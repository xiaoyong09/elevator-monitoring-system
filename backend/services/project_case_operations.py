"""Manager handovers and follow-up lists use project authorization and case versions."""
import json
import time
import uuid
from datetime import datetime

from .project_access import AccessError
from .alarm_receipts import receipt_summary,alarm_priority,PRIORITY_LABELS

PRIORITY_SQL="COALESCE(r.priority,CASE WHEN a.alarm_type='trap' OR a.level='emergency' THEN 'p1' WHEN a.alarm_type IN ('door_block','door_cycle') OR a.level='critical' THEN 'p2' ELSE 'p3' END)"


def case_candidates(store,user,alarm_id):
    with store.db._get_connection() as conn:
        alarm=conn.execute('SELECT project_id FROM access_alarm_projects WHERE alarm_id=?',(alarm_id,)).fetchone()
        if not alarm:raise AccessError('resource_not_found',404)
        store.require_project(conn,user,alarm['project_id'],manager=True)
        return [dict(r) for r in conn.execute('''SELECT u.id,u.display_name,m.role,m.on_duty FROM access_users u
            JOIN access_memberships m ON m.user_id=u.id WHERE m.project_id=? AND u.is_active=1
            AND m.role IN ('staff','manager') ORDER BY m.on_duty DESC,u.display_name''',(alarm['project_id'],))]


def transfer_case(store,user,alarm_id,target_id,note,version):
    if not note.strip() or len(note)>2000:raise AccessError('transfer_reason_required')
    with store.db._get_connection(write=True) as conn:
        conn.execute('BEGIN IMMEDIATE')
        alarm=conn.execute('''SELECT a.*,p.project_id FROM alarms a JOIN access_alarm_projects p ON p.alarm_id=a.id
            WHERE a.id=?''',(alarm_id,)).fetchone()
        if not alarm:raise AccessError('resource_not_found',404)
        store.require_project(conn,user,alarm['project_id'],manager=True)
        case=conn.execute('SELECT * FROM access_cases WHERE alarm_id=?',(alarm_id,)).fetchone()
        if not case or case['state'] not in {'accepted','arrived'} or alarm['status']!='handling':
            raise AccessError('case_not_transferable',409)
        if case['version']!=version:raise AccessError('case_changed_refresh',409)
        if target_id==case['claimant_id']:raise AccessError('case_already_assigned_to_employee',409)
        target=conn.execute('''SELECT u.* FROM access_users u JOIN access_memberships m ON m.user_id=u.id
            WHERE u.id=? AND u.is_active=1 AND m.project_id=? AND m.role IN ('staff','manager')''',(target_id,alarm['project_id'])).fetchone()
        if not target:raise AccessError('transfer_target_not_authorized',422)
        stamp=datetime.now().isoformat();now=time.time()
        event=dict(action='transfer',at=stamp,actor_id=user['id'],actor_name=user['display_name'],note=note.strip(),
            from_claimant_id=case['claimant_id'],target_id=target_id,target_name=target['display_name'],handler_name=target['display_name'])
        events=json.loads(case['timeline_json']);events.append(event)
        conn.execute("UPDATE access_cases SET state='accepted',claimant_id=?,version=version+1,timeline_json=? WHERE alarm_id=?",(target_id,json.dumps(events,ensure_ascii=False),alarm_id))
        conn.execute('UPDATE alarms SET handler=?,handle_note=?,updated_at=? WHERE id=?',(target['display_name'],note.strip(),stamp,alarm_id))
        for order in conn.execute('SELECT id,timeline_json FROM work_orders WHERE alarm_id=?',(alarm_id,)).fetchall():
            timeline=json.loads(order['timeline_json'] or '[]')
            timeline.append(dict(type='mobile_transfer',at=stamp,operator_id=user['id'],operator_name=user['display_name'],
                note=note.strip(),target_id=target_id,target_name=target['display_name']))
            conn.execute("UPDATE work_orders SET status='handling',notes=?,updated_at=?,timeline_json=? WHERE id=?",(note.strip(),stamp,json.dumps(timeline,ensure_ascii=False),order['id']))
        # Unsent notices for previous handovers must never reach the old owner.
        conn.execute("""UPDATE access_notifications SET status='cancelled',reason='case_assignment_superseded'
            WHERE alarm_id=? AND kind LIKE 'case_assignment:%' AND status IN ('queued','retry')""",(alarm_id,))
        simulated=conn.execute('SELECT 1 FROM access_simulations WHERE alarm_id=?',(alarm_id,)).fetchone()
        if not simulated:
            conn.execute('''INSERT INTO access_notifications(id,alarm_id,project_id,user_id,kind,available_at,created_at)
                VALUES (?,?,?,?,?,?,?)''',(uuid.uuid4().hex,alarm_id,alarm['project_id'],target_id,f'case_assignment:{version+1}',now,now))
        store.audit(conn,user['id'],alarm['project_id'],'case.transfer',alarm_id,dict(target_id=target_id,version=version+1,note=note.strip()))
    return dict(state='accepted',claimant_id=target_id,version=version+1,timeline=events,notification_queued=not bool(simulated))


def project_followups(store,user,project,*,priority='',status='pending',before='',limit=30):
    if priority not in {'','p1','p2','p3'} or status not in {'pending','handling','resolved'}:raise AccessError('invalid_followup_filter',422)
    limit=max(1,min(limit,50));clauses=['p.project_id=?','a.status=?'];args=[project,status]
    if priority:clauses.append(PRIORITY_SQL+'=?');args.append(priority)
    if before:
        try:rank,stamp,identifier=before.split('|',2)
        except ValueError:raise AccessError('invalid_followup_cursor',422)
        clauses.append(f'({PRIORITY_SQL}>? OR ({PRIORITY_SQL}=? AND (a.occurred_at>? OR (a.occurred_at=? AND a.id>?))))')
        args.extend([rank,rank,stamp,stamp,identifier])
    with store.db._get_connection() as conn:
        store.require_project(conn,user,project,manager=True)
        rows=conn.execute(f'''SELECT a.*,p.project_id,c.state AS case_state,c.claimant_id,c.version,{PRIORITY_SQL} AS priority
            FROM alarms a JOIN access_alarm_projects p ON p.alarm_id=a.id
            LEFT JOIN access_cases c ON c.alarm_id=a.id LEFT JOIN access_alarm_response_rules r ON r.alarm_id=a.id
            WHERE '''+' AND '.join(clauses)+f' ORDER BY {PRIORITY_SQL},a.occurred_at,a.id LIMIT ?',(*args,limit)).fetchall()
        counts={r['status']:r['n'] for r in conn.execute('''SELECT a.status,COUNT(*) AS n FROM alarms a
            JOIN access_alarm_projects p ON p.alarm_id=a.id WHERE p.project_id=? GROUP BY a.status''',(project,))}
        items=[]
        for row in rows:
            receipt=receipt_summary(conn,row,user)
            claimant=None
            if row['claimant_id']:
                claimant=conn.execute('''SELECT u.display_name,u.is_active,m.role FROM access_users u LEFT JOIN access_memberships m
                    ON m.user_id=u.id AND m.project_id=? WHERE u.id=?''',(project,row['claimant_id'])).fetchone()
            claimant_available=bool(claimant and claimant['is_active'] and claimant['role'] in {'staff','manager'})
            first=conn.execute("SELECT MIN(COALESCE(NULLIF(accepted_at,0),available_at)) FROM access_notifications WHERE alarm_id=? AND kind='initial' AND status='provider_accepted'",(row['id'],)).fetchone()[0]
            claim_overdue=bool(row['status']=='pending' and first and first+60<=time.time())
            flags=[]
            if row['status']=='pending':
                if receipt['complete']:flags.append('confirmed_unclaimed')
                if claim_overdue:flags.append('claim_overdue')
                if receipt['needs_manual_attention']:flags.append(receipt['progress'])
            elif row['status']=='handling' and row['case_state'] in {'accepted','arrived'} and not claimant_available:flags.append('claimant_unavailable')
            assignment=conn.execute('''SELECT status,reason FROM access_notifications WHERE alarm_id=? AND user_id=? AND kind=?''',
                (row['id'],row['claimant_id'] or '',f"case_assignment:{row['version']}")).fetchone() if row['status']=='handling' else None
            if assignment and 'claimant_unavailable' not in flags and (assignment['status'] in {'blocked','failed','uncertain'} or (assignment['status']=='cancelled' and assignment['reason']=='recipient_permission_revoked')):
                flags.append('assignment_delivery_unknown' if assignment['status']=='uncertain' else 'assignment_delivery_failed')
            if row['status']=='resolved':flags.append('awaiting_review')
            if not flags:flags.append('awaiting_claim' if row['status']=='pending' else 'in_progress')
            items.append(dict(id=row['id'],elevator_name=row['elevator_name'],alarm_type=row['alarm_type'],status=row['status'],
                occurred_at=row['occurred_at'],priority=row['priority'],priority_label=PRIORITY_LABELS[row['priority']],
                case_state=row['case_state'],claimant_name=claimant['display_name'] if claimant else '',
                claimant_available=claimant_available,flags=flags,receipt_progress=receipt['progress'],
                confirmed_count=receipt['confirmed_count'],required_count=receipt['required_count'],
                next_reminder_at=receipt['next_reminder_at'],needs_manual_attention=receipt['needs_manual_attention'] or claim_overdue or any(f in flags for f in ('claimant_unavailable','assignment_delivery_failed','assignment_delivery_unknown'))))
    return dict(items=items,counts=counts,next_cursor=(rows[-1]['priority']+'|'+rows[-1]['occurred_at']+'|'+rows[-1]['id']) if len(rows)==limit else '')
