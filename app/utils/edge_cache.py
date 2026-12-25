"""On-demand Vercel Edge Cache tag purging + local worker cache invalidation.

Allows public pages to stay cached at Vercel Edge for 5–30 minutes (conserving
Vercel Function invocations and Supabase DB egress by >97%) while reflecting
every admin setting save, newsroom publish/edit/delete, ad update, category edit,
podcast upload, and Desk AI story within ~300 ms worldwide.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Iterable

_TAG_CLEAN_RE = re.compile(r'[^a-zA-Z0-9_-]+')


def _sanitize_tag(raw: str | None) -> str:
    cleaned = _TAG_CLEAN_RE.sub('-', str(raw or '').strip().lower()).strip('-')
    return cleaned[:120]


def build_cache_tags_for_request(endpoint: str | None, view_args: dict | None = None) -> list[str]:
    """Compute granular Vercel-Cache-Tag values for a cacheable public endpoint."""
    ep = (endpoint or '').strip()
    args = view_args or {}
    tags: list[str] = ['site']

    if ep == 'main.index':
        tags.extend(['home', 'listings'])
    elif ep == 'main.category':
        tags.append('listings')
        slug = _sanitize_tag(args.get('slug'))
        if slug:
            tags.append(f'cat-{slug}')
    elif ep in ('main.topic', 'main.author', 'main.search', 'api.search_suggest'):
        tags.append('listings')
    elif ep in ('main.article', 'api.api_audio_article', 'main.og_article_image', 'main.og_article_jpeg'):
        slug = _sanitize_tag(args.get('slug'))
        if slug:
            tags.append(f'art-{slug}')
    elif ep in ('main.audio', 'main.podcast_detail', 'api.api_audio_briefing', 'api.api_audio_roundup'):
        tags.append('audio')
    elif ep in (
        'main.sitemap', 'main.sitemap_index', 'main.news_sitemap',
        'main.news_feed', 'main.news_feed_yoruba', 'main.news_feed_category',
        'main.llms_txt', 'main.llms_full_txt',
    ):
        tags.append('feeds')

    # Preserve order while deduplicating
    seen: set[str] = set()
    out: list[str] = []
    for t in tags:
        clean = _sanitize_tag(t)
        if clean and clean not in seen:
            seen.add(clean)
            out.append(clean)
    return out


def _is_testing_mode() -> bool:
    try:
        from flask import current_app
        return bool(current_app.config.get('TESTING'))
    except RuntimeError:
        return False


def purge_edge_tags(tags: Iterable[str], *, timeout: float = 2.5) -> bool:
    """Hard-purge specific Vercel Edge Cache tags so updates appear live globally in ~300 ms.

    Uses `dangerously-delete-by-tags` so the very next visitor triggers foreground revalidation
    (`REVALIDATED`) instead of seeing a stale SWR copy. Safe no-op in TESTING mode or when
    credentials are absent; strictly bounded timeout so admin actions never stall.
    """
    if _is_testing_mode():
        return False

    clean_tags: list[str] = []
    for raw in tags:
        t = _sanitize_tag(raw)
        if t and t not in clean_tags:
            clean_tags.append(t)
    if not clean_tags:
        return False

    purged_any = False

    v_token = (os.getenv('VERCEL_PURGE_TOKEN') or os.getenv('VERCEL_API_TOKEN') or '').strip()
    v_project = (os.getenv('VERCEL_PROJECT_ID') or '').strip()
    if v_token and v_project:
        qs = urllib.parse.urlencode({'projectIdOrName': v_project})
        url = f'https://api.vercel.com/v1/edge-cache/dangerously-delete-by-tags?{qs}'
        payload = json.dumps({'tags': clean_tags[:16], 'target': 'production'}).encode('utf-8')
        req = urllib.request.Request(
            url,
            data=payload,
            method='POST',
            headers={
                'Authorization': f'Bearer {v_token}',
                'Content-Type': 'application/json',
                'User-Agent': 'ImoleMediaHouse-CachePurge/1.0',
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if 200 <= getattr(resp, 'status', 200) < 300:
                    purged_any = True
        except Exception:
            pass

    # Optional Cloudflare zone purge if proxying is enabled in the future
    cf_token = (os.getenv('CLOUDFLARE_API_TOKEN') or '').strip()
    cf_zone = (os.getenv('CLOUDFLARE_ZONE_ID') or '').strip()
    if cf_token and cf_zone and 'site' in clean_tags:
        cf_url = f'https://api.cloudflare.com/client/v4/zones/{cf_zone}/purge_cache'
        cf_payload = json.dumps({'purge_everything': True}).encode('utf-8')
        cf_req = urllib.request.Request(
            cf_url,
            data=cf_payload,
            method='POST',
            headers={
                'Authorization': f'Bearer {cf_token}',
                'Content-Type': 'application/json',
            },
        )
        try:
            with urllib.request.urlopen(cf_req, timeout=timeout) as resp:
                if 200 <= getattr(resp, 'status', 200) < 300:
                    purged_any = True
        except Exception:
            pass

    return purged_any


def purge_article_caches(slug: str | None = None, category_slug: str | None = None) -> bool:
    """Immediately refresh homepage, desks, feeds, audio, and the affected article across Vercel Edge."""
    from app.utils.ttl_cache import ttl_invalidate

    ttl_invalidate('breaking_strip', 'home_sections', 'trending_articles')
    tags = ['home', 'listings', 'feeds', 'audio']
    if category_slug:
        tags.append(f'cat-{category_slug}')
    if slug:
        tags.append(f'art-{slug}')
    return purge_edge_tags(tags)


def purge_site_settings_caches() -> bool:
    """Immediately refresh all cached public pages when global settings, language mode, or categories change."""
    from app.utils.ttl_cache import ttl_invalidate

    ttl_invalidate()
    return purge_edge_tags(['site'])


def purge_audio_caches(slug: str | None = None) -> bool:
    """Immediately refresh Audio Hub and optional article podcast pages after podcast/jingle updates."""
    from app.utils.ttl_cache import ttl_invalidate

    ttl_invalidate('active_audio_jingles')
    tags = ['audio']
    if slug:
        tags.append(f'art-{slug}')
    return purge_edge_tags(tags)


def purge_ad_caches() -> bool:
    """Immediately refresh site pages when ad placements are added, edited, toggled, or deleted."""
    from app.utils.ttl_cache import ttl_invalidate

    ttl_invalidate('active_ads')
    return purge_edge_tags(['site'])
