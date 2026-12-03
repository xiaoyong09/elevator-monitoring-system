"""Verify the labelled loopback acceptance facts after backup/restart without new business writes."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
config=json.loads((ROOT/'.local/pilot/configuration.json').read_text(encoding='utf-8-sig'))
assert config['tenantName']=='首店试点组织（待实施核对）'
objects=json.loads((ROOT/'.local/pilot/acceptance-objects.json').read_text(encoding='utf-8'))
base=f"https://localhost:{config['httpsPort']}"
checks=[]
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    previous=browser.new_context(ignore_https_errors=True,storage_state=str(ROOT/'.local/pilot/acceptance-session.json'))
    assert previous.request.get(base+'/api/auth/me').status==401
    checks.append('Application restart revokes the previous in-memory session')
    context=browser.new_context(ignore_https_errors=True)
    page=context.new_page();page.goto(base);page.wait_for_load_state('networkidle')
    page.get_by_label('账号',exact=True).fill(config['administrator'])
    page.get_by_label('密码',exact=True).fill(config['administratorPassword'])
    page.get_by_role('button',name='登录工作台',exact=True).click()
    expect(page.get_by_label('当前门店',exact=True)).to_be_visible()
    me=context.request.get(base+'/api/auth/me').json()
    assert not me['passwordChangeRequired'] and not me['development']
    checks.append('The changed administrator password survives restart and repeated bootstrap')
    prefix=f"/api/properties/{objects['store']}"
    task=context.request.get(base+prefix+'/tasks/'+objects['task'])
    assert task.status==200 and '本机HTTPS部署验收样例' in task.json()['title']
    photo=context.request.get(base+prefix+'/media/'+objects['media'])
    assert photo.status==200 and photo.headers['content-type'].startswith('image/jpeg') and len(photo.body())>100
    checks.append('Original task and private photo evidence survive application restart')
    anonymous=browser.new_context(ignore_https_errors=True)
    forbidden=anonymous.request.get(base+prefix+'/media/'+objects['media'])
    assert forbidden.status==401
    checks.append('Restart does not make private evidence anonymously accessible')
    output=ROOT/'output/playwright/pilot-restart-result.json'
    output.write_text(json.dumps({'passed':len(checks),'checks':checks,'scope':'loopback-restart-and-private-evidence'},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'passed':len(checks),'scope':'pilot restart'},ensure_ascii=False))
    browser.close()
