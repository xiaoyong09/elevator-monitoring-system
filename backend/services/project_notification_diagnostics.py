"""Read-only notification readiness and timings. Never contacts a provider."""
import os
import re
import time
from urllib.parse import urlparse


def notification_metrics(row):
    item=dict(row)
    created=item.get('created_at',0)
    first=item.get('first_started_at',0)
    accepted=item.get('accepted_at',0)
    item['queue_wait_ms']=round(max(0,first-created)*1000,2) if created and first else None
    item['platform_latency_ms']=round(max(0,accepted-created)*1000,2) if created and accepted else None
    return item


def project_notification_status(store,project,worker=None):
    now=time.time()
    with store.db._get_connection() as conn:
        route=conn.execute('SELECT * FROM access_notification_routes WHERE project_id=?',(project,)).fetchone()
        members=conn.execute('''SELECT u.id,u.display_name,m.role,b.corp_id,b.provider_user_id FROM access_memberships m
            JOIN access_users u ON u.id=m.user_id
            LEFT JOIN access_notification_bindings b ON b.user_id=m.user_id AND b.project_id=m.project_id
            WHERE m.project_id=? AND m.on_duty=1 AND m.notify_enabled=1 AND m.role!='viewer' AND u.is_active=1''',(project,)).fetchall()
        counts={row['status']:row['n'] for row in conn.execute('''SELECT status,COUNT(*) AS n FROM access_notifications
            WHERE project_id=? GROUP BY status''',(project,))}
        oldest=conn.execute('''SELECT MIN(created_at) FROM access_notifications WHERE project_id=? AND status IN ('queued','retry')
            AND available_at<=? AND created_at>0''',(project,now)).fetchone()[0]
    recipients=[]
    for row in members:
        valid=bool(route and row['corp_id']==route['corp_id'] and row['provider_user_id']
            and re.fullmatch(r'[a-zA-Z0-9_@.\-]{1,64}',row['provider_user_id']) and row['provider_user_id'].lower()!='@all')
        recipients.append(dict(user_id=row['id'],display_name=row['display_name'],role=row['role'],binding_ready=valid))
    url=urlparse(route['public_base_url']) if route else None
    health=worker.health() if worker else dict(status='not_started',live_workers=0,worker_count=0)
    checks=[
        dict(code='channel_enabled',label='本项目通知已启用',ok=bool(route and route['enabled'])),
        dict(code='application_configured',label='企业与应用编号完整',ok=bool(route and route['corp_id'].strip() and route['agent_id'].isdigit())),
        dict(code='secret_configured',label='后端已读取密钥环境变量',ok=bool(route and os.environ.get(route['secret_env']))),
        dict(code='https_configured',label='手机HTTPS根地址已配置',ok=bool(url and url.scheme=='https' and url.hostname
            and not url.username and not url.password and not url.query and not url.fragment and url.path in {'','/'})),
        dict(code='recipients_ready',label='存在已绑定的当班接收人',ok=any(r['binding_ready'] for r in recipients)),
        dict(code='worker_ready',label='通知发送线程运行正常',ok=health['status']=='healthy'),
    ]
    return dict(project_id=project,checks=checks,recipients=recipients,worker=health,counts=counts,
        ready_for_attempt=all(c['ok'] for c in checks),all_recipients_ready=bool(recipients) and all(r['binding_ready'] for r in recipients),
        oldest_due_age_seconds=round(max(0,now-oldest),1) if oldest else None,network_verified=False)
