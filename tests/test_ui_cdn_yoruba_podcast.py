"""Regression tests for Must Read contrast, compact zero-reload language switcher,
Cloudflare Edge Media CDN + quota optimization, and fluent Yorùbá AI podcast."""

import os
import re
from datetime import datetime, timezone

import pytest

from app import create_app
from app.extensions import db
from app.models.article import Article
from app.models.category import Category
from app.models.setting import SiteSetting
from app.models.user import User


@pytest.fixture()
def app(tmp_path, monkeypatch):
    db_path = tmp_path / 'imole_ui_cdn_yo.db'
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{db_path}')
    flask_app = create_app('development')
    flask_app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI=f'sqlite:///{db_path}', WTF_CSRF_ENABLED=False)
    with flask_app.app_context():
        db.create_all()
    yield flask_app


@pytest.fixture()
def client(app):
    return app.test_client()


def _seed_story(app, slug='oyo-road-update', language='yo'):
    with app.app_context():
        user = User.query.filter_by(email='editor@imole.test').first()
        if not user:
            user = User(name='Imole Newsroom', email='editor@imole.test', role='admin')
            user.set_password('TestPass123!')
            db.session.add(user)
            db.session.flush()
        cat = Category.query.filter_by(slug='yoruba').first()
        if not cat:
            cat = Category(name='Ìròyìn Yorùbá', slug='yoruba', is_active=True, sort_order=1)
            db.session.add(cat)
            db.session.flush()
        SiteSetting.set_many({
            'enable_language_switcher': '1',
            'site_language_mode': 'normal',
            'enable_audio_briefing': '1',
        })
        art = Article.query.filter_by(slug=slug).first()
        if not art:
            art = Article(
                title='Ìjọba Ìpínlẹ̀ Ọ̀yọ́ gbé ìgbésẹ̀ tuntun lórí ọ̀nà Ìbàdàn sí Ògbómọ̀ṣọ́',
                subtitle='Gómìnà kéde ìgbésẹ̀ tuntun fún àwọn aráàlú.',
                slug=slug,
                content_blocks=[
                    {'type': 'paragraph', 'content': 'Ìjọba Ìpínlẹ̀ Ọ̀yọ́ ti bẹ̀rẹ̀ iṣẹ́ tuntun lórí ọ̀nà pàtàkì tó so Ìbàdàn àti Ògbómọ̀ṣọ́ pọ̀ fún ìrọ̀rùn àwọn ènìyàn.'},
                ],
                status='published',
                language=language,
                category_id=cat.id,
                author_id=user.id,
                published_at=datetime.now(timezone.utc),
            )
            db.session.add(art)
            db.session.commit()
        return art.id


def test_must_read_spotlight_css_high_contrast():
    css_path = os.path.join(os.path.dirname(__file__), '..', 'app', 'static', 'css', 'imole-edition.css')
    with open(css_path, encoding='utf-8') as f:
        css = f.read()
    # Must NOT apply dark var(--im-ink) to .ed-spot-row-headline
    assert '.ed-only-headline,.ed-card-headline,.ed-spot-row-headline' not in css
    # Must explicitly set crisp white headlines on dark spotlight surface
    assert '.ed-page .ed-spotlight .ed-spot-row-headline' in css
    assert 'color:#ffffff!important' in css


def test_article_compact_two_option_switcher_above_actions_no_badge(app, client):
    _seed_story(app, slug='yoruba-compact-switcher-test', language='yo')
    resp = client.get('/article/yoruba-compact-switcher-test')
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Circled red Yorùbá pill badge removed above article headline
    assert 'YORÙBÁ &middot; ÌRÒYÌN AKÉKÀKÁ' not in html
    assert 'imole-article-topbar' not in html

    # Switcher placed inside .bbc-article-meta-right right before .bbc-article-meta-actions
    pos_langbar = html.find('class="imole-article-langbar"')
    pos_actions = html.find('class="bbc-article-meta-actions"')
    pos_headline = html.find('class="bbc-article-headline"')
    assert pos_headline > 0 and pos_langbar > pos_headline
    assert pos_langbar < pos_actions

    # Only TWO buttons inside article switcher: English & Yorùbá (no Bilingual / normal)
    m = re.search(r'<div class="imole-lang-switch imole-lang-switch--article"[^>]*>(.*?)</div>', html, re.S)
    assert m is not None
    switcher_html = m.group(1)
    assert 'data-lang-switch="english"' in switcher_html
    assert 'data-lang-switch="yoruba"' in switcher_html
    assert 'data-lang-switch="normal"' not in switcher_html

    # Drawer & desktop switchers also tagged for zero-reload language switching
    assert html.count('data-lang-switch="normal"') >= 2
    assert 'data-lang="yo"' in html


def test_media_cdn_url_rewriting_and_robots_and_cdn_cache_headers(app, client):
    from app.utils.r2_helper import _supabase_public_url, cover_image_badge, rewrite_media_cdn_url

    _seed_story(app, slug='cdn-cache-lang-test', language='en')

    with app.app_context():
        app.config['SUPABASE_URL'] = 'https://demo.supabase.co'
        app.config['SUPABASE_STORAGE_BUCKET'] = 'imole-media'
        app.config['MEDIA_CDN_URL'] = 'https://media.imolemediahouse.com.ng'

        cdn_u = _supabase_public_url('articles/2026/12/photo.webp')
        direct_u = _supabase_public_url('articles/2026/12/photo.webp', direct=True)
        assert cdn_u == 'https://media.imolemediahouse.com.ng/articles/2026/12/photo.webp'
        assert direct_u == 'https://demo.supabase.co/storage/v1/object/public/imole-media/articles/2026/12/photo.webp'
        assert rewrite_media_cdn_url(direct_u) == cdn_u
        assert cover_image_badge('https://media.imolemediahouse.com.ng/news/2026/12/' + ('a' * 32) + '.webp') == 'embedded'

    # robots.txt allows Search & AI citation bots while blocking aggressive SEO scrapers
    rob = client.get('/robots.txt')
    assert rob.status_code == 200
    rtxt = rob.get_data(as_text=True)
    for allowed in ('Googlebot', 'Bingbot', 'OAI-SearchBot', 'PerplexityBot', 'ClaudeBot'):
        assert f'User-agent: {allowed}' in rtxt
    for blocked in ('Bytespider', 'AhrefsBot', 'SemrushBot', 'CCBot'):
        assert f'User-agent: {blocked}\nDisallow: /' in rtxt

    # Explicit ?lang=yoruba GET responses remain edge-cacheable on Vercel/Cloudflare
    r_lang = client.get('/article/cdn-cache-lang-test?lang=yoruba')
    assert r_lang.status_code == 200
    assert 's-maxage=' in (r_lang.headers.get('Vercel-CDN-Cache-Control') or '')


def test_fluent_yoruba_podcast_normalizer_and_api(app, client):
    from types import SimpleNamespace
    from app.utils.audio_narrator import (
        YORUBA_FEMALE_VOICE_ID,
        YORUBA_MALE_VOICE_ID,
        build_yoruba_article_opening_exchange,
        build_yoruba_roundup_opening_exchange,
        prepare_yoruba_tts_text,
        select_podcast_duo,
    )

    duo_yo = select_podcast_duo(language='yo')
    assert duo_yo['language'] == 'yo'
    assert duo_yo['hosts_label'] == 'Adéọlá & Kúnlé'
    assert duo_yo['A']['voice'] == YORUBA_FEMALE_VOICE_ID
    assert duo_yo['B']['voice'] == YORUBA_MALE_VOICE_ID

    spoken = prepare_yoruba_tts_text(
        'Imole Media House ròyìn pé ₦50bn àti ìdá 40% ló wà ní Ògbómọ̀ṣọ́ ní 2026.'
    )
    assert not any(ch.isdigit() for ch in spoken), f'Found digits in Yorùbá TTS text: {spoken}'
    assert 'Ile-Ishe Iroyin Imole' in spoken
    assert 'Ogbomosho' in spoken
    assert 'naira bilionu aadota' in spoken
    assert 'ida ogorun-un ogoji' in spoken
    assert 'ida ogoji ida' not in spoken

    sample = SimpleNamespace(
        id=42,
        slug='yoruba-test',
        title='Ìròyìn tuntun láti Ìbàdàn',
        display_title='Ìròyìn tuntun láti Ìbàdàn',
        subtitle='Àwọn aráàlú ń sọ̀rọ̀ nípa ètò tuntun yìí.',
        display_subtitle='Àwọn aráàlú ń sọ̀rọ̀ nípa ètò tuntun yìí.',
        language='yo',
        content_blocks=[],
    )
    opening = build_yoruba_article_opening_exchange(sample, duo_yo)
    assert len(opening) == 2
    assert opening[0]['speaker'] != opening[1]['speaker']
    assert 'Imole' in opening[0]['text']

    roundup_open = build_yoruba_roundup_opening_exchange([sample], duo_yo)
    assert len(roundup_open) == 2
    assert 'Imole' in roundup_open[0]['text']

    # API endpoints accept ?lang=yo&cached=1 and cross-language requests cleanly (no NameError: current_app)
    _seed_story(app, slug='yoruba-podcast-api-test', language='yo')
    _seed_story(app, slug='english-podcast-api-test', language='en')
    r1 = client.get('/api/audio/article/yoruba-podcast-api-test?lang=yo&cached=1')
    assert r1.status_code == 200
    r1_cross_yo = client.get('/api/audio/article/english-podcast-api-test?lang=yo&cached=1')
    assert r1_cross_yo.status_code == 200
    r1_cross_en = client.get('/api/audio/article/yoruba-podcast-api-test?lang=en&cached=1')
    assert r1_cross_en.status_code == 200
    r2 = client.get('/api/audio/roundup?lang=yo&cached=1')
    assert r2.status_code == 200

    # /audio page renders compact EN | YO toggle on the roundup player
    ra = client.get('/audio')
    assert ra.status_code == 200
    ahtml = ra.get_data(as_text=True)
    assert 'data-audio-lang="en"' in ahtml
    assert 'data-audio-lang="yo"' in ahtml

    # Player JS uses WeakSet remount guards (never dead after cached DOM restore) and has zero loadAndPlay typos
    player_path = os.path.join(os.path.dirname(__file__), '..', 'app', 'static', 'js', 'player.js')
    with open(player_path, encoding='utf-8') as f:
        pjs = f.read()
    assert 'loadAndPlay(' not in pjs
    assert 'mountedVoiceNodes = new WeakSet()' in pjs
    assert 'barsWrap.innerHTML = \'\'' in pjs

    # Article meta bar spans full width cleanly above Share/Save/Like actions
    theme_path = os.path.join(os.path.dirname(__file__), '..', 'app', 'static', 'css', 'imole-theme.css')
    with open(theme_path, encoding='utf-8') as f:
        tcss = f.read()
    assert 'align-items: stretch;' in tcss
    assert 'margin-top: 0 !important;' in tcss
