import pytest

from forgetme.browser import classify_listing, classify_search


PATHS = {
    "whitepages": "/name/Example-Person/Albany-NY/a123",
    "spokeo": "/Example-Person/New-York/Albany/a123",
    "truepeoplesearch": "/find/person/a123",
    "fastpeoplesearch": "/example-person_ID_a123",
}


def snapshot(site, path, *, text="Search results", status=200):
    url = f"https://www.{site.domain}{path}"
    return {"url": f"https://www.{site.domain}/search", "status": status, "text": text,
            "links": [{"href": url, "text": "View details", "context": "Example Person, Albany NY, 202-555-0100"}]}


@pytest.mark.parametrize("site_id", PATHS)
def test_candidates_need_confirmation_and_are_deduplicated(sites, profile, site_id):
    site = sites[site_id]
    page = snapshot(site, PATHS[site_id])
    page["links"] *= 2
    result = classify_search(site, profile, profile.full_name, page)
    assert result.outcome == "candidates"
    assert len(result.candidates) == 1
    assert "identity is unconfirmed" in result.candidates[0].evidence
    assert "City matches" in result.candidates[0].evidence


@pytest.mark.parametrize("status,text", [(403, "No records found"), (429, "No records found"),
                                       (200, "Verify you are human. No records found")])
def test_challenge_never_becomes_no_matches(sites, profile, status, text):
    site = sites["whitepages"]
    result = classify_search(site, profile, profile.full_name, snapshot(site, PATHS["whitepages"], text=text, status=status))
    assert result.outcome == "blocked"
    assert not result.candidates


def test_unrecognized_layout_not_no_matches(sites, profile):
    site = sites["whitepages"]
    page = snapshot(site, "/unexpected/new-layout")
    assert classify_search(site, profile, profile.full_name, page).outcome == "incomplete"
    page["text"] = "No matching people found"
    assert classify_search(site, profile, profile.full_name, page).outcome == "no_matches"


def test_same_first_name_is_not_a_match(sites, profile):
    site = sites["whitepages"]
    page = snapshot(site, PATHS["whitepages"])
    page["links"][0]["context"] = "Example Differentperson, Albany NY"
    assert classify_search(site, profile, profile.full_name, page).outcome == "incomplete"


@pytest.mark.parametrize("status,text", [(404, "Page not found"), (200, "Verify you are human"),
                                       (500, "Service unavailable"), (200, "Example Person search")])
def test_checks_do_not_claim_absence_from_error_or_name_echo(sites, profile, status, text):
    site = sites["whitepages"]
    page = {"status": status, "text": text, "url": f"https://{site.domain}/person"}
    assert classify_listing(site, page, profile.names()) == "unresolved"


def test_redirect_cannot_prove_presence(sites, profile):
    page = {"status": 200, "url": "https://attacker.example/person", "text": "", "cards": [profile.full_name]}
    assert classify_listing(sites["whitepages"], page, profile.names()) == "unresolved"


def test_structured_name_evidence_supports_presence(sites, profile):
    page = {"status": 200, "url": "https://whitepages.com/person", "text": "", "cards": [profile.full_name]}
    assert classify_listing(sites["whitepages"], page, profile.names()) == "present"
