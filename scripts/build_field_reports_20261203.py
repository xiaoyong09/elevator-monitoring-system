"""Read-only analysis of field evidence and traceable December 3 delivery records."""
from pathlib import Path
from collections import Counter
import csv
import hashlib
import json
import shutil
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.video_pilot_release import RELEASE
from scripts.door_scenario_check import run
from backend.core.state_machine import StateMachine, StateConfig


def main():
    reports = ROOT/'logs/field-fix-20261203'
    reports.mkdir(parents=True, exist_ok=True)
    evidence = ROOT/'data/field-feedback/20261203/电梯监控复测-Bug与证据汇总-20261202'
    records = []
    for p in sorted(evidence.rglob('*.json')):
        raw = json.loads(p.read_text(encoding='utf-8-sig'))
        result = raw.get('result') or raw.get('summary') or {}
        records.append(dict(name=p.relative_to(evidence).as_posix(), result=result))
    (reports/'evidence-analysis.json').write_text(json.dumps(dict(release=RELEASE,
        received='2026-12-03', attachments=[dict(name=p.relative_to(evidence).as_posix(),
        bytes=p.stat().st_size, sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(evidence.rglob('*')) if p.is_file()],
        field_records=records, recovery_limit_note='fourth termination did not recover; three restarts per ten minutes limit',
        source_project='H:/电梯监控系统 (新)/电梯监控系统'), ensure_ascii=False, indent=2),encoding='utf-8')
    run(reports/'obstruction-check.json')
    results = []
    for p in sorted(reports.glob('*-replay.json')):
        report=json.loads(p.read_text(encoding='utf-8'));obs=report['observations']
        results.append(dict(report=p.name, sample_count=len(obs), alarms=report['alarms'],
            max_trap_timer=max((r['state']['trap_timer'] for r in obs),default=0),
            door_states=dict(Counter(r['door'].get('state') for r in obs)),
            consensus_states=dict(Counter(r['consensus'].get('state') for r in obs)),
            limitation='estimated ROIs, exact field settings unavailable; offline sampling, not live acceptance',
            positive_alarm_reproduced=bool(report['alarms']) if p.name.startswith('moving') else None))
    (reports/'field-replay-check.json').write_text(json.dumps(dict(release=RELEASE,
        scope='real_model_estimated_roi_offline_not_field_acceptance', results=results),ensure_ascii=False,indent=2),encoding='utf-8')
    traces=[]
    for p in sorted((evidence/'01-移动困人漏报/数据').glob('移动*.json')):
        raw=json.loads(p.read_text(encoding='utf-8'));rows=raw['rows']
        m=StateMachine('field-trace',StateConfig(consecutive_frames=1))
        alarms=[];timeline=[];previous=None
        m.register_callback('on_alarm',lambda *a,**kw:alarms.append(current))
        for row in rows:
            current=float(row['t']);delta=0 if previous is None else min(3,max(0,current-previous));previous=current
            door=row['door']
            m.process_frame(is_door_open=door=='open',door_state=door,is_moving=bool(row.get('motion')),
                cabin_running=False,has_people=bool(row.get('people')),occupancy_state='person' if row.get('people') else 'uncertain',delta_seconds=delta)
            timeline.append(dict(t=current,**m.get_status()))
        traces.append(dict(source=p.name, alarms=alarms,max_trap_timer=max(r['trap_timer'] for r in timeline),timeline=timeline))
    (reports/'recorded-state-trace-check.json').write_text(json.dumps(dict(release=RELEASE,
        scope='recorded_door_person_inputs_only_not_model_replay',
        assumption='no reliable cabin running evidence supplied; motion is person activity, not travel', results=traces),ensure_ascii=False,indent=2),encoding='utf-8')
    shutil.copy2(ROOT/'build/dec03-frontend-tests.log',reports/'frontend-tests.txt')
    with (reports/'专项复测记录.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream)
        writer.writerow(['版本','用例','轮次','设备代号','统一时间','门ROI/楼层ROI','基线/阈值','真实场景','预期','实际/计时/暂停原因','结论','证据编号'])
        for case in ['持续走动','挥手转身','动静交替','真实运行负例','报警前开门','报警后开门','姿势切换','静止异物','空门口/通行负例','关门反弹正例','正常完整开关门','遮黑断流恢复','长稳2小时','长稳24-72小时']:
            for turn in range(1,4) if not case.startswith('长稳') else [1]:
                writer.writerow([RELEASE,case,turn,'','','','','','见专项复测说明','','待复测',''])
    print(json.dumps(dict(release=RELEASE,replay_results=results),ensure_ascii=True))


if __name__=='__main__':main()
