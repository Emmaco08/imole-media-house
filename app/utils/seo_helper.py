"""SEO, AEO, GEO & IndexNow helpers for Imole Media House (Ìròyìn Akékàká)."""
from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone

_INDEXNOW_KEY_RE = re.compile(r'^[A-Za-z0-9-]{8,128}$')
DEFAULT_INDEXNOW_KEY = '7e3a91c4d82b506f1c4e9b2d8a7f310c'

# Regional GEO entity map prioritizing Imole Media House's core Nigerian & Southwest bureaus.
_GEO_PLACES: tuple[tuple[tuple[str, ...], dict], ...] = (
    (
        ('ogbomoso', 'ògbómọ̀ṣọ́', 'lautech', 'sabo'),
        {'name': 'Ogbomoso, Oyo State, Nigeria', 'locality': 'Ogbomoso', 'region': 'Oyo State', 'country': 'NG'},
    ),
    (
        ('ibadan', 'ìbàdàn', 'basorun', 'bášọ̀run', 'eleyele', 'agodi', '3sc'),
        {'name': 'Ibadan, Oyo State, Nigeria', 'locality': 'Ibadan', 'region': 'Oyo State', 'country': 'NG'},
    ),
    (
        ('ejigbo', 'èjìgbò', 'osogbo', 'òṣogbo', 'ife', 'ilé-ifẹ̀', 'osun', 'ọ̀ṣun', 'oau'),
        {'name': 'Osun State, Nigeria', 'locality': 'Ejigbo', 'region': 'Osun State', 'country': 'NG'},
    ),
    (
        ('oyo', 'ọ̀yọ́', 'makinde', 'oke-ogun', 'ibarapa'),
        {'name': 'Oyo State, Nigeria', 'locality': 'Ibadan', 'region': 'Oyo State', 'country': 'NG'},
    ),
    (
        ('lagos', 'èkó', 'ikeja', 'lekki'),
        {'name': 'Lagos, Nigeria', 'locality': 'Lagos', 'region': 'Lagos State', 'country': 'NG'},
    ),
    (
        ('abuja', 'àbújá', 'fct', 'aso rock', 'national assembly', 'tinubu', 'cbn', 'inec'),
        {'name': 'Abuja, Nigeria', 'locality': 'Abuja', 'region': 'FCT', 'country': 'NG'},
    ),
    (
        ('kano', 'kánò', 'kaduna', 'benue', 'ogun', 'ondo', 'ekiti', 'kwara', 'rivers', 'port harcourt', 'enugu', 'anambra', 'nigeria', 'nàìjíríà', 'naira', 'náírà', 'nscdc', 'efcc'),
        {'name': 'Nigeria', 'locality': '', 'region': '', 'country': 'NG'},
    ),
    (
        ('ghana', 'kenya', 'south africa', 'ecowas', 'afcon', 'africa', 'áfíríkà'),
        {'name': 'Africa', 'locality': '', 'region': '', 'country': ''},
    ),
)


def format_iso_utc(dt: datetime | None) -> str:
    """Return clean RFC3339 / ISO-8601 UTC timestamp without microseconds (e.g. 2026-12-21T22:07:20Z)."""
    if not dt:
        return ''
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.replace(microsecond=0).strftime('%Y-%m-%dT%H:%M:%SZ')


def iso_duration_from_reading_time(raw_label: str | None) -> str:
    """Convert '3 min read' or 'Ìṣẹ́jú 3' into Schema.org ISO-8601 duration ('PT3M')."""
    m = re.search(r'(\d+)', str(raw_label or ''))
    mins = max(1, int(m.group(1))) if m else 2
    return f'PT{mins}M'


def iso_duration_from_seconds(seconds: int | float | None) -> str:
    """Convert raw audio/video seconds into ISO-8601 duration (e.g. 'PT4M15S')."""
    try:
        total = int(round(float(seconds or 0)))
    except Exception:
        total = 0
    if total <= 0:
        return ''
    hours, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    out = 'PT'
    if hours:
        out += f'{hours}H'
    if mins:
        out += f'{mins}M'
    if secs or (not hours and not mins):
        out += f'{secs}S'
    return out


def extract_article_plain_body(blocks: list | None, max_chars: int = 2400) -> str:
    """Extract clean plain-text reporting from content_blocks for NewsArticle.articleBody & GEO/AEO grounding."""
    if not blocks:
        return ''
    parts: list[str] = []
    for blk in blocks:
        if not isinstance(blk, dict):
            continue
        btype = (blk.get('type') or '').lower()
        if btype in ('paragraph', 'heading', 'quote', 'pullquote'):
            raw = str(blk.get('content') or blk.get('text') or '')
            clean = html.unescape(re.sub(r'<[^>]+>', ' ', raw))
            clean = re.sub(r'\s+', ' ', clean).strip()
            if clean:
                parts.append(clean)
        elif btype == 'list':
            for item in (blk.get('items') or []):
                clean = html.unescape(re.sub(r'<[^>]+>', ' ', str(item or '')))
                clean = re.sub(r'\s+', ' ', clean).strip()
                if clean:
                    parts.append(clean)
    joined = '\n\n'.join(parts).strip()
    if len(joined) <= max_chars:
        return joined
    cut = joined[:max_chars].rsplit(' ', 1)[0].rstrip('.,;:')
    return (cut or joined[:max_chars]) + '…'


def infer_article_content_location(article) -> dict:
    """Infer Schema.org Place for NewsArticle.contentLocation (Local SEO & GEO regional authority)."""
    title = str(getattr(article, 'display_title', None) or getattr(article, 'title', '') or '')
    sub = str(getattr(article, 'display_subtitle', None) or getattr(article, 'subtitle', '') or '')
    cat = getattr(article, 'category', None)
    cat_slug = str(getattr(cat, 'slug', '') or '').lower() if cat else ''
    tags = ' '.join(str(t) for t in (getattr(article, 'public_tags', None) or []))
    haystack = f'{title} {sub} {tags} {cat_slug}'.lower()

    matched = None
    for keywords, place in _GEO_PLACES:
        if any(kw in haystack for kw in keywords):
            matched = place
            break
    if matched is None:
        if cat_slug in ('nigeria', 'yoruba', 'politics', 'security', 'education'):
            matched = {'name': 'Nigeria', 'locality': '', 'region': '', 'country': 'NG'}
        else:
            return {'@type': 'Place', 'name': 'Nigeria & Global'}

    out: dict = {'@type': 'Place', 'name': matched['name']}
    addr: dict = {'@type': 'PostalAddress'}
    if matched.get('locality'):
        addr['addressLocality'] = matched['locality']
    if matched.get('region'):
        addr['addressRegion'] = matched['region']
    if matched.get('country'):
        addr['addressCountry'] = matched['country']
    if len(addr) > 1:
        out['address'] = addr
    return out


def build_article_entities(article) -> list[dict]:
    """Return structured Schema.org Thing entities for NewsArticle.about (Knowledge Graph & GEO)."""
    seen: set[str] = set()
    entities: list[dict] = []
    cat = getattr(article, 'category', None)
    if cat and getattr(cat, 'name', None):
        cname = str(cat.name).strip()
        if cname:
            seen.add(cname.lower())
            entities.append({'@type': 'Thing', 'name': cname})
    for tag in (getattr(article, 'public_tags', None) or [])[:8]:
        t = str(tag or '').strip()
        if t and t.lower() not in seen:
            seen.add(t.lower())
            entities.append({'@type': 'Thing', 'name': t})
    return entities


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
            [
                f'{site_url}/article/{article_slug}',
                f'{site_url}/',
                f'{site_url}/news-sitemap.xml',
                f'{site_url}/sitemap.xml',
                f'{site_url}/feed.xml',
            ],
            site_url=site_url,
            key=key,
            timeout=2.5,
        )
        return ok
    except Exception:
        return False
