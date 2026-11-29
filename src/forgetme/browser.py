"""Read-only discovery and assisted browsing, with conservative result classification."""

from __future__ import annotations

import asyncio
import fcntl
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

from .models import Candidate, Profile, SearchResult, canonical_url, clean_text, on_domain, words
from .registry import Site
from .store import private_dir


# Browser binaries, like Python packages, live inside the virtual environment.
# Reuse the previous installation rather than redownloading it after a rename.
_browser_cache = Path(sys.prefix) / "forgetme-browsers"
_legacy_browser_cache = Path(sys.prefix) / "unexist-browsers"
if not _browser_cache.exists() and _legacy_browser_cache.is_dir():
    _browser_cache = _legacy_browser_cache
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(_browser_cache))

CHALLENGES = (
    "verify you are human", "verify you're human", "checking your browser",
    "access denied", "just a moment", "unusual traffic", "security check",
    "complete the captcha", "please complete the security", "enable javascript and cookies to continue",
)


def blocked(text: str, status: int) -> bool:
    return status in {401, 403, 429} or any(marker in text.casefold() for marker in CHALLENGES)


def contains_name(text: str, name: str) -> bool:
    tokens = words(text)
    expected = words(name)
    return len(expected) >= 2 and set(expected).issubset(tokens)


def classify_search(site: Site, profile: Profile, name: str, snapshot: dict) -> SearchResult:
    text, status = snapshot.get("text", ""), snapshot.get("status", 200)
    if blocked(text, status):
        return SearchResult("blocked", detail="Website challenge or access restriction; open guided search.")
    if status < 200 or status >= 400 or not on_domain(snapshot.get("url", ""), site.domain):
        return SearchResult("incomplete", detail="Search could not be read on the expected website.")
    candidates: dict[str, Candidate] = {}
    for link in snapshot.get("links", []):
        url = link.get("href", "")
        if not site.accepts_listing(url):
            continue
        path = urlsplit(url).path + ("?" + urlsplit(url).query if urlsplit(url).query else "")
        if not site.profile_pattern or not re.search(site.profile_pattern, path):
            continue
        label = clean_text(link.get("text", ""), 200)
        context = clean_text(link.get("context", ""), 500)
        if not contains_name(label + " " + context, name):
            continue
        evidence = ["Name tokens match; identity is unconfirmed."]
        context_tokens = set(words(context))
        if profile.city and set(words(profile.city)).issubset(context_tokens):
            evidence.append("City matches.")
        if profile.state and profile.state.casefold() in context_tokens:
            evidence.append("State matches.")
        if any(set(words(address)).issubset(context_tokens) for address in profile.previous_addresses if words(address)):
            evidence.append("A saved previous address matches.")
        digits = re.sub(r"\D", "", context)
        if any(len(re.sub(r"\D", "", phone)) >= 7 and re.sub(r"\D", "", phone) in digits for phone in profile.phones):
            evidence.append("A saved phone number matches.")
        canonical = canonical_url(url)
        candidates[canonical] = Candidate(canonical, label or name, " ".join(evidence) + " Preview: " + context)
    if candidates:
        return SearchResult("candidates", list(candidates.values()), "Visible candidates only; review identity and check additional pages manually.")
    if any(marker.casefold() in text.casefold() for marker in site.no_results):
        return SearchResult("no_matches", detail="Website explicitly reported no results for this query; this is not proof of deletion.")
    return SearchResult("incomplete", detail="No reliable result structure recognized; guided review is needed.")


def classify_listing(site: Site, snapshot: dict, names: list[str]) -> str:
    text, status = snapshot.get("text", ""), snapshot.get("status", 200)
    if blocked(text, status) or status < 200 or status >= 400:
        # Even a 404 may be an anti-bot response rather than evidence of removal.
        return "unresolved"
    if not on_domain(snapshot.get("url", ""), site.domain):
        return "unresolved"
    if any(marker in text.casefold() for marker in site.absence_markers):
        return "absent"
    # A name echoed in the navigation or search field is insufficient evidence.
    for context in snapshot.get("cards", []):
        if any(contains_name(context, name) for name in names):
            return "present"
    return "unresolved"


class BrowserUnavailable(RuntimeError):
    def __init__(self, message: str, reason: str = "unavailable"):
        super().__init__(message)
        self.reason = reason


def navigation_failure(error) -> BrowserUnavailable:
    # Inspect locally, but return only a fixed category; raw errors can contain URLs.
    text = str(error)
    if "ERR_CERT_" in text:
        return BrowserUnavailable("Website TLS certificate validation failed. Check network trust settings and the Mac's clock.", "tls_error")
    if "ERR_NAME_NOT_RESOLVED" in text:
        return BrowserUnavailable("Website DNS lookup failed. Check connectivity and retry later.", "dns_error")
    if "ERR_CONNECTION" in text or "ERR_INTERNET" in text:
        return BrowserUnavailable("Website connection failed. Check connectivity or retry later.", "connection_error")
    return BrowserUnavailable("The page could not be loaded. Try guided search or retry later.")


class BrowserSession:
    def __init__(self, data_dir: Path, *, headless: bool = False):
        self.data_dir = data_dir
        self.headless = headless
        self.context = None
        self.playwright = None
        self.lock = None
        self.statuses = {}

    async def __aenter__(self):
        from playwright.async_api import Error, async_playwright

        path = self.data_dir / "browser.lock"
        if path.is_symlink():
            raise ValueError("The browser lock cannot be a symbolic link.")
        fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        self.lock = os.fdopen(fd, "w")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.lock.close()
            self.lock = None
            raise BrowserUnavailable("Another ForgetMe browser operation is active. Finish it first.") from None
        try:
            self.playwright = await async_playwright().start()
            session_dir = private_dir(self.data_dir / "browser-session")
            self.context = await self.playwright.chromium.launch_persistent_context(
                str(session_dir), headless=self.headless, accept_downloads=False,
                viewport={"width": 1200, "height": 850},
            )
            self.context.set_default_timeout(12000)
            self.context.set_default_navigation_timeout(25000)
            return self
        except (Error, OSError):
            await self.__aexit__(None, None, None)
            raise BrowserUnavailable("Browser could not start. Run `forgetme doctor`; install missing Chromium with `forgetme browser-install`. If installed, check operating-system permissions.") from None
        except BaseException:
            await self.__aexit__(None, None, None)
            raise

    async def __aexit__(self, *_):
        try:
            if self.context:
                await self.context.close()
        finally:
            try:
                if self.playwright:
                    await self.playwright.stop()
            finally:
                if self.lock:
                    self.lock.close()
                self.context = self.playwright = self.lock = None

    async def page_at(self, url: str):
        from playwright.async_api import Error, TimeoutError as NavigationTimeout

        page = await self.context.new_page()
        self.statuses[page] = 0

        def observed(response):
            if response.request.is_navigation_request() and response.frame == page.main_frame:
                self.statuses[page] = response.status

        page.on("response", observed)
        try:
            response = await page.goto(url, wait_until="domcontentloaded")
            # A bounded render window, not a wait for every advertising request.
            await page.wait_for_timeout(1600)
            return page, response.status if response else 0
        except NavigationTimeout:
            # A partially loaded challenge page may still be usable in guided mode.
            if self.statuses.get(page, 0) >= 200 and page.url.startswith("https://"):
                return page, self.statuses[page]
            await page.close()
            raise BrowserUnavailable("The page timed out. Try guided search or retry later.", "timeout") from None
        except Error as error:
            await page.close()
            raise navigation_failure(error) from None

    def status(self, page) -> int:
        return self.statuses.get(page, 0)

    async def snapshot(self, page, status: int, site: Site) -> dict:
        selector = site.card_selector or "[data-forgetme-no-card]"
        snapshot = await page.evaluate("""({selector, status}) => {
            const text = (document.body?.innerText || '').slice(0, 120000);
            const links = Array.from(document.querySelectorAll('a[href]')).slice(0, 2000).map(a => {
                const card = a.closest(selector) || a.closest('article, li') || a.parentElement;
                return {href: a.href, text: (a.innerText || '').slice(0, 200),
                    context: (card?.innerText || '').slice(0, 700)};
            });
            const cards = Array.from(document.querySelectorAll(selector)).slice(0, 100)
                .map(e => (e.innerText || '').slice(0, 700));
            return {url: location.href, status, text, links, cards};
        }""", {"selector": selector, "status": status})
        return snapshot

    async def search(self, site: Site, profile: Profile, name: str) -> SearchResult:
        from playwright.async_api import Error

        if not site.auto_discovery:
            return SearchResult("manual", detail="Guided search available; no automated adapter for this site.")
        page = None
        try:
            page, status = await self.page_at(site.search_for(profile, name))
            return classify_search(site, profile, name, await self.snapshot(page, status, site))
        except (BrowserUnavailable, Error):
            return SearchResult("error", detail="Search failed; retry or open guided search.")
        finally:
            if page and not page.is_closed():
                await page.close()

    async def check(self, site: Site, profile: Profile, url: str) -> str:
        from playwright.async_api import Error

        page = None
        try:
            page, status = await self.page_at(url)
            return classify_listing(site, await self.snapshot(page, status, site), profile.names())
        except (BrowserUnavailable, Error):
            return "unresolved"
        finally:
            if page and not page.is_closed():
                await page.close()

    async def probe(self, site: Site, kind: str) -> str:
        from playwright.async_api import Error

        page = None
        try:
            # Probe public entry points only, never send a person's profile.
            url = f"https://{site.domain}/" if kind == "search" else site.removal_url
            page, status = await self.page_at(url)
            text = await page.locator("body").inner_text(timeout=5000)
            if blocked(text, status):
                return "blocked"
            if status >= 400:
                return "unavailable"
            expected = site.domain if kind == "search" else (urlsplit(url).hostname or "")
            return "reachable" if status and on_domain(page.url, expected) else "redirected"
        except BrowserUnavailable as error:
            return error.reason
        except Error:
            return "unavailable"
        finally:
            if page and not page.is_closed():
                await page.close()


async def scan_sites(store, sites: list[Site], report, *, headless: bool = False) -> None:
    """Commit each site independently so cancellation cannot discard earlier work."""
    profile = store.profile()
    if not profile:
        raise ValueError("Create a local profile first with `forgetme profile`.")
    automated = [site for site in sites if site.auto_discovery]
    for site in sites:
        if not site.auto_discovery:
            run = store.start_scan(site.id)
            store.finish_scan(run, "manual", 0, "Guided search available; automated discovery is not implemented.")
            report(site.id, "manual", 0)
    if not automated:
        return
    async with BrowserSession(store.data_dir, headless=headless) as browser:
        for site in automated:
            run = store.start_scan(site.id)
            try:
                outcomes, candidates = [], {}
                for name in profile.names():
                    result = await browser.search(site, profile, name)
                    outcomes.append(result.outcome)
                    for candidate in result.candidates:
                        candidates[candidate.url] = candidate
                        store.add_candidate(site.id, candidate)
                    if result.outcome in {"blocked", "error"}:
                        break
                    await asyncio.sleep(1)
                if candidates:
                    outcome = "candidates"
                    detail = "Visible candidates only. " + ("Some queries were incomplete." if any(o != "candidates" and o != "no_matches" for o in outcomes) else "Review all identities.")
                elif outcomes and all(o == "no_matches" for o in outcomes):
                    outcome, detail = "no_matches", "The website reported no matches for the queried names; not proof of deletion."
                else:
                    outcome = next((o for o in ("blocked", "error", "incomplete") if o in outcomes), "incomplete")
                    detail = "Search unresolved. Open guided search or retry later."
                store.finish_scan(run, outcome, len(candidates), detail)
                report(site.id, outcome, len(candidates))
            except BaseException:
                store.finish_scan(run, "incomplete", len(candidates), "Interrupted; any saved candidates are retained.")
                raise
