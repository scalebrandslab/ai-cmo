"""Find a company's social media profile links on its website.

Plain HTML parsing, no LLM and no API keys: fetch the homepage and pick out
profile links (not share buttons or individual posts) for each platform.
"""

from __future__ import annotations

import html
import logging
import re
from collections import Counter
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml",
}

# platform -> (host pattern, allowed profile path pattern)
_RULES: dict[str, tuple[str, re.Pattern[str]]] = {
    "linkedin": (
        r"linkedin\.com",
        re.compile(r"^/(company|in|school|showcase)/[^/?#]+", re.I),
    ),
    "x": (
        r"(?:twitter|x)\.com",
        re.compile(r"^/(?!intent\b|share\b|home\b|i\b|search\b|hashtag\b|login\b|signup\b)[A-Za-z0-9_]{1,15}/?$"),
    ),
    "reddit": (
        r"reddit\.com",
        re.compile(r"^/(r|u|user)/[^/?#]+", re.I),
    ),
    "instagram": (
        r"instagram\.com",
        re.compile(r"^/(?!p/|reel/|reels/|explore/|accounts/|stories/|share)[A-Za-z0-9_.]{1,30}/?$"),
    ),
    "youtube": (
        r"youtube\.com",
        re.compile(r"^/(@[^/?#]+|channel/[^/?#]+|c/[^/?#]+|user/[^/?#]+)", re.I),
    ),
}

_URL_RE = re.compile(
    r"(?:https?:)?//(?:[a-z0-9-]+\.)*(linkedin\.com|twitter\.com|x\.com|reddit\.com|instagram\.com|youtube\.com)"
    r"(/[^\s\"'<>\\)]*)?",
    re.I,
)


def _clean_path(path: str, pattern: re.Pattern[str]) -> str | None:
    path = path.split("?")[0].split("#")[0]
    match = pattern.match(path)
    if not match:
        return None
    return match.group(0).rstrip("/")


def extract_social_links(raw_html: str) -> dict[str, str]:
    """Return {platform: profile_url} found in the given HTML.

    When a platform is linked more than once, the most frequent profile wins
    (footer and header links usually repeat the real account).
    """
    text = html.unescape(raw_html or "").replace("\\/", "/")
    found: dict[str, Counter] = {p: Counter() for p in _RULES}
    for match in _URL_RE.finditer(text):
        host, path = match.group(1).lower(), match.group(2) or ""
        for platform, (host_re, path_re) in _RULES.items():
            if not re.fullmatch(host_re, host):
                continue
            clean = _clean_path(path, path_re)
            if clean:
                domain = "x.com" if platform == "x" else host
                found[platform][f"https://{'www.' if platform != 'x' else ''}{domain}{clean}"] += 1
            break
    return {p: c.most_common(1)[0][0] for p, c in found.items() if c}


def _normalize_site_url(url: str) -> str:
    url = (url or "").strip()
    if url and not urlparse(url).scheme:
        url = f"https://{url}"
    return url


async def discover_social_links(url: str, timeout: float = 10.0) -> dict[str, str]:
    """Fetch the website and return any social profile links found. Never raises."""
    url = _normalize_site_url(url)
    if not url:
        return {}
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=timeout, headers=_HEADERS) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            return extract_social_links(resp.text)
    except Exception as exc:  # network errors, bad status, etc.
        logger.info("Social link discovery failed for %s: %s", url, exc)
        return {}


def merge_social_links(manual: dict | None, discovered: dict | None) -> dict[str, str]:
    """Manual links always win; discovered links only fill empty platforms."""
    merged = {k: v for k, v in (discovered or {}).items() if k in _RULES and v}
    for k, v in (manual or {}).items():
        if k in _RULES and isinstance(v, str) and v.strip():
            merged[k] = v.strip()
    return merged
