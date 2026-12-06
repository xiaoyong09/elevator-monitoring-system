"""Loopback-only H5 integration fixture, without cameras, audio or push workers.

Run: python -m scripts.serve_project_access_demo --port 8766
All records and disposable credentials are synthetic; never imports live config.
"""
from pathlib import Path
from types import SimpleNamespace
import argparse
from datetime import datetime,timedelta

from fastapi import FastAPI, WebSocket
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

from backend.api.project_access import router as access_router
from backend.api.auth import router as auth_router
from backend.runtime_context import RuntimeContext, bind_runtime
from backend.models.alarm import Alarm, AlarmType
from backend.models.elevator import Elevator
from backend.services.database import DatabaseService
from backend.services.project_access_guard import ProjectAccessGuard

DEMO_PASSWORD = 'demo-only-passphrase-42'
DEMO_OWNER = 'demo-only-owner-access-token'


def create_demo(root=None):
    source=Path(__file__).resolve().parents[1]
    root=Path(root or source/'build/project-access-demo').resolve()
    db=DatabaseService(str(root/'data/elevator.db'));store=db.project_access
    with db._get_connection() as conn:seeded=conn.execute('SELECT 1 FROM access_users').fetchone()
    if not seeded:
        a=store.create_project('滨江花园 · A项目','demo',is_test=True)['id']
        b=store.create_project('云庭小区 · B项目','demo',is_test=True)['id']
        for name, display, project, role in [('demo_a','张师傅',a,'staff'),('demo_b','李师傅',b,'staff'),('demo_manager','王主管',a,'manager')]:
            user=store.create_user(name,display,DEMO_PASSWORD,False,'demo')
            store.set_membership(user['id'],project,role,True,True,'demo')
        # One employee can switch explicitly between two authorized projects.
        multi=store.create_user('demo_multi','巡检主管',DEMO_PASSWORD,False,'demo')
        for project in (a,b):store.set_membership(multi['id'],project,'manager',True,True,'demo')
        folder=root/'logs/alarms';folder.mkdir(parents=True,exist_ok=True)
        from PIL import Image,ImageDraw
        image=Image.new('RGB',(640,360),'#233849');draw=ImageDraw.Draw(image)
        draw.rectangle((210,25,430,330),fill='#7890a0',outline='#dee5ec',width=5)
        draw.line((320,25,320,330),fill='#243546',width=5)
        draw.text((20,20),'SYNTHETIC TEST EVIDENCE - NOT A REAL ELEVATOR',fill='white')
        image.save(folder/'demo.jpg')
        before=image.copy();before_draw=ImageDraw.Draw(before)
        before_draw.rectangle((275,30,365,325),fill='#182833')
        before_draw.text((20,335),'CONTEXT FRAME: TWO SECONDS BEFORE EVENT',fill='white')
        before.save(folder/'demo-before.jpg')
        for identifier,project,name in [('a',a,'A区1号楼电梯'),('b',b,'B区2号楼电梯')]:
            db.save_elevator(Elevator(id='demo-'+identifier,name=name,location='测试环境 · '+name))
            store.assign_elevator('demo-'+identifier,project,'demo')
            for suffix,kind in [('trap',AlarmType.TRAP),('door',AlarmType.DOOR_BLOCK)]:
                stamp=datetime.now()
                db.save_alarm(Alarm(id=f'demo-{identifier}-{suffix}',elevator_id='demo-'+identifier,elevator_name=name,
                    alarm_type=kind,occurred_at=stamp,location='测试环境 · '+name,
                    description='使用合成图片验证手机端取证展示，非真实电梯报警。',
                    images=['logs/alarms/demo.jpg','logs/alarms/demo-before.jpg'],extra_data={
                        'snapshot_capture':dict(success=True,paired=True,source='decision_frame_at_trigger',captured_at=stamp.isoformat(),frame_id=52),
                        'post_processing':dict(status='completed'),
                        'evidence_frames':[dict(path='logs/alarms/demo-before.jpg',captured_at=(stamp-timedelta(seconds=2)).isoformat(),offset_seconds=-2)],
                    }))
    app=FastAPI()
    bind_runtime(app,RuntimeContext(db_service=db,runtime_root=root,
        system_config=SimpleNamespace(auth_enabled=True,operator_token=DEMO_OWNER)))
    app.add_middleware(ProjectAccessGuard)
    app.include_router(access_router);app.include_router(auth_router)
    @app.get('/api/elevators')
    def elevators():return [e.to_dict() for e in db.get_all_elevators()]
    @app.get('/api/alarms')
    def alarms():return [a.to_dict() for a in db.get_alarms()]
    @app.get('/api/wechat/status')
    def wechat():return dict(enabled=False)
    @app.get('/api/system/deployment-readiness')
    def ready():return dict(ready=True,checks=[],blockers=[])
    @app.websocket('/ws/alarms')
    async def socket(ws:WebSocket):
        await ws.accept()
        try:
            while True:
                if await ws.receive_text()=='ping':await ws.send_text('pong')
        except Exception:pass
    dist=source/'frontend/dist'
    app.mount('/assets',StaticFiles(directory=str(dist/'assets')),name='assets')
    @app.get('/{path:path}')
    def index(path:str):return FileResponse(dist/'index.html',headers={'Cache-Control':'no-store'})
    return app


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8766)
    parser.add_argument('--root',type=Path)
    args=parser.parse_args()
    uvicorn.run(create_demo(args.root),host='127.0.0.1',port=args.port,access_log=False)
