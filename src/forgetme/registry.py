"""Site capabilities are explicit; guided entries need no Python adapter."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from importlib.resources import files
from pathlib import Path
from string import Formatter
from urllib.parse import quote

from .models import Profile, on_domain, web_url


@dataclass
class Site:
    id: str
    name: str
    domain: str
    search_url: str
    removal_url: str
    instructions: str
    auto_discovery: bool = False
    profile_pattern: str = ""
    card_selector: str = ""
    no_results: list[str] = field(default_factory=list)
    absence_markers: list[str] = field(default_factory=list)
    validation: str = "guided; live flow not yet validated"
    last_validated: str | None = None
    custom: bool = False

    def search_for(self, profile: Profile, name: str | None = None) -> str:
        name = name or profile.full_name
        parts = name.split()
        raw = {
            "name": name, "first": parts[0], "last": " ".join(parts[1:]),
            "city": profile.city, "state": profile.state,
            "state_lower": profile.state.lower(),
            "location": ", ".join(p for p in (profile.city, profile.state) if p),
            "name_slug": "-".join(parts), "city_slug": "-".join(profile.city.split()),
            "location_slug": "-".join(p for p in ("-".join(profile.city.split()), profile.state) if p),
        }
        return self.search_url.format_map({key: quote(value, safe="") for key, value in raw.items()})

    def accepts_listing(self, url: str) -> bool:
        try:
            web_url(url)
        except ValueError:
            return False
        return on_domain(url, self.domain)

    def to_dict(self) -> dict:
        return asdict(self)


def validate_site(data: dict, *, custom: bool = True) -> Site:
    if custom:
        allowed = {"id", "name", "domain", "search_url", "removal_url", "instructions"}
        if set(data) - allowed:
            raise ValueError("Custom sites support only id, name, domain, search_url, removal_url and instructions.")
    site = Site(**data)
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,39}", site.id):
        raise ValueError("Site IDs must be 2–40 lowercase letters, digits or hyphens.")
    if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", site.domain) or site.domain.startswith("."):
        raise ValueError("Use a domain such as example.com.")
    permitted = {"name", "first", "last", "city", "state", "state_lower", "location", "name_slug", "city_slug", "location_slug"}
    for _, key, spec, conversion in Formatter().parse(site.search_url):
        if key is not None and (key not in permitted or spec or conversion):
            raise ValueError("Unsupported search URL placeholder.")
    sample = site.search_for(Profile("Example Person", "Example City", "NY"))
    web_url(sample)
    if not on_domain(sample, site.domain):
        raise ValueError("The search URL must belong to the site's domain.")
    web_url(site.removal_url)
    if not site.name.strip() or not site.instructions.strip():
        raise ValueError("A site needs a name and removal instructions.")
    if custom:
        site.custom = True
    return site


def load_sites(data_dir: Path) -> dict[str, Site]:
    builtin = json.loads(files("forgetme").joinpath("data/sites.json").read_text())
    sites = {item["id"]: validate_site(item, custom=False) for item in builtin}
    path = data_dir / "sites.json"
    if path.exists():
        if path.is_symlink():
            raise ValueError("Custom site configuration cannot be a symbolic link.")
        extras = json.loads(path.read_text())
        if not isinstance(extras, list):
            raise ValueError("sites.json must be a JSON list.")
        for item in extras:
            site = validate_site(item)
            if site.id in sites:
                raise ValueError("Custom site IDs must be unique and cannot override built-in sites.")
            sites[site.id] = site
    return sites
