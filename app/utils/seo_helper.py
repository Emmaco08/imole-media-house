"""SEO, AEO, GEO & IndexNow helpers for Imole Media House (The Light · Ìròyìn Akékàká)."""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone

_INDEXNOW_KEY_RE = re.compile(r'^[A-Za-z0-9-]{8,128}$')
DEFAULT_INDEXNOW_KEY = '7e3a91c4d82b506f1c4e9b2d8a7f310c'


def format_iso_utc(dt: datetime | None) -> str:
    """Return clean RFC3339 / ISO-8601 UTC timestamp without microseconds (e.g. 2026-12-21T22:07:20Z)."""
    if not dt:
        return ''
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.replace(microsecond=0).strftime('%Y-%m-%dT%H:%M:%SZ')


def normalize_verification_token(raw: str | None) -> str:
    """Allow pasting either a raw token or a full <meta content=\"...\"> tag from Google/Bing/Yandex."""
    val = (raw or '').strip()
    if not val:
        return ''
    m = re.search(r'content\s*=\s*["\']([^"\']+)["\']', val, re.I)
    if m:
        val = m.group(1).strip()
    return re.sub(r'[^A-Za-z0-9._-]', '', val)[:128]


def normalize_indexnow_key(raw: str | None) -> str:
    val = (raw or '').strip()
    if _INDEXNOW_KEY_RE.match(val):
        return val
    return ''


def submit_indexnow_urls(
    urls: list[str],
    site_url: str,
    key: str,
    timeout: float = 3.0,
) -> tuple[bool, int, str]:
    """
    Notify IndexNow (Bing, Yandex, Naver, Seznam, Yep) about newly published/updated URLs.
    Best-effort & bounded timeout so it never slows down publishing.
    """
    clean_key = normalize_indexnow_key(key)
    if not clean_key:
        return False, 0, 'IndexNow key is missing or invalid.'
    base = (site_url or '').strip().rstrip('/')
    host = (urllib.parse.urlsplit(base).netloc or '').strip().lower()
    if not host:
        return False, 0, 'Canonical site_url is invalid.'
    clean_urls = []
    for u in urls:
        u_str = (u or '').strip()
        if u_str.startswith(('http://', 'https://')) and urllib.parse.urlsplit(u_str).netloc.lower() == host:
            if u_str not in clean_urls:
                clean_urls.append(u_str)
    if not clean_urls:
        return False, 0, 'No valid canonical URLs to submit.'

    payload = json.dumps({
        'host': host,
        'key': clean_key,
        'keyLocation': f'{base}/{clean_key}.txt',
        'urlList': clean_urls[:100],
    }).encode('utf-8')
    req = urllib.request.Request(
        'https://api.indexnow.org/indexnow',
        data=payload,
        method='POST',
        headers={
            'Content-Type': 'application/json; charset=utf-8',
            'User-Agent': 'ImoleMediaHouse-IndexNow/1.0',
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            code = getattr(resp, 'status', 200)
            return (200 <= code < 300), int(code), f'Submitted {len(clean_urls)} URL(s) to IndexNow (HTTP {code}).'
    except urllib.error.HTTPError as exc:
        return False, int(exc.code), f'IndexNow returned HTTP {exc.code}.'
    except Exception as exc:
        return False, 0, f'IndexNow request failed: {exc}'


def ping_indexnow_for_article(article_slug: str, app=None) -> bool:
    """Safe fire-and-forget wrapper called on article publication (skipped in TESTING mode)."""
    if not article_slug:
        return False
    try:
        from flask import current_app
        flask_app = app or current_app
        if flask_app.config.get('TESTING'):
            return False
        from app.models.setting import SiteSetting
        settings = SiteSetting.get_all()
        key = normalize_indexnow_key(settings.get('indexnow_key') or DEFAULT_INDEXNOW_KEY)
        site_url = (settings.get('site_url') or flask_app.config.get('SITE_URL', 'https://www.imolemediahouse.com.ng')).rstrip('/')
        if not key or 'localhost' in site_url or '127.0.0.1' in site_url:
            return False
        ok, _code, _msg = submit_indexnow_urls(
            [f'{site_url}/article/{article_slug}', f'{site_url}/', f'{site_url}/news-sitemap.xml'],
            site_url=site_url,
            key=key,
            timeout=2.5,
        )
        return ok
    except Exception:
        return False
