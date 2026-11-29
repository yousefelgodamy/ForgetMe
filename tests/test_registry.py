import json

import pytest

from forgetme.models import Profile, web_url
from forgetme.registry import load_sites, validate_site
from forgetme.store import private_write


def custom():
    return {"id": "example", "name": "Example Directory", "domain": "example.com",
            "search_url": "https://example.com/search?name={name}&city={city}",
            "removal_url": "https://example.com/privacy", "instructions": "Follow the official opt-out form."}


def test_ten_sites_and_capabilities(sites):
    assert len(sites) == 10
    assert sites["whitepages"].auto_discovery
    assert all(s.instructions and s.removal_url for s in sites.values())
    assert all(s.last_validated is None for s in sites.values())


def test_custom_site_without_python_changes(store):
    private_write(store.data_dir / "sites.json", json.dumps([custom()]))
    sites = load_sites(store.data_dir)
    assert len(sites) == 11
    assert sites["example"].custom and not sites["example"].auto_discovery


def test_template_values_are_encoded():
    site = validate_site(custom())
    url = site.search_for(Profile("Example O'Person", "Albany & elsewhere", "NY"))
    assert "& elsewhere" not in url
    assert "Albany%20%26%20elsewhere" in url


@pytest.mark.parametrize("template", ["https://example.com/{name.__class__}", "https://example.com/{name!r}",
                                      "https://attacker.example/{name}"])
def test_unsafe_templates_rejected(template):
    data = custom()
    data["search_url"] = template
    with pytest.raises(ValueError):
        validate_site(data)


@pytest.mark.parametrize("url", ["http://example.com", "https://user:password@example.com", "https://127.0.0.1",
                                "file:///tmp/a", "https://host.local", "https://example.com:1234/"])
def test_nonpublic_or_nonhttps_urls_rejected(url):
    with pytest.raises(ValueError):
        web_url(url)


def test_custom_ids_cannot_override_builtins(store):
    data = custom()
    data["id"] = "whitepages"
    private_write(store.data_dir / "sites.json", json.dumps([data]))
    with pytest.raises(ValueError):
        load_sites(store.data_dir)
