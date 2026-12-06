"""Durable, project-scoped WeCom notifications, independent of video/TTS.

HTTP acceptance never marks a case as read or claimed. An uncertain POST is
kept for review instead of replaying it blindly.
"""
from __future__ import annotations

import html
import json
import os
import threading
import time
import uuid
from .alarm_receipts import alarm_priority,PRIORITY_LABELS,schedule_receipt_reminders,reminder_cancel_reason
from urllib.parse import urlencode

import httpx


class WeComSender:
    def __init__(self,client=None):
        self.client=client or httpx.Client(timeout=httpx.Timeout(5,connect=2),trust_env=False)
        self.cache={}
        self.cache_lock=threading.Lock()
        self.token_locks={}

    def close(self):self.client.close()

    def access_token(self,route,secret):
        # Different applications refresh independently; recipients sharing an
        # application reuse a single refresh even with concurrent senders.
        from .project_access import token_hash
        key=(route['corp_id'],token_hash(secret))
        with self.cache_lock:lock=self.token_locks.setdefault(key,threading.Lock())
        with lock:
            cached=self.cache.get(key)
            if cached and cached[1]>time.monotonic():return cached[0],key
            response=self.client.get('https://qyapi.weixin.qq.com/cgi-bin/gettoken',
                params=dict(corpid=route['corp_id'],corpsecret=secret))
            response.raise_for_status();data=response.json()
            if data.get('errcode') or not data.get('access_token'):return None,key
            token=data['access_token']
            self.cache[key]=(token,time.monotonic()+max(0,min(int(data.get('expires_in',7200))-120,7000)))
            return token,key

    def send(self,route,binding,alarm):
        recipient=str(binding.get('provider_user_id',''))
        # WeCom reserves @all for a company-wide broadcast. It is never a
        # valid employee binding, even if configuration was edited directly.
        import re
        if not re.fullmatch(r'[a-zA-Z0-9_@.\-]{1,64}',recipient) or recipient.lower()=='@all':
            return dict(status='failed',reason='wecom_recipient_rejected')
        secret=os.environ.get(route['secret_env'],'')
        if not secret:return dict(status='blocked',reason='wecom_secret_not_configured')
        try:
            token,key=self.access_token(route,secret)
            if not token:return dict(status='blocked',reason='wecom_token_rejected')
        except (httpx.HTTPError,ValueError,TypeError):
            return dict(status='retry',reason='wecom_token_unavailable')
        labels={'trap':'疑似困人','door_block':'疑似挡门','door_cycle':'门异常','offline':'设备离线'}
        title=labels.get(alarm['alarm_type'],'电梯异常')
        if alarm.get('notification_kind')=='escalation':title='未接单提醒：'+title
        assignment=alarm.get('notification_kind','').startswith('case_assignment:')
        if assignment:title='任务转派：'+title
        reminder=alarm.get('notification_kind','').startswith('receipt_reminder:')
        if reminder:title='未确认提醒：'+title
        priority=alarm.get('notification_priority') or alarm_priority(alarm['alarm_type'],alarm.get('level',''))
        title='【'+PRIORITY_LABELS[priority]+'】'+title
        description='<div>'+html.escape(alarm['elevator_name'] or '电梯')+'</div><div>'+html.escape(alarm['location'] or '')+'</div><div>'+html.escape(alarm['occurred_at'] or '')+'</div><div>请打开详情确认收到、查看现场图片并接单，图片保存后自动更新</div>'
        if reminder:description+='<div>这是第'+str(alarm['notification_kind'].split(':')[1])+'次未确认提醒</div>'
        if assignment:description+='<div>主管已将本任务转派给您，请查看记录并重新确认到场。任务版本：'+html.escape(alarm['notification_kind'].split(':',1)[1])+'</div>'
        payload=dict(touser=binding['provider_user_id'],agentid=int(route['agent_id']),msgtype='textcard',
            textcard=dict(title=title,description=description,
                url=route['public_base_url'].rstrip('/')+'/m?'+urlencode({'alarm':alarm['id']}),btntxt='查看转派任务' if assignment else '查看并确认'),
            enable_duplicate_check=1,duplicate_check_interval=1800)
        # Each intended reminder has distinct visible text; delivery retries
        # for that same round keep identical content for provider deduplication.
        try:
            response=self.client.post('https://qyapi.weixin.qq.com/cgi-bin/message/send',params={'access_token':token},json=payload)
            response.raise_for_status();data=response.json()
        except (httpx.HTTPError,ValueError,TypeError):
            return dict(status='uncertain',reason='wecom_send_response_unknown')
        if data.get('errcode'):
            if data['errcode'] in {40014,42001}:
                with self.cache_lock:
                    if self.cache.get(key,(None,))[0]==token:self.cache.pop(key,None)
                return dict(status='retry',reason='wecom_token_expired')
            if data['errcode']==45009:return dict(status='retry',reason='wecom_rate_limited')
            return dict(status='failed',reason='wecom_message_rejected')
        if data.get('invaliduser') or data.get('invalidparty') or data.get('invalidtag'):
            return dict(status='failed',reason='wecom_recipient_rejected')
        if not data.get('msgid'):
            return dict(status='uncertain',reason='wecom_message_id_missing')
        return dict(status='provider_accepted',reason='human_acknowledgement_pending',message_id=str(data['msgid'])[:256])


class ProjectNotificationWorker:
    def __init__(self,store,sender=None,worker_count=2):
        self.store=store;self.sender=sender or WeComSender()
        self.stop_event=threading.Event();self.thread=None;self.threads=[]
        self.worker_count=max(1,min(int(worker_count),4))
        self.health_lock=threading.Lock();self.heartbeat_at=0
        self.last_error_type='';self.error_count=0;self.last_error_at=0;self.last_success_at=0
        self.next_escalation_at=0;self.closed=False
        self.heartbeats={}

    def start(self):
        if any(t.is_alive() for t in self.threads):return
        if self.closed:raise RuntimeError('notification_worker_already_closed')
        self.threads=[threading.Thread(target=self._loop,name=f'project-notification-outbox-{i}',daemon=True)
            for i in range(self.worker_count)]
        self.thread=self.threads[0]
        for thread in self.threads:thread.start()

    def stop(self):
        self.stop_event.set()
        deadline=time.monotonic()+12
        for thread in self.threads:thread.join(timeout=max(0,deadline-time.monotonic()))
        if not any(t.is_alive() for t in self.threads) and not self.closed:
            self.sender.close();self.closed=True

    def health(self):
        with self.health_lock:
            live=sum(t.is_alive() for t in self.threads)
            ages={t.name:round(max(0,time.time()-self.heartbeats.get(t.name,time.time())),1) for t in self.threads}
            return dict(status='stopped' if self.stop_event.is_set() else
                'not_started' if not self.threads else 'healthy' if live==self.worker_count and max(ages.values(),default=0)<=20 and self.last_success_at>=self.last_error_at else 'degraded',
                live_workers=live,worker_count=self.worker_count,error_count=self.error_count,
                last_error_type=self.last_error_type,last_error_at=self.last_error_at,
                worker_heartbeat_ages=ages,
                heartbeat_age_seconds=round(max(0,time.time()-self.heartbeat_at),1) if self.heartbeat_at else None)

    def _loop(self):
        while not self.stop_event.is_set():
            with self.health_lock:
                self.heartbeat_at=time.time()
                self.heartbeats[threading.current_thread().name]=self.heartbeat_at
                escalate=time.monotonic()>=self.next_escalation_at
                if escalate:self.next_escalation_at=time.monotonic()+1
            try:
                if escalate:
                    self.escalate_unclaimed()
                    schedule_receipt_reminders(self.store)
                processed=self.run_once()
                with self.health_lock:self.last_success_at=time.time()
            except Exception as exc:
                # Never print network exceptions containing tokens/URLs.
                processed=False
                with self.health_lock:
                    self.error_count+=1;self.last_error_type=type(exc).__name__;self.last_error_at=time.time()
            if not processed:self.stop_event.wait(.25)

    def escalate_unclaimed(self):
        with self.store.db._get_connection(write=True) as conn:
            candidates=conn.execute('''SELECT DISTINCT n.alarm_id,n.project_id FROM access_notifications n
                JOIN alarms a ON a.id=n.alarm_id
                LEFT JOIN access_cases c ON c.alarm_id=a.id
                WHERE n.kind='initial' AND n.status='provider_accepted' AND COALESCE(NULLIF(n.accepted_at,0),n.available_at)<?
                AND a.status='pending' AND (c.state IS NULL OR c.state='waiting')
                AND NOT EXISTS(SELECT 1 FROM access_notifications e WHERE e.alarm_id=n.alarm_id AND e.kind='escalation')
                LIMIT 20''',(time.time()-60,)).fetchall()
            for alarm in candidates:
                managers=conn.execute('''SELECT m.user_id FROM access_memberships m JOIN access_users u ON u.id=m.user_id
                    WHERE m.project_id=? AND m.role='manager' AND m.on_duty=1 AND m.notify_enabled=1 AND u.is_active=1''',(alarm['project_id'],)).fetchall()
                if not managers:
                    conn.execute('''INSERT OR IGNORE INTO access_notifications
                        (id,alarm_id,project_id,user_id,kind,status,available_at,created_at,reason)
                        VALUES (?,?,?,'','escalation','blocked',?,?,'escalation_manager_missing')''',
                        (uuid.uuid4().hex,alarm['alarm_id'],alarm['project_id'],time.time(),time.time()))
                for manager in managers:
                    conn.execute('''INSERT OR IGNORE INTO access_notifications(id,alarm_id,project_id,user_id,kind,available_at,created_at)
                        VALUES (?,?,?,?,'escalation',?,?)''',(uuid.uuid4().hex,alarm['alarm_id'],alarm['project_id'],manager['user_id'],time.time(),time.time()))

    def run_once(self):
        now=time.time()
        started=time.monotonic()
        with self.store.db._get_connection(write=True) as conn:
            conn.execute('BEGIN IMMEDIATE')
            # A crashed process may already have sent the HTTP request.
            conn.execute("""UPDATE access_notification_attempts SET status='uncertain',reason='worker_interrupted_review_required',finished_at=?
                WHERE status='sending' AND notification_id IN (SELECT id FROM access_notifications WHERE status='sending' AND lease_until<?)""",(now,now))
            conn.execute("UPDATE access_notifications SET status='uncertain',reason='worker_interrupted_review_required',finished_at=? WHERE status='sending' AND lease_until<?",(now,now))
            row=conn.execute("""SELECT n.* FROM access_notifications n LEFT JOIN alarms a ON a.id=n.alarm_id
                LEFT JOIN access_alarm_response_rules r ON r.alarm_id=a.id
                WHERE n.status IN ('queued','retry') AND n.available_at<=?
                ORDER BY CASE COALESCE(r.priority,CASE WHEN a.alarm_type='trap' OR a.level='emergency' THEN 'p1'
                    WHEN a.alarm_type IN ('door_block','door_cycle') OR a.level='critical' THEN 'p2' ELSE 'p3' END)
                    WHEN 'p1' THEN 0 WHEN 'p2' THEN 1 ELSE 2 END,
                    CASE n.kind WHEN 'initial' THEN 0 ELSE 1 END,n.available_at,n.id LIMIT 1""",(now,)).fetchone()
            if not row:return False
            job=dict(row)
            assignment=job['kind'].startswith('case_assignment:')
            conn.execute("""UPDATE access_notifications SET status='sending',lease_until=?,attempts=attempts+1,
                started_at=?,finished_at=0,duration_ms=0,first_started_at=CASE WHEN first_started_at=0 THEN ? ELSE first_started_at END WHERE id=?""",(now+30,now,now,job['id']))
            attempt_id=conn.execute("""INSERT INTO access_notification_attempts(notification_id,attempt,started_at,status)
                VALUES (?,?,?,'sending')""",(job['id'],job['attempts']+1,now)).lastrowid
        with self.store.db._get_connection() as conn:
            member=conn.execute('''SELECT m.* FROM access_memberships m JOIN access_users u ON u.id=m.user_id
                JOIN access_projects p ON p.id=m.project_id
                WHERE m.project_id=? AND m.user_id=? AND (m.on_duty=1 OR ?=1) AND m.notify_enabled=1
                AND m.role!='viewer' AND u.is_active=1 AND p.is_active=1
                AND (?!='escalation' OR m.role='manager')''',(job['project_id'],job['user_id'],int(assignment),job['kind'])).fetchone()
            alarm=conn.execute('''SELECT a.*,r.priority AS notification_priority FROM alarms a JOIN access_alarm_projects p ON p.alarm_id=a.id
                LEFT JOIN access_alarm_response_rules r ON r.alarm_id=a.id
                WHERE a.id=? AND p.project_id=?''',(job['alarm_id'],job['project_id'])).fetchone()
            route=conn.execute('SELECT * FROM access_notification_routes WHERE project_id=?',(job['project_id'],)).fetchone()
            binding=conn.execute('SELECT * FROM access_notification_bindings WHERE user_id=? AND project_id=?',(job['user_id'],job['project_id'])).fetchone()
            simulated=conn.execute('SELECT 1 FROM access_simulations WHERE alarm_id=?',(job['alarm_id'],)).fetchone()
            receipt_reason=reminder_cancel_reason(conn,job,alarm) if alarm else ''
            case=conn.execute('SELECT * FROM access_cases WHERE alarm_id=?',(job['alarm_id'],)).fetchone() if assignment else None
            assignment_current=bool(assignment and case and alarm and alarm['status']=='handling' and case['state']=='accepted'
                and case['claimant_id']==job['user_id'] and str(case['version'])==job['kind'].split(':',1)[1])
        if simulated:result=dict(status='cancelled',reason='office_simulation_no_push')
        elif not member:result=dict(status='cancelled',reason='recipient_permission_revoked')
        elif assignment and not assignment_current:result=dict(status='cancelled',reason='case_assignment_superseded')
        elif not assignment and (not alarm or alarm['status']!='pending'):result=dict(status='cancelled',reason='alarm_already_handled')
        elif receipt_reason:result=dict(status='cancelled',reason=receipt_reason)
        elif not route or not route['enabled']:result=dict(status='blocked',reason='project_channel_not_enabled')
        elif not binding or binding['corp_id']!=route['corp_id']:result=dict(status='blocked',reason='project_user_binding_missing')
        else:
            try:result=self.sender.send(dict(route),dict(binding),dict(alarm,notification_kind=job['kind']))
            except Exception:result=dict(status='uncertain',reason='sender_outcome_unknown')
        attempts=job['attempts']+1
        if result['status']=='retry' and attempts>=4:result=dict(status='failed',reason='retry_limit_reached')
        finished=time.time();duration=round(max(0,(time.monotonic()-started)*1000),2)
        with self.store.db._get_connection(write=True) as conn:
            changed=conn.execute('''UPDATE access_notifications SET status=?,reason=?,message_id=?,available_at=?,lease_until=0,
                finished_at=?,duration_ms=?,accepted_at=CASE WHEN ?='provider_accepted' THEN ? ELSE accepted_at END
                WHERE id=? AND status='sending' AND started_at=?''',
                (result['status'],result.get('reason',''),result.get('message_id',''),finished+(min(300,5*2**attempts) if result['status']=='retry' else 0),
                 finished,duration,result['status'],finished,job['id'],now)).rowcount
            if changed:
                conn.execute('UPDATE access_notification_attempts SET finished_at=?,duration_ms=?,status=?,reason=? WHERE id=?',
                    (finished,duration,result['status'],result.get('reason',''),attempt_id))
        return True
