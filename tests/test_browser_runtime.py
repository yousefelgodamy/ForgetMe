from pathlib import Path

import pytest
from playwright.async_api import async_playwright

from forgetme.browser import BrowserSession, BrowserUnavailable, classify_search


@pytest.mark.browser
async def test_real_browser_extracts_only_matching_cards_and_locks_session(store, sites, profile):
    # Intercept every request. This test launches Chromium but does not contact a broker.
    async with async_playwright() as pw:
        if not Path(pw.chromium.executable_path).exists():
            pytest.skip("Run forgetme browser-install to test Chromium integration")
    async with BrowserSession(store.data_dir, headless=True) as browser:
        await browser.context.route("**/*", lambda route: route.fulfill(status=200, content_type="text/html", body="""
            <html><body><main>
            <article class="person-card">Example Person, Albany NY
              <a href="/name/Example-Person/Albany-NY/a123">View details</a></article>
            <article class="person-card">Somebody Else, Albany NY
              <a href="/name/Somebody-Else/Albany-NY/a999">View details</a></article>
            </main></body></html>
        """))
        page, status = await browser.page_at("https://www.whitepages.com/search")
        snapshot = await browser.snapshot(page, status, sites["whitepages"])
        result = classify_search(sites["whitepages"], profile, profile.full_name, snapshot)
        assert len(result.candidates) == 1
        assert result.candidates[0].url.endswith("a123")
        with pytest.raises(BrowserUnavailable, match="active"):
            async with BrowserSession(store.data_dir, headless=True):
                pass


@pytest.mark.browser
async def test_challenge_and_latest_navigation_status_in_real_browser(store, sites, profile):
    async with async_playwright() as pw:
        if not Path(pw.chromium.executable_path).exists():
            pytest.skip("Chromium not installed")
    async with BrowserSession(store.data_dir, headless=True) as browser:
        await browser.context.route("**/*", lambda route: route.fulfill(status=403, content_type="text/html", body="Verify you are human. No matching people found."))
        page, status = await browser.page_at("https://www.whitepages.com/search")
        snapshot = await browser.snapshot(page, browser.status(page), sites["whitepages"])
        assert status == 403
        assert classify_search(sites["whitepages"], profile, profile.full_name, snapshot).outcome == "blocked"
