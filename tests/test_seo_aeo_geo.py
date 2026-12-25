"""Comprehensive regression suite for SEO, AEO, GEO, Media RSS, Sitemaps, JSON-LD & IndexNow."""
from __future__ import annotations

import json
import re
from xml.etree import ElementTree

from app.extensions import db
from app.models.article import Article
from app.models.category import Category
from app.models.user import User


def _extract_ld_json(html: str) -> list[dict]:
    blocks = re.findall(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, re.I | re.S)
    return [json.loads(b) for b in blocks]


def test_robots_txt_welcomes_search_and_ai_crawlers_and_protects_private_routes(tmp_path, monkeypatch):
    from app import create_app

    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{tmp_path}/seo_robots.db')
    app = create_app('development')
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI=f'sqlite:///{tmp_path}/seo_robots.db')
    with app.app_context():
        db.create_all()

    res = app.test_client().get('/robots.txt')
    assert res.status_code == 200
    body = res.get_data(as_text=True)

    # Private / crawl-budget paths must be disallowed under wildcard
    for dis in ('Disallow: /admin/', 'Disallow: /auth/', 'Disallow: /account/', 'Disallow: /api/', 'Disallow: /search'):
        assert dis in body

    # Major search, news & AI crawlers must be explicitly welcomed (never blocked)
    for bot in (
        'Googlebot', 'Googlebot-News', 'Google-Extended', 'Bingbot', 'BraveBot',
        'OAI-SearchBot', 'ChatGPT-User', 'GPTBot', 'PerplexityBot', 'ClaudeBot', 'Claude-SearchBot',
    ):
        assert f'User-agent: {bot}\nAllow: /' in body, f'{bot} should be explicitly allowed'
    assert 'User-agent: *\nAllow: /' in body
    assert 'User-agent: *\nDisallow: /\n' not in body
    assert 'Sitemap:' in body and '/sitemap.xml' in body and '/news-sitemap.xml' in body


def test_seo_aeo_geo_sitemaps_rss_llms_schema_and_verification(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    from app import create_app
    from app.utils import seo_helper

    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{tmp_path}/seo_full.db')
    app = create_app('development')
    app.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        SQLALCHEMY_DATABASE_URI=f'sqlite:///{tmp_path}/seo_full.db',
    )
    client = app.test_client()

    with app.app_context():
        db.create_all()
        admin = User(name='Ada Editorial', email='ada@psgglobalmedia.com.ng', role='superadmin', is_active=True, bio='Senior correspondent covering Nigeria and West Africa.')
        admin.set_password('StrongPass123!')
        cat = Category(name='News', slug='news', description='Breaking Nigerian and global news', is_active=True)
        db.session.add_all([admin, cat])
        db.session.flush()
        art = Article(
            title='Nigeria Central Bank announces new digital payment rails',
            slug='nigeria-cbn-digital-payment-rails',
            subtitle='New instant settlement framework aims to cut cross-border remittance fees.',
            ai_summary='The Central Bank of Nigeria has unveiled upgraded instant settlement rails to cut fees and speed up cross-border transfers.',
            ai_bullets=['Instant settlement launches across Tier-1 banks', 'Remittance processing costs expected to drop'],
            ai_tags=['CBN', 'Nigeria Economy', 'Fintech'],
            featured_image='https://cdn.example.org/photos/cbn-lagos.webp',
            content_blocks=[
                {'type': 'paragraph', 'content': 'The Central Bank of Nigeria introduced upgraded real-time instant settlement rails across Tier-1 banks on Monday in Abuja.'},
                {'type': 'paragraph', 'content': 'Officials said cross-border remittance processing costs are expected to drop significantly for Nigerian households and businesses.'},
                {'type': 'video', 'url': 'https://www.youtube.com/embed/dQw4w9WgXcQ', 'caption': 'Governor briefing'},
            ],
            status='published',
            published_at=datetime.now(timezone.utc),
            author_id=admin.id,
            category_id=cat.id,
        )
        db.session.add(art)
        db.session.commit()
        admin_id = admin.id

    # 1. XML Sitemap, News Sitemap & Media RSS 2.0
    sm_res = client.get('/sitemap.xml')
    assert sm_res.status_code == 200
    sm_xml = sm_res.get_data(as_text=True)
    ElementTree.fromstring(sm_xml)
    assert 'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1"' in sm_xml
    assert '/article/nigeria-cbn-digital-payment-rails' in sm_xml
    assert f'/author/{admin_id}' in sm_xml
    assert '<image:loc>https://cdn.example.org/photos/cbn-lagos.webp</image:loc>' in sm_xml

    nsm_res = client.get('/news-sitemap.xml')
    assert nsm_res.status_code == 200
    nsm_xml = nsm_res.get_data(as_text=True)
    ElementTree.fromstring(nsm_xml)
    assert '<news:keywords>CBN, Nigeria Economy, Fintech</news:keywords>' in nsm_xml
    assert '<image:loc>https://cdn.example.org/photos/cbn-lagos.webp</image:loc>' in nsm_xml
    # Clean RFC3339 UTC timestamp with Z and no microseconds
    assert re.search(r'<news:publication_date>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z</news:publication_date>', nsm_xml)

    rss_res = client.get('/feed.xml')
    assert rss_res.status_code == 200
    rss_xml = rss_res.get_data(as_text=True)
    ElementTree.fromstring(rss_xml)
    assert 'xmlns:media="http://search.yahoo.com/mrss/"' in rss_xml
    assert '<dc:creator>Ada Editorial</dc:creator>' in rss_xml
    assert '<media:content url="https://cdn.example.org/photos/cbn-lagos.webp"' in rss_xml
    assert '<lastBuildDate>' in rss_xml

    # 2. GEO /llms.txt and /llms-full.txt
    llms = client.get('/llms.txt')
    assert llms.status_code == 200
    llms_txt = llms.get_data(as_text=True)
    assert '/llms-full.txt' in llms_txt
    assert 'Nigeria Central Bank announces new digital payment rails' in llms_txt

    llms_full = client.get('/llms-full.txt')
    assert llms_full.status_code == 200
    full_txt = llms_full.get_data(as_text=True)
    assert '**Key Points:**' in full_txt
    assert 'real-time instant settlement rails across Tier-1 banks' in full_txt
    assert 'Ada Editorial' in full_txt

    # 3. IndexNow key file verification
    key_res = client.get(f'/{seo_helper.DEFAULT_INDEXNOW_KEY}.txt')
    assert key_res.status_code == 200
    assert key_res.get_data(as_text=True).strip() == seo_helper.DEFAULT_INDEXNOW_KEY
    assert client.get('/nonexistent-random-key.txt').status_code == 404

    # 4. Article JSON-LD (NewsArticle + Speakable + wordCount + articleBody + contentLocation + entities + crawlable AudioObject + VideoObject)
    art_html = client.get('/article/nigeria-cbn-digital-payment-rails').get_data(as_text=True)
    art_schemas = _extract_ld_json(art_html)
    assert art_schemas[0]['@type'] == 'NewsArticle'
    assert art_schemas[0]['speakable']['@type'] == 'SpeakableSpecification'
    assert '.bbc-article-headline' in art_schemas[0]['speakable']['cssSelector']
    assert art_schemas[0]['wordCount'] > 10
    assert art_schemas[0]['timeRequired'].startswith('PT')
    assert 'Central Bank of Nigeria' in art_schemas[0]['articleBody']
    assert art_schemas[0]['contentLocation']['@type'] == 'Place'
    assert art_schemas[0]['contentLocation']['address']['addressCountry'] == 'NG'
    assert len(art_schemas[0]['about']) >= 3
    assert art_schemas[0]['audio']['@type'] == 'AudioObject'
    assert '?cached=1' in art_schemas[0]['audio']['contentUrl']
    assert art_schemas[0]['video']['@type'] == 'VideoObject'
    assert art_schemas[0]['author']['jobTitle'] == 'Super Administrator'
    assert art_schemas[0]['author']['worksFor']['@id'].endswith('/#publisher')
    assert art_schemas[0]['publisher']['logo']['width'] == 512
    assert art_schemas[0]['datePublished'].endswith('Z')
    assert art_schemas[1]['@type'] == 'BreadcrumbList'

    # 4b. New SEO/AEO/GEO discovery endpoints: sitemap-index, opensearch, ai.txt, .well-known/llms.txt, Yorùbá & desk RSS
    smi_res = client.get('/sitemap-index.xml')
    assert smi_res.status_code == 200
    ElementTree.fromstring(smi_res.get_data(as_text=True))
    assert '/sitemap.xml' in smi_res.get_data(as_text=True) and '/news-sitemap.xml' in smi_res.get_data(as_text=True)

    os_res = client.get('/opensearch.xml')
    assert os_res.status_code == 200
    ElementTree.fromstring(os_res.get_data(as_text=True))
    assert '/search?q={searchTerms}' in os_res.get_data(as_text=True)

    ai_res = client.get('/ai.txt')
    assert ai_res.status_code == 200
    assert 'LLMs-Guide:' in ai_res.get_data(as_text=True)
    assert client.get('/.well-known/llms.txt').status_code == 200

    yo_rss = client.get('/feed/yoruba.xml')
    assert yo_rss.status_code == 200
    ElementTree.fromstring(yo_rss.get_data(as_text=True))
    assert '<language>yo-ng</language>' in yo_rss.get_data(as_text=True)

    desk_rss = client.get('/feed/news.xml')
    assert desk_rss.status_code == 200
    ElementTree.fromstring(desk_rss.get_data(as_text=True))
    assert '<enclosure ' in desk_rss.get_data(as_text=True)

    # 5. Homepage, Category, Audio, Author & Trust Pages Schema + Title hygiene + Headers + Removed lead badge
    home_resp = client.get('/')
    home_html = home_resp.get_data(as_text=True)
    assert 'imole-lead-label' not in home_html
    assert 'rel="describedby"' in (home_resp.headers.get('Link') or '')
    assert home_resp.headers.get('Content-Language') in ('en-NG', 'yo-NG')
    assert home_resp.headers.get('X-Content-Type-Options') == 'nosniff'
    home_schemas = _extract_ld_json(home_html)
    org = next(s for s in home_schemas if s['@type'] == 'NewsMediaOrganization')
    assert 'Ogbomoso' in org['foundingLocation']['name']
    assert 'NG' in org['areaServed']
    assert org['logo']['width'] == 512
    assert len(org['department']) == 3
    assert 'yo-NG' in org['knowsLanguage']
    assert 'hreflang="x-default"' in home_html
    assert 'hreflang="yo-NG" href="https://www.imolemediahouse.com.ng/category/yoruba"' not in home_html
    assert 'type="text/plain"' in home_html and '/llms.txt' in home_html
    assert 'application/opensearchdescription+xml' in home_html

    cat_schemas = _extract_ld_json(client.get('/category/news').get_data(as_text=True))
    assert {'CollectionPage', 'BreadcrumbList', 'ItemList'} <= {s['@type'] for s in cat_schemas}

    audio_html = client.get('/audio').get_data(as_text=True)
    title_m = re.search(r'<title>(.*?)</title>', audio_html, re.S)
    assert title_m and title_m.group(1).count('Imole Media House') == 1
    assert {'PodcastSeries', 'BreadcrumbList'} <= {s['@type'] for s in _extract_ld_json(audio_html)}

    auth_schemas = _extract_ld_json(client.get(f'/author/{admin_id}').get_data(as_text=True))
    prof = next(s for s in auth_schemas if s['@type'] == 'ProfilePage')
    assert prof['mainEntity']['@type'] == 'Person' and prof['mainEntity']['name'] == 'Ada Editorial'

    about_schemas = _extract_ld_json(client.get('/about-us').get_data(as_text=True))
    assert {'AboutPage', 'FAQPage', 'BreadcrumbList'} <= {s['@type'] for s in about_schemas}
    faq = next(s for s in about_schemas if s['@type'] == 'FAQPage')
    assert len(faq['mainEntity']) >= 5

    for trust_path in ('/contact', '/advertise', '/privacy-policy', '/terms-of-service', '/subscribe', '/editorial-policy', '/corrections'):
        t_resp = client.get(trust_path)
        assert t_resp.status_code == 200, f'Trust page failed: {trust_path}'
        t_types = {s['@type'] for s in _extract_ld_json(t_resp.get_data(as_text=True))}
        assert 'BreadcrumbList' in t_types, f'Missing BreadcrumbList on {trust_path}'

    # 6. Private/API/Search routes send X-Robots-Tag: noindex
    assert 'noindex' in (client.get('/auth/login').headers.get('X-Robots-Tag') or '')
    assert 'noindex' in (client.get('/api/audio/voices').headers.get('X-Robots-Tag') or '')
    assert 'noindex' in (client.get('/search?q=cbn').headers.get('X-Robots-Tag') or '')

    # 7. Admin Settings verification token extraction & IndexNow ping
    with client.session_transaction() as sess:
        sess['_user_id'] = str(admin_id)
        sess['_fresh'] = True

    post_res = client.post('/admin/settings', data={
        'site_name': 'PSG Global Media',
        'google_site_verification': '<meta name="google-site-verification" content="gsc-token-9988" />',
        'bing_site_verification': '<meta name="msvalidate.01" content="BINGTOKEN7766" />',
        'yandex_site_verification': 'yandex_5544',
        'indexnow_key': 'abcd1234efgh5678',
    }, follow_redirects=False)
    assert post_res.status_code == 302

    # Sign out (new client) and confirm meta tags + custom IndexNow key file render live
    pub = app.test_client()
    pub_home = pub.get('/').get_data(as_text=True)
    assert '<meta name="google-site-verification" content="gsc-token-9988">' in pub_home
    assert '<meta name="msvalidate.01" content="BINGTOKEN7766">' in pub_home
    assert '<meta name="yandex-verification" content="yandex_5544">' in pub_home
    assert pub.get('/abcd1234efgh5678.txt').get_data(as_text=True).strip() == 'abcd1234efgh5678'

    called = {}
    def _fake_submit(urls, site_url, key, timeout=3.0):
        called['urls'] = urls
        called['key'] = key
        return True, 200, f'Submitted {len(urls)} URL(s) to IndexNow (HTTP {code if False else 200}).'

    monkeypatch.setattr(seo_helper, 'submit_indexnow_urls', _fake_submit)
    ping_res = client.post('/admin/settings/ping-indexnow', follow_redirects=False)
    assert ping_res.status_code == 302
    assert called['key'] == 'abcd1234efgh5678'
    assert any('nigeria-cbn-digital-payment-rails' in u for u in called['urls'])
