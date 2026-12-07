"""로컬 Edge에서 사진 삭제·교체 시 초안 요청의 기기 후보를 확인한다."""
import threading
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from browser_workplace_edit_smoke import Quiet


def check(browser, origin, replace):
    page = browser.new_page()
    profile = {'email': 'photo@test.invalid', 'name': '사진 검증'}
    pending = []
    sent = []
    page.route('https://**/*', lambda route: route.abort())
    page.add_init_script("window.SAFET_API_BASE=location.origin+'/api'")
    page.route('**/api/auth/me', lambda r: r.fulfill(json=profile))
    page.route('**/api/workplaces', lambda r: r.fulfill(json=[
        {'work_no': 2, 'workplace': '검증 매장', 'biz_nm': '음식점', 'machines': []}]))
    page.route('**/api/detect-equipment', lambda r: pending.append(r))

    def receive(route):
        sent.append(route.request.post_data_json)
        route.fulfill(status=503, json={'message': '테스트 종료'})

    page.route('**/api/evals', receive)
    page.goto(origin + '/js/config.js')
    page.evaluate("""profile=>{
        sessionStorage.setItem('safet.token','fixture');
        sessionStorage.setItem('safet.user',JSON.stringify(profile));
    }""", profile)
    page.goto(origin + '/pages/write.html?work_no=2')
    expect(page.locator('#work_no')).to_have_value('2')
    page.evaluate("SafeT.go('v-field')")
    page.locator('#file_text').fill('기기를 확인합니다')
    button = page.locator('button[form=equip-form]')
    names = page.locator('input[name=ai_machine_nm]')

    def attach(name, color):
        image = page.evaluate("""color=>{
            const c=document.createElement('canvas'), g=c.getContext('2d');
            g.fillStyle=color;g.fillRect(0,0,300,150);
            return Array.from(Uint8Array.from(atob(c.toDataURL().split(',')[1]),x=>x.charCodeAt(0)));
        }""", color)
        page.locator('#photo-input').set_input_files(
            {'name': name, 'mimeType': 'image/png', 'buffer': bytes(image)})
        expect(page.locator('.photo__name')).to_have_text(Path(name).stem + '.jpg')
        with page.expect_request('**/api/detect-equipment'):
            page.evaluate("SafeT.go('v-equipment')")
        expect(button).to_be_disabled()

    attach('A.png', 'red')
    if not replace:
        pending[0].fulfill(json={'enabled': True, 'names': ['튀김기']})
        expect(names).to_be_checked()
    page.evaluate("SafeT.go('v-field')")
    page.locator('.photo__del').click()
    expect(names).to_have_count(0)
    if replace:
        attach('B.png', 'blue')
        pending[1].fulfill(json={'enabled': True, 'names': ['반죽기']})
        expect(names).to_have_value('반죽기')
        with page.expect_event('requestfinished', predicate=lambda r: r == pending[0].request):
            pending[0].fulfill(json={'enabled': True, 'names': ['튀김기']})
        expect(names).to_have_count(1)
        expect(names).to_have_value('반죽기')
    else:
        page.evaluate("SafeT.go('v-equipment')")
        expect(page.locator('.eq-found')).to_be_hidden()
    expect(button).to_be_enabled()
    with page.expect_response('**/api/evals'):
        button.click()
    assert len(sent) == 1
    assert sent[0]['detected_machine_names'] == (['반죽기'] if replace else [])
    assert [p['name'] for p in sent[0]['photos']] == (['B.jpg'] if replace else [])
    page.close()


if __name__ == '__main__':
    frontend = Path(__file__).resolve().parents[2] / 'frontend'
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Quiet, directory=str(frontend)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge')
            for replace in (False, True):
                check(browser, f'http://127.0.0.1:{server.server_port}', replace)
                print('PASS', 'replace A with B' if replace else 'remove all photos')
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
