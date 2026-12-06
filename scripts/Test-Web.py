"""Browser acceptance for the isolated DEVELOPMENT sample only. Creates labelled demo records."""
import json
from datetime import datetime
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / 'output' / 'playwright'
ARTIFACTS.mkdir(parents=True, exist_ok=True)
CONFIG = json.loads((ROOT / '.local/development-accounts.json').read_text(encoding='utf-8-sig'))
TITLE = '浏览器验收样例 ' + datetime.now().strftime('%m%d%H%M%S')
checks, errors = [], []


def login(browser, account, mobile=False):
    context = browser.new_context(viewport={'width': 390, 'height': 844} if mobile else {'width': 1440, 'height': 1000})
    page = context.new_page()
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto('http://127.0.0.1:5173')
    page.wait_for_load_state('networkidle')
    page.get_by_label('账号', exact=True).fill(account)
    page.get_by_label('密码', exact=True).fill(CONFIG['developmentPassword'])
    page.get_by_role('button', name='登录工作台', exact=True).click()
    expect(page.get_by_text('开发样例环境', exact=True)).to_be_visible()
    page.wait_for_load_state('networkidle')
    me = context.request.get('http://127.0.0.1:5173/api/auth/me').json()
    assert me['development'], 'Browser acceptance requires DEVELOPMENT samples'
    store = next(s['id'] for s in me['properties'] if s['code'] == 'DEMO-01')
    page.get_by_label('当前门店', exact=True).select_option(store)
    return context, page


def nav(page, name):
    page.locator('nav').get_by_role('button', name=name, exact=True).click()
    expect(page.get_by_role('heading', name=name, exact=True)).to_be_visible()


def no_page_overflow(page):
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), 'Page overflows viewport'


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context, manager = login(browser, 'manager')
    manager.screenshot(path=str(ARTIFACTS / '01-overview-desktop.png'), full_page=True)
    checks.append('Manager login and live dashboard')

    manager.get_by_role('button', name='快速报事', exact=True).click()
    dialog = manager.get_by_role('dialog')
    dialog.get_by_label('问题标题', exact=True).fill(TITLE)
    dialog.get_by_label('位置', exact=True).select_option(label='301')
    dialog.get_by_label('类别', exact=True).select_option('QUALITY')
    dialog.get_by_label('具体情况', exact=True).fill('自动化验收样例：可见表面待清洁，非真实酒店问题。')
    dialog.get_by_role('button', name='创建报事', exact=True).click()
    expect(dialog).not_to_be_visible()
    nav(manager, '任务与客需')
    manager.get_by_role('button', name=TITLE, exact=True).click()
    dialog = manager.get_by_role('dialog')
    dialog.get_by_label('分派给', exact=True).select_option(label='李阿姨 · 保洁员工')
    dialog.get_by_label('操作说明 / 验收结果', exact=True).fill('分派保洁现场处理，浏览器测试')
    dialog.get_by_role('button', name='分派任务', exact=True).click()
    expect(dialog.locator('.detail-title .tag')).to_have_text('处理中')
    dialog.get_by_role('button', name='关闭', exact=True).click()
    checks.append('Create quality finding and assign worker')

    cleaner_context, cleaner = login(browser, 'cleaner', mobile=True)
    expect(cleaner.locator('nav').get_by_role('button', name='多店比较', exact=True)).to_have_count(0)
    cleaner.get_by_role('button', name=TITLE, exact=True).click()
    detail = cleaner.get_by_role('dialog')
    evidence = ARTIFACTS / 'synthetic-evidence.png'
    # A synthetic image, explicitly marked; no guest data or real safety claim.
    cleaner.locator('.brand').first.screenshot(path=str(evidence))
    detail.get_by_label('上传任务照片', exact=True).set_input_files(str(evidence))
    expect(detail.get_by_alt_text('人工复核证据照片')).to_be_visible()
    detail.get_by_label('操作说明 / 验收结果', exact=True).fill('样例处理完成并上传合成测试图片，待主管现场复核')
    detail.get_by_role('button', name='提交验收', exact=True).click()
    expect(detail.locator('.detail-title .tag')).to_have_text('待验收')
    detail.screenshot(path=str(ARTIFACTS / '02-task-mobile.png'))
    detail.get_by_role('button', name='关闭', exact=True).click()
    no_page_overflow(cleaner)
    checks.append('Mobile staff scope, photo upload and submission')

    nav(manager, '任务与客需')
    manager.get_by_role('button', name='刷新数据', exact=True).click()
    manager.get_by_role('button', name=TITLE, exact=True).click()
    dialog = manager.get_by_role('dialog')
    expect(dialog.locator('.detail-title .tag')).to_have_text('待验收')
    dialog.get_by_label('操作说明 / 验收结果', exact=True).fill('样例由不同人员验收，完成闭环验证')
    dialog.get_by_role('button', name='验收并关闭', exact=True).click()
    expect(dialog.locator('.detail-title .tag')).to_have_text('已关闭')
    dialog.get_by_role('button', name='关闭', exact=True).click()
    nav(manager, '安全与整改')
    row = manager.get_by_role('row').filter(has=manager.get_by_role('button', name=TITLE, exact=True))
    expect(row.get_by_text('已消除', exact=True)).to_be_visible()
    checks.append('Independent acceptance resolves linked quality finding')

    nav(manager, '耗材与库存')
    manager.get_by_role('button', name='登记库存流转', exact=True).click()
    dialog = manager.get_by_role('dialog')
    dialog.get_by_label('动作', exact=True).select_option('RECEIPT')
    dialog.get_by_label('目标库位', exact=True).select_option(label='总仓')
    dialog.get_by_label('数量（基本单位）', exact=True).fill('2')
    dialog.get_by_label('用途 / 来源与验收说明', exact=True).fill(TITLE+' 样例入库')
    dialog.get_by_role('button', name='确认登记', exact=True).click()
    expect(dialog).not_to_be_visible()
    manager.get_by_role('button', name='登记库存流转', exact=True).click()
    dialog = manager.get_by_role('dialog')
    dialog.get_by_label('来源库位', exact=True).select_option(label='总仓')
    dialog.get_by_label('数量（基本单位）', exact=True).fill('1')
    dialog.get_by_label('用途 / 来源与验收说明', exact=True).fill(TITLE+' 样例耗用')
    dialog.get_by_role('button', name='确认登记', exact=True).click()
    expect(dialog).not_to_be_visible()
    manager.get_by_role('button', name='读取流水', exact=True).click()
    expect(manager.get_by_text(TITLE+' 样例耗用', exact=True)).to_be_visible()
    checks.append('Receipt and actual consumption through UI')

    nav(cleaner, '检查与品质')
    template = cleaner.locator('article.template').filter(has=cleaner.get_by_role('heading', name='公区可见问题巡查（演示标准）', exact=True))
    template.get_by_role('button', name='开始检查', exact=True).click()
    dialog = cleaner.get_by_role('dialog')
    dialog.get_by_label('检查位置', exact=True).select_option(label='走廊')
    dialog.get_by_label('发现问题', exact=True).first.check()
    dialog.get_by_placeholder('具体问题与观察证据（必填）').fill(TITLE+' 巡查发现问题样例')
    dialog.get_by_label('现场检查通过', exact=True).nth(1).check()
    dialog.get_by_role('button', name='提交检查记录', exact=True).click()
    expect(dialog).not_to_be_visible()
    expect(cleaner.get_by_text('1 个不合格项', exact=True).first).to_be_visible()
    nav(manager, '安全与整改')
    expect(manager.get_by_role('row').filter(has_text='通道未见堆物或明显阻挡').first).to_be_visible()
    checks.append('Failed checklist generates remediation finding')

    nav(manager, '多店比较')
    expect(manager.get_by_role('button', name='SKU明细').nth(1)).to_be_visible()
    demo_name=next(p['name'] for p in context.request.get('http://127.0.0.1:5173/api/auth/me').json()['properties'] if p['code']=='DEMO-01')
    manager.get_by_label('搜索比较门店',exact=True).fill(demo_name)
    manager.get_by_role('row').filter(has=manager.get_by_text(demo_name,exact=True)).get_by_role('button',name='SKU明细',exact=True).click()
    expect(manager.get_by_role('heading', name='追溯原始耗用流水', exact=True)).to_be_visible()
    expect(manager.get_by_text(TITLE+' 样例耗用', exact=True)).to_be_visible()
    with manager.expect_download() as download_event:
        manager.get_by_role('button', name='导出当前汇总', exact=True).click()
    download = download_event.value
    download.save_as(ARTIFACTS / 'comparison.csv')
    assert '耗用基准金额' in (ARTIFACTS / 'comparison.csv').read_text(encoding='utf-8-sig')
    manager.screenshot(path=str(ARTIFACTS / '03-comparison-desktop.png'), full_page=True)
    checks.append('Two-store comparison, source drilldown, CSV download')
    nav(manager, '操作记录')
    expect(manager.get_by_text('COMPARISON_EXPORTED', exact=True).first).to_be_visible()
    checks.append('Export audit visible')

    nav(manager, '设备设施')
    manager.get_by_role('button', name='登记设备', exact=True).click()
    dialog = manager.get_by_role('dialog')
    dialog.get_by_label('设备名称', exact=True).fill(TITLE+' 测试设备')
    dialog.get_by_label('设备编码', exact=True).fill('TEST-'+datetime.now().strftime('%H%M%S'))
    dialog.get_by_label('位置', exact=True).select_option(label='308')
    dialog.get_by_role('button', name='保存设备', exact=True).click()
    expect(dialog).not_to_be_visible()
    expect(manager.get_by_text(TITLE+' 测试设备', exact=True)).to_be_visible()
    checks.append('Asset registration')

    mobile_context, mobile = login(browser, 'manager', mobile=True)
    no_page_overflow(mobile)
    mobile.screenshot(path=str(ARTIFACTS / '04-overview-mobile.png'), full_page=True)
    nav(mobile, '多店比较')
    expect(mobile.get_by_role('button', name='SKU明细').nth(1)).to_be_visible()
    no_page_overflow(mobile)
    mobile.screenshot(path=str(ARTIFACTS / '05-comparison-mobile.png'), full_page=True)
    checks.append('390px mobile layout and horizontal table scrolling')
    assert not errors, errors
    browser.close()

(ARTIFACTS / 'result.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'pageErrors':errors,'sampleTitle':TITLE},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False))
