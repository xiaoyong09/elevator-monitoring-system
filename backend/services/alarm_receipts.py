"""Project-scoped human receipt confirmation and durable reminder rules."""
import json
import time
import uuid

from .project_access import AccessError

PRIORITY_LABELS={'p1':'P1紧急','p2':'P2重要','p3':'P3一般'}
DEFAULT_RULES={
    'p1':dict(ack_timeout_seconds=30,repeat_interval_seconds=60,max_repeats=3),
    'p2':dict(ack_timeout_seconds=120,repeat_interval_seconds=120,max_repeats=3),
    'p3':dict(ack_timeout_seconds=300,repeat_interval_seconds=300,max_repeats=2),
}


def alarm_priority(alarm_type,level):
    if alarm_type=='trap' or level=='emergency':return 'p1'
    if alarm_type in {'door_block','door_cycle'} or level=='critical':return 'p2'
    return 'p3'


def project_policy(conn,project):
    row=conn.execute('SELECT * FROM access_notification_policies WHERE project_id=?',(project,)).fetchone()
    return dict(ack_mode=row['ack_mode'] if row else 'any',rules=json.loads(row['rules_json']) if row else DEFAULT_RULES)


def snapshot_rule(conn,alarm_id,project,alarm_type,level):
    policy=project_policy(conn,project);priority=alarm_priority(alarm_type,level)
    rule=policy['rules'][priority]
    conn.execute('''INSERT OR IGNORE INTO access_alarm_response_rules
        (alarm_id,project_id,priority,ack_mode,ack_timeout_seconds,repeat_interval_seconds,max_repeats)
        VALUES (?,?,?,?,?,?,?)''',(alarm_id,project,priority,policy['ack_mode'],
        rule['ack_timeout_seconds'],rule['repeat_interval_seconds'],rule['max_repeats']))
    conn.execute('''INSERT OR IGNORE INTO access_alarm_receipt_targets(alarm_id,user_id)
        SELECT ?,m.user_id FROM access_memberships m JOIN access_users u ON u.id=m.user_id
        WHERE m.project_id=? AND m.on_duty=1 AND m.notify_enabled=1 AND m.role IN ('staff','manager') AND u.is_active=1''',
        (alarm_id,project))


def recipient_progress(initial,latest,*,confirmed,required,rule,now):
    """Explain the next actual step, including exhaustion and unknown delivery."""
    if confirmed:return dict(state='confirmed',next_reminder_at=None,reminder_round=0)
    if not required:return dict(state='out_of_scope',next_reminder_at=None,reminder_round=0)
    anchor=latest or initial
    number=int(latest['kind'].split(':')[1]) if latest else 0
    if not anchor:return dict(state='not_queued',next_reminder_at=None,reminder_round=number)
    status=anchor['status']
    if status in {'blocked','failed','uncertain'}:
        return dict(state={'blocked':'delivery_blocked','failed':'delivery_failed','uncertain':'delivery_unknown'}[status],
            next_reminder_at=None,reminder_round=number)
    if status in {'queued','retry','sending'}:
        return dict(state='reminder_sending' if latest else 'waiting_delivery',next_reminder_at=None,reminder_round=number)
    if status!='provider_accepted':return dict(state='stopped',next_reminder_at=None,reminder_round=number)
    if number>=rule['max_repeats']:return dict(state='reminder_exhausted',next_reminder_at=None,reminder_round=number)
    accepted=anchor['accepted_at'] or anchor['available_at']
    due=accepted+(rule['repeat_interval_seconds'] if latest else rule['ack_timeout_seconds'])
    return dict(state='reminder_due' if due<=now else 'waiting_confirmation',next_reminder_at=due,reminder_round=number)


def receipt_summary(conn,alarm,user=None):
    alarm=dict(alarm)
    rule=conn.execute('SELECT * FROM access_alarm_response_rules WHERE alarm_id=?',(alarm['id'],)).fetchone()
    snapshotted=bool(rule)
    if not rule:
        priority=alarm_priority(alarm['alarm_type'],alarm['level']);policy=project_policy(conn,alarm['project_id'])
        rule=dict(priority=priority,ack_mode=policy['ack_mode'],**policy['rules'][priority])
    else:rule=dict(rule)
    receipts=[dict(r) for r in conn.execute('''SELECT user_id,actor_name,confirmed_at,source FROM access_alarm_receipts
        WHERE alarm_id=? ORDER BY confirmed_at,user_id''',(alarm['id'],))]
    confirmed={r['user_id'] for r in receipts}
    notifications=[dict(r) for r in conn.execute("SELECT * FROM access_notifications WHERE alarm_id=? AND (kind='initial' OR kind LIKE 'receipt_reminder:%')",(alarm['id'],))]
    initial_by_user={r['user_id']:r for r in notifications if r['kind']=='initial'}
    latest_by_user={}
    for item in notifications:
        if item['kind'].startswith('receipt_reminder:'):
            previous=latest_by_user.get(item['user_id'])
            if not previous or int(item['kind'].split(':')[1])>int(previous['kind'].split(':')[1]):latest_by_user[item['user_id']]=item
    recipients=[]
    for row in conn.execute('''SELECT targets.user_id,n.status,u.display_name,u.is_active,m.role,m.on_duty,m.notify_enabled
        FROM (SELECT user_id FROM access_alarm_receipt_targets WHERE alarm_id=?
            UNION SELECT user_id FROM access_notifications WHERE alarm_id=? AND kind='initial' AND user_id!='') targets
        LEFT JOIN access_notifications n ON n.alarm_id=? AND n.user_id=targets.user_id AND n.kind='initial'
        LEFT JOIN access_users u ON u.id=targets.user_id
        LEFT JOIN access_memberships m ON m.user_id=targets.user_id AND m.project_id=?
        ORDER BY u.display_name''',(alarm['id'],alarm['id'],alarm['id'],alarm['project_id'])):
        eligible=bool(row['is_active'] and row['role'] in {'staff','manager'} and row['on_duty'] and row['notify_enabled'])
        recipients.append(dict(user_id=row['user_id'],display_name=row['display_name'] or '已移除员工',
            required=eligible,confirmed=row['user_id'] in confirmed,delivery_status=row['status'],
            **recipient_progress(initial_by_user.get(row['user_id']),latest_by_user.get(row['user_id']),
                confirmed=row['user_id'] in confirmed,required=eligible,rule=rule,now=time.time())))
    required=[r for r in recipients if r['required']]
    complete=bool(receipts) if rule['ack_mode']=='any' else bool(required) and all(r['confirmed'] for r in required)
    count=conn.execute("SELECT COUNT(*) FROM access_notifications WHERE alarm_id=? AND kind LIKE 'receipt_reminder:%'",(alarm['id'],)).fetchone()[0]
    simulated=bool(conn.execute('SELECT 1 FROM access_simulations WHERE alarm_id=?',(alarm['id'],)).fetchone())
    unconfirmed=[r for r in required if not r['confirmed']]
    states={r['state'] for r in unconfirmed}
    if alarm['status']!='pending':progress='stopped'
    elif complete:progress='receipt_complete'
    elif simulated:progress='simulation'
    elif not snapshotted:progress='legacy'
    elif not required:progress='no_recipient'
    elif rule['max_repeats']==0:progress='disabled'
    else:progress=next((state for state in ('delivery_unknown','delivery_failed','delivery_blocked','not_queued','reminder_exhausted',
        'reminder_sending','reminder_due','waiting_delivery','waiting_confirmation') if state in states),'stopped')
    future=[r['next_reminder_at'] for r in unconfirmed if r['next_reminder_at'] and progress not in {'stopped','receipt_complete','simulation','legacy','disabled','no_recipient'}]
    attention=progress in {'no_recipient','delivery_unknown','delivery_failed','delivery_blocked','not_queued','reminder_exhausted'}
    active=progress in {'reminder_sending','reminder_due','waiting_confirmation','waiting_delivery'}
    return dict(priority=rule['priority'],priority_label=PRIORITY_LABELS[rule['priority']],ack_mode=rule['ack_mode'],
        ack_timeout_seconds=rule['ack_timeout_seconds'],repeat_interval_seconds=rule['repeat_interval_seconds'],max_repeats=rule['max_repeats'],
        complete=complete,confirmed_count=len(receipts),required_count=len(required),recipients=recipients,confirmations=receipts,
        my_confirmed=bool(user and user['id'] in confirmed),reminder_notification_count=count,
        reminders_active=active,progress=progress,next_reminder_at=min(future) if future else None,
        needs_manual_attention=attention,exhausted_count=sum(r['state']=='reminder_exhausted' for r in unconfirmed),
        delivery_issue_count=sum(r['state'] in {'delivery_unknown','delivery_failed','delivery_blocked','not_queued'} for r in unconfirmed),
        rule_snapshotted=snapshotted)


def confirm_receipt_conn(store,conn,user,alarm_id,source='button'):
    row=conn.execute('''SELECT a.*,p.project_id FROM alarms a JOIN access_alarm_projects p ON p.alarm_id=a.id WHERE a.id=?''',(alarm_id,)).fetchone()
    if not row:raise AccessError('resource_not_found',404)
    store.require_project(conn,user,row['project_id'],write=True)
    inserted=conn.execute('''INSERT OR IGNORE INTO access_alarm_receipts(alarm_id,user_id,actor_name,confirmed_at,source)
        VALUES (?,?,?,?,?)''',(alarm_id,user['id'],user['display_name'],time.time(),source)).rowcount
    if inserted:store.audit(conn,user['id'],row['project_id'],'alarm.confirm_receipt',alarm_id,dict(source=source))
    summary=receipt_summary(conn,row,user)
    if summary['complete']:
        conn.execute("""UPDATE access_notifications SET status='cancelled',reason='receipt_confirmed'
            WHERE alarm_id=? AND kind LIKE 'receipt_reminder:%' AND status IN ('queued','retry')""",(alarm_id,))
    else:
        conn.execute("""UPDATE access_notifications SET status='cancelled',reason='recipient_already_confirmed'
            WHERE alarm_id=? AND user_id=? AND kind LIKE 'receipt_reminder:%' AND status IN ('queued','retry')""",(alarm_id,user['id']))
    return summary


def schedule_receipt_reminders(store):
    now=time.time()
    with store.db._get_connection(write=True) as conn:
        conn.execute('BEGIN IMMEDIATE')
        candidates=conn.execute('''SELECT a.*,r.project_id,r.ack_mode,r.ack_timeout_seconds,r.repeat_interval_seconds,r.max_repeats
            FROM access_alarm_response_rules r JOIN alarms a ON a.id=r.alarm_id
            WHERE a.status='pending' AND r.max_repeats>0
            AND NOT EXISTS(SELECT 1 FROM access_simulations s WHERE s.alarm_id=a.id)
            AND NOT (r.ack_mode='any' AND EXISTS(SELECT 1 FROM access_alarm_receipts c WHERE c.alarm_id=a.id))
            AND EXISTS(SELECT 1 FROM access_notifications n
                JOIN access_memberships m ON m.user_id=n.user_id AND m.project_id=n.project_id
                JOIN access_users u ON u.id=m.user_id
                LEFT JOIN access_notifications last ON last.id=(SELECT newer.id FROM access_notifications newer
                    WHERE newer.alarm_id=n.alarm_id AND newer.user_id=n.user_id AND newer.kind LIKE 'receipt_reminder:%'
                    ORDER BY CAST(SUBSTR(newer.kind,18) AS INTEGER) DESC LIMIT 1)
                WHERE n.alarm_id=a.id AND n.kind='initial' AND n.status='provider_accepted'
                AND u.is_active=1 AND m.on_duty=1 AND m.notify_enabled=1 AND m.role IN ('staff','manager')
                AND NOT EXISTS(SELECT 1 FROM access_alarm_receipts c WHERE c.alarm_id=a.id AND c.user_id=n.user_id)
                AND COALESCE(last.status,n.status)='provider_accepted'
                AND COALESCE(CAST(SUBSTR(last.kind,18) AS INTEGER),0)<r.max_repeats
                AND (CASE WHEN last.id IS NULL THEN COALESCE(NULLIF(n.accepted_at,0),n.available_at)+r.ack_timeout_seconds
                    ELSE COALESCE(NULLIF(last.accepted_at,0),last.available_at)+r.repeat_interval_seconds END)<=?)
            ORDER BY r.priority,a.occurred_at LIMIT 100''',(now,)).fetchall()
        for alarm in candidates:
            summary=receipt_summary(conn,alarm)
            if summary['complete']:continue
            for recipient in summary['recipients']:
                if not recipient['required'] or recipient['confirmed']:continue
                initial=conn.execute("SELECT * FROM access_notifications WHERE alarm_id=? AND user_id=? AND kind='initial'",(alarm['id'],recipient['user_id'])).fetchone()
                if not initial or initial['status']!='provider_accepted':continue
                previous=conn.execute("""SELECT * FROM access_notifications WHERE alarm_id=? AND user_id=?
                    AND kind LIKE 'receipt_reminder:%' ORDER BY CAST(SUBSTR(kind,18) AS INTEGER) DESC LIMIT 1""",(alarm['id'],recipient['user_id'])).fetchone()
                number=int(previous['kind'].split(':')[1])+1 if previous else 1
                if number>alarm['max_repeats']:continue
                anchor=previous or initial
                if anchor['status']!='provider_accepted':continue
                accepted=anchor['accepted_at'] or anchor['available_at']
                interval=alarm['repeat_interval_seconds'] if previous else alarm['ack_timeout_seconds']
                if accepted+interval>now:continue
                # A recent manager escalation can carry this reminder;
                # wait one interval before prompting that same recipient again.
                duplicate=conn.execute("""SELECT 1 FROM access_notifications WHERE alarm_id=? AND user_id=? AND kind='escalation'
                    AND created_at>? AND status NOT IN ('failed','blocked','uncertain','cancelled')""",(alarm['id'],recipient['user_id'],now-interval)).fetchone()
                if duplicate:continue
                conn.execute('''INSERT OR IGNORE INTO access_notifications
                    (id,alarm_id,project_id,user_id,kind,available_at,created_at) VALUES (?,?,?,?,?,?,?)''',
                    (uuid.uuid4().hex,alarm['id'],alarm['project_id'],recipient['user_id'],f'receipt_reminder:{number}',now,now))


def reminder_cancel_reason(conn,job,alarm):
    if not job['kind'].startswith('receipt_reminder:'):return ''
    summary=receipt_summary(conn,dict(alarm,project_id=job['project_id']))
    if summary['complete']:return 'receipt_confirmed'
    if any(r['user_id']==job['user_id'] for r in summary['confirmations']):return 'recipient_already_confirmed'
    return ''
