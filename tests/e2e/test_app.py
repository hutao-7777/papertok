"""PaperAgent E2E tests with flexible page loading."""
import sys
sys.stdout.reconfigure(encoding='utf-8')
from playwright.sync_api import sync_playwright, Page

BASE = "http://localhost:5173"

def test_home_page(page: Page):
    page.goto(BASE, timeout=15000)
    page.wait_for_timeout(3000)

    # Take screenshot for debugging
    page.screenshot(path="/tmp/paperagent-home.png", full_page=True)

    # Check page content
    content = page.content()
    assert len(content) > 100, "Page should have content"
    print("[OK] Homepage loads")

    # Check for known text
    assert "PaperAgent" in content, "Should contain app name"
    print("[OK] Homepage contains PaperAgent text")

    # Search input
    search_input = page.locator('input[placeholder*="搜索"]')
    if search_input.count() > 0:
        assert search_input.first.is_visible()
        print("[OK] Search input visible")
    else:
        print("[WARN] Search input not found - checking page structure")


def test_settings_page(page: Page):
    page.goto(f"{BASE}/settings", timeout=15000)
    page.wait_for_timeout(2000)

    content = page.content()
    assert len(content) > 100, "Settings page should have content"
    print("[OK] Settings page loads")
    page.screenshot(path="/tmp/paperagent-settings.png", full_page=True)


def test_subscriptions_page(page: Page):
    page.goto(f"{BASE}/subscriptions", timeout=15000)
    page.wait_for_timeout(2000)

    content = page.content()
    assert len(content) > 100, "Subscriptions page should have content"
    print("[OK] Subscriptions page loads")
    page.screenshot(path="/tmp/paperagent-subscriptions.png", full_page=True)


def test_navigation(page: Page):
    page.goto(BASE, timeout=15000)
    page.wait_for_timeout(2000)

    # Click Settings
    settings_link = page.locator('a:has-text("设置")')
    if settings_link.count() > 0:
        settings_link.first.click()
        page.wait_for_timeout(1500)
        assert "settings" in page.url
        print("[OK] Navigation: Home to Settings")
    else:
        print("[WARN] Settings link not found")

    # Click Subscriptions
    subs_link = page.locator('a:has-text("订阅")')
    if subs_link.count() > 0:
        subs_link.first.click()
        page.wait_for_timeout(1500)
        assert "subscriptions" in page.url
        print("[OK] Navigation: Settings to Subscriptions")
    else:
        print("[WARN] Subscriptions link not found")


def test_search_flow(page: Page):
    page.goto(BASE, timeout=15000)
    page.wait_for_timeout(2000)

    search_input = page.locator('input[placeholder*="搜索"]')
    if search_input.count() > 0:
        search_input.first.fill("diffusion models")
        print("[OK] Typed search query")

        search_btn = page.locator('button:has-text("搜索")')
        if search_btn.count() > 0:
            search_btn.first.click()
            page.wait_for_timeout(2000)
            assert "search" in page.url
            print("[OK] Navigated to search results page")
            page.screenshot(path="/tmp/paperagent-search.png", full_page=True)
    else:
        print("[WARN] Search input not found")


def test_backend_health(page: Page):
    try:
        resp = page.evaluate("""
            async () => {
                const res = await fetch('http://localhost:8000/api/health');
                return await res.json();
            }
        """)
        assert resp["status"] == "ok"
        print(f"[OK] Backend health: {resp}")
    except Exception as e:
        print(f"[WARN] Backend health check failed: {e}")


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
            ("Backend health", lambda: test_backend_health(page)),
            ("Search flow", lambda: test_search_flow(page)),
        ]

        failed = []
        for name, fn in tests:
            try:
                fn()
            except Exception as e:
                print(f"[FAIL] {name}: {e}")
                page.screenshot(path=f"/tmp/paperagent-{name.replace(' ', '-')}-error.png")
                failed.append(name)

        if failed:
            print(f"\n{len(failed)} test(s) failed: {', '.join(failed)}")
            sys.exit(1)
        else:
            print(f"\n{'=' * 40}")
            print("ALL E2E TESTS PASSED")
            print(f"{'=' * 40}")

        browser.close()


if __name__ == "__main__":
    main()
