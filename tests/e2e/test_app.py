"""PaperAgent E2E Playwright test suite."""
import sys
sys.stdout.reconfigure(encoding='utf-8')
from playwright.sync_api import sync_playwright, Page

BASE = "http://localhost:4173"

def test_home_page(page: Page):
    page.goto(BASE, timeout=15000)
    page.wait_for_timeout(3000)

    body = page.locator("body").inner_text()
    assert "PaperAgent" in body, "Should show app name"
    assert "论文检索" in body, "Should show hero title"
    assert "今日推荐" in body, "Should show recommendations section"
    assert "设置" in body, "Should show settings nav link"
    assert "订阅" in body, "Should show subscriptions nav link"
    print("[OK] Homepage renders all expected content")


def test_settings_page(page: Page):
    page.goto(f"{BASE}/settings", timeout=15000)
    page.wait_for_timeout(2000)

    body = page.locator("body").inner_text()
    assert "LLM 配置" in body, "Should show LLM config section"
    assert "测试连接" in body, "Should show test button"
    assert "研究领域" in body, "Should show research fields"
    print("[OK] Settings page renders correctly")


def test_subscriptions_page(page: Page):
    page.goto(f"{BASE}/subscriptions", timeout=15000)
    page.wait_for_timeout(2000)

    body = page.locator("body").inner_text()
    assert "订阅管理" in body, "Should show subscriptions header"
    assert "新建订阅" in body, "Should show new subscription button"
    print("[OK] Subscriptions page renders correctly")


def test_navigation(page: Page):
    page.goto(BASE, timeout=15000)
    page.wait_for_timeout(2000)

    page.locator('a:has-text("设置")').click()
    page.wait_for_timeout(1500)
    assert "settings" in page.url, "Should navigate to settings"
    print("[OK] Nav: Home -> Settings")

    page.locator('a:has-text("订阅")').click()
    page.wait_for_timeout(1500)
    assert "subscriptions" in page.url, "Should navigate to subscriptions"
    print("[OK] Nav: Settings -> Subscriptions")

    page.locator('a:has-text("PaperAgent")').click()
    page.wait_for_timeout(1500)
    assert page.url.rstrip("/") == BASE, "Should navigate back to home"
    print("[OK] Nav: Subscriptions -> Home")


def test_search_flow(page: Page):
    page.goto(BASE, timeout=15000)
    page.wait_for_timeout(2000)

    search_input = page.locator('input[placeholder*="搜索"]')
    search_input.fill("diffusion models for image generation")
    print("[OK] Typed search query")

    page.locator('button:has-text("搜索")').first.click()
    page.wait_for_timeout(2000)
    assert "search" in page.url, "Should navigate to search results"
    print("[OK] Navigated to search results page")


def test_mobile_layout(page: Page):
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(BASE, timeout=15000)
    page.wait_for_timeout(2000)

    body = page.locator("body").inner_text()
    assert "论文检索" in body, "Title should be visible on mobile"
    assert "PaperAgent" in body, "App name should be visible on mobile"
    print("[OK] Mobile layout works")


def test_dark_mode(page: Page):
    page.goto(BASE, timeout=15000)
    page.wait_for_timeout(2000)

    initial_bg = page.evaluate("() => getComputedStyle(document.body).backgroundColor")

    dark_btn = page.locator("button").filter(has_text="☾")
    if dark_btn.count() > 0 and dark_btn.is_visible():
        dark_btn.click()
        page.wait_for_timeout(500)
        new_bg = page.evaluate("() => getComputedStyle(document.body).backgroundColor")
        assert new_bg != initial_bg, "Background should change on dark mode toggle"
        print("[OK] Dark mode toggle works")
    else:
        print("[WARN] Dark mode toggle not found")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_default_timeout(10000)

        tests = [
            ("Home page", lambda: test_home_page(page)),
            ("Settings page", lambda: test_settings_page(page)),
            ("Subscriptions page", lambda: test_subscriptions_page(page)),
            ("Navigation", lambda: test_navigation(page)),
            ("Search flow", lambda: test_search_flow(page)),
            ("Mobile layout", lambda: test_mobile_layout(page)),
            ("Dark mode", lambda: test_dark_mode(page)),
        ]

        failed = []
        for name, fn in tests:
            try:
                fn()
            except Exception as e:
                print(f"[FAIL] {name}: {e}")
                page.screenshot(path=f"/tmp/paperagent-{name}-error.png")
                failed.append(name)

        browser.close()

        if failed:
            print(f"\n{len(failed)} tests failed: {', '.join(failed)}")
            sys.exit(1)
        else:
            print(f"\n{'='*40}")
            print("ALL E2E TESTS PASSED")
            print(f"{'='*40}")


if __name__ == "__main__":
    main()
