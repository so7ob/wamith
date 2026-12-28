"""Playwright smoke test against the isolated V2 server, using a synthetic PDF."""

import argparse
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edge", default=__import__("os").environ.get("WAMITH_BROWSER"))
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()

    import pymupdf
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(prefix="waraqa-v2-ui-") as folder, sync_playwright() as playwright:
        fixture = Path(folder) / "fixture.pdf"
        with pymupdf.open() as document:
            for number in range(1, 4):
                document.new_page().insert_text((72, 90), f"Local browser fixture page {number}")
            document.save(fixture)
        title = f"V2 browser fixture {uuid4().hex[:8]}"
        browser = playwright.chromium.launch(executable_path=args.edge, headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 950}, locale="ar-SA")
        page.set_default_timeout(20_000)
        errors = []
        external_requests = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("dialog", lambda dialog: dialog.accept())

        def local_requests_only(route):
            url = urlparse(route.request.url)
            if url.scheme in ("http", "https") and url.hostname not in ("127.0.0.1", "localhost"):
                external_requests.append(route.request.url)
                route.abort()
            else:
                route.continue_()

        page.route("**/*", local_requests_only)

        def nav(screen):
            page.locator(f'[data-nav="{screen}"]').first.click()
            page.wait_for_selector(f"#screen-{screen}", state="visible")

        def click(name):
            page.get_by_role("button", name=name, exact=True).click()

        def ready():
            page.wait_for_function("typeof window.waraqaCapture === 'function'")

        page.goto("http://127.0.0.1:7861/", wait_until="domcontentloaded")
        ready()
        nav("import")
        model = page.get_by_text("نموذج القراءة القياسي", exact=True)
        assert not model.is_visible()
        page.get_by_text("متقدم", exact=True).click()
        model.wait_for(state="visible")
        page.get_by_text("مبسط", exact=True).click()
        model.wait_for(state="hidden")
        page.locator("#screen-import input[type=file]").first.set_input_files(str(fixture))
        page.wait_for_function("Array.from(document.querySelectorAll('#screen-import img')).some(x=>x.naturalWidth>0)")
        page.get_by_label("عنوان الكتاب", exact=True).fill(title)
        page.get_by_placeholder("1-20,25", exact=True).fill("1,3")
        page.get_by_text("استخراج طبقة PDF النصية", exact=True).click()
        click("تحويل الكتاب")
        page.wait_for_function(
            "Array.from(document.querySelectorAll('button')).some(x=>"
            "x.textContent.trim()==='فتح نتيجة المعالجة'&&!x.disabled)",
            timeout=90_000,
        )
        click("فتح نتيجة المعالجة")
        page.wait_for_selector("#screen-editor", state="visible", timeout=30_000)
        page.wait_for_function("document.querySelector('.ws-image img')?.naturalWidth>0")
        editor = page.locator(".ws-editor")
        key = editor.get_attribute("data-session")
        assert "page 1" in page.locator(".ws-text").inner_text()
        click("التالي")
        page.wait_for_function("document.querySelector('.ws-text')?.textContent.includes('page 3')")
        click("السابق")
        page.wait_for_function("document.querySelector('.ws-text')?.textContent.includes('page 1')")
        line = page.locator(".ws-line").first
        line.focus()
        line.press("F2")
        line.fill("مُسَوَّدَة اختبار ABC 123")
        line.press("Enter")
        page.wait_for_function("document.querySelector('#v2-draft-status')?.textContent.includes('تم حفظ')")
        page.context.set_offline(True)
        page.wait_for_function("document.querySelector('#v2-online')?.textContent.includes('متعذر')", timeout=25_000)
        page.context.set_offline(False)
        page.reload(wait_until="domcontentloaded")
        ready()
        nav("library")
        page.locator(f'#v2-library-cards [data-book-key="{key}"]').click()
        page.wait_for_function("(key)=>document.querySelector('#book-library input')?.value.includes(key)", arg=key)
        started = time.perf_counter()
        click("متابعة القراءة")
        page.wait_for_selector("#screen-editor", state="visible", timeout=30_000)
        page.wait_for_function(
            "(key)=>document.querySelector('.ws-editor')?.dataset.session===key && "
            "document.querySelector('.ws-image img')?.naturalWidth>0",
            arg=key,
        )
        print(f"Saved-book open: {time.perf_counter() - started:.3f} seconds")
        assert "مُسَوَّدَة اختبار ABC 123" in line.inner_text()
        line.focus()
        line.press("F2")
        line.fill("تعديل آخر")
        line.press("Enter")
        line.focus()
        page.keyboard.press("Control+z")
        assert "مُسَوَّدَة اختبار ABC 123" in line.inner_text()
        page.keyboard.press("Control+y")
        assert line.inner_text() == "تعديل آخر"
        if args.screenshots:
            args.screenshots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(args.screenshots / "browser-smoke-editor.png"))
        page.locator("#v2-theme").click()
        assert page.locator("html").get_attribute("data-waraqa-theme") == "dark"
        page.set_viewport_size({"width": 430, "height": 860})
        assert page.evaluate("document.documentElement.scrollWidth") <= 430
        if args.screenshots:
            page.screenshot(path=str(args.screenshots / "browser-smoke-mobile.png"))
        assert page.locator(".ws-editor:visible").count() == 1
        assert page.evaluate("Array.from(document.querySelectorAll('.ws-image img')).every(i=>i.naturalWidth>0)")
        assert not errors, errors
        assert not external_requests, external_requests
        print(f"PASS isolated browser smoke test: {key}")
        browser.close()


if __name__ == "__main__":
    main()
