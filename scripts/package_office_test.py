"""Assemble a new isolated office test delivery; never copy live data/settings."""
from pathlib import Path
import argparse
import csv
import hashlib
import html
import json
import re
import shutil
import sys
import zipfile
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.video_pilot_release import RELEASE, BUILD_KEY, RUNTIME_NAME
from scripts.full_test_materials import create_materials

BUILD=ROOT/f'build/office-test-{BUILD_KEY}'
DIST=ROOT/f'dist/office-test-{BUILD_KEY}'
APP=DIST/'ElevatorMonitorOfficeTest'
SETUP=DIST/f'ElevatorMonitor-OfficeTest-{BUILD_KEY}-setup.exe'
REPORTS=ROOT/f'logs/office-test-{BUILD_KEY}'
DELIVERY=ROOT/f'output/电梯监控系统-办公室联调测试包-{BUILD_KEY}'


def digest(path):
    result=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for blob in iter(lambda:stream.read(1024*1024),b''):result.update(blob)
    return result.hexdigest()


def zip_tree(folder, target):
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for path in sorted(folder.rglob('*')):
            if path.is_file():archive.write(path,path.relative_to(folder).as_posix())
    with zipfile.ZipFile(target) as archive:assert archive.testzip() is None


GUIDE=f'''电梯监控系统 办公室安装与联调测试说明
版本：{RELEASE}
适用：Windows 10/11 64位办公室电脑。无需安装Python、Node.js或另行下载模型。
本包用于办公室安装、语音链路及录像回放测试，不代表实梯验收或吸烟准确率已通过。

一 安装与启动
1. 将整个外层ZIP解压到本地可写目录，不要直接在压缩包中运行。
2. 双击 {SETUP.name}。默认安装到 %LOCALAPPDATA%\\Programs\\{RUNTIME_NAME}，并创建“电梯监控-办公室联调”桌面快捷方式。
3. 安装完成自动启动并打开浏览器。首次启动会做人员模型自检，请等待控制台显示OK；控制台须保持打开。
4. 默认端口18080，若被占用会自动选择可用端口，以启动时打开的网页地址为准。
5. 安装文件和运行数据分开。数据在 %LOCALAPPDATA%\\{RUNTIME_NAME}，与旧现场试测版的数据目录独立。不要把本包指定安装到旧现场版目录。
6. 绿色版备用：解压portable.zip，运行START_OFFICE_TEST.cmd；与安装版使用相同办公室数据目录，二者不要同时启动。
7. 写入登录：打开上述运行数据目录的config\\system.json，查看本机首次启动生成的operator_token，网页“登录写入”输入该令牌和操作人姓名。

二 测试前准备
1. 在“设备管理”添加办公室摄像机，填写真实地址、厂商、型号、音频能力；只保存设备，做语音联调无需启动真实监控或绘制电梯ROI。
2. 系统配置中启用语音并保存。默认关闭语音、推送和微信，不会一安装就出声。
3. 办公室联调只使用已获准播放声音的设备。没有喇叭或不支持对讲的摄像机，可先测“运行后端的电脑扬声器”，该结果只证明电脑播放。
4. 本包已包含人员模型和专用疑似吸烟模型。吸烟识别默认关闭，不会自动创建困人报警、工单或微信消息。

三 先做无需摄像机的安装自检
1. 在应用安装目录运行office-self-check.cmd，或运行应用EXE加 --office-self-check。
2. 自检包含真实吸烟模型子进程推理和Windows语音预生成/缓存，不播放声音、不连接摄像机。
3. 检查运行数据目录logs\\video-only\\office-self-check.json的passed为true。此结果不表示实际喇叭已出声。

四 办公室语音联调步骤
1. 打开“语音联调”，选择办公室设备，选择“指定摄像机喇叭”或“运行后端的电脑扬声器”。
2. 点击“检查语音链路”，确认所选出口；勾选设备确认后创建测试会话。会话最长15分钟。
3. 先不预生成，分别测试“试听困人安抚”“模拟困人报警”“模拟挡门报警”“模拟疑似关门受阻”“模拟吸烟语音提示”，记录首次首声延迟与是否完整播完。
4. 点击“预生成常用测试语音”，再重复上述测试各3次，比较缓存命中、准备耗时和人工测得首声延迟。
5. 所有模拟语音带“现在进行电梯语音模拟测试”前缀。无需办公室出现困人、挡门或吸烟场景。
6. 用录像/秒表记录“点击到首声”，填入毫秒，选择“完整听到”“听到但不完整”或“未听到”，同时记录清晰/卡顿/音量小/失真及现象备注。投递成功不是实际听到。
7. 测试吸烟提示时接着触发模拟困人报警，观察优先处理情况。正式安全报警优先于测试；设备已接收音频是否能及时停止，需具体设备实测。
8. 测试自动后续提醒、模拟可靠开门/解除、停止全部测试、离开页面，确认后续任务取消。
9. 在测试设备上断开网络后测试，再恢复，确认失败/超时可见且不重复补播旧语音。摄像机播音失败不会自动回退到电脑冒充成功。
10. 点击“导出本次测试记录”保存JSON，配合本包的测试记录表回传。仅模拟语音不创建正式报警、工单或微信消息。

五 吸烟识别测试边界与录像回放
1. 页面入口：设备参数配置 → 疑似吸烟识别与提示。先用静默观察复核，再评估自动提示。
2. 当前352×288现场码流不满足本轮识别条件。在线支路至少640×360、最多1080P，建议清晰720P/1080P，人员原图高度至少120像素，每帧最多覆盖3人；这些是工作边界，不是准确率保证。
3. 当前功能识别疑似吸烟候选，未验证电子烟，不证明点燃，也不是火灾探测。应使用有权使用的本地录像做吸烟、喝水、吃东西、打电话、摸脸、遮挡等对照，办公室不需要制造真实吸烟场景。
4. 办公室没有电梯场景时，不要通过伪造门状态启动真实困人监控来替代测试；语音用模拟页，识别用录像回放。
5. 无需Python的回放命令，在应用目录打开终端执行：
   .\\ElevatorMonitorVideoPilot.exe --replay-smoking "D:\\测试录像\\对照.mp4" --replay-output "D:\\测试结果\\对照-01.jsonl"
   输出文件必须不存在，默认最多回放10分钟。输出逐次候选与事件原图，不发送语音或创建业务报警。回放工具不自动继承设备遮罩，含镜像/广告时另行评估。
6. 在线默认同人至少3个独立观测、跨度至少2秒后记录；同事件不连续播报，设备冷却120秒。断流、旧帧和无有效人员证据不继续累计。
7. 自动语音需要完成本机位静默对照和真实播音复核，并通过设备音频能力检查；无喇叭的现场摄像机先保持静默。

六 图像与状态对应核查
本包包含触发时冻结原图、帧号与状态配对、采集/事件/查询时间分开展示、清零原因审计及楼层原始裁剪检查。
办公室可检查页面及记录字段，真实困人/挡门的图像对应关系仍须实梯或对应录像复测，不能用后来查询时间推断截图延迟。

七 性能与及时性记录
1. 先单设备测试。记录电脑CPU/内存、设备型号、网络、码流分辨率及是否缓存命中。
2. 分别记录模型确认、语音排队、音频准备、开始上传和人工首声；设备投递完成不等于首声时间。
3. 吸烟提示提交后等待/准备超过3秒即过期，不延后补播；及时开始投递后按实际音频时长加8秒设置播放预算，最长60秒。设备返回响应不等于真实出声，需实测。
4. 本轮安装验证是无真实摄像机的本机检查，不替代办公室实机声音、真实识别准确率和多路24～72小时测试。

八 问题回传
1. 完成本包“办公室测试记录.csv”，每次记录用例、时间、设备代号、预期/实际、首声毫秒、是否听全、证据编号。
2. 导出语音联调JSON；需要时运行collect-feedback.cmd，取得运行数据目录feedback中的诊断ZIP。
3. collect-feedback只打包白名单诊断，不自动包含摄像机地址、令牌、数据库或吸烟原图。经允许的原图/录像另行附上。
4. 不要回传config\\system.json、完整数据库或含摄像机密码的画面。错误发生时记录软件版本和控制台错误时间，保留现场原始证据。

九 退出与恢复
停止全部模拟任务后关闭应用控制台。再次从同一快捷方式启动会保留办公室设备和设置。异常退出有进程守护，但真实设备故障及语音协议仍需单独验证。
本包不覆盖旧现场安装包，不自动迁移/启动旧现场摄像机。
'''


def source_files():
    for name in ('backend','frontend/src','scripts','packaging'):
        for path in sorted((ROOT/name).rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix in {'.py','.vue','.js','.mjs','.css','.spec','.ps1'}:
                yield path


def guide_text():
    return GUIDE+'\n\n'+(ROOT/'docs/voice-state-20261204-test4-retest.txt').read_text(encoding='utf-8')


def stage():
    assert (APP/'ElevatorMonitorVideoPilot.exe').is_file()
    settings=json.loads((APP/'_internal/config/system.json').read_text(encoding='utf-8'))
    assert settings['operator_token']=='' and settings['enable_voice'] is False and settings['enable_push'] is False
    assert (APP/'_internal/assets/models/smoking/smoking.onnx').is_file()
    commands={'START_OFFICE_TEST.cmd':'','office-self-check.cmd':'--office-self-check',
              'model-check.cmd':'--model-check','collect-feedback.cmd':'--collect-results'}
    for name,args in commands.items():
        text='@echo off\r\ncd /d "%~dp0"\r\n"%~dp0ElevatorMonitorVideoPilot.exe" '+args+'\r\n'
        text+='echo.\r\necho Runtime: %LOCALAPPDATA%\\'+RUNTIME_NAME+'\r\npause\r\n'
        (APP/name).write_bytes(text.encode('ascii'))
    guide = guide_text()
    (APP/'办公室测试说明.txt').write_text(guide,encoding='utf-8-sig')
    create_materials(APP/'测试文档')
    shutil.copy2(ROOT/'docs/voice-state-20261204-test4-retest.txt',APP/'测试文档/语音状态与诊断专项说明.txt')
    identity=dict(project='电梯监控系统（新）',release=RELEASE,source_root=str(ROOT),
        source_sha256={p.relative_to(ROOT).as_posix():digest(p) for p in source_files()})
    (APP/'BUILD-IDENTITY.json').write_text(json.dumps(identity,ensure_ascii=False,indent=2),encoding='utf-8')
    zip_tree(APP,BUILD/'payload.zip')
    print('Staged office payload',BUILD/'payload.zip')


def deliver():
    checks=[]
    for name in ('packaged-office-check.json','installed-office-check.json'):
        report=json.loads((REPORTS/name).read_text(encoding='utf-8'))
        assert report['passed'] and report['release']==RELEASE
        assert report['app_sha256']==digest(APP/'ElevatorMonitorVideoPilot.exe')
        assert report['office_self_check']['passed'] and report['office_api']['passed']
        diagnostic_cases=report['office_self_check']['voice_transport']['diagnostics']
        assert {case['case'] for case in diagnostic_cases}=={'no_headers','unfinished_body','device_rejected'}
        assert all(case['passed'] and case['no_replay'] for case in diagnostic_cases)
        assert report['websocket_check']['alarm_upgrade']==101
        checks.append(report)
    assert checks[1]['local_service_soak']['requested_seconds']>=120
    recovery=json.loads((REPORTS/'frozen-recovery-check.json').read_text(encoding='utf-8'))
    assert recovery['passed'] and recovery['duplicate_runtime_owner_refused']
    assert recovery['app_sha256']==digest(APP/'ElevatorMonitorVideoPilot.exe')
    suites=ET.parse(REPORTS/'backend-regression.xml').getroot()
    if suites.tag!='testsuite':suites=list(suites)[0]
    tests={k:int(suites.attrib.get(k,0)) for k in ('tests','failures','errors','skipped')}
    assert not tests['failures'] and not tests['errors']
    frontend_log=(REPORTS/'frontend-tests.txt').read_text(encoding='utf-8-sig')
    frontend_count=int(re.search(r'Tests\s+(\d+) passed',frontend_log).group(1))
    assert frontend_count>=283 and re.search(r'# pass 4|ℹ pass 4',frontend_log)
    upgrade=json.loads((REPORTS/'upgraded-office-check.json').read_text(encoding='utf-8'))
    assert upgrade['passed'] and upgrade['release']==RELEASE and all(upgrade['upgrade_checks'].values())
    assert SETUP.is_file() and not DELIVERY.exists()
    promotion=BUILD/'promotion'
    media=json.loads((promotion/'素材清单.json').read_text(encoding='utf-8'))
    assert media['release']==RELEASE and media['demonstration_data'] and not media['real_camera_connected']
    assert len(list(promotion.glob('*.png')))>=6 and list(promotion.glob('*.mp4'))
    DELIVERY.mkdir(parents=True)
    comprehensive=create_materials(DELIVERY/'测试文档')
    shutil.copytree(promotion,DELIVERY/'推广素材')
    shutil.copy2(SETUP,DELIVERY/SETUP.name)
    shutil.copy2(BUILD/'payload.zip',DELIVERY/'portable.zip')
    guide = guide_text()
    (DELIVERY/'先读-办公室安装测试说明.txt').write_text(guide,encoding='utf-8-sig')
    page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>办公室安装与联调测试说明</title>'
    page+='<style>body{max-width:1000px;margin:32px auto;padding:0 24px;color:#17263b;font:16px/1.85 "Microsoft YaHei",sans-serif}pre{font:inherit;white-space:pre-wrap;overflow-wrap:anywhere}@media print{body{margin:0}}</style>'
    page+='<h1>办公室安装与联调测试说明</h1><p><a href="测试文档/全功能测试操作手册.html">明日全功能测试手册</a> · <a href="测试文档/全功能测试记录.csv">全功能逐项记录</a> · <a href="语音状态与诊断专项记录.csv">本轮D1至D9语音诊断记录</a> · <a href="release-validation.json">安装验证摘要</a></p><pre>'+html.escape(guide)+'</pre></html>'
    (DELIVERY/'先读-办公室安装测试说明.html').write_text(page,encoding='utf-8')
    (DELIVERY/'00-总包目录与版本.txt').write_text(
        f'电梯监控系统（新）完整测试与推广资料包\n唯一版本：{RELEASE}\n'
        f'1. 安装：{SETUP.name}，或绿色版portable.zip，二选一。\n'
        '2. 全功能测试：测试文档/全功能测试操作手册.html及全功能测试记录.csv。\n'
        '3. 本轮语音整改：voice-state-20261204-test4-retest.txt及语音状态与诊断专项记录.csv。\n'
        '4. 推广：推广素材/功能介绍与PPT素材使用说明.md、PNG实际界面截图及MP4短视频；数据为演示，不是实梯测试证据。\n'
        '5. 研发与验证：source.zip、release-validation.json、verification及SHA256SUMS.txt。\n'
        '不要与旧test3/旧实梯版混用。先关闭旧办公室版再升级，安装验证不等于全面现场验收。\n',encoding='utf-8-sig')
    with (DELIVERY/'办公室测试记录.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream)
        writer.writerow(['软件版本','用例','轮次','设备代号/型号','测试时间','播放出口/码流','预期','实际','点击到首声毫秒','完整听到','排队/准备/发送毫秒','结论','证据编号'])
        for case in ('全新安装启动','离线模型与语音预生成自检','困人安抚冷启动','困人安抚预生成后','困人报警','挡门报警','关门受阻','吸烟语音提示','低优先级与困人优先','解除停止后续提醒','断网恢复','语音JSON导出','录像吸烟正例','录像喝水吃东西负例','低清视频抑制','退出重启保留设置'):
            for turn in (1,2,3):writer.writerow([RELEASE,case,turn,'','','','见测试说明','','','','','待测试',''])
    for name in ('voice-lab-development.md','smoking-development.md','image-state-consistency.md','latest-field-report-assessment.md',
                 'voice-feedback-20261204-assessment.md','voice-state-20261204-test4-retest.txt'):
        shutil.copy2(ROOT/'docs'/name,DELIVERY/name)
    with (DELIVERY/'语音状态与诊断专项记录.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream)
        writer.writerow(['软件版本','用例','轮次','设备代号/型号','测试时间','会话ID/任务ID','播放出口','缓存命中','软件状态','协议原因','提交字节/计划字节','完整提交','HTTP状态/响应头毫秒','正文完整/字节','会话关闭结果','排队/准备/上传毫秒','人工首声毫秒','人工完整性','音质','实际停止/接管毫秒','备注/证据编号','协议诊断结论','声音完整性结论','时效结论'])
        for case in ('D1首次安抚','D2缓存困人','D2缓存挡门','D2缓存受阻','D2缓存吸烟提示','D3状态与听感独立','D4吸烟切困人','D5主动停止','D6播前断网','D7播中断网','D8恢复安抚','D9导出核查'):
            for turn in (1,2,3):writer.writerow([RELEASE,case,turn]+['']*18+['待测试']*3)
    with (DELIVERY/'语音专项复测记录.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream)
        writer.writerow(['软件版本','对应旧证据','轮次','设备型号','音量/编码/采样率','点击时间','排队毫秒','音频准备毫秒','开始上传毫秒','人工首声毫秒','完整/不完整/未听到','音质','抢占取消及新任务首声','备注/证据编号','结论'])
        for case in ('J1安抚冷启动','J2安抚缓存','J3困人报警','J4挡门','J5关门受阻首次','J6关门受阻重复','J7吸烟提示','J8-J9同会话吸烟切困人','J10断网','J11恢复后安抚','长句超过15秒','会话到期中断'):
            for turn in (1,2,3):writer.writerow([RELEASE,case,turn,'','','','','','','','','','','','待复测'])
    with zipfile.ZipFile(DELIVERY/'source.zip','w',zipfile.ZIP_DEFLATED) as archive:
        for path in source_files():archive.write(path,path.relative_to(ROOT).as_posix())
        for name in ('requirements.txt','requirements-dev.txt','pytest.ini','frontend/package.json','frontend/package-lock.json','frontend/index.html','frontend/vite.config.js','config/video-only.json','assets/models/SOURCE_README.md','assets/models/ULTRALYTICS_LICENSE.txt','assets/models/smoking/source.json','assets/models/smoking/upstream-LICENSE','assets/models/smoking/upstream-README.md'):
            archive.write(ROOT/name,name)
        archive.write(ROOT/'docs/voice-state-20261204-test4-retest.txt','docs/voice-state-20261204-test4-retest.txt')
        archive.writestr('README-source.txt',f'Office test {RELEASE}. Build frontend, then scripts/build_office_test.ps1. Models are included in portable.zip. No live config/database is distributed.\n')
    verification=DELIVERY/'verification';verification.mkdir()
    for path in REPORTS.iterdir():
        if path.suffix in {'.json','.xml','.txt'}:
            payload=path.read_bytes()
            if path.name in {'packaged-office-check.json','installed-office-check.json'}:
                parsed=json.loads(payload);parsed.get('model_preflight',{}).pop('model_path',None)
                payload=json.dumps(parsed,ensure_ascii=False,indent=2).encode('utf-8')
            (verification/path.name).write_bytes(payload)
    summary=dict(release=RELEASE,release_type='office_install_and_integration_test',
        installer_verified=True,portable_verified=True,python_required=False,models_bundled=True,
        frozen_smoking_process_and_tts_preparation_verified=True,actual_camera_audio_verified=False,
        real_smoking_accuracy_verified=False,smoking_default='off',voice_default=False,
        source_project='电梯监控系统（新）',runtime_directory=f'%LOCALAPPDATA%/{RUNTIME_NAME}',
        backend_related_tests=tests,frontend_tests=frontend_count,supervisor_tests=4,
        installed_service_soak=checks[1]['local_service_soak'],owned_worker_recovery=recovery['passed'],
        installer_sha256=digest(SETUP),installer_bytes=SETUP.stat().st_size,
        smoking_model_sha256=digest(APP/'_internal/assets/models/smoking/smoking.onnx'),
        previous_field_package_overwritten=False,live_credentials_or_database_distributed=False)
    summary.update(voice_response_wait_and_pacing_verified=True, same_session_test_priority_verified=True,
                   full_playback_requires_target_retest=True,voice_transport_diagnostics_schema=1,
                   frozen_transport_diagnostic_cases_verified=True,voice_test_records='语音状态与诊断专项记录.csv',
                   upgrade_preserves_office_settings=all(upgrade['upgrade_checks'].values()))
    summary.update(comprehensive_test_cases=comprehensive['cases'],comprehensive_test_records=comprehensive['records'],
                   promotion_screenshots=len(list(promotion.glob('*.png'))),promotion_demo_video=True,
                   promotion_data_is_demonstration=True)
    (DELIVERY/'release-validation.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    sums=[f'{digest(p)}  {p.relative_to(DELIVERY).as_posix()}' for p in sorted(DELIVERY.rglob('*')) if p.is_file()]
    (DELIVERY/'SHA256SUMS.txt').write_text('\n'.join(sums)+'\n',encoding='utf-8')
    final=DELIVERY.with_suffix('.zip');assert not final.exists();zip_tree(DELIVERY,final)
    result=dict(path=str(final),bytes=final.stat().st_size,sha256=digest(final),**summary)
    (BUILD/'final-delivery.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('mode',choices=['stage','deliver'])
    if parser.parse_args().mode=='stage':stage()
    else:deliver()
