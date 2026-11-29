"""Small, serializable application models and input validation."""

from __future__ import annotations

import ipaddress
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def clean_text(value: str, limit: int = 600) -> str:
    # Website text must not inject terminal escape sequences or control characters.
    return " ".join("".join(c for c in str(value) if not unicodedata.category(c).startswith("C")).split())[:limit]


def words(value: str) -> list[str]:
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold())


def web_url(value: str) -> str:
    value = value.strip()
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise ValueError("The website URL is malformed.") from None
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host or parts.username or parts.password:
        raise ValueError("Use an HTTPS website URL without embedded credentials.")
    if port not in (None, 443) or "." not in host or host.endswith((".local", ".localhost", ".internal")):
        raise ValueError("Use a public HTTPS website URL.")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("Use a website hostname, not an IP address.")
    if "\\" in value or any(c.isspace() or unicodedata.category(c).startswith("C") for c in value):
        raise ValueError("URLs cannot contain spaces, backslashes or control characters.")
    return value


def canonical_url(value: str) -> str:
    p = urlsplit(web_url(value))
    query = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in {"gclid", "fbclid"}]
    return urlunsplit(("https", p.hostname.lower(), p.path.rstrip("/") or "/", urlencode(sorted(query)), ""))


def on_domain(url: str, domain: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host == domain or host.endswith("." + domain)


@dataclass
class Profile:
    full_name: str
    city: str = ""
    state: str = ""
    aliases: list[str] = field(default_factory=list)
    previous_addresses: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)
    contact_email: str = ""

    def __post_init__(self) -> None:
        for key in ("full_name", "city", "state", "contact_email"):
            setattr(self, key, clean_text(getattr(self, key), 200))
        if not self.full_name or len(words(self.full_name)) < 2:
            raise ValueError("Enter a full name with at least two name parts.")
        if self.state and not re.fullmatch(r"[A-Za-z]{2}", self.state):
            raise ValueError("Use a two-letter US state abbreviation, or leave state blank.")
        self.state = self.state.upper()
        for key in ("aliases", "previous_addresses", "phones"):
            values = getattr(self, key)
            if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                raise ValueError("Profile lists must contain text values.")
            setattr(self, key, list(dict.fromkeys(clean_text(v, 200) for v in values if clean_text(v)))[:10])

    def to_dict(self) -> dict:
        return asdict(self)

    def names(self) -> list[str]:
        return list(dict.fromkeys([self.full_name, *self.aliases]))


@dataclass
class Candidate:
    url: str
    label: str
    evidence: str


@dataclass
class SearchResult:
    outcome: str  # candidates, no_matches, blocked, incomplete, manual, error
    candidates: list[Candidate] = field(default_factory=list)
    detail: str = ""


REQUEST_STATES = ("not_started", "submitted", "verification_needed", "broker_completed")
OBSERVATIONS = ("present", "absent", "unresolved")
