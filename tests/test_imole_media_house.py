"""Comprehensive Imole Media House (THE LIGHT · Ìròyìn Akékàká) verification suite."""
from __future__ import annotations

import io
import json
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from app import create_app
from app.extensions import db
from app.models.ai_news import AIBatchJob, AISource
from app.models.article import Article
from app.models.auth_otp import AdminInviteToken
from app.models.category import Category
from app.models.setting import SiteSetting
from app.models.user import User


@pytest.fixture()
def imole_app(tmp_path):
    # Bind SQLAlchemy to the test database before extensions initialise.
    with patch.dict('os.environ', DATABASE_URL='sqlite:///:memory:'):
        app = create_app('testing')
    app.config.update(
        SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
        UPLOAD_FOLDER=str(tmp_path / 'uploads'),
        WTF_CSRF_ENABLED=False,
        R2_ACCESS_KEY_ID='',
        R2_SECRET_ACCESS_KEY='',
        R2_BUCKET_NAME='',
        SUPABASE_URL='',
        SUPABASE_SERVICE_ROLE_KEY='',
        SUPABASE_STORAGE_BUCKET='',
    )
    with app.app_context():
        from app.models.setting import DEFAULT_SETTINGS
        db.create_all()
        SiteSetting.set_many(DEFAULT_SETTINGS)
        AISource.ensure_defaults(sync_missing=True)

        cat_news = Category(name='News', slug='news', color='#C8102E', sort_order=1, is_active=True)
        cat_yo = Category(name='Yorùbá', slug='yoruba', color='#C8102E', sort_order=2, is_active=True)
        cat_ng = Category(name='Nigeria', slug='nigeria', color='#0D0D0D', sort_order=3, is_active=True)
        db.session.add_all([cat_news, cat_yo, cat_ng])

        author = User(
            email='desk@imolemediahouse.com.ng',
            name='Imole Desk',
            role='admin',
            is_active=True,
            email_verified=True,
        )
        author.set_password('unused-test-secret')
        db.session.add(author)
        db.session.flush()

        now = datetime.now(timezone.utc)
        en_art = Article(
            title='Oyo State Unveils New Ogbomoso-Ibadan Expressway Corridor',
            slug='oyo-state-unveils-ogbomoso-ibadan-corridor',
            subtitle='Commuters and traders across Southwest Nigeria welcome major road upgrade.',
            language='en',
            category_id=cat_ng.id,
            author_id=author.id,
            status='published',
            is_featured=True,
            published_at=now,
            content_blocks=[
                {'type': 'paragraph', 'content': 'The Oyo State Government has commissioned a fresh phase of the Ogbomoso-Ibadan road corridor.'},
                {'type': 'paragraph', 'content': 'Transport unions and agricultural traders in Sabo and Basorun described the project as timely.'},
            ],
            ai_summary='Oyo State upgrades the vital Ogbomoso-Ibadan highway link.',
            ai_bullets=['Corridor cuts travel time between Ogbomoso and Ibadan.', 'Agricultural traders expect lower haulage costs.'],
        )
        yo_art = Article(
            title='Ìjọba Ìpínlẹ̀ Ọ̀yọ́ Ṣí Ọ̀nà Tuntun ní Ògbómọ̀ṣọ́ àti Ìbàdàn',
            slug='ijoba-ipinle-oyo-si-ona-tuntun-ogbomoso',
            subtitle='Àwọn aráàlú ní Ògbómọ̀ṣọ́, Ìbàdàn àti Èjìgbò yọ̀ fún ìdàgbàsókè ọ̀nà yìí.',
            language='yo',
            category_id=cat_yo.id,
            author_id=author.id,
            status='published',
            is_featured=False,
            published_at=now,
            content_blocks=[
                {'type': 'paragraph', 'content': 'Ìjọba Ìpínlẹ̀ Ọ̀yọ́ ti ṣí iṣẹ́ ọ̀nà tuntun tó so Ògbómọ̀ṣọ́ mọ́ Ìbàdàn fún ìrọ̀rùn aráàlú.'},
                {'type': 'paragraph', 'content': 'Àwọn oníṣòwò ní agbègbè Sabo àti Bášọ̀run sọ pé èyí yóò mú ètò ọrọ̀ ajé gbèrú sí i.'},
            ],
            ai_summary='Ìpínlẹ̀ Ọ̀yọ́ ti mú ìdàgbàsókè bá ọ̀nà Ògbómọ̀ṣọ́ sí Ìbàdàn.',
            ai_bullets=['Ìrìnàjò láti Ògbómọ̀ṣọ́ sí Ìbàdàn yóò yára sí i.', 'Àwọn àgbẹ̀ àti oníṣòwò yóò jàǹfààní rẹ̀.'],
        )
        db.session.add_all([en_art, yo_art])
        db.session.commit()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def imole_client(imole_app):
    return imole_app.test_client()


def test_imole_branding_bureaus_phones_socials_and_zero_psg_leakage(imole_client):
    """Verify full Imole Media House identity, all 3 bureaus, all 3 phones, IMOLE TV YORUBA socials, and zero PSG text."""
    for path in ('/', '/contact', '/about-us', '/category/yoruba', '/audio', '/auth/login', '/robots.txt', '/llms.txt'):
        resp = imole_client.get(path)
        assert resp.status_code == 200, f'Failed on {path}: {resp.status_code}'
        body = resp.get_data(as_text=True)
        assert 'PSG Global Media' not in body, f'PSG leakage in {path}'
        assert 'psgglobalmedia.com.ng' not in body, f'psgglobalmedia domain leakage in {path}'
        assert 'psgglobalworldltd' not in body, f'PSG email leakage in {path}'

    home_html = imole_client.get('/').get_data(as_text=True)
    assert 'Imole Media House' in home_html
    assert 'Ìròyìn Yorùbá' in home_html
    assert '08036956116' in home_html
    assert '07033271789' in home_html
    assert '09155649441' in home_html
    assert 'Ogbomoso' in home_html
    assert 'Orita Basorun' in home_html
    assert 'Ejigbo' in home_html
    assert 'ojasopeproduction@gmail.com' in home_html
    assert 'https://www.facebook.com/share/1ESXkhZNdi/' in home_html
    assert 'https://youtube.com/@iroyinimoleonlinetv1037' in home_html
    assert 'https://www.tiktok.com/@imoletvyoruba' in home_html

    contact_html = imole_client.get('/contact').get_data(as_text=True)
    assert 'Tanimola, Sabo Area, Okeanu Road, Ogbomoso' in contact_html
    assert 'Sacred C&amp;S Secretariat' in contact_html or 'Sacred C&S Secretariat' in contact_html
    assert 'Adjacent Idiape Baptist Church, Ejigbo' in contact_html


def test_yoruba_desk_article_and_homepage_showcase(imole_client):
    """Yorùbá Desk route, homepage Yorùbá band, and article Kókó Ìròyìn / lang='yo' markup work cleanly."""
    yo_page = imole_client.get('/category/yoruba').get_data(as_text=True)
    assert 'Ìjọba Ìpínlẹ̀ Ọ̀yọ́' in yo_page

    art_resp = imole_client.get('/article/ijoba-ipinle-oyo-si-ona-tuntun-ogbomoso')
    assert art_resp.status_code == 200
    art_html = art_resp.get_data(as_text=True)
    assert 'lang="yo"' in art_html
    assert 'property="og:locale" content="yo_NG"' in art_html
    assert 'class="imole-sections"' in yo_page
    assert 'Kókó Ìròyìn' in art_html
    assert 'Yorùbá' in art_html
    assert 'YORÙBÁ &middot; ÌRÒYÌN AKÉKÀKÁ' not in art_html


def test_imole_og_cards_and_cover_watermark_render_yoruba_cleanly(imole_app):
    """Render Imole logo OG card, Yorùbá article OG card, and cover watermark without errors."""
    from app.utils.og_image import (
        apply_imole_cover_watermark,
        render_article_og_card,
        render_site_logo_og_card,
    )

    with imole_app.app_context():
        site_og = render_site_logo_og_card()
        with Image.open(io.BytesIO(site_og)) as img:
            assert img.size == (1200, 630)

        yo_card = render_article_og_card(
            title='Ìròyìn Akékàká: Ọ̀yọ́ àti Ọ̀ṣun ṣí iṣẹ́ ìdàgbàsókè tuntun',
            category_name='Yorùbá',
            excerpt='Ìjọba ti ṣe ìlérí ìrọ̀rùn fún àwọn ará Ògbómọ̀ṣọ́, Ìbàdàn àti Èjìgbò.',
            style='auto',
        )
        with Image.open(io.BytesIO(yo_card)) as img:
            assert img.size == (1200, 630)

        sample = io.BytesIO()
        Image.new('RGB', (1200, 675), (30, 50, 70)).save(sample, format='JPEG')
        wm = apply_imole_cover_watermark(sample.getvalue(), label='NEWS')
        with Image.open(io.BytesIO(wm)) as img:
            assert img.size == (1200, 675)


def test_nigeria_first_and_yoruba_ai_desk_sources_and_batch_language(imole_app):
    """Default AI sources include BBC News Yorùbá & Oyo/Osun feeds; Nigeria-first ordering prioritizes local wires."""
    from app.utils.ai_newsroom import _order_sources_by_region, create_batch_job

    with imole_app.app_context():
        sources = AISource.query.filter_by(is_active=True).all()
        names = [s.name for s in sources]
        assert any('Yorùbá' in n or 'Yoruba' in n for n in names)
        assert any('InsideOyo' in n for n in names)
        assert any('OyoInsight' in n for n in names)
        assert any('Osun Defender' in n for n in names)

        ng_first = _order_sources_by_region(sources, 'nigeria_first')
        local_top8 = sum(1 for s in ng_first[:8] if (s.region or '') in ('nigeria', 'yoruba'))
        assert local_top8 >= 5, f'Expected Nigeria-first top 8 to be mostly local, got {local_top8}'

        yo_only = _order_sources_by_region(sources, 'yoruba')
        assert yo_only and all((s.region or '') in ('yoruba', 'nigeria') for s in yo_only[:4])

        # Verify output_language persists cleanly on AIBatchJob
        SiteSetting.set_many({'ai_nvidia_api_key': 'nvapi-test-key'})
        res = create_batch_job(
            target_count=2,
            publish_mode='manual',
            region_mode='yoruba',
            output_language='yoruba',
            preselected_items=[{
                'title': 'Oyo road project opens in Ogbomoso',
                'url': 'https://example.org/oyo-road',
                'source_name': 'InsideOyo',
                'region': 'nigeria',
                'language': 'en',
                'category_slug': 'nigeria',
            }],
        )
        assert res['ok'] is True
        job = db.session.get(AIBatchJob, res['job']['id'])
        assert job.output_language == 'yoruba'
        assert job.region_mode == 'yoruba'


def test_translate_yoruba_admin_api(imole_app, imole_client):
    """Verify /admin/api/translate-yoruba endpoint returns translated Yorùbá draft for authenticated staff."""
    with imole_app.app_context():
        admin = User.query.filter_by(email='desk@imolemediahouse.com.ng').first()
        SiteSetting.set_many({'ai_nvidia_api_key': 'nvapi-test-key'})
        admin_id = admin.id

    with imole_client.session_transaction() as sess:
        sess['_user_id'] = str(admin_id)

    mock_result = {
        'ok': True,
        'title': 'Ìjọba Ṣí Ọ̀nà Tuntun ní Ògbómọ̀ṣọ́',
        'subtitle': 'Ìrọ̀rùn bá aráàlú.',
        'summary': 'Ọ̀nà tuntun ṣí ní Ọ̀yọ́.',
        'bullets': ['Kókó 1', 'Kókó 2', 'Kókó 3'],
        'blocks': [{'type': 'paragraph', 'content': 'Ìròyìn kíkún ní èdè Yorùbá.'}],
        'language': 'yo',
    }
    with patch('app.utils.ai_newsroom.translate_draft_to_yoruba', return_value=mock_result):
        resp = imole_client.post(
            '/admin/api/translate-yoruba',
            json={'title': 'New road opens in Ogbomoso', 'blocks': [{'type': 'paragraph', 'content': 'Full report.'}]},
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert data['ok'] is True
        assert 'Ògbómọ̀ṣọ́' in data['title']


def test_supabase_storage_backend_unit(imole_app):
    """Verify r2_helper seamlessly routes uploads, HEAD, reads, signed PUTs, and deletes to Supabase Storage."""
    from app.utils.r2_helper import (
        create_r2_presigned_put,
        delete_from_r2,
        head_object_in_cloud,
        is_r2_configured,
        is_supabase_storage_configured,
        put_object_to_cloud,
        read_bytes_from_r2,
    )

    imole_app.config.update(
        SUPABASE_URL='https://demo.supabase.co',
        SUPABASE_SERVICE_ROLE_KEY='svc-test-key',
        SUPABASE_STORAGE_BUCKET='imole-media',
    )

    def _fake_urlopen(req, timeout=15):
        resp = MagicMock()
        resp.__enter__.return_value = resp
        resp.status = 200
        resp.headers = {'Content-Length': '512'}
        url = req.full_url
        method = req.get_method()
        if '/upload/sign/' in url:
            resp.read.return_value = json.dumps({'url': '/object/upload/sign/imole-media/podcasts/a.mp3?token=abc'}).encode()
        elif url.endswith('.meta.json') and method == 'GET':
            resp.read.return_value = json.dumps({'duration_seconds': '125.5', 'levels': '[10,50,90]'}).encode()
        elif method == 'GET':
            resp.read.return_value = b'MP3-DATA'
        else:
            resp.read.return_value = b'{"Key":"ok"}'
        return resp

    with imole_app.app_context(), patch('urllib.request.urlopen', side_effect=_fake_urlopen):
        assert is_supabase_storage_configured()
        assert is_r2_configured()
        pub_url, prov = put_object_to_cloud('audio/test.mp3', b'MP3-DATA', content_type='audio/mpeg', metadata={'duration_seconds': '125.5'})
        assert prov == 'supabase'
        assert pub_url == 'https://demo.supabase.co/storage/v1/object/public/imole-media/audio/test.mp3'

        head = head_object_in_cloud('audio/test.mp3')
        assert head and head['storage'] == 'supabase'
        assert head['metadata'].get('duration_seconds') == '125.5'

        assert read_bytes_from_r2(pub_url) == b'MP3-DATA'

        signed = create_r2_presigned_put('show.mp3', 'audio/mpeg', folder='podcasts')
        assert signed and signed['provider'] == 'supabase'
        assert signed['upload_url'].startswith('https://demo.supabase.co/storage/v1/object/upload/sign/')

        assert delete_from_r2(pub_url) is True


def test_audio_endpoints_block_bots_and_prefetch_live_synthesis(imole_client):
    """Bots & browser prefetch headers must never trigger live TTS synthesis on /api/audio/*."""
    bot_resp = imole_client.get(
        '/api/audio/article/oyo-state-unveils-ogbomoso-ibadan-corridor',
        headers={'User-Agent': 'Googlebot/2.1 (+http://www.google.com/bot.html)'},
    )
    assert bot_resp.status_code == 403

    prefetch_resp = imole_client.get(
        '/api/audio/roundup',
        headers={'Sec-Purpose': 'prefetch'},
    )
    assert prefetch_resp.status_code == 403

    # Cache-only probe remains harmless & allowed
    cached_resp = imole_client.get(
        '/api/audio/article/oyo-state-unveils-ogbomoso-ibadan-corridor?cached=1',
        headers={'User-Agent': 'Googlebot/2.1'},
    )
    assert cached_resp.status_code == 200


def test_founder_one_time_bootstrap_superadmin_invite(imole_app, imole_client):
    """Founder bootstrap token works strictly once, GET does not consume, POST creates & signs in Superadmin."""
    with imole_app.app_context():
        invite, raw = AdminInviteToken.create_invite(
            role='superadmin',
            label='bootstrap:ojasopeproduction@gmail.com',
            created_by_id=None,
            expires_hours=72,
        )
        assert invite.is_bootstrap is True

    # GET does not consume token (safe from WhatsApp/Telegram link preview crawlers)
    get_resp = imole_client.get(f'/auth/invite/{raw}')
    assert get_resp.status_code == 200
    assert 'Claim Super Administrator Access' in get_resp.get_data(as_text=True)

    # POST atomically consumes token, creates superadmin, logs them in, and redirects to /admin/settings
    post_resp = imole_client.post(
        f'/auth/invite/{raw}',
        data={'name': 'Imole Founder', 'email': 'ojasopeproduction@gmail.com'},
        follow_redirects=False,
    )
    assert post_resp.status_code == 302
    assert '/admin/settings' in post_resp.headers['Location']

    with imole_app.app_context():
        founder = User.query.filter_by(email='ojasopeproduction@gmail.com').first()
        assert founder is not None
        assert founder.role == 'superadmin'
        assert founder.email_verified is True

    # Second GET/POST shows already redeemed
    second_resp = imole_client.get(f'/auth/invite/{raw}')
    assert 'already been used' in second_resp.get_data(as_text=True).lower()


def test_dynamic_vercel_og_image_origin_and_no_the_light(imole_client):
    """OG images use live .vercel.app origin on preview hosts and custom domain on primary domain; zero 'THE LIGHT' text."""
    vercel_home = imole_client.get('/', headers={'Host': 'imole-media-house.vercel.app'})
    assert vercel_home.status_code == 200
    html = vercel_home.get_data(as_text=True)
    assert 'content="https://imole-media-house.vercel.app/og/site.jpg' in html
    assert 'the light' not in html.lower()

    vercel_art = imole_client.get(
        '/article/oyo-state-unveils-ogbomoso-ibadan-corridor',
        headers={'Host': 'imole-media-house.vercel.app'},
    )
    assert vercel_art.status_code == 200
    assert 'content="https://imole-media-house.vercel.app/og/article/oyo-state-unveils-ogbomoso-ibadan-corridor.jpg' in vercel_art.get_data(as_text=True)

    custom_home = imole_client.get('/', headers={'Host': 'www.imolemediahouse.com.ng'})
    assert 'content="https://www.imolemediahouse.com.ng/og/site.jpg' in custom_home.get_data(as_text=True)


def test_site_wide_language_mode_admin_toggle_and_reader_switcher(imole_app, imole_client):
    """Admin can switch website between Normal (Bilingual), All English, and All Yorùbá with optional reader switcher."""
    with imole_app.app_context():
        admin = User.query.filter_by(email='desk@imolemediahouse.com.ng').first()
        admin_id = admin.id

    with imole_client.session_transaction() as sess:
        sess['_user_id'] = str(admin_id)
        sess['_fresh'] = True

    # Switch to All English + enable header switcher
    r_en = imole_client.post(
        '/admin/settings/language-mode',
        json={'site_language_mode': 'english', 'enable_language_switcher': True},
    )
    assert r_en.status_code == 200
    assert r_en.get_json()['site_language_mode'] == 'english'

    pub = imole_app.test_client()
    html_en = pub.get('/').get_data(as_text=True)
    assert 'Oyo State Unveils New Ogbomoso-Ibadan Expressway Corridor' in html_en
    assert 'Ìjọba Ìpínlẹ̀ Ọ̀yọ́ Ṣí Ọ̀nà Tuntun' not in html_en
    assert 'imole-lang-switch' in html_en

    # Switch to All Yorùbá
    r_yo = imole_client.post(
        '/admin/settings/language-mode',
        json={'site_language_mode': 'yoruba', 'enable_language_switcher': True},
    )
    assert r_yo.status_code == 200
    html_yo = pub.get('/').get_data(as_text=True)
    assert 'lang="yo"' in html_yo
    assert 'Ìjọba Ìpínlẹ̀ Ọ̀yọ́ Ṣí Ọ̀nà Tuntun' in html_yo
    assert 'Oyo State Unveils New Ogbomoso-Ibadan Expressway Corridor' not in html_yo
    assert 'Ìròyìn Tuntun' in html_yo

    # Switch back to Normal (Bilingual) and verify reader switcher cookie overrides cleanly
    r_norm = imole_client.post(
        '/admin/settings/language-mode',
        json={'site_language_mode': 'normal', 'enable_language_switcher': True},
    )
    assert r_norm.status_code == 200
    html_norm = pub.get('/').get_data(as_text=True)
    assert 'Oyo State Unveils New Ogbomoso-Ibadan Expressway Corridor' in html_norm
    assert 'Ìjọba Ìpínlẹ̀ Ọ̀yọ́ Ṣí Ọ̀nà Tuntun' in html_norm

    r_cookie = pub.get('/set-language/yoruba', follow_redirects=True)
    assert r_cookie.status_code == 200
    html_cookie = r_cookie.get_data(as_text=True)
    assert 'lang="yo"' in html_cookie
    assert 'Ìjọba Ìpínlẹ̀ Ọ̀yọ́ Ṣí Ọ̀nà Tuntun' in html_cookie
    assert 'Oyo State Unveils New Ogbomoso-Ibadan Expressway Corridor' not in html_cookie


def test_google_oauth_button_and_https_redirect_uri(imole_app, imole_client):
    """Google Sign-In renders when configured and normalizes apex domain to canonical HTTPS www callback."""
    from urllib.parse import parse_qs, urlsplit

    imole_app.config['GOOGLE_CLIENT_ID'] = 'test-imole-client-id.apps.googleusercontent.com'
    imole_app.config['GOOGLE_CLIENT_SECRET'] = 'test-imole-client-secret'

    login_html = imole_client.get('/auth/login').get_data(as_text=True)
    assert 'Continue with Google' in login_html

    # Apex domain should normalize to canonical https://www.imolemediahouse.com.ng/auth/google/callback
    apex_resp = imole_client.get('/auth/google', headers={'Host': 'imolemediahouse.com.ng'})
    assert apex_resp.status_code == 302
    loc = apex_resp.headers['Location']
    assert loc.startswith('https://accounts.google.com/o/oauth2/v2/auth?')
    qs = parse_qs(urlsplit(loc).query)
    assert qs['redirect_uri'] == ['https://www.imolemediahouse.com.ng/auth/google/callback']

    # Preview vercel.app domain uses its own https callback URL
    preview_resp = imole_client.get('/auth/google', headers={'Host': 'imole-media-house.vercel.app'})
    assert preview_resp.status_code == 302
    qs_p = parse_qs(urlsplit(preview_resp.headers['Location']).query)
    assert qs_p['redirect_uri'] == ['https://imole-media-house.vercel.app/auth/google/callback']


def test_yoruba_translation_overlay_lossless_across_site_and_search(imole_app, imole_client):
    """In All Yorùbá mode, English stories with cached ArticleTranslation render in Yorùbá everywhere without mutating English DB rows."""
    from app.models.translation import ArticleTranslation

    with imole_app.app_context():
        en_art = Article.query.filter_by(slug='oyo-state-unveils-ogbomoso-ibadan-corridor').first()
        assert en_art is not None
        original_en_title = en_art.title

        tr = ArticleTranslation(
            article_id=en_art.id,
            language='yo',
            title='Ìjọba Ọ̀yọ́ Ṣí Ọ̀nà Màrósẹ̀ Ògbómọ̀ṣọ́-Ìbàdàn Tuntun',
            subtitle='Àwọn arìnrìn-àjò àti oníṣòwò ní Gúúsù Ìwọ̀-Oòrùn Nàìjíríà yọ̀ fún ọ̀nà yìí.',
            ai_summary='Ìpínlẹ̀ Ọ̀yọ́ ti ṣí ọ̀nà màrósẹ̀ tuntun láti Ògbómọ̀ṣọ́ sí Ìbàdàn.',
            ai_bullets=[
                'Ọ̀nà náà yóò dín àkókò ìrìnàjò kù láàárín Ògbómọ̀ṣọ́ àti Ìbàdàn.',
                'Àwọn àgbẹ̀ àti oníṣòwò ní Sabo àti Bášọ̀run yóò rí ìrọ̀rùn.',
            ],
            content_blocks=[
                {'type': 'paragraph', 'content': 'Ìjọba Ìpínlẹ̀ Ọ̀yọ́ ti ṣí apá tuntun ti ọ̀nà màrósẹ̀ Ògbómọ̀ṣọ́ sí Ìbàdàn.'},
                {'type': 'paragraph', 'content': 'Àwọn ẹgbẹ́ awakọ̀ àti oníṣòwò ọjà oko ní Sabo àti Bášọ̀run yin iṣẹ́ náà.'},
            ],
        )
        db.session.add(tr)
        SiteSetting.set_many({'site_language_mode': 'yoruba'})
        db.session.commit()

    # Homepage shows translated Yorùbá headline & chrome, NOT raw English headline, and populates Most Read tab
    home_html = imole_client.get('/').get_data(as_text=True)
    assert 'Ìjọba Ọ̀yọ́ Ṣí Ọ̀nà Màrósẹ̀ Ògbómọ̀ṣọ́-Ìbàdàn Tuntun' in home_html
    assert 'Oyo State Unveils New Ogbomoso-Ibadan Expressway Corridor' not in home_html
    assert 'Ìròyìn Tuntun' in home_html
    assert 'ed-ranked-item' in home_html

    # Category page shows translated Yorùbá headline
    cat_html = imole_client.get('/category/nigeria').get_data(as_text=True)
    assert 'Ìjọba Ọ̀yọ́ Ṣí Ọ̀nà Màrósẹ̀ Ògbómọ̀ṣọ́-Ìbàdàn Tuntun' in cat_html
    assert 'Oyo State Unveils New Ogbomoso-Ibadan Expressway Corridor' not in cat_html

    # Article page renders translated Yorùbá headline, Kókó Ìròyìn, body, and lang="yo"
    art_html = imole_client.get('/article/oyo-state-unveils-ogbomoso-ibadan-corridor').get_data(as_text=True)
    assert 'lang="yo"' in art_html
    assert 'Ìjọba Ọ̀yọ́ Ṣí Ọ̀nà Màrósẹ̀ Ògbómọ̀ṣọ́-Ìbàdàn Tuntun' in art_html
    assert 'Ìjọba Ìpínlẹ̀ Ọ̀yọ́ ti ṣí apá tuntun' in art_html
    assert 'Kókó Ìròyìn' in art_html
    assert 'Oyo State Unveils New Ogbomoso-Ibadan Expressway Corridor' not in art_html

    # Search matches both English keywords (via base row) and Yorùbá diacritic keywords (via ArticleTranslation)
    sr_en_query = imole_client.get('/search?q=Ogbomoso').get_data(as_text=True)
    assert 'Ìjọba Ọ̀yọ́ Ṣí Ọ̀nà Màrósẹ̀ Ògbómọ̀ṣọ́-Ìbàdàn Tuntun' in sr_en_query

    sr_yo_query = imole_client.get('/search?q=Màrósẹ̀').get_data(as_text=True)
    assert 'Ìjọba Ọ̀yọ́ Ṣí Ọ̀nà Màrósẹ̀ Ògbómọ̀ṣọ́-Ìbàdàn Tuntun' in sr_yo_query

    # Suggest API returns translated Yorùbá title
    sug_resp = imole_client.get('/api/search/suggest?q=Ogbomoso')
    assert sug_resp.status_code == 200
    sug_titles = [item['title'] for item in sug_resp.get_json().get('results', [])]
    assert 'Ìjọba Ọ̀yọ́ Ṣí Ọ̀nà Màrósẹ̀ Ògbómọ̀ṣọ́-Ìbàdàn Tuntun' in sug_titles

    # Audio, Subscribe, Contact, and Auth pages render cleanly in Yorùbá mode
    for path in ('/audio', '/subscribe', '/contact', '/auth/login'):
        r = imole_client.get(path)
        assert r.status_code == 200, f'Expected 200 on {path} in Yorùbá mode, got {r.status_code}'
        body_txt = r.get_data(as_text=True)
        assert 'lang="yo"' in body_txt
        if path == '/subscribe':
            assert 'Ìròyìn Kíákíá' in body_txt
            assert '>breaking<' not in body_txt
        if path == '/contact':
            assert 'Olóòtú àti Ilé Ìròyìn' in body_txt
            assert 'Ìpolówó Ọjà àti Ìbáṣepọ̀ Ilé-Iṣẹ́' in body_txt
            assert 'Polówó pẹ̀lú wa' in body_txt

    # Switching back to English restores original untouched English DB row losslessly
    with imole_app.app_context():
        en_check = Article.query.filter_by(slug='oyo-state-unveils-ogbomoso-ibadan-corridor').first()
        assert en_check.title == original_en_title
        SiteSetting.set_many({'site_language_mode': 'english'})
        db.session.commit()

    en_home = imole_client.get('/').get_data(as_text=True)
    assert original_en_title in en_home
    assert 'Ìjọba Ọ̀yọ́ Ṣí Ọ̀nà Màrósẹ̀' not in en_home


def test_upgraded_bilingual_category_dropdown_topics():
    """Every desk in SECTION_SUBTOPICS has >=4 rich, deduplicated bilingual topics and Yorùbá localization."""
    from app.utils.topics import (
        SECTION_SUBTOPICS,
        get_homepage_explore_topics,
        get_subtopics_for_category,
        get_topic_by_slug,
    )

    assert len(SECTION_SUBTOPICS) >= 18
    seen_slugs = set()
    for desk_slug, items in SECTION_SUBTOPICS.items():
        if desk_slug == 'Educational':
            # Intentional legacy DB alias pointing to 'education'
            assert items is SECTION_SUBTOPICS['education']
            continue
        assert len(items) >= 4, f'Desk {desk_slug} has fewer than 4 subtopics ({len(items)})'
        for item in items:
            slug = item['slug']
            assert slug not in seen_slugs, f'Duplicate subtopic slug {slug!r} in desk {desk_slug}'
            seen_slugs.add(slug)
            assert item.get('name_yo'), f'Missing name_yo for {desk_slug}/{slug}'
            assert item.get('desc_yo'), f'Missing desc_yo for {desk_slug}/{slug}'

    news_yo = get_subtopics_for_category('news', 'yoruba')
    assert len(news_yo) >= 5
    assert any(t['name'] == t['name_yo'] for t in news_yo)
    assert any('Ọ̀yọ́' in t['name'] or 'Nàìjíríà' in t['name'] for t in news_yo)

    explore_yo = get_homepage_explore_topics('yoruba')
    assert len(explore_yo) >= 8
    assert all(t['name'] == t['name_yo'] for t in explore_yo)

    topic_yo = get_topic_by_slug(news_yo[0]['slug'], 'yoruba')
    assert topic_yo is not None
    assert topic_yo['name'] == topic_yo['name_yo']


def test_breaking_news_detection_english_and_yoruba_vs_non_breaking():
    """Genuine urgent English & Yorùbá crises promote to breaking while explainers, recaps, and word-part collisions do not."""
    import time
    from app.utils.ai_newsroom import _has_breaking_signal, _resolve_placement

    now_ts = time.time() - 1800
    settings = {'ai_smart_placement': '1', 'ai_breaking_threshold': '80', 'ai_hero_threshold': '76'}

    # 1. English flood/casualty disaster promotes reliably when breaking bar is empty
    tier, score, is_feat, _pick, is_brk, until = _resolve_placement(
        {'title': 'DR Congo floods kill at least 115 in Kinshasa after torrential rain', 'importance_score': 74, 'placement': 'hero_lead', 'content_type': 'news'},
        settings,
        site_ctx={'active_breaking_count': 0, 'hero_in_batch': 0},
        published_ts=now_ts,
        has_image=True,
    )
    assert tier == 'breaking' and is_brk is True and is_feat is True and until is not None and score >= 80

    # 2. Nigerian security attack promotes cleanly
    tier_ng, _, _, _, is_brk_ng, _ = _resolve_placement(
        {'title': 'Suspected herders kill two vigilante youths in Benue', 'importance_score': 71, 'placement': 'standard', 'content_type': 'news'},
        settings,
        site_ctx={'active_breaking_count': 0, 'hero_in_batch': 0},
        published_ts=now_ts,
        has_image=True,
    )
    assert tier_ng == 'breaking' and is_brk_ng is True

    # 3. Translated Yorùbá story preserves breaking urgency via both Yorùbá signals and original source_title
    tier_yo, _, _, _, is_brk_yo, _ = _resolve_placement(
        {'title': 'Ìjàmbá ìkún-omi pa ènìyàn mẹ́wàá ní Ìbàdàn', 'importance_score': 72, 'placement': 'standard', 'content_type': 'news'},
        settings,
        site_ctx={'active_breaking_count': 0, 'hero_in_batch': 0},
        published_ts=now_ts,
        has_image=True,
        source_title='Flooding kills ten residents in Ibadan',
    )
    assert tier_yo == 'breaking' and is_brk_yo is True

    # 4. Non-breaking recaps, explainers, and substring collisions ('skill' != 'kill') NEVER trigger breaking
    assert _has_breaking_signal('Skill acquisition workshop opens for youths in Ibadan') is False
    for non_brk in (
        'Morning recap: Tinubu, Akpabio, govs preach peace at Christmas',
        "Access Bank's $500m Decision: Why not calling a Bond is not the same as failing",
        'Senate President Akpabio urges Nigerians to embrace unity at Christmas',
    ):
        t_nb, _, _, _, b_nb, _ = _resolve_placement(
            {'title': non_brk, 'importance_score': 88, 'placement': 'breaking', 'content_type': 'news'},
            settings,
            site_ctx={'active_breaking_count': 0, 'hero_in_batch': 0},
            published_ts=now_ts,
            has_image=True,
        )
        assert b_nb is False and t_nb != 'breaking', f'False positive breaking on: {non_brk}'


def test_desk_ai_step_overlap_lease_and_timeout(imole_app, monkeypatch):
    """process_batch_job_step skips overlapping workers cleanly and never hangs past step_timeout_sec."""
    import time
    from datetime import datetime, timezone
    from app.extensions import db
    from app.models.ai_news import AIBatchJob
    from app.utils import ai_newsroom as ai

    with imole_app.app_context():
        job = AIBatchJob(
            trigger_type='manual',
            status='running',
            publish_mode='auto',
            target_count=3,
            completed_count=0,
            current_step='Reading full reports & fine-tuning 2 stories (Channels TV, BBC)...',
            candidate_queue=[
                {'url': 'https://example.org/story-1', 'title': 'Story One', 'source_name': 'Wire A'},
                {'url': 'https://example.org/story-2', 'title': 'Story Two', 'source_name': 'Wire B'},
            ],
            created_articles=[],
            activity_log=[],
            updated_at=datetime.now(timezone.utc),
        )
        db.session.add(job)
        db.session.commit()
        jid = job.id

        # 1. Active lease (<38s old) blocks concurrent overlapping step without popping queue
        res_busy = ai.process_batch_job_step(jid, concurrency=3)
        assert res_busy['ok'] is True
        assert res_busy.get('busy') is True
        assert res_busy['done'] is False
        reloaded = db.session.get(AIBatchJob, jid)
        assert len(reloaded.candidate_queue) == 2

        # 2. Once lease is free, a hung source respects step_timeout_sec instead of stalling forever
        reloaded.current_step = 'Ready for next batch...'
        db.session.commit()

        def slow_prep(*args, **kwargs):
            time.sleep(8.0)
            raise RuntimeError('should time out first')

        monkeypatch.setattr(ai, '_prepare_story_payload', slow_prep)
        t0 = time.monotonic()
        res_to = ai.process_batch_job_step(jid, concurrency=2, step_timeout_sec=0.35)
        elapsed = time.monotonic() - t0
        assert res_to['ok'] is True
        assert elapsed < 3.0


def test_article_detail_language_switcher_and_bidirectional_translation(imole_app, imole_client):
    """Drawer & article detail pages render the upgraded sharp language switcher and support YO->EN cached overlay."""
    from app.extensions import db
    from app.models.article import Article
    from app.models.setting import SiteSetting
    from app.models.translation import ArticleTranslation

    with imole_app.app_context():
        SiteSetting.set_many({'enable_language_switcher': '1', 'site_language_mode': 'normal'})
        yo_art = Article.query.filter_by(language='yo').first()
        assert yo_art is not None
        yo_slug = yo_art.slug
        en_tr = ArticleTranslation(
            article_id=yo_art.id,
            language='en',
            title='Oyo State Governor Launches Ogbomoso Agricultural Hub',
            subtitle='Southwest farmers welcome the new cooperative corridor.',
            ai_summary='Oyo State has inaugurated a modern agricultural processing center in Ogbomoso.',
            ai_bullets=['Farmers across Ogbomoso and Ejigbo will access cold storage.'],
            content_blocks=[
                {'type': 'paragraph', 'content': 'Oyo State officials formally launched the Ogbomoso agro-industrial hub today.'},
            ],
        )
        db.session.add(en_tr)
        db.session.commit()

    # Article detail page displays the new sharp article language switcher AND upgraded drawer card
    art_resp = imole_client.get(f'/article/{yo_slug}')
    assert art_resp.status_code == 200
    html_norm = art_resp.get_data(as_text=True)
    assert 'imole-article-langbar' in html_norm
    assert 'imole-lang-switch--article' in html_norm
    assert 'imole-lang-drawer' in html_norm
    assert 'Edition Language' in html_norm
    assert 'Read in' in html_norm

    # Switching to English translates the native Yorùbá article via its cached English overlay
    sw = imole_client.get(f'/set-language/english?next=/article/{yo_slug}', follow_redirects=True)
    assert sw.status_code == 200
    html_en = sw.get_data(as_text=True)
    assert 'Oyo State Governor Launches Ogbomoso Agricultural Hub' in html_en
    assert 'Oyo State officials formally launched the Ogbomoso agro-industrial hub today.' in html_en





def test_live_desk_stream_keeps_application_context(imole_client, monkeypatch):
    from flask import current_app
    from app.utils.sse import sse_manager

    stream = MagicMock()
    stream.listen.return_value = [
        {'type': 'subscribe', 'data': 1},
        {'type': 'message', 'data': '{"content":"Ibadan update"}'},
    ]

    def subscribe(channel):
        # The Redis connection is resolved lazily, after the view returns.
        assert current_app.testing
        assert channel.startswith('live:')
        return stream

    monkeypatch.setattr(sse_manager, 'subscribe', subscribe)
    response = imole_client.get('/live/oyo-state-unveils-ogbomoso-ibadan-corridor/stream')
    assert response.mimetype == 'text/event-stream'
    events = response.get_data(as_text=True).strip().split('\n\n')
    assert len(events) == 2
    assert json.loads(events[0].removeprefix('data: '))['type'] == 'connected'
    assert json.loads(events[1].removeprefix('data: '))['content'] == 'Ibadan update'
    stream.close.assert_called_once()
