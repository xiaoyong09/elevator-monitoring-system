"""Build the December rectification workbook and traceable verification summaries."""
from pathlib import Path
import hashlib
import json
import sys
from collections import Counter

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.video_pilot_release import RELEASE
from backend.core.doorway_obstruction import FailedClosureEvidence
from backend.core.state_machine import StateMachine, StateConfig


def main():
    reports = ROOT / 'logs/field-fix-20261201'
    reports.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    sheet = wb.active
    sheet.title = '整改清单'
    sheet.append(['编号', '问题或能力', '优先级', '本轮处理', '验证范围', '现场复测要求', '限制', '现场结论', '回传证据'])
    entries = [
        ['OB-01', '静止纸箱/垃圾桶不报警', 'P0', '新增人工确认的多帧空门口参考，跨开关门和重启保存', '持久参考与首帧已有物体的合成回归', '采集空参考后，纸箱/垃圾桶分别至少3次；空门口负例', '未完成现场复测；无基线时不可认为静止物体能力就绪'],
        ['OB-02', '身体挡门60秒阈值实际偏晚', 'P1', '门计时独立于人员证据；确认与超时并行', '60秒有效时间与慢处理时间增量测试', '身体挡门至少3次，对齐门态/目标/抑制/报警时刻', '有效观测阈值不等同任何条件下墙钟第60秒'],
        ['JC-01', '果核/小石子等小异物', 'P0', '通过至少3次关门失败重开且持续未关好推断疑似受阻', '门相位序列正例与正常周期/通行/反光/断流负例', '获准的既有录像或测试台模拟；不在运行梯制造卡门', '不识别果核种类；动作/门缝不可见时仍可漏检'],
        ['SV-01', '偶发后端不可用', 'P0', '独立健康核验、守护受控服务、限次恢复、进程/数据库诊断', '服务退出与挂起恢复、拒绝重复实例、无残留进程', '保留异常时诊断；确认监控设备恢复最新帧', '原始现场根因未证实；进程健康不等同摄像头健康'],
        ['BUG08', '门区金属反光', 'P1', '保留现场ROI修复，不全局硬编码x172', '现场表原有5循环通过记录', '升级后复核门态和光照条件', '机位改变需重新标定'],
        ['CFG-01', '摄像机OSD漂移', 'P2', '测试说明要求NTP与电脑统一校时；使用单调时钟计时', '时钟与现场配置分工说明', 'NTP配置及OSD/电脑偏差记录', '未远程修改摄像机配置'],
        ['RT-06', '正常完整反复开关门', 'P1', '保留上一版完整周期逻辑，区别于未完成关闭反弹', '多帧closing/六周期回归', '补120秒内3个完整周期现场测试', '现场上次未开始'],
        ['RT-08/09', '低位与多人遮挡', 'P1', '模型与双视图保留，不在无新样本时改阈值', '既有模型与人员证据回归', '每姿势30～60秒；1/2/3人及遮挡原片', '当前没有新增规范连续样本，不声称识别率提高'],
        ['RT-03', '实际现场参数对照回放', 'P1', '保留原有90秒逻辑，不放宽运动/门阈值凑结果', '估计ROI回放未复现90秒，最大43.5秒', '回传脱敏实际ROI/参数，做3次90秒安全复测', '本次回放不是通过项'],
        ['RT-10/11', '长稳与误报率', 'P1', '增加运行健康摘要，补两个遮黑视频负向回放', '392/373采样点无报警；本地服务连续检查另见报告', '先2小时，再24～72小时，有效/无效时段单列', '不把失效时段零报警算准确率'],
    ]
    for row in entries: sheet.append([*row, '待复测', ''])
    choices = DataValidation(type='list', formula1='"待复测,通过,不通过,证据不足,需持续观察"')
    sheet.add_data_validation(choices); choices.add('H2:H11')
    instructions = wb.create_sheet('使用说明')
    for row in [('版本', RELEASE), ('日期', '2026-12-01'),
                ('用途', '本机代码验证与现场结案分开，本表现场栏初始均为待复测。'),
                ('果核卡门', '检测异常关门动作，不声称识别果核；没有可见异常动作不能保证检出。'),
                ('新准备项', '静止目标检测前，先保存门槛区并采集已人工确认的空门口参考。'),
                ('独立服务', '守护仅恢复自己创建的进程，连续故障才恢复；10分钟最多3次自动恢复。'),
                ('证据', '原现场清单、录像未修改；包内不附原始人像录像或凭据。'),
                ('未关闭', '现场偶发不可用根因、真实果核卡门连续样本、低位/多人和长稳。'),
                ('公式', '本清单无公式。原始测量和文字结论不转成虚构准确率。')]: instructions.append(row)
    record = wb.create_sheet('复测记录')
    record.append(['设备代号', '版本', '用例编号', '时间/时区', 'ROI/阈值/基线', '真实情况', '预期', '实际/计时/抑制', '负载/延迟', '结论', '证据编号'])
    for case in ['OB-01','OB-02','OB-03','OB-04','OB-05','JC-01','JC-02','JC-03','JC-04','JC-05','SV-01','SV-02','SV-03','SV-04','RT-03','RT-06','RT-08','RT-09','RT-10/11']:
        record.append(['',RELEASE,case,'','','','见本轮整改复测步骤.txt','','','待复测',''])
    original = next((ROOT / 'data/field-feedback/20261201').rglob('*.xlsx'))
    source = load_workbook(original, data_only=False)
    for source_sheet in source:
        target = wb.create_sheet('原反馈-' + source_sheet.title[:20])
        for row in source_sheet.iter_rows(values_only=True):
            target.append(list(row))
    for ws in wb:
        ws.freeze_panes = 'A2'; ws.auto_filter.ref = ws.dimensions; ws.sheet_view.zoomScale = 75
        for cell in ws[1]:
            cell.font=Font(name='Microsoft YaHei',bold=True,color='FFFFFF',size=11)
            cell.fill=PatternFill('solid',fgColor='183B57')
        for row in ws.iter_rows(min_row=2):
            ws.row_dimensions[row[0].row].height=100
            for cell in row:
                cell.font=Font(name='Microsoft YaHei',size=10);cell.alignment=Alignment(wrap_text=True,vertical='top')
                if cell.row%2==0:cell.fill=PatternFill('solid',fgColor='F1F5F9')
        for col in ws.columns:ws.column_dimensions[col[0].column_letter].width=35
    instructions.column_dimensions['B'].width=100
    for column in ('D','E','F','G'):sheet.column_dimensions[column].width=48
    target = reports / '现场问题整改与复测清单.xlsx';wb.save(target)
    checked=load_workbook(target)
    assert checked['整改清单'].max_row==11
    assert not any(c.data_type in {'e','f'} for ws in checked for row in ws for c in row)
    replay_rows=[]
    for filename in ('rt03-replay.json','rt05-blackout3-replay.json','rt05-blackout4-replay.json'):
        report=json.loads((reports/filename).read_text(encoding='utf-8'));observations=report['observations']
        replay_rows.append({'report':filename,'sample_count':report['sample_count'],'sample_seconds':report['sample_seconds'],
            'alarm_count':len(report['alarms']),'alarms':report['alarms'],
            'max_trap_timer':max(x['state']['trap_timer'] for x in observations),
            'door_state_samples':dict(Counter(x['door'].get('state') for x in observations)),
            'limitations':'estimated ROIs, no exact field configuration, offline sampling; not an accuracy acceptance test',
            'positive_alarm_reproduced': bool(report['alarms']) if filename=='rt03-replay.json' else None})
    (reports/'field-replay-check.json').write_text(json.dumps({'release':RELEASE,'scope':'offline_with_estimated_rois_not_field_acceptance','results':replay_rows},ensure_ascii=False,indent=2),encoding='utf-8')
    tracker=FailedClosureEvidence();alerts=[]
    for index in range(140):
        state=(['open']*10+['closing']*4+['opening']*2)[index%16]
        result=tracker.update(state,valid=True,traffic=False,delta=.5)
        if result['alert']:alerts.append({'seconds':(index+1)*.5,**result})
    machine=StateMachine('synthetic',StateConfig(consecutive_frames=5,door_block_time=60,door_block_quiet_time=3));events=[]
    machine.register_callback('on_door_block',lambda context,**kw:events.append(kw))
    for _ in range(120):machine.update_door_status(True,delta_seconds=.5,door_block_confirmed=True)
    assert alerts and events[0]['door_timer']==60
    (reports/'obstruction-check.json').write_text(json.dumps({'scope':'synthetic_state_sequences_not_real_fruit_pit_footage','release':RELEASE,
        'failed_closure_alerts':alerts,'parallel_timer_alarm':events,'tiny_object_type_identified':False,
        'field_validation_required':True},ensure_ascii=False,indent=2),encoding='utf-8')
    files=[{'name':p.relative_to(ROOT/'data/field-feedback/20261201').as_posix(),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
        for p in (ROOT/'data/field-feedback/20261201').rglob('*') if p.is_file()]
    (reports/'evidence-analysis.json').write_text(json.dumps({'release':RELEASE,'received':'2026-12-01','attachments':files,
        'missing':['RT07 continuous object obstruction footage','actual complete field ROI/configuration','fruit pit jam footage','new low-position/occlusion testing','24-72 hour stability logs']},ensure_ascii=False,indent=2),encoding='utf-8')
    (reports/'frontend-tests.txt').write_bytes((ROOT/'build/december-frontend-tests.log').read_bytes())
    print(target)


if __name__=='__main__':main()
