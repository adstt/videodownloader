import re
from dataclasses import dataclass
from urllib.parse import urlparse, urlunparse

URL_RE = re.compile(r"https?://[^\s<>()]+", re.IGNORECASE)


@dataclass(frozen=True)
class UrlValidationResult:
    is_valid: bool
    url: str | None
    domain: str | None
    reason: str | None


def normalize_domain(hostname: str | None) -> str | None:
    if not hostname:
        return None
    domain = hostname.lower().strip(".")
    if domain.startswith("www."):
        domain = domain[4:]
    return domain


def extract_first_url(text: str | None) -> str | None:
    if not text:
        return None
    match = URL_RE.search(text)
    if not match:
        return None
    return match.group(0).rstrip(".,);]")


def validate_url(text: str | None, allowed_domains: list[str]) -> UrlValidationResult:
    raw_url = extract_first_url(text)
    if not raw_url:
        return UrlValidationResult(False, None, None, "no_url")

    parsed = urlparse(raw_url)
    if parsed.scheme not in {"http", "https"}:
        return UrlValidationResult(False, None, None, "invalid_scheme")

    domain = normalize_domain(parsed.hostname)
    allowed = {normalize_domain(item) for item in allowed_domains}
    if domain not in allowed:
        return UrlValidationResult(False, None, domain, "unsupported_domain")

    netloc = domain
    if parsed.port:
        netloc = f"{domain}:{parsed.port}"
    clean_url = urlunparse((parsed.scheme.lower(), netloc, parsed.path, "", parsed.query, ""))
    return UrlValidationResult(True, clean_url, domain, None)
