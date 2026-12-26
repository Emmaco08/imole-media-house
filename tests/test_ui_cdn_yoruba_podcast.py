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
    from app.utils.yoruba_tts import (
        prepare_mms_yoruba_text,
        restore_yoruba_diacritics,
        yoruba_to_ipa,
    )

    duo_yo = select_podcast_duo(language='yo')
    assert duo_yo['language'] == 'yo'
    assert duo_yo['engine'] == 'mms_yor'
    assert duo_yo['hosts_label'] == 'Fúnkẹ́ & Kúnlé'
    assert duo_yo['A']['voice'] == YORUBA_FEMALE_VOICE_ID
    assert duo_yo['B']['voice'] == YORUBA_MALE_VOICE_ID

    # Native Yorùbá broadcast normalizer MUST preserve tone marks & underdots and convert all digits to toned Yorùbá words
    native_spoken = prepare_mms_yoruba_text(
        'Imole Media House ròyìn pé ₦50bn àti ìdá 40% ló wà ní Ògbómọ̀ṣọ́ ní 2026.'
    )
    assert not any(ch.isdigit() for ch in native_spoken), f'Found digits in native Yorùbá TTS text: {native_spoken}'
    assert 'Ilé-Iṣẹ́ Ìròyìn Ìmọ́lẹ̀' in native_spoken
    assert 'Ògbómọ̀ṣọ́' in native_spoken
    assert 'náírà bílíọ̀nù àádọ́ta' in native_spoken
    assert 'ìdá ogójì nínú ọgọ́rùn-ún' in native_spoken
    assert 'telemedisine' in prepare_mms_yoruba_text('telemedicine').lower()
    assert 'abala ìgbóhùnsáfẹ́fẹ́ Ilé-Iṣẹ́ Ìròyìn Ìmọ́lẹ̀' in prepare_mms_yoruba_text('ibùdó Audio ti Ilé Media Ilé Ìmọ́lẹ̀')

    # AMI + Authoritative Broadcast Lexicon restores accurate Yorùbá tones on untoned NMT copy
    untoned_news = (
        'Gomina Seyi Makinde so pe ijoba ipinle Oyo yoo pari ona Ibadan si Ogbomoso '
        'pelu awon olopa ati Funke ati Kunle.'
    )
    restored = restore_yoruba_diacritics(untoned_news, use_neural=True)
    for expected_tok in ('Gómìnà', 'Ṣèyí Mákìńdé', 'ìjọba', 'ìpínlẹ̀', 'Ọ̀yọ́', 'Ìbàdàn', 'Ògbómọ̀ṣọ́', 'pẹ̀lú', 'ọlọ́pàá', 'Fúnkẹ́', 'Kúnlé'):
        assert expected_tok in restored, f'Missing toned token {expected_tok!r} in: {restored}'

    # Tone-aware Yorùbá IPA G2P preserves tones (1/2/3), punctuation, and toned syllabic nasals (ń -> n3)
    ipa_makinde = yoruba_to_ipa('Ṣèyí Mákìńdé sọ pé, ṣé ẹ rí i?')
    assert 'n3' in ipa_makinde, f'Syllabic nasal tone dropped in G2P: {ipa_makinde}'
    assert ',' in ipa_makinde and ipa_makinde.endswith('?')

    # Legacy Edge-TTS fallback normalizer remains intact
    spoken = prepare_yoruba_tts_text(
        'Imole Media House ròyìn pé ₦50bn àti ìdá 40% ló wà ní Ògbómọ̀ṣọ́ ní 2026.'
    )
    assert not any(ch.isdigit() for ch in spoken), f'Found digits in Yorùbá TTS text: {spoken}'
    assert 'Ile-Ishe Iroyin Imole' in spoken
    assert 'Ogbomosho' in spoken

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
    assert 'Ìmọ́lẹ̀' in opening[0]['text']
    assert 'Fúnkẹ́' in opening[0]['text'] and 'Kúnlé' in opening[0]['text']

    roundup_open = build_yoruba_roundup_opening_exchange([sample], duo_yo)
    assert len(roundup_open) == 2
    assert 'Ìmọ́lẹ̀' in roundup_open[0]['text']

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

    # Article meta bar spans full width edge-to-edge with enlarged READ IN label & globe icon
    theme_path = os.path.join(os.path.dirname(__file__), '..', 'app', 'static', 'css', 'imole-theme.css')
    with open(theme_path, encoding='utf-8') as f:
        tcss = f.read()
    assert 'align-items: stretch;' in tcss
    assert 'justify-content: space-between;' in tcss
    assert 'font-size: 0.84rem;' in tcss
    assert 'margin-top: 0 !important;' in tcss

    art_tpl_path = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates', 'article.html')
    with open(art_tpl_path, encoding='utf-8') as f:
        art_tpl = f.read()
    assert 'width="18" height="18"' in art_tpl


def test_menu_dropdown_parentheses_and_zero_reload_lang_switch_fixes(app, client):
    from app.utils.topics import get_subtopics_for_category

    # Nigeria dropdown topics use parentheses instead of middot bullets
    ng_en = [t['name'] for t in get_subtopics_for_category('nigeria', 'english')]
    ng_yo = [t['name'] for t in get_subtopics_for_category('nigeria', 'yoruba')]
    assert 'Oyo (Ogbomoso & Ibadan)' in ng_en
    assert 'Osun (Ejigbo & Osogbo)' in ng_en
    assert 'Ọ̀yọ́ (Ògbómọ̀ṣọ́ & Ìbàdàn)' in ng_yo
    assert 'Ọ̀ṣun (Èjìgbò & Òṣogbo)' in ng_yo
    assert all('·' not in n and '•' not in n for n in ng_en + ng_yo)

    # main.js never snapshots outerHTML into langHtmlCache, prioritizes ?lang=, closes drawer, and reinits placements
    main_js_path = os.path.join(os.path.dirname(__file__), '..', 'app', 'static', 'js', 'main.js')
    with open(main_js_path, encoding='utf-8') as f:
        mjs = f.read()
    assert 'document.documentElement.outerHTML' not in mjs
    assert "new URLSearchParams(window.location.search).get('lang')" in mjs
    assert 'setDrawerOpen(false)' in mjs
    assert 'window.imoleInitPlacements?.()' in mjs

    # _nc=1 bypasses public CDN cache for authenticated switches
    _seed_story(app, slug='nc-cache-bypass-test', language='en')
    r_nc = client.get('/article/nc-cache-bypass-test?lang=yoruba&_nc=1')
    assert r_nc.status_code == 200
    assert 'no-store' in (r_nc.headers.get('Cache-Control') or '')
    assert 'no-store' in (r_nc.headers.get('Vercel-CDN-Cache-Control') or '')


def test_chunked_native_yoruba_podcast_assembly(app, client, tmp_path, monkeypatch):
    """Verify Turn-0 single-turn intro persists t0.mp3 and chunked assembly steps cleanly to stage=full."""
    import array
    import math
    import app.utils.audio_narrator as narr
    import app.utils.yoruba_tts as ytts

    app.config['UPLOAD_FOLDER'] = str(tmp_path / 'uploads')
    _seed_story(app, slug='yoruba-chunked-test', language='yo')

    synth_calls = []

    def _fake_pcm(text: str, speaker: str = 'A') -> bytes:
        synth_calls.append((speaker, text))
        # Generate 1.2s audible 24kHz mono 16-bit sine wave so RMS trimmer & LAME encoder run for real
        sr = 24000
        freq = 330.0 if speaker == 'A' else 240.0
        n = int(sr * 1.2)
        arr = array.array('h', (int(7000 * math.sin(2.0 * math.pi * freq * i / sr)) for i in range(n)))
        return arr.tobytes()

    fake_turns = [
        {'speaker': 'A', 'text': 'Ẹ káàbọ̀ sí Ilé-Iṣẹ́ Ìròyìn Ìmọ́lẹ̀.'},
        {'speaker': 'B', 'text': 'Bẹ́ẹ̀ ni, ìròyìn tuntun lónìí ṣe pàtàkì.'},
        {'speaker': 'A', 'text': 'Àwọn aráàlú ń sọ̀rọ̀ nípa iṣẹ́ ọ̀nà Ìbàdàn sí Ògbómọ̀ṣọ́.'},
        {'speaker': 'B', 'text': 'Ẹ ṣeun tí ẹ bá wa gbọ́ lónìí. Ó dàbọ̀!'},
    ]

    monkeypatch.setattr(ytts, 'is_native_yoruba_tts_available', lambda: True)
    monkeypatch.setattr(ytts, 'synthesize_yoruba_turn_pcm', _fake_pcm)
    monkeypatch.setattr(
        narr,
        'build_yoruba_article_opening_exchange',
        lambda art, duo, first_turn_only=False: fake_turns[:1] if first_turn_only else fake_turns[:2],
    )
    monkeypatch.setattr(narr, 'generate_yoruba_podcast_dialogue', lambda art, duo, mode='full': list(fake_turns))

    # 1. Stage=intro synthesizes ONLY Turn 0 and persists t0.mp3
    r_intro = client.get('/api/audio/article/yoruba-chunked-test?lang=yo&stage=intro')
    assert r_intro.status_code == 200
    assert 'no-store' in (r_intro.headers.get('Cache-Control') or '')
    d_intro = r_intro.get_json()
    assert d_intro['ok'] is True
    assert d_intro['stage'] == 'intro'
    assert d_intro['intro_turns_count'] == 1
    assert d_intro['audio_url'].startswith('data:audio/mpeg;base64,')
    assert d_intro['intro_duration_seconds'] > 0.5
    assert len(synth_calls) == 1

    # 2. First chunked call skips already-saved Turn 0 -> synthesizes Turn 1 -> returns stage='chunk'
    r_c1 = client.get('/api/audio/article/yoruba-chunked-test?lang=yo&chunked=1')
    assert r_c1.status_code == 200
    assert 'no-store' in (r_c1.headers.get('Cache-Control') or '')
    d_c1 = r_c1.get_json()
    assert d_c1['ok'] is True
    assert d_c1['stage'] == 'chunk'
    assert d_c1['chunk'] == 1
    assert d_c1['next_chunk'] == 2
    assert d_c1['total_chunks'] == 4
    assert len(synth_calls) == 2

    # 3. Chunk 2 -> returns stage='chunk', next_chunk=3
    r_c2 = client.get('/api/audio/article/yoruba-chunked-test?lang=yo&chunked=1&chunk=2')
    assert r_c2.status_code == 200
    d_c2 = r_c2.get_json()
    assert d_c2['stage'] == 'chunk'
    assert d_c2['chunk'] == 2
    assert d_c2['next_chunk'] == 3

    # 4. Final Chunk 3 -> assembles all 4 turns into mastered full stereo MP3
    r_c3 = client.get('/api/audio/article/yoruba-chunked-test?lang=yo&chunked=1&chunk=3')
    assert r_c3.status_code == 200
    d_c3 = r_c3.get_json()
    assert d_c3['ok'] is True
    assert d_c3['stage'] == 'full'
    assert d_c3['cached'] is False
    assert d_c3['audio_url'].startswith('/uploads/audio/podcast/')
    assert d_c3['duration_seconds'] > 3.5
    assert d_c3['intro_duration_seconds'] > 0.5
    assert len(d_c3['waveform']) == 96

    # 5. Subsequent request serves cached full MP3 immediately with zero extra synthesis!
    calls_before = len(synth_calls)
    r_warm = client.get('/api/audio/article/yoruba-chunked-test?lang=yo&chunked=1')
    assert r_warm.status_code == 200
    d_warm = r_warm.get_json()
    assert d_warm['stage'] == 'full'
    assert d_warm['cached'] is True
    assert len(synth_calls) == calls_before

    # Verify player.js implements chunked stepping for lang=yo
    player_path = os.path.join(os.path.dirname(__file__), '..', 'app', 'static', 'js', 'player.js')
    with open(player_path, encoding='utf-8') as f:
        pjs = f.read()
    assert '&chunked=1' in pjs
    assert "data.stage === 'chunk'" in pjs


def test_bilingual_homepage_title_and_description_modes(app, client):
    """Homepage <title>, og:title, and meta description dynamically follow Admin/reader language mode."""
    import html as _html
    import re
    from app.models.setting import SiteSetting

    with app.app_context():
        # Simulate legacy DB value that started with Yorùbá prefix
        SiteSetting.set_many({
            'site_tagline': 'Ìròyìn Akékàká · Nigeria, Yorùbá & World News',
            'site_tagline_yo': 'Ìròyìn Akékàká · Nàìjíríà, Ọ̀yọ́, Ọ̀ṣun àti Àgbáyé',
            'site_language_mode': 'english',
            'enable_language_switcher': '1',
        })

    # 1. English mode: pure English title (legacy Yorùbá prefix stripped cleanly)
    r_en = client.get('/')
    assert r_en.status_code == 200
    html_en = r_en.get_data(as_text=True)
    m_en = re.search(r'<title>(.*?)</title>', html_en, re.S)
    assert m_en is not None
    title_en = _html.unescape(m_en.group(1)).strip()
    assert title_en == 'Nigeria, Yorùbá & World News | Imole Media House'
    assert 'Ìròyìn Akékàká' not in title_en
    assert '&amp;amp;' not in html_en
    assert 'hreflang="en-NG"' in html_en
    assert 'hreflang="yo-NG"' in html_en
    assert 'hreflang="x-default"' in html_en

    # 2. Yorùbá mode: full Yorùbá title + Yorùbá meta description
    with app.app_context():
        SiteSetting.set_many({'site_language_mode': 'yoruba'})
    r_yo = client.get('/')
    assert r_yo.status_code == 200
    html_yo = r_yo.get_data(as_text=True)
    m_yo = re.search(r'<title>(.*?)</title>', html_yo, re.S)
    assert m_yo is not None
    title_yo = _html.unescape(m_yo.group(1)).strip()
    assert title_yo == 'Ìròyìn Akékàká · Nàìjíríà, Ọ̀yọ́, Ọ̀ṣun àti Àgbáyé | Imole Media House'
    assert 'Ilé-iṣẹ́ ìròyìn alómìnira' in html_yo

    # 3. Normal (Bilingual) mode: English + Yorùbá together in <title>
    with app.app_context():
        SiteSetting.set_many({
            'site_tagline': 'Nigeria, Oyo, Osun & World Breaking News',
            'site_language_mode': 'normal',
        })
    r_bi = client.get('/')
    assert r_bi.status_code == 200
    html_bi = r_bi.get_data(as_text=True)
    m_bi = re.search(r'<title>(.*?)</title>', html_bi, re.S)
    assert m_bi is not None
    title_bi = _html.unescape(m_bi.group(1)).strip()
    assert 'Nigeria, Oyo, Osun & World Breaking News' in title_bi
    assert 'Ìròyìn Akékàká' in title_bi
    assert title_bi.endswith('| Imole Media House')


def test_vercel_cache_tags_and_instant_purge_hooks(app, client, monkeypatch):
    """Public pages emit granular Vercel-Cache-Tag headers and admin/publish mutations trigger targeted Edge purges."""
    import app.utils.edge_cache as ec
    from app.models.setting import SiteSetting
    from app.models.article import Article
    from app.models.user import User
    from app.services.article_service import publish_article

    _seed_story(app, slug='edge-cache-purge-story', language='en')

    # Verify granular Vercel-Cache-Tag headers on anonymous public endpoints
    r_home = client.get('/')
    assert r_home.status_code == 200
    home_tags = set((r_home.headers.get('Vercel-Cache-Tag') or '').split(','))
    assert {'site', 'home', 'listings'}.issubset(home_tags)

    r_cat = client.get('/category/yoruba')
    assert r_cat.status_code == 200
    cat_tags = set((r_cat.headers.get('Vercel-Cache-Tag') or '').split(','))
    assert {'site', 'listings', 'cat-yoruba'}.issubset(cat_tags)

    r_art = client.get('/article/edge-cache-purge-story')
    assert r_art.status_code == 200
    art_tags = set((r_art.headers.get('Vercel-Cache-Tag') or '').split(','))
    assert {'site', 'art-edge-cache-purge-story'}.issubset(art_tags)

    r_audio = client.get('/audio')
    assert r_audio.status_code == 200
    assert 'audio' in (r_audio.headers.get('Vercel-Cache-Tag') or '').split(',')

    r_sm = client.get('/sitemap.xml')
    assert r_sm.status_code == 200
    assert 'feeds' in (r_sm.headers.get('Vercel-Cache-Tag') or '').split(',')

    # Verify mutation hooks invoke purge_edge_tags with the right granular tags
    purged_calls = []

    def _fake_purge(tags, *, timeout=2.5):
        purged_calls.append(list(tags))
        return True

    monkeypatch.setattr(ec, 'purge_edge_tags', _fake_purge)

    with app.app_context():
        # Internal AI cursor keys must NOT trigger global Edge purge
        SiteSetting.set_many({'ai_last_auto_run_at': '2026-12-25T17:30:00Z'})
        assert purged_calls == []

        # Public site setting change MUST trigger global ['site'] Edge purge
        SiteSetting.set_many({'site_language_mode': 'english'})
        assert len(purged_calls) == 1
        assert purged_calls[-1] == ['site']

        # Publishing an article MUST purge home, listings, feeds, audio, category, and article slug tags
        art = Article.query.filter_by(slug='edge-cache-purge-story').first()
        author = User.query.first()
        publish_article(art, author)
        assert len(purged_calls) == 2
        pub_tags = set(purged_calls[-1])
        assert {'home', 'listings', 'feeds', 'audio', 'cat-yoruba', 'art-edge-cache-purge-story'}.issubset(pub_tags)


def test_admin_language_change_overrides_stale_browser_cookie_and_native_purge(app, client, monkeypatch):
    """Admin changing site_language_mode bumps site_language_version so stale imole_lang cookies yield immediately."""
    import html as _html
    import json
    import re
    import urllib.request
    import app.utils.edge_cache as ec
    from app.models.setting import SiteSetting

    with app.app_context():
        SiteSetting.set_many({
            'site_language_mode': 'english',
            'enable_language_switcher': '1',
            'site_tagline': 'Nigeria, Oyo, Osun & World Breaking News',
        })
        ver1 = SiteSetting.get_all()['site_language_version']

    # Browser saves reader preference cookie matching ver1
    client.set_cookie('imole_lang', 'english')
    client.set_cookie('imole_lang_v', ver1)
    r1 = client.get('/')
    assert r1.status_code == 200
    assert f'data-lang-ver="{ver1}"' in r1.get_data(as_text=True)

    # Admin switches site-wide language to normal (bilingual) -> epoch bumps -> stale cookie ignored!
    with app.app_context():
        SiteSetting.set_many({'site_language_mode': 'normal'})
        ver2 = SiteSetting.get_all()['site_language_version']
    assert ver2 != ver1

    r2 = client.get('/')
    assert r2.status_code == 200
    html2 = r2.get_data(as_text=True)
    m2 = re.search(r'<title>(.*?)</title>', html2, re.S)
    assert m2 is not None
    assert 'Ìròyìn Akékàká' in _html.unescape(m2.group(1))
    assert f'data-lang-ver="{ver2}"' in html2

    # If reader picks Yorùbá AFTER the admin switch (cookie stamped with ver2), it IS honored again
    client.set_cookie('imole_lang', 'yoruba')
    client.set_cookie('imole_lang_v', ver2)
    r3 = client.get('/')
    assert r3.status_code == 200
    assert '<html lang="yo"' in r3.get_data(as_text=True)

    # Verify purge_edge_tags sends X-Imole-Purge-Secret to /api/_edge_purge when not in TESTING mode
    called_reqs = []

    class _FakeResp:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps({'ok': True, 'purged': ['site'], 'native': True}).encode()

    def _fake_urlopen(req, timeout=4.0):
        called_reqs.append((req.full_url, req.get_header('X-imole-purge-secret'), json.loads(req.data.decode())))
        return _FakeResp()

    monkeypatch.setattr(ec, '_is_testing_mode', lambda: False)
    monkeypatch.setenv('CRON_SECRET', 'unit-test-purge-secret')
    monkeypatch.setenv('SITE_URL', 'https://www.imolemediahouse.com.ng')
    monkeypatch.setattr(urllib.request, 'urlopen', _fake_urlopen)

    assert ec.purge_edge_tags(['site']) is True
    assert len(called_reqs) == 1
    assert called_reqs[0][0] == 'https://www.imolemediahouse.com.ng/api/_edge_purge'
    assert called_reqs[0][1] == 'unit-test-purge-secret'
    assert called_reqs[0][2] == {'tags': ['site']}


def test_yoruba_podcast_fast_startup_progressive_chunks_and_canonical_cache(app, client, tmp_path, monkeypatch):
    """
    Verify fast Yorùbá & English podcast startup guarantees:
    1) /api/audio/article NEVER triggers blocking live full-article translation (translate_if_missing=False).
    2) Canonical cache digest is identical whether or not an ArticleTranslation overlay is loaded.
    3) Every stage='chunk' response streams inline stereo `chunk_audio_url` + `chunk_duration_seconds`,
       and the final stage='full' response includes frame-exact `turn_starts` timestamps.
    4) ?stage=intro&fresh=1 skips redundant cloud HEAD / t0 part checks.
    5) player.js implements progressive chunk playback, &fresh=1, startChunk=1, and quota-safe click-intent warming.
    """
    import array
    import math
    import app.utils.audio_narrator as narr
    import app.utils.r2_helper as r2
    import app.utils.translator as tr_mod
    import app.utils.yoruba_tts as ytts
    from app.models.article import Article
    from app.models.translation import ArticleTranslation

    app.config['UPLOAD_FOLDER'] = str(tmp_path / 'uploads')
    _seed_story(app, slug='yoruba-fast-stream-test', language='en')

    # 1. Verify canonical=True digest invariance across raw vs translated article wrappers
    with app.app_context():
        art = Article.query.filter_by(slug='yoruba-fast-stream-test').first()
        tr = ArticleTranslation(
            article_id=art.id,
            language='yo',
            title='Ìjọba Ọ̀yọ́ bẹ̀rẹ̀ iṣẹ́ ọ̀nà tuntun',
            subtitle='Àwọn aráàlú yọ̀ fún iṣẹ́ náà.',
            content_blocks=[{'type': 'paragraph', 'content': 'Ìjọba ìpínlẹ̀ Ọ̀yọ́ ti ṣí ọ̀nà tuntun láàárín Ìbàdàn àti Ògbómọ̀ṣọ́.'}],
        )
        db.session.add(tr)
        db.session.commit()

        raw_canonical = narr.build_article_narration_script(art, mode='full', canonical=True)
        wrapped = tr_mod.localize_article_for_mode(art, 'yoruba', translate_if_missing=False)
        wrapped_canonical = narr.build_article_narration_script(wrapped, mode='full', canonical=True)
        assert raw_canonical == wrapped_canonical

    # 2. Verify /api/audio/article passes translate_if_missing=False (never blocks on live translation)
    seen_translate_flags = []
    orig_localize = tr_mod.localize_article_for_mode

    def _spy_localize(article, lang_mode, *, translate_if_missing=False):
        seen_translate_flags.append(bool(translate_if_missing))
        return orig_localize(article, lang_mode, translate_if_missing=translate_if_missing)

    monkeypatch.setattr(tr_mod, 'localize_article_for_mode', _spy_localize)

    # 3. Verify progressive chunk_audio_url + chunk_duration_seconds + turn_starts + fresh=1 skip
    def _fake_pcm(text: str, speaker: str = 'A') -> bytes:
        sr = 24000
        freq = 320.0 if speaker == 'A' else 235.0
        n = int(sr * 1.1)
        return array.array('h', (int(7000 * math.sin(2.0 * math.pi * freq * i / sr)) for i in range(n))).tobytes()

    fake_turns = [
        {'speaker': 'A', 'text': 'Ẹ káàbọ̀ sí Ilé-Iṣẹ́ Ìròyìn Ìmọ́lẹ̀.'},
        {'speaker': 'B', 'text': 'Bẹ́ẹ̀ gẹ́gẹ́ ni, ìròyìn òní ṣe pàtàkì.'},
        {'speaker': 'A', 'text': 'Àwọn aráàlú ń sọ̀rọ̀ nípa ọ̀nà Ìbàdàn sí Ògbómọ̀ṣọ́.'},
        {'speaker': 'B', 'text': 'Ẹ ṣeun tí ẹ bá wa gbọ́. Ó dàbọ̀!'},
    ]
    monkeypatch.setattr(ytts, 'is_native_yoruba_tts_available', lambda: True)
    monkeypatch.setattr(ytts, 'synthesize_yoruba_turn_pcm', _fake_pcm)
    monkeypatch.setattr(ytts, 'prewarm_yoruba_models_parallel', lambda background=False: None)
    monkeypatch.setattr(
        narr,
        'build_yoruba_article_opening_exchange',
        lambda art, duo, first_turn_only=False: fake_turns[:1] if first_turn_only else fake_turns[:2],
    )
    monkeypatch.setattr(narr, 'generate_yoruba_podcast_dialogue', lambda art, duo, mode='full': list(fake_turns))

    # Spy on _read_part_bytes to verify fresh=1 skips t0.mp3 lookup on stage=intro
    read_keys = []
    orig_read = narr._read_part_bytes

    def _spy_read(part_key, use_cloud, upload_root):
        read_keys.append(part_key)
        return orig_read(part_key, use_cloud, upload_root)

    monkeypatch.setattr(narr, '_read_part_bytes', _spy_read)

    r_intro = client.get('/api/audio/article/yoruba-fast-stream-test?lang=yo&stage=intro&fresh=1')
    assert r_intro.status_code == 200
    d_intro = r_intro.get_json()
    assert d_intro['stage'] == 'intro'
    assert d_intro['intro_turns_count'] == 1
    assert d_intro['audio_url'].startswith('data:audio/mpeg;base64,')
    assert all(flag is False for flag in seen_translate_flags)
    assert not any(k.endswith('/t0.mp3') for k in read_keys)

    # Chunk 1 returns inline stereo chunk_audio_url + chunk_duration_seconds
    r_c1 = client.get('/api/audio/article/yoruba-fast-stream-test?lang=yo&chunked=1&chunk=1')
    assert r_c1.status_code == 200
    d_c1 = r_c1.get_json()
    assert d_c1['stage'] == 'chunk'
    assert d_c1['chunk'] == 1
    assert d_c1['chunk_audio_url'].startswith('data:audio/mpeg;base64,')
    assert d_c1['chunk_duration_seconds'] > 0.5

    # Chunk 2 also streams inline stereo chunk_audio_url
    r_c2 = client.get('/api/audio/article/yoruba-fast-stream-test?lang=yo&chunked=1&chunk=2')
    assert r_c2.status_code == 200
    d_c2 = r_c2.get_json()
    assert d_c2['stage'] == 'chunk'
    assert d_c2['chunk_audio_url'].startswith('data:audio/mpeg;base64,')

    # Final chunk 3 returns stage='full' with exact per-turn start timestamps
    r_c3 = client.get('/api/audio/article/yoruba-fast-stream-test?lang=yo&chunked=1&chunk=3')
    assert r_c3.status_code == 200
    d_c3 = r_c3.get_json()
    assert d_c3['stage'] == 'full'
    assert isinstance(d_c3.get('turn_starts'), list)
    assert len(d_c3['turn_starts']) == 4
    assert d_c3['turn_starts'][0] == 0.0
    assert d_c3['turn_starts'][1] > 0.5
    assert d_c3['turn_starts'][2] > d_c3['turn_starts'][1]
    assert d_c3['turn_starts'][3] > d_c3['turn_starts'][2]

    # ?cached=1 now immediately hits the cached full Yorùbá podcast!
    r_cached = client.get('/api/audio/article/yoruba-fast-stream-test?lang=yo&cached=1')
    assert r_cached.status_code == 200
    d_cached = r_cached.get_json()
    assert d_cached['ok'] is True
    assert d_cached['cached'] is True
    assert d_cached['stage'] == 'full'

    # Verify cloud HEAD skip when fresh=1 is set on stage=intro
    head_calls = []
    monkeypatch.setattr(r2, 'is_r2_configured', lambda: True)
    monkeypatch.setattr(r2, 'head_object_in_cloud', lambda key: head_calls.append(key) or None)
    monkeypatch.setattr(narr, '_write_part_bytes', lambda *a, **kw: True)
    r_cloud_fresh = client.get('/api/audio/article/yoruba-fast-stream-test?lang=yo&stage=intro&fresh=1')
    assert r_cloud_fresh.status_code == 200
    assert head_calls == []

    # Verify player.js progressive streaming, dual-deck Blob pre-staging & click-intent pre-warming markers
    player_path = os.path.join(os.path.dirname(__file__), '..', 'app', 'static', 'js', 'player.js')
    with open(player_path, encoding='utf-8') as f:
        pjs = f.read()
    assert 'progressiveChunks' in pjs
    assert 'advanceProgressiveOrFull' in pjs
    assert 'chunk_audio_url' in pjs
    assert 'turn_starts' in pjs
    assert '&fresh=1' in pjs
    assert 'dataUriToBlobUrl' in pjs
    assert 'const decks = [new Audio(), new Audio()]' in pjs
    assert 'prestageNextChunk' in pjs
    assert 'clearStandbyDeck' in pjs
    assert 'introTurnsCount' in pjs
    assert 'intro_turns_count' in pjs
    assert "playBtn.addEventListener('pointerenter'" in pjs
    assert "playBtn.addEventListener('touchstart'" in pjs


def test_cross_page_language_persistence_and_edge_cache(app, client):
    """
    Verify reader-chosen language persists from Home -> Article -> Category -> Audio while preserving
    full Vercel/Cloudflare Edge CDN cacheability (zero Vary: Cookie, clean SEO canonical URLs).
    """
    _seed_story(app, slug='cross-page-lang-story', language='en')
    with app.app_context():
        ver = SiteSetting.get_all().get('site_language_version', '1')

    # 1. Default homepage (mode=normal, no override cookie): internal links remain clean without ?lang=
    r_def = client.get('/')
    assert r_def.status_code == 200
    html_def = r_def.get_data(as_text=True)
    assert 'data-lang-mode="normal"' in html_def
    assert 'data-default-lang="normal"' in html_def
    assert '/article/cross-page-lang-story"' in html_def
    assert '/article/cross-page-lang-story?lang=' not in html_def
    assert 'cookie' not in (r_def.headers.get('Vary') or '').lower()

    # 2. Explicit /?lang=yoruba propagates ?lang=yoruba onto internal links while keeping clean SEO canonical & CDN cache!
    r_yo = client.get('/?lang=yoruba')
    assert r_yo.status_code == 200
    html_yo = r_yo.get_data(as_text=True)
    assert 'data-lang-mode="yoruba"' in html_yo
    assert 'data-default-lang="normal"' in html_yo
    assert '/article/cross-page-lang-story?lang=yoruba' in html_yo
    assert '/audio?lang=yoruba' in html_yo
    # Canonical link must stay clean (no ?lang=) for Google/Bing SEO
    m_canon = re.search(r'<link\s+rel="canonical"\s+href="([^"]+)"', html_yo)
    assert m_canon is not None
    assert '?lang=' not in m_canon.group(1)
    assert 's-maxage=' in (r_yo.headers.get('Vercel-CDN-Cache-Control') or '')
    assert 'cookie' not in (r_yo.headers.get('Vary') or '').lower()

    # 3. Navigating to the propagated article URL renders full Yorùbá mode cleanly
    r_art = client.get('/article/cross-page-lang-story?lang=yoruba')
    assert r_art.status_code == 200
    html_art = r_art.get_data(as_text=True)
    assert '<html lang="yo"' in html_art
    assert 'data-lang-mode="yoruba"' in html_art
    m_art_canon = re.search(r'<link\s+rel="canonical"\s+href="([^"]+)"', html_art)
    assert m_art_canon is not None
    assert '?lang=' not in m_art_canon.group(1)

    # 4. Active cookie override (imole_lang=yoruba with matching epoch) also stamps ?lang=yoruba onto links
    client.set_cookie('imole_lang', 'yoruba')
    client.set_cookie('imole_lang_v', ver)
    r_cookie_home = client.get('/')
    assert r_cookie_home.status_code == 200
    assert '/article/cross-page-lang-story?lang=yoruba' in r_cookie_home.get_data(as_text=True)

    # 5. main.js implements client-side link sync, capture-phase click stamping, and CDN-cache self-healing
    main_js_path = os.path.join(os.path.dirname(__file__), '..', 'app', 'static', 'js', 'main.js')
    with open(main_js_path, encoding='utf-8') as f:
        mjs = f.read()
    for marker in (
        'syncInternalLinksLang',
        'reconcilePersistedLanguage',
        'getStickyLangMode',
        'applyLangToAnchor',
        "window.addEventListener('pageshow'",
    ):
        assert marker in mjs


def test_yoruba_lexicon_vigesimal_numbers_and_cloud_studio_tts(app, client, tmp_path, monkeypatch):
    """
    Verify:
    1) Authentic mid-tone radio phrases ('Èmi ni', 'Orúkọ mi ni') are NOT over-marked as high-tone 'ní'.
    2) Vigesimal numbers (2026, 208%) & Nigerian agencies (NigComSat, NCC, NITDA) convert cleanly to spoken Yorùbá.
    3) 4-provider studio cloud Yorùbá TTS cascade (Spitch > YarnGPT > ElevenLabs > Gemini 3.8) works cleanly
       and bypasses the 8-chunk ONNX loop when active.
    """
    import array
    import base64
    import json as _json
    import math
    import urllib.request
    import app.utils.audio_narrator as narr
    import app.utils.yoruba_tts as ytts

    # 1. Lexicon, mid-tone phrase lock & vigesimal number expansion
    sample_txt = 'Èmi ni Fúnkẹ́! Orúkọ mi ni Kúnlé. NigComSat revenue rose 208% in 2026 with NCC and NITDA.'
    local_out = ytts.prepare_yoruba_broadcast_text(sample_txt, use_neural_diacritics=True, phonetic_fallback=True)
    assert not any(ch.isdigit() for ch in local_out), f'Digits leaked into Yorùbá TTS text: {local_out}'
    assert 'Èmi ni' in local_out and 'Èmi ní' not in local_out
    assert 'Orúkọ mi ni' in local_out and 'Orúkọ mi ní' not in local_out
    assert 'ìdá igba ó lé mẹ́jọ nínú ọgọ́rùn-ún' in local_out
    assert 'ẹgbẹ̀rún méjì ó lé mẹ́rìndínlọ́gbọ̀n' in local_out
    assert 'Nàígíkọ́m̀sáàtì' in local_out
    assert 'Ẹ́n Sí Sí' in local_out
    assert 'Nítídà' in local_out

    # Cloud TTS keeps natural proper names unmangled when phonetic_fallback=False
    cloud_out = ytts.prepare_yoruba_broadcast_text('Charlie visited Zurich with Victoria.', use_neural_diacritics=False, phonetic_fallback=False)
    assert 'Charlie' in cloud_out and 'Zurich' in cloud_out and 'Victoria' in cloud_out

    # 2. Provider cascade priority: spitch > yarngpt > elevenlabs > gemini > ''
    for k in ('SPITCH_API_KEY', 'YARNGPT_API_KEY', 'ELEVENLABS_API_KEY', 'GEMINI_API_KEY'):
        monkeypatch.delenv(k, raising=False)
    assert ytts.get_active_cloud_yoruba_provider() == ''
    assert ytts.has_cloud_studio_yoruba_tts() is False

    monkeypatch.setenv('GEMINI_API_KEY', 'gem-key')
    assert ytts.get_active_cloud_yoruba_provider() == 'gemini'
    monkeypatch.setenv('ELEVENLABS_API_KEY', 'el-key')
    assert ytts.get_active_cloud_yoruba_provider() == 'elevenlabs'
    monkeypatch.setenv('YARNGPT_API_KEY', 'yg-key')
    assert ytts.get_active_cloud_yoruba_provider() == 'yarngpt'
    monkeypatch.setenv('SPITCH_API_KEY', 'sp-key')
    assert ytts.get_active_cloud_yoruba_provider() == 'spitch'
    assert ytts.has_cloud_studio_yoruba_tts() is True

    # 3. Verify all 4 HTTP adapters produce valid studio PCM when mocked
    sr = 24000
    tone_pcm = array.array('h', (int(6500 * math.sin(2.0 * math.pi * 290.0 * i / sr)) for i in range(int(sr * 0.6)))).tobytes()
    tone_mp3 = narr._encode_mono_pcm_mp3(tone_pcm)
    assert len(tone_mp3) > 800

    seen_urls = []

    class _FakeHttpResp:
        def __init__(self, body: bytes, status: int = 200):
            self._body = body
            self.status = status
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return self._body

    def _fake_urlopen(req, timeout=20):
        seen_urls.append(req.full_url)
        if 'generativelanguage.googleapis.com' in req.full_url:
            payload = {
                'candidates': [{
                    'content': {
                        'parts': [{
                            'inlineData': {
                                'mimeType': 'audio/L16;codec=pcm;rate=24000',
                                'data': base64.b64encode(tone_pcm).decode('ascii'),
                            }
                        }]
                    }
                }]
            }
            return _FakeHttpResp(_json.dumps(payload).encode('utf-8'))
        return _FakeHttpResp(tone_mp3)

    monkeypatch.setattr(urllib.request, 'urlopen', _fake_urlopen)

    assert len(ytts._synth_spitch_yoruba_pcm('Ẹ káàbọ̀.', 'A', 'sp-key') or b'') >= 400
    assert len(ytts._synth_yarngpt_yoruba_pcm('Ẹ káàbọ̀.', 'B', 'yg-key') or b'') >= 400
    assert len(ytts._synth_elevenlabs_yoruba_pcm('Ẹ káàbọ̀.', 'A', 'el-key') or b'') >= 400
    assert len(ytts._synth_gemini_yoruba_pcm('Ẹ káàbọ̀.', 'B', 'gem-key') or b'') >= 400
    assert any('api.spitch.app/v1/speech' in u for u in seen_urls)
    assert any('yarngpt.ai/api/v1/tts' in u for u in seen_urls)
    assert any('api.elevenlabs.io/v1/text-to-speech/' in u for u in seen_urls)
    assert any('gemini-3.8-flash-tts:generateContent' in u for u in seen_urls)

    # 4. When cloud studio Yorùbá TTS is configured, stage=intro sends 2 turns & chunked=1 bypasses chunk loop -> stage='full'!
    app.config['UPLOAD_FOLDER'] = str(tmp_path / 'uploads_cloud_yo')
    _seed_story(app, slug='yoruba-cloud-studio-test', language='yo')
    fake_turns = [
        {'speaker': 'A', 'text': 'Ẹ káàbọ̀ sí Ilé-Iṣẹ́ Ìròyìn Ìmọ́lẹ̀.'},
        {'speaker': 'B', 'text': 'Bẹ́ẹ̀ gẹ́gẹ́ ni, Fúnkẹ́! Èmi ni Kúnlé.'},
        {'speaker': 'A', 'text': 'Ìjọba Ọ̀yọ́ ti bẹ̀rẹ̀ iṣẹ́ ọ̀nà tuntun.'},
        {'speaker': 'B', 'text': 'Ẹ ṣeun tí ẹ bá wa gbọ́. Ó dàbọ̀!'},
    ]
    monkeypatch.setattr(
        narr,
        'build_yoruba_article_opening_exchange',
        lambda art, duo, first_turn_only=False: fake_turns[:1] if first_turn_only else fake_turns[:2],
    )
    monkeypatch.setattr(narr, 'generate_yoruba_podcast_dialogue', lambda art, duo, mode='full': list(fake_turns))

    r_ci = client.get('/api/audio/article/yoruba-cloud-studio-test?lang=yo&stage=intro')
    assert r_ci.status_code == 200
    d_ci = r_ci.get_json()
    assert d_ci['stage'] == 'intro'
    assert d_ci['intro_turns_count'] == 2

    r_cf = client.get('/api/audio/article/yoruba-cloud-studio-test?lang=yo&chunked=1&chunk=1')
    assert r_cf.status_code == 200
    d_cf = r_cf.get_json()
    assert d_cf['stage'] == 'full'
    assert d_cf['audio_url'].startswith('/uploads/audio/podcast/')
    assert '-v23-yo-spitch|' == narr._yoruba_cache_version_tag('podcast').replace('podcast', '')


def test_yoruba_chunk1_parallel_turn1_overlap(app, client, tmp_path, monkeypatch):
    """Verify chunk=1 overlaps Turn 1 ONNX synthesis with turns_builder() and never synthesizes Turn 1 twice."""
    import array
    import math
    import threading
    import time
    import app.utils.audio_narrator as narr
    import app.utils.yoruba_tts as ytts

    for k in ('SPITCH_API_KEY', 'YARNGPT_API_KEY', 'ELEVENLABS_API_KEY', 'GEMINI_API_KEY'):
        monkeypatch.delenv(k, raising=False)

    app.config['UPLOAD_FOLDER'] = str(tmp_path / 'uploads_overlap')
    _seed_story(app, slug='yoruba-overlap-test', language='yo')

    fake_turns = [
        {'speaker': 'A', 'text': 'Ẹ káàbọ̀ sí Ilé-Iṣẹ́ Ìròyìn Ìmọ́lẹ̀.'},
        {'speaker': 'B', 'text': 'Bẹ́ẹ̀ gẹ́gẹ́ ni, Fúnkẹ́! Èmi ni Kúnlé.'},
        {'speaker': 'A', 'text': 'Ìjọba Ọ̀yọ́ ti bẹ̀rẹ̀ iṣẹ́ ọ̀nà tuntun.'},
        {'speaker': 'B', 'text': 'Ẹ ṣeun tí ẹ bá wa gbọ́. Ó dàbọ̀!'},
    ]

    t1_started = threading.Event()
    overlap_observed = {'hit': False}
    synth_texts = []

    def _fake_pcm(text: str, speaker: str = 'A') -> bytes:
        synth_texts.append((speaker, text))
        if text == fake_turns[1]['text']:
            t1_started.set()
            time.sleep(0.08)
        sr = 24000
        return array.array('h', (int(6500 * math.sin(2.0 * math.pi * 260.0 * i / sr)) for i in range(int(sr * 0.8)))).tobytes()

    def _fake_dialogue(art, duo, mode='full'):
        # Confirm Turn 1 worker thread is already running concurrently while dialogue LLM runs!
        if t1_started.wait(timeout=1.5):
            overlap_observed['hit'] = True
        return list(fake_turns)

    monkeypatch.setattr(ytts, 'is_native_yoruba_tts_available', lambda: True)
    monkeypatch.setattr(ytts, 'synthesize_yoruba_turn_pcm', _fake_pcm)
    monkeypatch.setattr(
        narr,
        'build_yoruba_article_opening_exchange',
        lambda art, duo, first_turn_only=False: fake_turns[:1] if first_turn_only else fake_turns[:2],
    )
    monkeypatch.setattr(narr, 'generate_yoruba_podcast_dialogue', _fake_dialogue)

    r_c1 = client.get('/api/audio/article/yoruba-overlap-test?lang=yo&chunked=1&chunk=1')
    assert r_c1.status_code == 200
    d_c1 = r_c1.get_json()
    assert d_c1['stage'] == 'chunk'
    assert d_c1['chunk'] == 1
    assert d_c1['chunk_audio_url'].startswith('data:audio/mpeg;base64,')
    assert overlap_observed['hit'] is True, 'Turn 1 synthesis did not overlap concurrently with dialogue generation!'
    assert synth_texts == [('B', fake_turns[1]['text'])], f'Expected Turn 1 synthesized exactly once, got: {synth_texts}'







