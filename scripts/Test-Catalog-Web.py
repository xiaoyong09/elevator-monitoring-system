"""Catalog acceptance in local dev only; creates labelled samples, no real hotel data."""
import json
from datetime import datetime
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / 'output' / 'playwright'
ARTIFACTS.mkdir(parents=True, exist_ok=True)
CONFIG = json.loads((ROOT / '.local/development-accounts.json').read_text(encoding='utf-8-sig'))
SAMPLE = '资料验收 ' + datetime.now().strftime('%m%d%H%M%S')
checks, errors = [], []


def login(browser, account, mobile=False):
    context = browser.new_context(viewport={'width':390,'height':844} if mobile else {'width':1440,'height':1000})
    page = context.new_page()
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto('http://127.0.0.1:5173')
    page.wait_for_load_state('networkidle')
    page.get_by_label('账号', exact=True).fill(account)
    page.get_by_label('密码', exact=True).fill(CONFIG['developmentPassword'])
    page.get_by_role('button', name='登录工作台', exact=True).click()
    expect(page.get_by_text('开发样例环境', exact=True)).to_be_visible()
    me = context.request.get('http://127.0.0.1:5173/api/auth/me').json()
    assert me['development'], 'Catalog acceptance requires DEVELOPMENT samples'
    store = next(s['id'] for s in me['properties'] if s['code'] == 'DEMO-01')
    page.get_by_label('当前门店', exact=True).select_option(store)
    return context, page


def nav(page, name):
    page.locator('nav').get_by_role('button', name=name, exact=True).click()
    expect(page.get_by_role('heading', name=name, exact=True)).to_be_visible()


def tab(page, name):
    page.get_by_role('tab', name=name, exact=True).click()


def row(page, name):
    return page.locator('.content table').get_by_role('row').filter(has_text=name)


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context, manager = login(browser, 'manager')
    nav(manager, '基础资料')
    manager.get_by_role('button', name='新建位置', exact=True).click()
    dialog = manager.get_by_role('dialog')
    dialog.get_by_label('位置名称', exact=True).fill(SAMPLE+' 现场点位')
    dialog.get_by_label('位置类型', exact=True).select_option('PUBLIC')

    # Simulate lost response AFTER successful commit, then retry the same form.
    def lose_response(route):
        response = route.fetch()
        assert response.status == 200
        route.abort('failed')
    manager.route('**/catalog/locations', lose_response, times=1)
    dialog.get_by_role('button', name='保存位置', exact=True).click()
    expect(dialog.get_by_role('alert')).to_be_visible()
    dialog.get_by_role('button', name='保存位置', exact=True).click()
    expect(dialog).not_to_be_visible()
    expect(row(manager, SAMPLE+' 现场点位')).to_have_count(1)
    row(manager, SAMPLE+' 现场点位').get_by_role('button', name='停用位置', exact=True).click()
    dialog = manager.get_by_role('dialog')
    dialog.get_by_label('操作原因', exact=True).fill('样例暂停使用')
    dialog.get_by_role('button', name='确认停用', exact=True).click()
    expect(row(manager, SAMPLE+' 现场点位').get_by_text('已停用', exact=True)).to_be_visible()
    row(manager, SAMPLE+' 现场点位').get_by_role('button', name='恢复使用', exact=True).click()
    dialog = manager.get_by_role('dialog')
    dialog.get_by_label('操作原因', exact=True).fill('样例恢复使用')
    dialog.get_by_role('button', name='恢复使用', exact=True).click()
    expect(dialog).not_to_be_visible()
    expect(row(manager, SAMPLE+' 现场点位').get_by_text('可使用', exact=True)).to_be_visible()
    checks.append('Location lost-response retry, no duplicate, disable and restore')

    manager.get_by_role('button', name='批量导入', exact=True).click()
    dialog = manager.get_by_role('dialog')
    dialog.get_by_label('导入内容', exact=True).fill(f'name,kind\n{SAMPLE}重复,ROOM\n{SAMPLE}重复,BAD')
    dialog.get_by_role('button', name='逐行预检', exact=True).click()
    expect(dialog.get_by_text('本批次名称或编码重复', exact=False)).to_be_visible()
    expect(dialog.get_by_role('button', name='核对后整批导入', exact=True)).to_be_disabled()
    # Quoted CSV field contains a comma; parser must preserve it as one name.
    warehouse = SAMPLE+' 仓,一'
    dialog.get_by_label('导入内容', exact=True).fill(f'name,kind\n"{warehouse}",STORE\n{SAMPLE} 客房,ROOM')
    dialog.get_by_role('button', name='逐行预检', exact=True).click()
    expect(dialog.get_by_text('预检通过，共2行', exact=False)).to_be_visible()
    dialog.get_by_label('导入说明', exact=True).fill('样例CSV两行已核对，无真实期初库存')
    dialog.get_by_role('button', name='核对后整批导入', exact=True).click()
    expect(dialog).not_to_be_visible()
    expect(row(manager, warehouse)).to_have_count(1)
    expect(row(manager, SAMPLE+' 客房')).to_have_count(1)
    manager.screenshot(path=str(ARTIFACTS/'06-catalog-locations.png'), full_page=True)
    checks.append('CSV row errors, quoted comma, preview and atomic import')

    tab(manager, '物料目录')
    manager.get_by_role('button', name='新建物料', exact=True).click()
    dialog = manager.get_by_role('dialog')
    code = 'CAT-'+datetime.now().strftime('%m%d%H%M%S')
    dialog.get_by_label('物料名称', exact=True).fill(SAMPLE+' 样例耗材')
    dialog.get_by_label('物料编码', exact=True).fill(code)
    dialog.get_by_label('基本单位', exact=True).fill('瓶')
    dialog.get_by_label('单位参考价（元）', exact=True).fill('1.25')
    dialog.get_by_label('补货参考线（基本单位）', exact=True).fill('5')
    dialog.get_by_role('button', name='保存物料', exact=True).click()
    expect(dialog).not_to_be_visible()
    row(manager, code).get_by_role('button', name='调整设置', exact=True).click()
    dialog = manager.get_by_role('dialog')
    dialog.get_by_label('单位参考价（元）', exact=True).fill('2.5')
    dialog.get_by_label('变更原因', exact=True).fill('参考价调整样例，非采购实际价')
    dialog.get_by_role('button', name='保存物料', exact=True).click()
    expect(row(manager, code).get_by_text('¥2.5', exact=True)).to_be_visible()
    checks.append('Item creation and versioned reference-price settings')

    supervisor_context, supervisor = login(browser, 'supervisor')
    nav(supervisor, '基础资料')
    tab(supervisor, '物料目录')
    expect(row(supervisor, code).get_by_text('当前岗位不可见', exact=True)).to_be_visible()
    expect(supervisor.get_by_role('button', name='新建物料', exact=True)).to_have_count(0)
    tab(supervisor, '检查标准')
    supervisor.get_by_role('button', name='新建标准', exact=True).click()
    dialog = supervisor.get_by_role('dialog')
    title = SAMPLE+' 可见品质标准'
    dialog.get_by_label('标准名称', exact=True).fill(title)
    dialog.get_by_label('第1项检查对象', exact=True).fill('台面外观')
    dialog.get_by_label('第1项合格条件', exact=True).fill('在规定光照下未见可见污物，不代表微生物检测合格')
    dialog.get_by_role('button', name='保存草稿', exact=True).click()
    expect(dialog).not_to_be_visible()
    expect(row(supervisor, title).get_by_text('待发布草稿', exact=True)).to_be_visible()
    expect(row(supervisor, title).get_by_role('button', name='审核发布', exact=True)).to_have_count(0)
    checks.append('Supervisor can draft, cannot see prices or approve standards')

    cleaner_context, cleaner = login(browser, 'cleaner')
    expect(cleaner.locator('nav').get_by_role('button', name='基础资料', exact=True)).to_have_count(0)
    nav(cleaner, '检查与品质')
    expect(cleaner.get_by_role('heading', name=title, exact=True)).to_have_count(0)
    tab(manager, '检查标准')
    manager.get_by_role('button', name='刷新数据', exact=True).click()
    tab(manager, '检查标准')
    row(manager, title).get_by_role('button', name='审核发布', exact=True).click()
    dialog = manager.get_by_role('dialog')
    expect(dialog.get_by_text('在规定光照下未见可见污物，不代表微生物检测合格', exact=True)).to_be_visible()
    dialog.get_by_label('批准说明', exact=True).fill('仅限本机演示；由店长核对并批准v1')
    dialog.get_by_role('button', name='批准并立即发布', exact=True).click()
    expect(dialog).not_to_be_visible()
    expect(row(manager, title).get_by_text('当前生效', exact=True)).to_be_visible()
    cleaner.get_by_role('button', name='刷新数据', exact=True).click()
    template = cleaner.locator('article.template').filter(has=cleaner.get_by_role('heading', name=title, exact=True))
    template.get_by_role('button', name='开始检查', exact=True).click()
    dialog = cleaner.get_by_role('dialog')
    expect(dialog.get_by_text('合格条件：在规定光照下未见可见污物，不代表微生物检测合格', exact=True)).to_be_visible()
    dialog.get_by_label('检查位置', exact=True).select_option(label='301')
    dialog.get_by_label('现场检查通过', exact=True).check()
    dialog.get_by_role('button', name='提交检查记录', exact=True).click()
    expect(dialog).not_to_be_visible()
    cleaner.get_by_role('button', name=title, exact=True).click()
    expect(cleaner.get_by_role('dialog').get_by_text('台面外观', exact=True)).to_be_visible()
    cleaner.get_by_role('dialog').get_by_role('button', name='关闭', exact=True).click()
    checks.append('Only published standards reach staff; inspection saves original conditions')

    row(manager, title).get_by_role('button', name='修订新版本', exact=True).click()
    dialog = manager.get_by_role('dialog')
    dialog.get_by_label('第1项检查对象', exact=True).fill('台面和把手外观')
    dialog.get_by_label('第1项合格条件', exact=True).fill('本次修订新增把手检查，仅供演示')
    dialog.get_by_role('button', name='保存草稿', exact=True).click()
    expect(dialog).not_to_be_visible()
    draft = row(manager, title).filter(has_text='待发布草稿')
    expect(draft.get_by_text('v2', exact=True)).to_be_visible()
    draft.get_by_role('button', name='审核发布', exact=True).click()
    dialog = manager.get_by_role('dialog')
    dialog.get_by_label('批准说明', exact=True).fill('批准第二版样例，旧记录保持原标准')
    dialog.get_by_role('button', name='批准并立即发布', exact=True).click()
    expect(dialog).not_to_be_visible()
    expect(row(manager, title).filter(has_text='历史版本').get_by_text('v1', exact=True)).to_be_visible()
    expect(row(manager, title).filter(has_text='当前生效').get_by_text('v2', exact=True)).to_be_visible()
    cleaner.get_by_role('button', name='刷新数据', exact=True).click()
    cleaner.get_by_role('button', name=title, exact=True).click()
    dialog = cleaner.get_by_role('dialog')
    expect(dialog.get_by_role('heading', name=title+' · 检查时版本 v1', exact=True)).to_be_visible()
    expect(dialog.get_by_text('台面外观', exact=True)).to_be_visible()
    expect(dialog.get_by_text('台面和把手外观', exact=True)).to_have_count(0)
    dialog.screenshot(path=str(ARTIFACTS/'07-inspection-original-standard.png'))
    manager.screenshot(path=str(ARTIFACTS/'08-template-versions.png'), full_page=True)
    checks.append('Revision publishes v2, retires v1, old inspection retains v1 snapshot')

    mobile_context, mobile = login(browser, 'manager', mobile=True)
    nav(mobile, '基础资料')
    tab(mobile, '检查标准')
    expect(row(mobile, title)).to_have_count(2)
    assert mobile.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    mobile.screenshot(path=str(ARTIFACTS/'09-catalog-mobile.png'), full_page=True)
    checks.append('Mobile catalog layout stays within 390px viewport')
    assert not errors, errors
    browser.close()

(ARTIFACTS/'catalog-result.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'pageErrors':errors,'sample':SAMPLE},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'passed':len(checks),'pageErrors':errors},ensure_ascii=False))
