"""Shared workflows for both interfaces. No final removal submissions are automated."""

from __future__ import annotations

from .browser import BrowserSession, classify_search
from .models import Candidate, canonical_url
from .registry import Site


def add_listing(store, site: Site, url: str) -> int:
    if not site.accepts_listing(url):
        raise ValueError("The listing URL must be HTTPS and belong to the selected site's domain.")
    return store.add_candidate(site.id, Candidate(canonical_url(url), "Manually added listing", "User supplied URL; identity needs confirmation."), "user")


async def guided_search(store, site: Site, wait_for_user):
    profile = store.profile()
    if not profile:
        raise ValueError("Create a local profile first.")
    run = store.start_scan(site.id)
    try:
        async with BrowserSession(store.data_dir) as browser:
            page, _ = await browser.page_at(site.search_for(profile))
            await wait_for_user(site.instructions)
            if page.is_closed():
                store.finish_scan(run, "incomplete", 0, "Browser page closed; add any listing URL manually.")
                return "incomplete", 0
            if not site.auto_discovery:
                store.finish_scan(run, "manual", 0, "Guided search opened; add any matching listing URL manually.")
                return "manual", 0
            snapshot = await browser.snapshot(page, browser.status(page), site)
            found, outcomes = {}, []
            for name in profile.names():
                result = classify_search(site, profile, name, snapshot)
                outcomes.append(result.outcome)
                for candidate in result.candidates:
                    found[candidate.url] = candidate
                    store.add_candidate(site.id, candidate)
            outcome = "candidates" if found else outcomes[0]
            store.finish_scan(run, outcome, len(found), "User-assisted search. Review identities; this is not an exhaustive scan.")
            return outcome, len(found)
    except BaseException:
        store.finish_scan(run, "incomplete", 0, "Assisted search interrupted; saved candidates retained.")
        raise


async def visit_listing(store, site: Site, listing: dict, wait_for_user, *, removal: bool):
    url = site.removal_url if removal else listing["url"]
    if not removal and not site.accepts_listing(url):
        raise ValueError("Saved listing does not belong to the selected site.")
    if removal and listing["match_status"] != "confirmed":
        raise ValueError("Confirm that the listing is yours before beginning removal.")
    async with BrowserSession(store.data_dir) as browser:
        await browser.page_at(url)
        await wait_for_user(site.instructions if removal else "Review the listing in the browser. Record what you actually observed afterwards.")
