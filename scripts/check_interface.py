"""Exercise Phase 18 with disposable browser storage against a running ATLAS."""
import argparse
from playwright.sync_api import sync_playwright, expect


def check(port):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', headless=True)
        page = browser.new_page(viewport={'width': 1280, 'height': 850})
        errors = []
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        page.goto(f'http://127.0.0.1:{port}/')
        page.click('#projects')
        page.get_by_role('button', name='New project', exact=True).click()
        page.fill('#project-name', 'Interface test')
        page.fill('#project-rules', 'Answer in short sentences.')
        page.click('#save-project')
        expect(page.locator('#project-label')).to_have_text('Interface test')
        page.fill('#question', 'Project draft')
        page.click('#projects')
        page.get_by_role('button', name='All conversations', exact=True).click()
        expect(page.locator('#question')).to_have_value('')
        page.click('#projects')
        page.get_by_role('button', name='Interface test', exact=True).click()
        expect(page.locator('#question')).to_have_value('Project draft')
        page.fill('#question', 'What is 9 * 9?')
        page.click('#send')
        expect(page.locator('.message .answer')).to_contain_text('81', timeout=20000)
        expect(page.locator('#queue')).to_be_hidden()
        page.get_by_role('button', name='Save reply', exact=True).click()
        expect(page.get_by_role('button', name='Save reply', exact=True)).to_have_attribute('aria-pressed', 'true')
        page.get_by_role('button', name='Pin reply', exact=True).click()
        expect(page.locator('.pinned-reply')).to_have_count(1)
        page.click('#saved-answers')
        page.get_by_role('button', name='Pinned · What is 9 * 9?', exact=True).click()
        expect(page.locator('.pinned-reply')).to_have_count(1)
        page.reload()
        page.click('#saved-answers')
        page.get_by_role('button', name='Pinned · What is 9 * 9?', exact=True).click()
        expect(page.get_by_role('button', name='Save reply', exact=True)).to_have_attribute('aria-pressed', 'true')
        page.get_by_role('button', name='Edit in a new branch').click()
        expect(page.locator('#question')).to_have_value('What is 9 * 9?')
        page.fill('#question', 'What is 9 * 8?'); page.click('#send')
        expect(page.locator('.message .answer')).to_contain_text('72', timeout=20000)
        # Commands must respond even while IndexedDB history is still loading.
        page.evaluate("""() => {
            window.originalHistoryStore = historyStore;
            historyStore = async (...args) => {
                if (args[0] === 'getAll') await new Promise(r => setTimeout(r, 1000));
                return window.originalHistoryStore(...args);
            };
        }""")
        page.keyboard.press('Control+k')
        expect(page.locator('#navigator')).to_be_visible()
        page.fill('#nav-search', 'preferences')
        page.keyboard.press('Enter')
        expect(page.locator('#prefs')).to_be_visible()
        page.evaluate('() => { historyStore = window.originalHistoryStore; }')
        page.select_option('#typeface', 'Georgia')
        page.check('#reduce')
        page.get_by_role('button', name='Done', exact=True).click()
        assert page.evaluate("document.documentElement.style.getPropertyValue('--reading-font')") == 'Georgia'
        page.click('#theme'); page.screenshot(path='/tmp/atlas18-light.png')
        page.click('#theme'); page.click('#theme')
        docs = page.evaluate('state.docs')
        if docs:
            page.evaluate('(id)=>openReader(id,1)', docs[0]['id'])
            expect(page.locator('#page-image')).to_be_visible(timeout=15000)
            if docs[0]['pages'] > 1:
                page.click('#next-page'); expect(page.locator('#page-number')).to_have_value('2')
                expect(page.locator('#page-image')).to_be_visible(timeout=15000)
            page.screenshot(path='/tmp/atlas18-reader.png')
            page.fill('#page-number', '999999'); page.locator('#page-number').press('Tab')
            expect(page.locator('#page-number')).to_have_value(str(docs[0]['pages']))
            page.click('#close-reader')
        for width in (320, 390, 760, 1280):
            page.set_viewport_size({'width':width,'height':850});page.wait_for_timeout(350)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), width
        page.set_viewport_size({'width':1280,'height':850})
        page.screenshot(path='/tmp/atlas18-conversation.png')
        assert not errors, errors
        browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8765)
    check(parser.parse_args().port)
    print('Projects, bookmarks, branches, palette, themes and PDF reader passed.')
