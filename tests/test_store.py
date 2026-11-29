import json
from datetime import datetime, timedelta, timezone

import pytest

import forgetme.store as storage
from forgetme.actions import add_listing
from forgetme.models import Candidate, canonical_url
from forgetme.store import Store, private_write


def candidate():
    return Candidate("https://www.whitepages.com/name/Example-Person/Albany-NY/a1", "Example Person", "Name and city match")


def test_private_profile_and_permissions(store, profile):
    store.save_profile(profile)
    assert store.profile() == profile
    assert store.data_dir.stat().st_mode & 0o777 == 0o700
    assert store.path.stat().st_mode & 0o777 == 0o600
    private_write(store.data_dir / "sites.json", "[]")
    assert (store.data_dir / "sites.json").stat().st_mode & 0o777 == 0o600


def test_rename_reuses_existing_history_in_place(store, profile):
    store.save_profile(profile)
    listing_id = store.add_candidate("whitepages", candidate())
    store.review(listing_id, "confirmed")
    store.record_request(listing_id, "submitted")
    legacy = store.data_dir / "unexist.sqlite3"
    store.path.rename(legacy)

    renamed = Store(store.data_dir)
    assert renamed.path == legacy
    assert renamed.profile() == profile
    assert renamed.listing(listing_id)["request_status"] == "submitted"
    assert not (store.data_dir / "forgetme.sqlite3").exists()


def test_legacy_database_symlink_is_rejected(tmp_path):
    data_dir = tmp_path / "private"
    data_dir.mkdir()
    (data_dir / "unexist.sqlite3").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(ValueError, match="symbolic link"):
        Store(data_dir)


def test_reject_and_deduplicate_survive_restart(store):
    entry = candidate()
    first = store.add_candidate("whitepages", entry)
    store.review(first, "rejected")
    other = Store(store.data_dir)
    assert other.add_candidate("whitepages", entry) == first
    assert other.listing(first)["match_status"] == "rejected"
    assert other.listing(first)["evidence"] == ""
    assert other.listings() == []


def test_canonical_url_keeps_record_identity():
    assert canonical_url("https://a.example.com/details?rid=one&utm_source=x#foo") == "https://a.example.com/details?rid=one"
    assert canonical_url("https://a.example.com/details?rid=one") != canonical_url("https://a.example.com/details?rid=two")


def test_request_does_not_prove_absence(store):
    listing_id = store.add_candidate("whitepages", candidate())
    with pytest.raises(ValueError, match="Confirm"):
        store.record_request(listing_id, "submitted")
    store.review(listing_id, "confirmed")
    store.record_request(listing_id, "broker_completed")
    row = store.listing(listing_id)
    assert row["request_status"] == "broker_completed"
    assert row["observation"] is None
    assert store.listings(due_only=True)[0]["id"] == listing_id
    store.record_observation(listing_id, "absent", "user")
    row = store.listing(listing_id)
    assert row["observation_source"] == "user"
    assert row["request_status"] == "broker_completed"


def test_reminder_milestones_and_reappearance(store, monkeypatch):
    start = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(storage, "now", lambda: start)
    listing_id = store.add_candidate("whitepages", candidate())
    store.review(listing_id, "confirmed")
    store.record_request(listing_id, "submitted")
    assert store.listing(listing_id)["due_at"].startswith("2026-01-08")
    monkeypatch.setattr(storage, "now", lambda: start + timedelta(days=8))
    store.record_observation(listing_id, "present", "automatic")
    assert store.listing(listing_id)["due_at"].startswith("2026-01-31")
    store.record_observation(listing_id, "unresolved", "automatic")
    assert store.listings(due_only=True)
    store.record_observation(listing_id, "absent", "user")
    assert not store.listings(due_only=True)
    store.record_observation(listing_id, "present", "user")
    assert store.listing(listing_id)["observation"] == "present"
    assert [e["kind"] for e in store.history(listing_id)][-2:] == ["observed_absent", "observed_present"]


def test_history_cannot_be_discarded_by_reject(store):
    listing_id = store.add_candidate("whitepages", candidate())
    store.review(listing_id, "confirmed")
    store.record_request(listing_id, "submitted")
    with pytest.raises(ValueError):
        store.review(listing_id, "rejected")


def test_listing_site_domain_is_checked(store, sites):
    with pytest.raises(ValueError):
        add_listing(store, sites["whitepages"], "https://whitepages.com.attacker.example/listing")


def test_symlinks_rejected(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "linked"
    link.symlink_to(target)
    with pytest.raises(ValueError):
        Store(link)
    (target / "forgetme.sqlite3").symlink_to(tmp_path / "other")
    with pytest.raises(ValueError):
        Store(target)


def test_unfinished_scans_remain_unresolved_after_restart(store):
    store.start_scan("whitepages")
    row = Store(store.data_dir).latest_scans()["whitepages"]
    assert row["outcome"] == "incomplete"
    assert row["finished_at"] is None


def test_reminder_validation(store):
    with pytest.raises(ValueError):
        store.set_reminders(30, 7, 90)
    store.set_reminders(3, 14, 60)
    assert store.reminders() == (3, 14, 60)
