"""PaperAgent end-to-end Playwright tests."""
from playwright.sync_api import sync_playwright, Page
import time

BASE = "http://localhost:5173"

def test_home_page(page: Page):
    """Verify homepage loads with search UI."""
    page.goto(BASE)
    page.wait_for_load_state("networkidle")

    # Should show the vertical title
    assert page.locator("text=论文检索").is_visible()
    print("[OK] Homepage loads with title visible")

    # Search input should exist
    search_input = page.locator('input[placeholder*="搜索"]')
    assert search_input.is_visible()
    print("[OK] Search input visible")

    # Take screenshot
    page.screenshot(path="/tmp/paperagent-home.png", full_page=True)
    print("[OK] Screenshot saved: /tmp/paperagent-home.png")


def test_settings_page(page: Page):
    """Verify settings page loads correctly."""
    page.goto(f"{BASE}/settings")
    page.wait_for_load_state("networkidle")

    # Should see settings title
    assert page.locator("text=LLM 配置").is_visible()
    print("[OK] Settings page loads with LLM config section")

    # API key input should exist
    api_input = page.locator('input[type="password"]')
    assert api_input.is_visible()
    print("[OK] API key input visible")

    # Test button should exist
    test_btn = page.locator('button:has-text("测试连接")')
    assert test_btn.is_visible()
    print("[OK] Test connection button visible")

    page.screenshot(path="/tmp/paperagent-settings.png", full_page=True)
    print("[OK] Screenshot saved: /tmp/paperagent-settings.png")


def test_subscriptions_page(page: Page):
    """Verify subscriptions page loads."""
    page.goto(f"{BASE}/subscriptions")
    page.wait_for_load_state("networkidle")

    assert page.locator("text=订阅管理").is_visible()
    print("[OK] Subscriptions page loads")

    # Should show empty state or new subscription button
    new_btn = page.locator('button:has-text("新建订阅")')
    assert new_btn.is_visible()
    print("[OK] New subscription button visible")

    page.screenshot(path="/tmp/paperagent-subscriptions.png", full_page=True)
    print("[OK] Screenshot saved")


def test_navigation(page: Page):
    """Verify navigation between pages."""
    page.goto(BASE)
    page.wait_for_load_state("networkidle")

    # Click Settings nav link
    page.locator('a:has-text("设置")').click()
    page.wait_for_load_state("networkidle")
    assert "settings" in page.url
    print("[OK] Navigation: Home → Settings")

    # Click Subscriptions nav link
    page.locator('a:has-text("订阅")').click()
    page.wait_for_load_state("networkidle")
    assert "subscriptions" in page.url
    print("[OK] Navigation: Settings → Subscriptions")

    # Go back to home
    page.locator('a:has-text("PaperAgent")').click()
    page.wait_for_load_state("networkidle")
    assert page.url == f"{BASE}/" or page.url == f"{BASE}"
    print("[OK] Navigation: Subscriptions → Home")


def test_search_flow(page: Page):
    """Verify search input works on homepage."""
    page.goto(BASE)
    page.wait_for_load_state("networkidle")

    # Type a query
    search_input = page.locator('input[placeholder*="搜索"]')
    search_input.fill("diffusion models for image generation")
    print("[OK] Typed search query")

    # Click search button
    search_btn = page.locator('button:has-text("搜索")')
    search_btn.click()

    # Should navigate to search results page
    page.wait_for_load_state("networkidle")
    assert "search" in page.url
    print("[OK] Navigated to search results page")

    page.screenshot(path="/tmp/paperagent-search.png", full_page=True)
    print("[OK] Screenshot saved: /tmp/paperagent-search.png")


def test_dark_mode(page: Page):
    """Verify dark mode toggle."""
    page.goto(BASE)
    page.wait_for_load_state("networkidle")

    # Initial state should be light
    initial_bg = page.evaluate(
        "() => getComputedStyle(document.body).backgroundColor"
    )
    print(f"[OK] Initial background: {initial_bg}")

    # Toggle dark mode - the moon/star button
    dark_toggle = page.locator("button").filter(has_text="☾").first
    if dark_toggle.is_visible():
        dark_toggle.click()
        page.wait_for_timeout(300)
        dark_bg = page.evaluate(
            "() => getComputedStyle(document.body).backgroundColor"
        )
        assert dark_bg != initial_bg
        print(f"[OK] Dark mode toggled, new background: {dark_bg}")
    else:
        print("[WARN] Dark mode toggle not found, skipping")

    page.screenshot(path="/tmp/paperagent-dark-mode.png", full_page=True)


def test_responsive(page: Page):
    """Verify mobile layout."""
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(BASE)
    page.wait_for_load_state("networkidle")

    # Title should still be visible on mobile
    assert page.locator("text=论文检索").is_visible()
    print("[OK] Mobile viewport: title visible")

    # Search input should still work
    search_input = page.locator('input[placeholder*="搜索"]')
    assert search_input.is_visible()
    print("[OK] Mobile viewport: search input visible")

    page.screenshot(path="/tmp/paperagent-mobile.png", full_page=True)
    print("[OK] Screenshot saved: /tmp/paperagent-mobile.png")


def test_backend_health(page: Page):
    """Verify backend API is reachable."""
    resp = page.evaluate("""
        async () => {
            const res = await fetch('http://localhost:8000/api/health');
            return await res.json();
        }
    """)
    assert resp["status"] == "ok"
    print(f"[OK] Backend health check: {resp}")

    resp2 = page.evaluate("""
        async () => {
            const res = await fetch('http://localhost:8000/api/stats');
            return await res.json();
        }
    """)
    assert "total_searches" in resp2
    print(f"[OK] Backend stats endpoint: {resp2}")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        try:
            test_home_page(page)
            test_settings_page(page)
            test_subscriptions_page(page)
            test_navigation(page)
            test_backend_health(page)
            test_dark_mode(page)
            test_responsive(page)
            test_search_flow(page)

            print("\n" + "=" * 50)
            print("ALL TESTS PASSED")
            print("=" * 50)
        except Exception as e:
            page.screenshot(path="/tmp/paperagent-error.png", full_page=True)
            print(f"\nTest failed: {e}")
            print(f"Error screenshot saved: /tmp/paperagent-error.png")
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    main()
