from datetime import datetime, timedelta, timezone

import pytest

import forgetme.store as storage
from forgetme.browser import classify_listing, classify_search
from forgetme.models import Candidate


def test_new_submission_resets_followup_anchor(store, monkeypatch):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(storage, "now", lambda: start)
    listing_id = store.add_candidate("whitepages", Candidate("https://whitepages.com/person/a", "Example Person", ""))
    store.review(listing_id, "confirmed")
    store.record_request(listing_id, "submitted")
    monkeypatch.setattr(storage, "now", lambda: start + timedelta(days=100))
    store.record_request(listing_id, "submitted")
    assert store.listing(listing_id)["due_at"].startswith("2026-04-18")


def test_unknown_http_status_does_not_establish_result(sites, profile):
    site = sites["whitepages"]
    snapshot = {"url": "https://whitepages.com/person/a", "status": 0, "text": "No matching people found", "cards": [profile.full_name]}
    assert classify_search(site, profile, profile.full_name, snapshot).outcome == "incomplete"
    assert classify_listing(site, snapshot, profile.names()) == "unresolved"
