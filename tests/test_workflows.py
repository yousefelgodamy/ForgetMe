import pytest

import forgetme.browser as automation
from forgetme.models import Candidate, SearchResult


async def test_partial_scan_retains_candidates_and_marks_interruption(store, sites, profile, monkeypatch):
    store.save_profile(profile)

    class FakeBrowser:
        def __init__(self, *args, **kwargs):
            self.calls = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def search(self, site, profile, name):
            self.calls += 1
            if self.calls == 2:
                raise RuntimeError("simulated interruption")
            return SearchResult("candidates", [Candidate("https://whitepages.com/name/Example-Person/NY/a1", "Example Person", "Unconfirmed")])

    async def no_wait(*_):
        pass

    monkeypatch.setattr(automation, "BrowserSession", FakeBrowser)
    monkeypatch.setattr(automation.asyncio, "sleep", no_wait)
    with pytest.raises(RuntimeError):
        await automation.scan_sites(store, [sites["whitepages"]], lambda *_: None)
    assert len(store.listings()) == 1
    assert store.latest_scans()["whitepages"]["outcome"] == "incomplete"


async def test_manual_sites_do_not_launch_browser(store, sites, profile, monkeypatch):
    store.save_profile(profile)

    class NeverBrowser:
        def __init__(self, *_args, **_kwargs):
            raise AssertionError("guided registry entries must not launch automation")

    monkeypatch.setattr(automation, "BrowserSession", NeverBrowser)
    await automation.scan_sites(store, [sites["radaris"]], lambda *_: None)
    assert store.latest_scans()["radaris"]["outcome"] == "manual"
