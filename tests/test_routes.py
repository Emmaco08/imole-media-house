import io
import os
import pytest
from PIL import Image

from app import create_app
from app.extensions import db
from app.models.article import Article
from app.models.category import Category
from app.models.user import User


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{tmp_path}/test.db')
    monkeypatch.delenv('R2_ACCESS_KEY_ID', raising=False)
    monkeypatch.delenv('R2_SECRET_ACCESS_KEY', raising=False)
    monkeypatch.delenv('R2_BUCKET_NAME', raising=False)

    application = create_app('development')
    application.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        SQLALCHEMY_DATABASE_URI=f'sqlite:///{tmp_path}/test.db',
        UPLOAD_FOLDER=str(tmp_path / 'uploads'),
    )
    os.makedirs(application.config['UPLOAD_FOLDER'], exist_ok=True)

    with application.app_context():
        db.create_all()
        admin = User(email='editor@psgglobalmedia.com', name='PSG Editor', role='admin', is_active=True, email_verified=True)
        admin.set_password('StrongPass123!')
        cat_news = Category(name='News', slug='news', description='Top news', color='#0B4FD9', sort_order=1)
        cat_pol = Category(name='Politics', slug='politics', description='Politics & governance', color='#1D4ED8', sort_order=2)
        db.session.add_all([admin, cat_news, cat_pol])
        db.session.flush()

        art = Article(
            title='PSG Global Media Launches Digital Broadcast Desk',
            subtitle='A new chapter for independent journalism and community storytelling.',
            content_type='news',
            content_blocks=[
                {'type': 'paragraph', 'content': 'PSG Global Media has officially launched its modern digital newsroom.'},
                {'type': 'heading', 'content': 'What Readers Can Expect'},
                {'type': 'paragraph', 'content': 'Faster breaking alerts, in-depth analysis, and mobile-first coverage.'},
            ],
            status='published',
            is_featured=True,
            is_editors_pick=True,
            author_id=admin.id,
            category_id=cat_news.id,
        )
        art.update_searchable_text()
        from datetime import datetime, timezone
        art.published_at = datetime.now(timezone.utc)
        db.session.add(art)
        db.session.commit()

    yield application


@pytest.fixture
def client(app):
    return app.test_client()


def test_public_pages_render(client):
    for path in ('/', '/category/news', '/search?q=Broadcast', '/auth/login', '/auth/register', '/about-us', '/contact', '/advertise', '/privacy-policy', '/terms-of-service', '/editorial-policy', '/corrections', '/robots.txt', '/sitemap.xml', '/llms.txt'):
        res = client.get(path)
        assert res.status_code == 200, f'Expected 200 for {path}, got {res.status_code}'


def test_homepage_contains_psg_branding(client):
    res = client.get('/')
    html = res.get_data(as_text=True)
    assert 'Imole Media House' in html
    assert 'THE LIGHT' not in html
    assert 'Ìròyìn Akékàká' in html
    assert 'imole-theme.css' in html


def test_article_page_renders(client):
    res = client.get('/article/psg-global-media-launches-digital-broadcast-desk')
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert 'PSG Global Media Launches Digital Broadcast Desk' in html
    assert 'story-body' in html


def test_r2_helper_local_fallback_optimizes_to_webp(app):
    from werkzeug.datastructures import FileStorage
    from app.utils.r2_helper import upload_to_r2

    img_buf = io.BytesIO()
    Image.new('RGB', (800, 500), color=(7, 25, 68)).save(img_buf, format='PNG')
    img_buf.seek(0)
    fs = FileStorage(stream=img_buf, filename='sample.png', content_type='image/png')

    with app.app_context():
        res = upload_to_r2(fs, folder='news')
        assert res['storage'] == 'local'
        assert res['url'].startswith('/uploads/news/')
        assert '/clean-' in res['url']
        assert res['format'] == 'webp'
        assert res['width'] == 800
        assert res['height'] == 500


@pytest.mark.parametrize("url,expected", [
    ('https://covers.example.org/psg/ai-news/2026/12/' + 'a' * 32 + '.webp', 'embedded'),
    ('https://covers.example.org/psg/news/2026/12/' + 'b' * 32 + '.jpg?version=2', 'embedded'),
    ('/uploads/news/2026/12/' + 'c' * 32 + '.webp', 'embedded'),
    ('https://covers.example.org/psg/ai-news/2026/12/clean-' + 'd' * 32 + '.webp', 'overlay'),
    ('https://covers.example.org/psg/news/2026/12/' + 'e' * 32 + '.gif', 'overlay'),
    ('https://publisher.example.org/psg/ai-news/2026/12/' + 'f' * 32 + '.webp', 'overlay'),
    ('https://covers.example.org.evil.test/psg/news/2026/12/' + 'c' * 32 + '.webp', 'overlay'),
    ('https://[broken/', 'overlay'),
])
def test_cover_badges_only_recognize_legacy_owned_images(app, url, expected):
    from app.utils.r2_helper import cover_image_badge

    with app.app_context():
        app.config['R2_PUBLIC_URL'] = 'https://covers.example.org/psg'
        assert cover_image_badge(url) == expected


def test_legacy_lead_keeps_one_credit_below_photo_and_existing_badge(client, app):
    from app.models.ai_news import AIRunLog

    with app.app_context():
        app.config['R2_PUBLIC_URL'] = 'https://covers.example.org/psg'
        story = Article.query.one()
        story.featured_image = f"https://covers.example.org/psg/ai-news/2026/12/{'a' * 32}.webp"
        story.featured_image_credit = 'Leadership Nigeria'
        story.featured_image_caption = 'Photo via Leadership Nigeria'
        db.session.add(AIRunLog(article_id=story.id, source_url='https://leadership.ng/original-story/',
                                source_name='Leadership Nigeria'))
        db.session.commit()
        slug = story.slug

    article = client.get(f'/article/{slug}')
    cover = article.get_data(as_text=True).split('<figure class="bbc-article-media">', 1)[1].split('</figure>', 1)[0]
    image, caption = cover.split('<figcaption', 1)
    assert 'data-psg-cover="embedded"' in image
    assert 'Leadership Nigeria' not in image
    assert 'bbc-credit-pill' not in cover
    assert 'Photo via <a href="https://leadership.ng/original-story/">Leadership Nigeria</a>' in caption
    assert cover.count('Leadership Nigeria') == 1
    for path in ('/', '/category/news'):
        page = client.get(path)
        assert page.status_code == 200
        assert b'data-psg-cover="embedded"' in page.data


def test_manual_credit_and_editorial_caption_stay_below_photo(client, app):
    from app.models.ai_news import AIRunLog

    with app.app_context():
        story = Article.query.one()
        story.featured_image = 'https://media.example.org/photo.jpg'
        story.featured_image_credit = 'Staff photographer'
        story.featured_image_caption = 'A view of the city from the bridge.'
        db.session.add(AIRunLog(article_id=story.id, source_url='javascript:example()',
                                source_name='Staff photographer'))
        db.session.commit()
        slug = story.slug

    cover = client.get(f'/article/{slug}').get_data(as_text=True).split('<figure class="bbc-article-media">', 1)[1].split('</figure>', 1)[0]
    image, caption = cover.split('<figcaption', 1)
    assert 'data-psg-cover="overlay"' in image
    assert 'Staff photographer' not in image
    assert 'A view of the city from the bridge.' in caption
    assert 'Photo via Staff photographer' in caption
    assert 'javascript:' not in cover


def test_automatic_ai_cover_mirror_uses_clean_photo_and_keeps_linked_credit(client, app, monkeypatch):
    from app.models.setting import SiteSetting
    from app.utils import ai_newsroom as ai, r2_helper as media

    class TestBucket:
        def put_object(self, **params):
            self.params = params

    public_url = 'https://covers.example.org/psg'
    bucket = TestBucket()
    app.config.update(R2_PUBLIC_URL=public_url, R2_BUCKET_NAME='test',
                      R2_ACCESS_KEY_ID='dummy', R2_SECRET_ACCESS_KEY='dummy', R2_ACCOUNT_ID='dummy')

    raw_photo = io.BytesIO()
    Image.new('RGB', (800, 600), (165, 192, 204)).save(raw_photo, 'JPEG')
    source_url = 'https://leadership.ng/original-report/'
    photo_url = 'https://media.example.org/photo.jpg'
    monkeypatch.setattr(media, 'get_r2_client', lambda: bucket)
    monkeypatch.setattr(ai, 'get_nvidia_api_key', lambda settings: 'test-key')
    monkeypatch.setattr(ai, '_http_get', lambda *args, **kwargs: (raw_photo.getvalue(), 'image/jpeg'))
    monkeypatch.setattr(ai, 'extract_story_details', lambda url: {
        'url': url, 'title': 'Community update', 'text': SOURCE_BODY, 'image_url': photo_url,
    })
    monkeypatch.setattr(ai, '_call_nvidia_rewrite', lambda *args: (
        {'title': 'Community update', 'blocks': _well_formed_ai_blocks()}, 'test-model'
    ))
    with app.app_context():
        SiteSetting.set_many({'ai_mirror_images_r2': '1'})

    sign_in(client)
    response = client.post('/admin/ai-newsroom/write-url', json={'url': source_url, 'draft_only': True})
    assert response.status_code == 200
    assert bucket.params['Key'].startswith('ai-news/')
    assert '/clean-' in bucket.params['Key']
    photo = Image.open(io.BytesIO(bucket.params['Body'])).convert('RGB')
    assert all(min(pixel) > 110 for pixel in photo.crop((0, 510, 240, 600)).getdata())

    with app.app_context():
        story = Article.query.filter_by(title='Community update').one()
        assert story.featured_image == f"{public_url}/{bucket.params['Key']}"
        assert story.featured_image_caption is None
        assert story.featured_image_credit
        slug = story.slug

    cover = client.get(f'/article/{slug}').get_data(as_text=True).split('<figure class="bbc-article-media">', 1)[1].split('</figure>', 1)[0]
    assert 'data-psg-cover="overlay"' in cover
    assert f'<a href="{source_url}">' in cover
    assert 'bbc-credit-pill' not in cover


def test_social_cards_and_monochrome_signature(client, monkeypatch):
    from app.utils import og_image

    photo = Image.new('RGB', (1280, 720), '#27748d')
    monkeypatch.setattr(og_image, '_fetch_photo', lambda url: photo)
    cards = set()
    for style in og_image.OG_STYLES:
        response = client.get('/og/site.png', query_string={'style': style})
        assert response.status_code == 200
        assert Image.open(io.BytesIO(response.data)).size == (1200, 630)
        cards.add(response.data)
    assert len(cards) == len(og_image.OG_STYLES)
    white = Image.new('RGBA', photo.size, 'white')
    signed = og_image._stamp_psg_cover_on_rgba(white)
    # Real circular Imole emblem medallion is stamped cleanly into the bottom-left corner
    changed_bl = sum(1 for x in range(0, 180) for y in range(560, 720) if signed.getpixel((x, y)) != white.getpixel((x, y)))
    changed_tr = sum(1 for x in range(1100, 1280) for y in range(0, 160) if signed.getpixel((x, y)) != white.getpixel((x, y)))
    assert changed_bl > 5000
    assert changed_tr == 0


def test_audio_and_indexing(client):
    assert b'data-track="0"' in client.get('/audio').data
    assert b'/audio</loc>' in client.get('/sitemap.xml').data
    assert b'noindex' in client.get('/auth/login').data
    assert b'noindex' in client.get('/search?q=broadcast').data
    assert b'/category/news?page=2"' in client.get('/category/news?page=2').data


@pytest.mark.parametrize('subscribe', [False, True])
def test_registration_requires_verified_opt_in(client, monkeypatch, subscribe):
    import re
    from app.blueprints.auth import routes

    sent, subscriptions = [], []
    config = routes.resolve_brevo_config()
    config['api_key'] = 'test'
    monkeypatch.setattr(routes, 'resolve_brevo_config', lambda settings: config)
    monkeypatch.setattr(routes, 'send_brevo_email', lambda **data: sent.append(data) or {'ok': True})
    monkeypatch.setattr(routes, '_maybe_subscribe_and_welcome', lambda *args: subscriptions.append(args[0]))
    email = 'reader@example.org'
    response = client.post('/auth/otp/send', json={
        'email': email, 'subscribe': subscribe, 'first_name': '<Reader>', 'purpose': 'register'
    })
    assert response.json['ok']
    assert not subscriptions
    message = sent[0]['html_content']
    assert '&lt;Reader&gt;' in message and '10 minutes' in message
    code = re.search(r'>(\d{6})</p>', message).group(1)
    assert code not in sent[0]['subject']
    payload = {'email': email, 'code': code}
    assert client.post('/auth/otp/verify', json=payload).json['ok']
    assert client.post('/auth/otp/verify', json=payload).status_code == 400
    assert subscriptions == ([email] if subscribe else [])


SOURCE_BODY = "\n\n".join([
    ("The municipal office released the consultation calendar after meeting with neighborhood leaders. "
     "Residents can review the documents in the public reading room and send written comments. "
     "Officials will publish a revised plan after the comment period concludes. Community delegates will also attend a follow-up meeting."),
    ("The planning team proposed a flood response network near the coastal road, where storms regularly obstruct access. "
     "Staff described the construction sequence and the temporary transport changes needed before the work. The public report describes "
     "how the district will keep its main bus routes available during the project."),
    ("The committee will examine responses and decide whether the proposal needs changes. Its decision will follow an open session. "
     "Local transport operators asked for advance notice because changes can affect regular passengers who rely on morning connections. "
     "Residents who cannot attend the hearing can send questions by post or drop them off at a local library.")
])

DRAFT_TEXTS = [
    "The city put its plans out for feedback following discussions with community representatives. The public can see those proposals at the reading room.",
    "Coastal flooding motivated the proposed response network. Storms can block the area's road, disrupting the routes people normally use.",
    "The proposal sets out how the work would be staged and how travelers would get around while construction is underway.",
    "Transport providers want early notice of any disruption. They say a change can make a difference for passengers who depend on early connections.",
    "The council's panel will discuss the responses at a public meeting before deciding whether it should alter the proposal.",
    "Staff plan to share an updated version once the consultation closes. Until then, residents can submit their views in writing.",
    "People who miss the hearing have other ways to take part: send questions by mail or leave them with library staff.",
]


def _well_formed_ai_blocks():
    return [{'type': 'paragraph', 'content': text} for text in DRAFT_TEXTS]


def test_editor_can_hold_ai_story_for_review(app, monkeypatch):
    from app.utils import ai_newsroom as ai

    monkeypatch.setattr(ai, 'get_nvidia_api_key', lambda settings: 'test')
    monkeypatch.setattr(ai, 'extract_story_details', lambda url: {'url': url, 'text': SOURCE_BODY})
    monkeypatch.setattr(ai, '_call_nvidia_rewrite', lambda *args: (
        {'title': 'Report ready for review', 'blocks': _well_formed_ai_blocks()},
        'test-model'
    ))
    with app.app_context():
        response = ai.generate_from_single_url('https://example.org/report', draft_only=True)
        article = db.session.get(Article, response['article']['id'])
        assert article.status == 'draft'
        assert article.published_at is None


def sign_in(client, user_id=1):
    with client.session_transaction() as state:
        state['_user_id'] = str(user_id)
        state['_fresh'] = True


@pytest.mark.parametrize('page', [
    'dashboard', 'articles', 'articles/new', 'articles/1/edit', 'media',
    'media/search', 'comments', 'users', 'categories', 'ads', 'frontpage',
    'analytics', 'articles/export.csv', 'subscribers', 'subscribers/export.csv',
    'settings', 'ai-newsroom', 'profile',
])
def test_admin_pages(client, page):
    sign_in(client)
    result = client.get('/admin/' + page)
    assert result.status_code == 200
    assert b'nr-mobile-dock' not in result.data
    if page == 'users':
        assert b'name="password"' not in result.data


def test_email_invitation_round_trip(app, client, monkeypatch):
    import re
    from app.models.auth_otp import AdminInviteToken, EmailOTP
    from app.utils import brevo_mailer

    sign_in(client)
    sent = []
    monkeypatch.setattr(brevo_mailer, 'send_brevo_email', lambda **kw: sent.append(kw) or {'ok': True})
    email = 'reporter@example.org'
    form = {'role': 'reporter', 'email': email, 'password': 'Ignored-password1'}
    assert client.post('/admin/users/create', data=form).status_code == 404
    assert client.post('/admin/users/invites/create', data=form).status_code == 302
    assert sent[0]['to_email'] == email
    path = re.search(r'/auth/invite/[\w-]+', sent[0]['text_content']).group()
    assert path in sent[0]['html_content']
    assert path.encode() not in client.get('/admin/users').data
    with app.app_context():
        assert User.query.count() == 1
        token = AdminInviteToken.query.one()
        assert not token.is_used and token.recipient == email
        _, code = EmailOTP.issue_code(email=email)
    guest = app.test_client()
    assert guest.get(path).status_code == 200
    assert guest.post(path).location.startswith('/auth/login')
    response = guest.post('/auth/otp/verify', json={'email': email, 'code': code, 'next': path})
    assert response.json['redirect_url'] == path
    assert guest.get('/admin/dashboard').status_code == 403
    assert b'Accept invitation' in guest.get(path).data
    assert guest.post(path).location.endswith('/admin/dashboard')
    assert guest.get('/admin/dashboard').status_code == 200
    assert guest.get('/admin/users').status_code == 403
    assert guest.get('/admin/ai-newsroom').status_code == 403
    assert b'Already Redeemed' in guest.post(path).data
    with app.app_context():
        user = User.query.filter_by(email=email).one()
        assert user.role == 'reporter' and not user.check_password(form['password'])
        assert AdminInviteToken.query.one().used_by_id == user.id


def test_wrong_address_expiry_revocation_and_delivery_failure(app, client, monkeypatch):
    from app.utils import brevo_mailer
    from app.models.auth_otp import AdminInviteToken
    from datetime import datetime, timezone, timedelta

    sign_in(client)
    reader = app.test_client()
    with app.app_context():
        u = User(name='Nora', email='nora@example.org', role='reader', password_hash='-', email_verified=True)
        db.session.add(u)
        db.session.commit()
        sign_in(reader, u.id)
        invite, raw = AdminInviteToken.create_invite(role='editor', label='mail:other@example.org', created_by_id=1)
        invite_id = invite.id
    path = '/auth/invite/' + raw
    assert reader.post(path).status_code == 200
    with app.app_context():
        invite = db.session.get(AdminInviteToken, invite_id)
        assert not invite.is_used
        invite.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.session.commit()
    assert b'expired' in reader.post(path).data
    assert client.post(f'/admin/users/invites/{invite_id}/revoke').status_code == 302
    assert b'Invitation not found' in reader.get(path).data
    monkeypatch.setattr(brevo_mailer, 'send_brevo_email', lambda **kw: {'ok': False})
    form = {'email': 'nora@example.org', 'role': 'superadmin'}
    assert client.post('/admin/users/invites/create', data=form).status_code == 403
    form['role'] = 'editor'
    assert reader.post('/admin/users/invites/create', data=form).status_code == 403
    assert client.post('/admin/users/invites/create', data=form).status_code == 302
    client.post('/admin/users/2/role', data=form)
    with app.app_context():
        assert AdminInviteToken.query.count() == 0
        assert db.session.get(User, 2).role == 'reader'


def test_profile_photo_and_byline(app, client):
    sign_in(client)
    pic = io.BytesIO()
    Image.new('RGB', (620, 560), 'white').save(pic, format='PNG')
    pic.seek(0)
    result = client.post('/admin/profile', data={'name': 'Ada Ojo', 'avatar': (pic, 'portrait.png'), 'bio': 'Political editor'})
    assert result.status_code == 302
    page = client.get('/article/psg-global-media-launches-digital-broadcast-desk')
    assert b'Ada Ojo' in page.data and b'/uploads/avatars/' in page.data
    client.post('/account/profile', data={'name': 'Wrong', 'avatar': (io.BytesIO(b'fake'), 'bad.png')})
    with app.app_context():
        assert db.session.get(User, 1).name == 'Ada Ojo'
    client.post('/account/profile', data={'name': 'Ada Ojo', 'remove': 'on'})
    with app.app_context():
        assert db.session.get(User, 1).avatar is None


def test_engagement_and_moderation(client):
    sign_in(client)
    prefix = '/api/articles/1/'
    assert client.post(prefix + 'like').json == {'liked': True, 'count': 1}
    assert client.post(prefix + 'bookmark').json['bookmarked']
    assert b'Liked (1)' in client.get('/account/my-account').data
    assert b'Saved Stories (1)' in client.get('/account/my-account').data
    assert client.post(prefix + 'like').json == {'liked': False, 'count': 0}
    assert not client.post(prefix + 'bookmark').json['bookmarked']
    assert client.post(prefix + 'comments', json={'body': 'ok'}).status_code == 400
    assert client.post(prefix + 'comments', json={'body': 'Question about the report'}).json['success']
    assert client.post('/admin/comments/1/approve').status_code == 302
    assert b'Question about the report' in client.get(prefix + 'comments').data
    assert client.post('/admin/comments/1/delete').status_code == 302
    assert not client.get(prefix + 'comments').json['comments']


def test_manual_campaign_schedule_and_delivery(client, app):
    from app.models.ad import Advertisement
    sign_in(client)
    form = dict(title='Test sponsor', position='sidebar', image_url='https://example.org/ad.png',
                link_url='https://example.org/visit', mobile_image_url='https://example.org/mobile.png')
    client.post('/admin/ads/add', data={**form, 'link_url': 'javascript:void(0)'})
    client.post('/admin/ads/add', data={**form, 'starts_at': '2028-01-01', 'ends_at': '2027-01-01'})
    with app.app_context():
        assert Advertisement.query.count() == 0
    client.post('/admin/ads/add', data={**form, 'hold': 'on'})
    assert b'https://example.org/mobile.png' not in app.test_client().get('/').data
    client.post('/admin/ads/1/toggle')
    assert b'https://example.org/mobile.png' in client.get('/').data
    assert client.post('/api/ads/1/impression').status_code == 204
    assert client.get('/admin/ads/1/click').location == form['link_url']
    client.post('/admin/ads/1/edit', data={**form, 'starts_at': '2090-01-01T10:00'})
    assert b'Scheduled' in client.get('/admin/ads').data
    assert client.get('/admin/ads/1/click').status_code == 404
    with app.app_context():
        ad = Advertisement.query.one()
        assert ad.clicks == ad.views == 1
    client.post('/admin/ads/1/delete')
    with app.app_context():
        assert not Advertisement.query.count()


def test_new_story_workflow(app, client):
    import json
    sign_in(client)
    client.post('/admin/categories/add', data={'name': 'Culture'})
    form = dict(title='New community story', category_id=3, action='review',
                content_json=json.dumps([{'type': 'paragraph', 'content': 'Local news'}]))
    assert client.post('/admin/articles/new', data=form).status_code == 302
    assert app.test_client().get('/article/new-community-story').status_code == 404
    client.post('/admin/articles/2/publish')
    assert app.test_client().get('/article/new-community-story').status_code == 200
    assert b'New community story' in client.get('/feed.xml').data
    client.post('/admin/articles/2/unpublish')
    assert b'New community story' not in client.get('/feed.xml').data
    client.post('/admin/articles/2/delete')
    client.post('/admin/categories/3/delete')
    with app.app_context():
        assert Article.query.count() == 1 and Category.query.count() == 2


def test_metadata_and_feed(client):
    from xml.etree import ElementTree
    import re
    import json
    for path in ['/', '/article/psg-global-media-launches-digital-broadcast-desk']:
        html = client.get(path).get_data(as_text=True)
        schemas = [json.loads(data) for data in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]
        assert schemas
        if path == '/':
            assert html.count('property="og:image"') == 1
            assert '/og/site.jpg' in html
            assert 'ItemList' in {s['@type'] for s in schemas}
        else:
            assert schemas[0]['@type'] == 'NewsArticle'
    for path in ['/feed.xml', '/sitemap.xml', '/news-sitemap.xml']:
        xml = ElementTree.fromstring(client.get(path).data)
        assert 'psg-global-media-launches-digital-broadcast-desk' in ElementTree.tostring(xml).decode()


def test_scheduled_stories_and_permissions(client, app):
    from datetime import datetime, timezone, timedelta
    sign_in(client)
    form = {'title': 'Scheduled report', 'publish_at': '2090-01-01T10:00', 'action': 'schedule'}
    assert client.post('/admin/articles/new', data=form).status_code == 302
    assert b'Scheduled report' in client.get('/admin/articles?status=ready').data
    assert app.test_client().get('/article/scheduled-report').status_code == 404
    with app.app_context():
        article = Article.query.filter_by(slug='scheduled-report').one()
        article.publish_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.session.add(User(name='Desk reporter', role='reporter', email='writer@example.org', password_hash='-'))
        db.session.commit()
    assert app.test_client().get('/article/scheduled-report').status_code == 200
    assert b'Scheduled report' in client.get('/feed.xml').data
    sign_in(client, 2)
    assert client.post('/admin/articles/new', data=form).status_code == 403
    with app.app_context():
        db.session.get(User, 2).role = 'author'
        db.session.commit()
    assert client.post('/admin/articles/1/unpublish').status_code == 403


def test_ai_review_queue_and_duplicate_guard(client, app, monkeypatch):
    from app.utils import ai_newsroom as ai
    from app.models.setting import SiteSetting

    sign_in(client)
    with app.app_context():
        SiteSetting.set_many({'ai_nvidia_api_key': 'local-override-test', 'ai_auto_publish': '1'})
    monkeypatch.setattr(ai, 'get_nvidia_api_key', lambda settings: 'test')
    monkeypatch.setattr(ai, 'extract_story_details', lambda url: {'url': url, 'text': SOURCE_BODY})
    monkeypatch.setattr(ai, '_call_nvidia_rewrite', lambda *args: (
        {'title': 'Regional update', 'blocks': _well_formed_ai_blocks()}, 'test-model'
    ))
    payload = {'url': 'https://example.org/regional'}
    response = client.post('/admin/ai-newsroom/write-url', json=payload)
    assert response.json['article']['status'] == 'draft'
    assert client.post('/admin/ai-newsroom/write-url', json=payload).status_code == 400
    page = client.get('/admin/ai-newsroom')
    assert b'Review draft' in page.data and b'local-override-test' not in page.data
    with app.app_context():
        assert DRAFT_TEXTS[0] in Article.query.filter_by(title='Regional update').one().searchable_text


def test_safe_auth_redirects_and_private_responses(client):
    from app.blueprints.auth.routes import _safe_next_url

    assert _safe_next_url('/article/sample') == '/article/sample'
    for target in ['//example.org/', '/\\example.org/', '/\n/example.org/', 'https://example.org/']:
        assert _safe_next_url(target) is None
    assert 'no-store' in client.get('/auth/login').headers['Cache-Control']
    sign_in(client)
    assert 'no-store' in client.get('/admin/users').headers['Cache-Control']
    assert 'no-store' in client.get('/account/my-account').headers['Cache-Control']


def test_desk_configuration_and_sections(client, app):
    from app.models.ai_news import AISource
    from app.models.setting import SiteSetting

    sign_in(client)
    for slot in ('featured', 'spotlight', 'breaking'):
        assert client.post('/admin/frontpage/1/toggle', data={'slot': slot}).status_code == 302
    with app.app_context():
        story = db.session.get(Article, 1)
        assert not story.is_featured and not story.is_editors_pick and story.is_breaking
    assert client.post('/admin/settings', data={'og_card_style': 'folio', 'enable_dark_mode': 'on'}).status_code == 302
    with app.app_context():
        assert SiteSetting.get_all()['og_card_style'] == 'folio'
    url = 'https://example.org/wire'
    assert client.post('/admin/ai-newsroom/sources/add', data={'name': 'Test wire', 'url': url}).status_code == 302
    with app.app_context():
        source_id = AISource.query.filter_by(url=url).one().id
    prefix = f'/admin/ai-newsroom/sources/{source_id}'
    assert client.post(prefix + '/toggle').status_code == 302
    with app.app_context():
        assert not db.session.get(AISource, source_id).is_active
    assert client.post(prefix + '/delete').status_code == 302
    with app.app_context():
        assert db.session.get(AISource, source_id) is None


def test_local_banner_and_subscriber_management(app, client):
    from app.models.auth_otp import NewsletterSubscriber

    sign_in(client)
    image = io.BytesIO()
    Image.new('RGB', (640, 200), 'white').save(image, format='PNG')
    image.seek(0)
    result = client.post('/admin/media/upload', data={'purpose': 'advertisement', 'file': (image, 'campaign.png')})
    assert result.json['success']
    media = result.json['media']
    assert media['url'].startswith('/uploads/ads/')
    assert client.get(media['url']).status_code == 200
    assert client.get('/admin/media/search?search=campaign').json['total'] == 1
    assert client.post(f"/admin/media/{media['id']}/delete").status_code == 302
    with app.app_context():
        subscriber, _ = NewsletterSubscriber.upsert_subscriber('reader@example.org')
        subscriber_id = subscriber.id
    assert b'reader@example.org' in client.get('/admin/subscribers/export.csv').data
    assert client.post(f'/admin/subscribers/{subscriber_id}/toggle').status_code == 302
    with app.app_context():
        assert not db.session.get(NewsletterSubscriber, subscriber_id).is_active
    assert client.post(f'/admin/subscribers/{subscriber_id}/delete').status_code == 302
    with app.app_context():
        assert NewsletterSubscriber.query.count() == 0


@pytest.mark.parametrize(('generated', 'source', 'expected'), [
    ('  schools reopen after floods  ', '', 'Schools reopen after floods'),
    ('“why now?” asks BBC editor', '', '“Why now?” asks BBC editor'),
    ('iPhone sales rise in Lagos', '', 'iPhone sales rise in Lagos'),
    ('eBay joins OpenAI on project', '', 'eBay joins OpenAI on project'),
    ('uk talks with ecowas open', 'UK talks with ECOWAS open', 'UK talks with ECOWAS open'),
    ('bbc reviews iphone launch', 'BBC covers iPhone release', 'BBC reviews iPhone launch'),
    ('schools reopen', 'SCHOOLS REOPEN', 'Schools reopen'),
    ('flood warnings issued for lagos', 'New alert issued for Lagos', 'Flood warnings issued for Lagos'),
    ('schools announce new term', 'Schools Announce New Term Dates', 'Schools announce new term'),
    ('2027: schools get new funding', '', '2027: Schools get new funding'),
    ('Nigeria updates VAT policy', '', 'Nigeria updates VAT policy'),
    ('2nd round opens', '', '2nd round opens'),
    ('@newsroom explains changes', '', '@newsroom explains changes'),
    ('17-year-old earns scholarship', '', '17-year-old earns scholarship'),
])
def test_ai_headline_respects_sentence_case(generated, source, expected):
    from app.utils.ai_newsroom import _editorial_headline

    assert _editorial_headline(generated, source) == expected


@pytest.mark.parametrize('draft_only', [True, False])
def test_ai_desk_generation_persists_corrected_headline(client, app, monkeypatch, draft_only):
    from app.models.ai_news import AIRunLog
    from app.utils import ai_newsroom as ai

    sign_in(client)
    monkeypatch.setattr(ai, 'get_nvidia_api_key', lambda settings: 'test')
    monkeypatch.setattr(ai, 'extract_story_details', lambda url: {
        'url': url, 'title': 'BBC reports on iPhone rollout', 'text': SOURCE_BODY,
    })
    monkeypatch.setattr(ai, '_call_nvidia_rewrite', lambda *args: (
        {'title': 'bbc reviews iphone rollout', 'blocks': _well_formed_ai_blocks()}, 'test-model'
    ))
    res = client.post('/admin/ai-newsroom/write-url', json={
        'url': 'https://example.org/rollout', 'draft_only': draft_only,
    })
    assert res.status_code == 200 and res.json['ok']
    record = res.json['article']
    title = 'BBC reviews iPhone rollout'
    assert record['title'] == title
    with app.app_context():
        article = db.session.get(Article, record['id'])
        assert article.title == article.featured_image_alt == title
        assert AIRunLog.query.filter_by(article_id=article.id).one().article_title == title
    page = '/admin/ai-newsroom' if draft_only else record['url']
    assert title.encode() in client.get(page).data


def test_ai_desk_automatic_run_saves_sentence_case(client, app, monkeypatch):
    from app.models.ai_news import AISource
    from app.models.setting import SiteSetting
    from app.utils import ai_newsroom as ai

    with app.app_context():
        AISource.ensure_defaults(sync_missing=False)
        source_id = AISource.query.filter_by(is_active=True).first().id
        SiteSetting.set_many({'ai_nvidia_api_key': 'test'})
    url = 'https://example.org/weather'
    monkeypatch.setattr(ai, 'discover_source_items', lambda *a, **kw: [
        {'url': url, 'title': 'New alert issued for Lagos'}
    ])
    monkeypatch.setattr(ai, 'extract_story_details', lambda url, **kw: {
        'url': url, 'title': kw['fallback_title'], 'text': SOURCE_BODY,
    })
    monkeypatch.setattr(ai, '_call_nvidia_rewrite', lambda *a: (
        {'title': 'flood warnings issued for lagos', 'blocks': _well_formed_ai_blocks()}, 'test-model'
    ))
    sign_in(client)
    result = client.post('/admin/ai-newsroom/run-step', json={'source_id': source_id})
    assert result.status_code == 200, result.json
    assert result.json['created_count'] == 1
    assert result.json['articles'][0]['title'] == 'Flood warnings issued for Lagos'
    assert b'Flood warnings issued for Lagos' in client.get('/admin/ai-newsroom').data


def test_source_extraction_uses_later_paragraphs_and_genuine_quotes(monkeypatch):
    from app.utils import ai_newsroom as ai

    body = ''.join(
        f'<p>Detail {i} provides a separate dated development from the reporting team and matters to the affected neighborhood.</p>'
        for i in range(1, 36)
    )
    html = (
        '<main><article><p>This is a short teaser for a different article entirely.</p></article>'
        '<article><nav><p>Hidden navigation does not belong in the story prose.</p></nav>'
        + body
        + '<p>“We will keep the route open for everyone,” Ada Okafor said.</p>'
        '<aside><p>Non-reporting sidebar prose should not become source material.</p></aside>'
        '<p hidden>The hidden section should never be passed to the provider.</p>'
        '<div class="paywall-content"><p>This blocked content is not visible to the reader.</p></div></article></main>'
    )
    monkeypatch.setattr(ai, '_http_get', lambda *a, **kw: (html.encode(), 'text/html'))
    story = ai.extract_story_details('https://example.org/report')
    assert all(fragment not in story['text'] for fragment in ('teaser', 'navigation', 'sidebar', 'hidden', 'blocked'))
    assert 'Detail 35' in story['text']
    assert story['quote_evidence'] == [
        {'quote_id': 1, 'text': 'We will keep the route open for everyone,', 'attribution': 'Ada Okafor'}
    ]


def test_model_request_budgets_expanded_report_and_recovers_from_truncation(monkeypatch):
    from app.utils import ai_newsroom as ai
    import json

    payloads = []
    class Reply(io.BytesIO):
        pass

    def mock_open(req, timeout):
        payloads.append(json.loads(req.data))
        response = {'choices': [{'finish_reason': 'length'}]} if len(payloads) == 1 else {
            'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps({
                'title': 'City consultation opens', 'blocks': _well_formed_ai_blocks(),
            })}}]
        }
        return Reply(json.dumps(response).encode())

    monkeypatch.setattr(ai.urllib.request, 'urlopen', mock_open)
    story = {
        'url': 'https://example.org/full', 'title': 'Consultation plan',
        'text': SOURCE_BODY + '\nLate material is retained.',
        'quote_evidence': [],
    }
    ctx = {'categories': [], 'current_hero': [], 'current_breaking': []}
    doc, model = ai._call_nvidia_rewrite(story, 'Example News', 'international', ctx, 'test', 'one-model', '', '')
    assert doc['title'] == 'City consultation opens' and model != 'one-model'
    assert len(payloads) == 2 and payloads[0]['max_tokens'] >= 3000
    prompts = payloads[0]['messages']
    assert '140–220 word story' in prompts[0]['content']
    assert 'omit quote blocks entirely' in prompts[0]['content']
    assert 'Late material is retained' in prompts[1]['content']


@pytest.mark.parametrize('automatic', [True, False])
def test_ai_desk_holds_inadequate_draft_and_checks_quote_evidence(client, app, monkeypatch, automatic):
    from app.models.ai_news import AISource
    from app.models.setting import SiteSetting
    from app.utils import ai_newsroom as ai

    sign_in(client)
    with app.app_context():
        AISource.ensure_defaults(sync_missing=False)
        source_id = AISource.query.filter_by(is_active=True).first().id
        SiteSetting.set_many({'ai_nvidia_api_key': 'test', 'ai_auto_publish': '1'})
    url = 'https://example.org/deep'
    quote = 'The road will stay open during construction.'
    monkeypatch.setattr(ai, 'extract_story_details', lambda *a, **kw: {
        'url': url, 'title': 'Road work update', 'text': SOURCE_BODY + '\n\n' + quote,
        'quote_evidence': [{'quote_id': 1, 'text': quote, 'attribution': 'Ada Okafor'}],
    })
    monkeypatch.setattr(ai, 'discover_source_items', lambda *a, **kw: [{'url': url, 'title': 'Road work update'}])
    doc = {
        'title': 'City holds public consultation', 'importance_score': 95, 'placement': 'breaking',
        'blocks': [
            *_well_formed_ai_blocks(),
            {'type': 'paragraph', 'content': DRAFT_TEXTS[0]},
            {'type': 'quote', 'text': 'No direct quotes were provided', 'attribution': 'N/A'},
            {'type': 'pullquote', 'content': 'Invented quote'},
            {'type': 'quote', 'quote_id': 33, 'text': 'Invented quote'},
            {'type': 'quote', 'quote_id': 1, 'text': 'Invented quote', 'attribution': 'False name'},
            {'type': 'quote', 'quote_id': 1},
            {'type': 'paragraph', 'content': 'An unnamed person said “This was just made up for the test.”'},
        ],
    }
    monkeypatch.setattr(ai, '_call_nvidia_rewrite', lambda *a: (doc, 'test-model'))
    if automatic:
        res = client.post('/admin/ai-newsroom/run-step', json={'source_id': source_id, 'draft_only': False})
        info = res.json['articles'][0]
    else:
        res = client.post('/admin/ai-newsroom/write-url', json={'url': url, 'draft_only': False})
        info = res.json['article']
    assert res.status_code == 200 and info['status'] == 'draft'
    assert 'Unverified direct quotes' in info['review_note']
    with app.app_context():
        article = db.session.get(Article, info['id'])
        assert article.published_at is None and not article.is_breaking
        quotes = [b for b in article.content_blocks if b['type'] != 'paragraph']
        assert quotes == [{'type': 'quote', 'text': quote, 'attribution': 'Ada Okafor'}]
        assert article.searchable_text.count(DRAFT_TEXTS[0]) == 1
        assert 'made up' not in article.searchable_text
    assert b'Unverified direct quotes' in client.get('/admin/ai-newsroom').data


def test_ai_desk_rejects_feed_excerpt_and_does_not_call_model(client, app, monkeypatch):
    from app.models.ai_news import AISource
    from app.models.setting import SiteSetting
    from app.utils import ai_newsroom as ai

    sign_in(client)
    with app.app_context():
        AISource.ensure_defaults(sync_missing=False)
        source_id = AISource.query.filter_by(is_active=True).first().id
        SiteSetting.set_many({'ai_nvidia_api_key': 'test'})
    url = 'https://example.org/only-teaser'
    monkeypatch.setattr(ai, '_http_get', lambda *a, **kw: (b'<main><p>Sign in to read more.</p></main>', 'text/html'))
    monkeypatch.setattr(ai, 'discover_source_items', lambda *a, **kw: [
        {'url': url, 'title': 'Only a teaser', 'description': SOURCE_BODY},
    ])
    monkeypatch.setattr(ai, '_call_nvidia_rewrite', lambda *a: pytest.fail('Never call Nvidia for an excerpt'))
    res = client.post('/admin/ai-newsroom/write-url', json={'url': url})
    assert res.status_code == 400 and 'full article' in res.json['error']
    res = client.post('/admin/ai-newsroom/run-step', json={'source_id': source_id, 'draft_only': False})
    assert res.json['created_count'] == 0 and 'without enough' in res.json['errors'][0]
    with app.app_context():
        assert Article.query.count() == 1


def test_published_legacy_quote_placeholders_hidden_in_html_and_api_without_db_changes(client, app):
    with app.app_context():
        story = db.session.get(Article, 1)
        story.content_blocks = story.content_blocks + [
            {'type': 'quote', 'text': 'No direct quotes were provided in the source text.', 'attribution': 'N/A'},
            {'type': 'pullquote', 'content': 'N/A'},
            {'type': 'quote', 'text': 'We are open to suggestions.', 'attribution': 'Ada Okafor'},
        ]
        db.session.commit()
        slug = story.slug

    page = client.get('/article/' + slug)
    assert page.status_code == 200
    assert b'We are open to suggestions.' in page.data
    assert b'No direct quotes were provided' not in page.data and b'<p>N/A</p>' not in page.data
    api = client.get('/api/v1/articles/' + slug).json
    assert len(api['content_blocks']) == 4
    with app.app_context():
        assert len(db.session.get(Article, 1).content_blocks) == 6


def test_source_overlap_and_unsupported_figures_trigger_editor_review():
    from app.utils.story_quality import prepare_ai_blocks

    detail = {'title': 'Public consultation', 'text': SOURCE_BODY}
    doc = {
        'title': 'City pledges 900,000 for review',
        'blocks': _well_formed_ai_blocks() + [{'type': 'paragraph', 'content': SOURCE_BODY.split('\n\n')[0]}],
    }
    blocks, note = prepare_ai_blocks(detail, doc)
    assert len(blocks) == len(DRAFT_TEXTS)
    assert 'figures' in note and 'closely matches' in note


@pytest.mark.parametrize('automatic', [False, True])
def test_ai_desk_retries_short_rewrite_then_publishes_substantial_original_story(client, app, monkeypatch, automatic):
    import json
    from app.models.ai_news import AISource
    from app.models.setting import SiteSetting
    from app.utils import ai_newsroom as ai

    extra_source = [
        "The engineering group mapped a temporary path for people walking to the nearby market during repairs. The project drawings preserve "
        "an entrance on the east side and include signs at the junction. Vendors will receive written instructions before each stage of the "
        "work begins. Street businesses near the entrance objected to shutting both sides of the road at once, which prompted the latest design.",
        "The official documents also describe drainage on the approach to the coastal route. Crews will inspect the existing channels before "
        "sealing the surface. Water from the road will pass through collection points and inspectors will monitor those points for blockages "
        "during the rainy season. These operational checks are distinct from the committee's review of the public plans for construction access.",
        "The city will set up a service desk at the market to receive questions about access. Printed maps will be available there, an "
        "option for people unable to use the online materials. The information desk will also share changes to bus stops while the construction "
        "teams are working nearby. The plan does not yet give an opening date for the information service or specify who will staff it.",
        "A separate review will consider how emergency crews can reach the area. Planners will ask the fire service and ambulance operators "
        "to review the proposed traffic layout. Changes may be introduced before the contractors start. The review comes after local "
        "business owners asked the council to make sure its arrangements apply during overnight work as well as during the day.",
        "The report describes a follow-up inspection after the roadway has reopened to verify drainage and pedestrian access. The transport "
        "department expects the findings to identify any remaining barriers. Staff will bring the assessment to a later committee session "
        "and put its record alongside the project documents so residents can compare implementation with what was proposed during the consultation.",
    ]
    full = SOURCE_BODY + '\n\n' + '\n\n'.join(extra_source)
    new_details = [
        "In its latest design, the city kept an eastern entrance open to market visitors while crews repair the surrounding streets. A pedestrian diversion should help shoppers reach it. Shopkeepers had objected to a proposal that would have closed access from both sides, and vendors are to receive updates as the changes take effect.",
        "Part of the project addresses water that collects around the road. The drawings show collection points for runoff. The city will examine the channels before repaving, then watch for blocked drains during the rainy period. Those tasks are separate from the committee's decision on how the public will get around the site.",
        "The council expects to provide printed maps at a market help desk for people who cannot see information online. Visitors would also be able to learn whether their bus stop has moved. The report stops short of naming the desk staff or saying when that service would start.",
        "Firefighters and ambulance operators will be asked whether they could reach the neighborhood under the revised street plan. Businesses wanted the arrangements to work during nighttime repairs as well. Feedback from the emergency services could change the layout before construction teams arrive on site.",
        "Once traffic can use the road again, transport staff will inspect the drainage and find out whether pedestrians can use the new access routes. Their assessment will go to the committee later and will be filed with the plans, giving residents a way to compare the result with the city's commitments.",
    ]
    with app.app_context():
        SiteSetting.set_many({'ai_nvidia_api_key': 'test', 'ai_auto_publish': '1'})
        AISource.ensure_defaults(sync_missing=False)
        source_id = AISource.query.filter_by(is_active=True).first().id
    monkeypatch.setattr(ai, '_http_get', lambda *a, **kw: (
        ('<article>' + ''.join(f'<p>{p}</p>' for p in full.split('\n\n')) + '</article>').encode(), 'text/html'
    ))
    doc = {'title': 'city sets out work plan', 'blocks': _well_formed_ai_blocks() + [
        {'type': 'paragraph', 'content': t} for t in new_details
    ] + [{'type': 'quote', 'quote_id': 1}, {'type': 'pullquote', 'content': 'N/A'}]}
    calls = []
    def provider(req, timeout):
        calls.append((json.loads(req.data), timeout))
        first = dict(doc, blocks=_well_formed_ai_blocks()[:3])
        response = {'choices': [{'finish_reason': 'stop', 'message': {
            'content': json.dumps(first if len(calls) == 1 else doc),
        }}]}
        return io.BytesIO(json.dumps(response).encode())
    monkeypatch.setattr(ai.urllib.request, 'urlopen', provider)
    url = 'https://example.org/long'
    monkeypatch.setattr(ai, 'discover_source_items', lambda *a, **kw: [{'url': url, 'title': 'City sets out work plan'}])
    sign_in(client)
    if automatic:
        res = client.post('/admin/ai-newsroom/run-step', json={'source_id': source_id, 'draft_only': False})
        assert res.status_code == 200, res.json
        record = res.json['articles'][0]
    else:
        res = client.post('/admin/ai-newsroom/write-url', json={'url': url, 'draft_only': False})
        assert res.status_code == 200, res.json
        record = res.json['article']
    assert len(calls) == 2
    assert calls[0][0]['model'] != calls[1][0]['model']
    assert 'EDITORIAL RETRY' in calls[1][0]['messages'][1]['content']
    assert '350–550 words' in calls[0][0]['messages'][0]['content']
    assert sum(timeout for _, timeout in calls) <= 42
    assert record['status'] == 'published' and not record['review_note']
    public = client.get(record['url']).data
    assert b'market help desk' in public and b'bbc-quote' not in public
    with app.app_context():
        article = db.session.get(Article, record['id'])
        assert len(article.searchable_text.split()) >= 350
        assert not any(b['type'] in {'quote', 'pullquote'} for b in article.content_blocks)



@pytest.mark.parametrize('automatic', [False, True])
def test_ai_desk_never_saves_a_thin_story_even_if_review_first(client, app, monkeypatch, automatic):
    import json
    from app.models.ai_news import AISource
    from app.models.setting import SiteSetting
    from app.utils import ai_newsroom as ai

    with app.app_context():
        SiteSetting.set_many({'ai_nvidia_api_key': 'test'})
        AISource.ensure_defaults(sync_missing=False)
        source_id = AISource.query.filter_by(is_active=True).first().id
    url = 'https://example.org/editorial-retry-exhausted'
    monkeypatch.setattr(ai, '_http_get', lambda *a, **kw: (
        ('<article>' + ''.join(f'<p>{b}</p>' for b in SOURCE_BODY.split('\n\n')) + '</article>').encode(), 'text/html'
    ))
    monkeypatch.setattr(ai, 'discover_source_items', lambda *a, **kw: [{'url': url, 'title': 'New story'}])
    calls = []
    def provider(req, timeout):
        calls.append(json.loads(req.data))
        article = {'title': 'Consultation', 'blocks': _well_formed_ai_blocks()[:2]}
        return io.BytesIO(json.dumps({'choices': [{'message': {'content': json.dumps(article)}}]}).encode())
    monkeypatch.setattr(ai.urllib.request, 'urlopen', provider)
    sign_in(client)
    if automatic:
        res = client.post('/admin/ai-newsroom/run-step', json={'source_id': source_id, 'draft_only': True})
        assert res.json['created_count'] == 0
        msg = res.json['errors'][0]
    else:
        res = client.post('/admin/ai-newsroom/write-url', json={'url': url, 'draft_only': True})
        assert res.status_code == 400
        msg = res.json['error']
    assert 'Nothing was saved' in msg
    assert len(calls) == 3
    with app.app_context():
        assert Article.query.count() == 1


def test_evening_delivery_and_open_privacy(app, client, monkeypatch):
    from datetime import datetime, timezone
    from app.models.setting import SiteSetting
    from app.models.auth_otp import NewsletterSubscriber
    from app.models.studio import Delivery
    from app.utils import brevo_mailer
    from app.utils.briefings import run_evening

    outbox = []
    monkeypatch.setenv('BREVO_API_KEY', 'test')
    monkeypatch.setattr(brevo_mailer, '_send_transactional',
                        lambda **data: outbox.append(data) or {'ok': True})
    with app.test_request_context('/'):
        now = datetime.now(timezone.utc).replace(hour=17, minute=5)
        Article.query.first().published_at = now
        NewsletterSubscriber.upsert_subscriber('reader@example.org')
        other, _ = NewsletterSubscriber.upsert_subscriber('former@example.org')
        other.is_active = False
        db.session.commit()
        assert run_evening(now) == 0
        SiteSetting.set_many({'evening_enabled': '1', 'evening_hour': '18'})
        assert run_evening(now.replace(hour=16)) == 0
        assert run_evening(now) == 1
        assert run_evening(now) == 0
        delivery = Delivery.query.one()
        assert delivery.status == 'sent' and delivery.opened is None
        token = delivery.token
    assert len(outbox) == 1 and outbox[0]['to_email'] == 'reader@example.org'
    url = '/api/mail/open/' + token + '.gif'
    assert url in outbox[0]['html_content']
    assert 'unsubscribe' in outbox[0]['html_content'].lower()
    assert client.get(url, headers={'User-Agent': 'GoogleImageProxy'}).mimetype == 'image/gif'
    client.get(url, headers={'User-Agent': 'iPhone'})
    with app.app_context():
        row = Delivery.query.one()
        assert row.device == 'Proxy / unknown' and row.opened


def test_audience_respects_dnt_and_excludes_staff(client, app):
    from app.models.studio import Audience

    for dnt in ('1', '0', '0'):
        assert client.post('/api/audience/audio', headers={'User-Agent': 'Android Mobile', 'DNT': dnt}).status_code == 204
    sign_in(client)
    client.post('/api/audience/audio', headers={'User-Agent': 'Android Mobile'})
    with app.app_context():
        row = Audience.query.one()
        assert (row.device, row.visits) == ('Phone', 2)


def test_moderation_screens_edits_and_rejects_spam(client, app):
    from app.models.comment import Comment

    sign_in(client)
    url = '/api/articles/1/comments'
    for text in ['A worthwhile investment', 'Free crypto https://spam.example', 'Please see https://example.org']:
        assert client.post(url, json={'body': text}).json['success']
    assert len(client.get(url).json['comments']) == 1
    assert client.put('/api/comments/1', json={'body': 'Contact me on WhatsApp'}).json['success']
    assert not client.get(url).json['comments']
    with app.app_context():
        assert Comment.query.count() == 2


def test_page_tour_is_per_page_and_replayable(client, app):
    from app.models.studio import TourVisit

    sign_in(client)
    assert b'data-tour="yes"' in client.get('/admin/dashboard').data
    for page in ('dashboard', 'dashboard', 'new_article'):
        assert client.post('/admin/tours/' + page).json['ok']
    with app.app_context():
        assert TourVisit.query.count() == 2
    assert b'data-tour="no"' in client.get('/admin/dashboard').data
    assert b'data-tour="yes"' in client.get('/admin/articles').data
    assert client.post('/admin/tours/reset').json['ok']
    with app.app_context():
        assert TourVisit.query.count() == 0
    assert b'data-tour="yes"' in client.get('/admin/dashboard').data


def test_inspector_maps_supported_fields_without_publishing(client, app, monkeypatch):
    from app.utils import inspector
    from types import SimpleNamespace

    sign_in(client)
    monkeypatch.setenv('NVIDIA_API_KEY', 'local')
    response = SimpleNamespace(raise_for_status=lambda: None, json=lambda: {'choices': [{'message': {
        'content': '{"title":"An expanded service","desk":"news","tags":["Rail","Transport"],"status":"published"}'
    }}]})
    monkeypatch.setattr(inspector.requests, 'post', lambda *a, **kw: response)
    assert client.post('/admin/articles/assist', json={'text': 'too short'}).status_code == 400
    data = client.post('/admin/articles/assist', json={'text': 'Public transport links have expanded. ' * 6}).json
    assert data['fields']['category_id'] == 1
    assert data['fields']['ai_tags'] == 'Rail, Transport'
    assert 'status' not in data['fields']
    with app.app_context():
        assert Article.query.count() == 1


def test_public_links_preserve_format_and_strip_unsafe_attributes():
    from app.utils.story_quality import public_story_blocks
    body = '<a onclick="void(0)" href="https://example.org">Read <b>more</b></a><a href="javascript:void(0)">X</a>'
    result = list(public_story_blocks([{'type': 'paragraph', 'content': body}, {'type': 'list', 'items': [body]}]))
    assert result[0]['content'] == result[1]['items'][0]
    assert result[0]['content'] == '<a href="https://example.org">Read <b>more</b></a><a>X</a>'


def test_audio_warmup_never_generates_and_profile_is_measured(client, monkeypatch):
    import wave
    from app.utils import audio_narrator

    def forbid_generation(*args, **kwargs):
        pytest.fail('Cache probe attempted to synthesise audio')

    monkeypatch.setattr(audio_narrator, 'generate_daily_roundup_dialogue', forbid_generation)
    assert client.get('/api/audio/roundup?cached=1').json == {'ok': False, 'cached': False}
    data = io.BytesIO()
    with wave.open(data, 'wb') as audio:
        audio.setparams((1, 2, 8000, 0, 'NONE', 'NONE'))
        audio.writeframes(bytes(8000) + b'\x00\x40' * 4000)
    duration, levels = audio_narrator._audio_profile(data.getvalue(), 45)
    assert duration == 1
    assert len(levels) == 96 and levels[0] == 0 and levels[-1] == 100


def test_programme_preparation_is_bounded(app, client, monkeypatch):
    from app.blueprints.api.routes import _prepare_next_programme
    from app.utils import audio_narrator, r2_helper

    path = '/api/audio/article/psg-global-media-launches-digital-broadcast-desk?cached=1'
    assert client.get(path).json == {'ok': False, 'cached': False}
    generated = []
    monkeypatch.setattr(r2_helper, 'is_r2_configured', lambda: True)

    def show(stories):
        recorded = 'show' in generated
        if not recorded:
            generated.append('show')
        return {'ok': True, 'cached': recorded}

    def story(article, cache_only=False):
        recorded = article.id in generated
        if not cache_only and not recorded:
            generated.append(article.id)
        return {'ok': recorded, 'cached': recorded}

    monkeypatch.setattr(audio_narrator, 'get_or_generate_daily_roundup_audio', show)
    monkeypatch.setattr(audio_narrator, 'get_or_generate_article_audio', story)
    with app.app_context():
        _prepare_next_programme()
        assert generated == ['show']
        _prepare_next_programme()
        assert generated == ['show', 1]
        _prepare_next_programme()
        assert generated == ['show', 1]


def test_extended_writer_tour_replaces_short_guide_and_can_reopen(client, app):
    from app.models.studio import TourVisit

    sign_in(client)
    with app.app_context():
        db.session.add(TourVisit(user_id=1, page='guided:new_article'))
        db.session.commit()

    writer = '/admin/articles/new'
    assert b'data-tour="yes"' in client.get(writer).data
    assert client.post('/admin/tours/new_article').json['ok']
    completed = client.get(writer).data
    assert b'data-tour="no"' in completed
    assert b'data-guide-start' in completed
    assert b'data-tour="yes"' in client.get('/admin/articles/1/edit').data
    assert client.post('/admin/tours/reset').json['ok']
    assert b'data-tour="yes"' in client.get(writer).data


def test_flyer_preview_and_motion_link(client, app):
    from app.models.media import Media
    from app.utils.ad_artwork import SIZES
    path = '/admin/ads/artwork'
    assert client.post(path).status_code != 200
    sign_in(client)
    assert client.post(path, data={'size':'970x250', 'layout':'fit',
                                   'file': (io.BytesIO(b'broken'), 'invalid.jpg')}).status_code == 400
    source = io.BytesIO()
    flyer = Image.new('RGB', (540, 960), 'navy')
    flyer.paste('white', (0, 0, 540, 80))
    flyer.paste('orange', (0, 880, 540, 960))
    flyer.save(source, 'PNG')
    for size, dimensions in SIZES.items():
        animated = size == '970x250'
        response = client.post(path, data={
            'size': size, 'layout': 'poster' if animated else 'fit',
            'headline': 'A day at the waterfront', 'cta': 'Visit',
            'output': 'gif' if animated else 'webp',
            'file': (io.BytesIO(source.getvalue()), 'flyer.png')
        })
        assert response.status_code == 200 and response.cache_control.no_store
        with Image.open(io.BytesIO(response.data)) as result:
            assert result.size == dimensions
            if animated:
                assert result.format == 'GIF' and result.n_frames > 1
            else:
                assert result.format == 'WEBP'
                margin = max(0, (result.height - round(result.width * 16 / 9)) // 2)
                assert result.getpixel((result.width//2, margin + 2))[0] > 225
                assert result.getpixel((result.width//2, result.height - margin - 3))[1] > 120
    with app.app_context():
        assert Media.query.count() == 0
    client.post('/admin/ads/add', data=dict(title='Test', position='home_lead', ad_type='motion',
                image_url='https://example.org/banner.gif', link_url='https://example.org/visit'))
    guest = app.test_client()
    assert b'example.org/banner.gif' in guest.get('/').data
    assert guest.get('/admin/ads/1/click').location == 'https://example.org/visit'


def test_placement_feed_ignores_old_pages_and_worker_cache(app, client):
    from app.models.setting import SiteSetting
    from app.utils.ttl_cache import ttl_get_or_set
    sign_in(client)
    guest = app.test_client()
    url = '/api/placements?slots=header,popup'
    assert guest.get(url).json == {}
    assert b'data-placement="header"' in guest.get('/').data
    for n in range(1,6):
        client.post('/admin/ads/add', data=dict(title=f'Brand {n}', position='header',
                    priority=20 if n == 2 else 10, image_url=f'https://example.org/{n}.png',
                    link_url='https://example.org'))
    with app.app_context():
        ttl_get_or_set('active_ads', 60, lambda: {'header': []})
    response = guest.get(url)
    assert response.cache_control.no_store
    assert response.headers['Vercel-CDN-Cache-Control'] == 'no-store'
    html = response.json['header']
    assert html.count('data-ad-id=') == 5
    assert html.index('Brand 2') < html.index('Brand 5') < html.index('Brand 1')
    client.post('/admin/ads/5/delete')
    client.post('/admin/ads/2/toggle')
    html = guest.get(url).json['header']
    assert 'Brand 2' not in html and 'Brand 5' not in html
    with app.app_context():
        SiteSetting.set_many({'ads_enabled': '0'})
    assert guest.get(url).json == {}
    assert guest.get('/admin/ads/1/click').status_code == 404
    assert b'Site paused' in client.get('/admin/ads').data


def test_detect_and_recompose_layers(client):
    import json
    from PIL import ImageDraw
    sign_in(client)
    flyer = Image.new('RGB', (270,480), 'white')
    draw = ImageDraw.Draw(flyer)
    draw.ellipse((70,20,200,120),fill='navy')
    draw.rectangle((22,180,246,320),fill='orange')
    draw.rounded_rectangle((50,400,220,460),radius=14,fill='black')
    data = io.BytesIO()
    flyer.save(data,'PNG')

    def send(output, layers=None):
        return client.post('/admin/ads/artwork', data={
            'file': (io.BytesIO(data.getvalue()),'offer.png'), 'layout':'layers',
            'size':'728x90', 'output':output, 'layers':json.dumps(layers)
        })

    regions = send('detect').json['layers']
    assert len(regions) == 3
    assert regions[0]['box'][3] == regions[1]['box'][1]
    regions[0]['effect'] = 'still'
    regions[1]['effect'] = 'slide'
    response = send('gif', regions)
    with Image.open(io.BytesIO(response.data)) as gif:
        assert gif.size == (728,90) and gif.n_frames >= 6
        initial = gif.convert('RGB')
        gif.seek(gif.n_frames-1)
        final = gif.convert('RGB')
        assert initial.tobytes() != final.tobytes()
        assert list(initial.getdata()).count((0,0,128)) == list(final.getdata()).count((0,0,128)) > 20
    assert send('webp', regions).mimetype == 'image/webp'
    assert send('gif', regions*3).status_code == 400
    regions[0]['box'][0] = -1
    assert send('gif', regions).status_code == 400


def test_automatic_banner_uses_source_details_and_preserves_contact_strip(client):
    import json
    from PIL import ImageDraw, ImageChops
    sign_in(client)
    art = Image.new('RGB', (540, 810), 'white')
    draw = ImageDraw.Draw(art)
    draw.rectangle((30, 100, 510, 400), fill='#050b60')
    draw.rectangle((140, 190, 490, 230), fill='#ffb516')
    stream = io.BytesIO()
    art.save(stream, 'PNG')

    def submit(**fields):
        return client.post('/admin/ads/artwork', data={
            'layout': 'story', 'size': '1080x360', 'file': (io.BytesIO(stream.getvalue()), 'event.png'), **fields})

    copy = ['Academy', 'Training', 'Design', 'Finance', 'Apply now', 'example.org',
            '08012345678', '07012345678', '12 River Street']
    lines = [dict(text=t, box=[0.1, y, .7, y+.02], confidence=94)
             for t,y in zip(copy,[.04,.22,.58,.61,.67,.70,.76,.83,.90])]
    script = submit(output='analyse', lines=json.dumps(lines)).json
    assert script['brand'] == 'Academy'
    assert script['action'] == 'Apply now'
    assert script['site'] == 'example.org'
    assert script['phones'] == copy[6:8]
    assert script['pages'][0]['items'] == ['Design', 'Finance']
    assert script['pages'][1]['items'] == ['12 River Street']
    assert script['palette'][0] != script['palette'][1]
    assert script['hero'][1] < .22 < script['hero'][3] < .58
    script['pages'][1]['items'] = ['A corrected address']
    reply = submit(output='gif', story=json.dumps(script))
    assert reply.status_code == 200 and reply.cache_control.no_store
    assert reply.mimetype == 'image/gif'
    with Image.open(io.BytesIO(reply.data)) as gif:
        assert gif.size == (1080,360)
        first = gif.convert('RGB')
        assert gif.info['duration'] >= 4000
        gif.seek(gif.n_frames//2)
        second = gif.convert('RGB')
        assert ImageChops.difference(first, second).getbbox()
        assert first.crop((0,300,1080,360)).tobytes() == second.crop((0,300,1080,360)).tobytes()
    for changes in ({'palette':['red']}, {'hero':[-1,0,1,1]}, {'pages':[]}, {'phones':42}):
        assert submit(output='gif', story=json.dumps(dict(script,**changes))).status_code == 400


def test_shared_ad_slots_have_no_slider_or_popup_card(client, app):
    sign_in(client)
    for placement in ('header', 'article_inline', 'popup'):
        for n in (1, 2):
            client.post('/admin/ads/add', data=dict(
                title=f'{placement} {n}', position=placement, priority=n,
                image_url=f'https://example.org/{placement}-{n}.png', link_url='https://example.org'))
    with app.app_context():
        slug = Article.query.first().slug
    reader = app.test_client()
    story = reader.get('/article/' + slug).get_data(as_text=True)
    assert story.count('data-placement="article_inline"') == 1
    assert story.count('class="bbc-p"') == 2
    assert story.index('class="bbc-p"') < story.index('data-placement="article_inline"') < story.rindex('class="bbc-p"')
    dialog = story.split('<dialog id="sponsor-dialog"', 1)[1].split('</dialog>', 1)[0]
    assert dialog.count('<button') == 1 and 'aria-label="Close advertisement"' in dialog
    assert 'Continue reading' not in dialog and 'Visit advertiser' not in dialog
    pool = reader.get('/api/placements?slots=header,article_inline,popup').json
    for position in ('header', 'article_inline', 'popup'):
        assert pool[position].count('data-ad-id=') == 2
        assert 'data-priority="2"' in pool[position]
        assert 'ad-nav-dot' not in pool[position]
        assert story.count(f'https://example.org/{position}-') == 1


def test_shortcut_redirects_and_ui_bugfix_guards(client):
    expected_redirects = {
        '/about': '/about-us',
        '/privacy': '/privacy-policy',
        '/terms': '/terms-of-service',
        '/videos': '/category/videos',
    }
    for src, target in expected_redirects.items():
        res = client.get(src, follow_redirects=False)
        assert res.status_code == 301, f"{src} returned {res.status_code}"
        assert res.headers['Location'].endswith(target)

    # Verify static UI/player bugfix invariants remain intact
    from pathlib import Path
    repo = Path(__file__).resolve().parent.parent
    player_js = (repo / 'app/static/js/player.js').read_text(encoding='utf-8')
    edition_css = (repo / 'app/static/css/edition.css').read_text(encoding='utf-8')
    theme_css = (repo / 'app/static/css/psg-theme.css').read_text(encoding='utf-8')

    # Sticky mini-player immediately refreshes elapsed/total when shown
    sync_fn = player_js.split('function syncStickyVisibility()', 1)[1].split('function updateProgressUI', 1)[0]
    assert 'updateProgressUI();' in sync_fn
    # Dynamically appended podcast episode thumbnails include descriptive alt text
    assert "image.alt = item.title || 'Podcast episode cover';" in player_js
    # Mobile hero uses container-matched width instead of 100vw scrollbar overflow
    assert 'margin-inline:calc(50% - 50vw);width:100vw' not in edition_css
    assert 'margin-inline:-1rem;width:calc(100% + 2rem)' in edition_css
    # Desktop topic pills and audio desks wrap cleanly instead of clipping mid-word
    assert '.ed-topics-list { flex-wrap: wrap; }' in edition_css
    assert '.bbc-audio-desks-inner {flex-wrap:wrap;overflow-x:visible' in edition_css
    # Advertisement label centers above centered ad creatives
    ad_label_rule = theme_css.split('.bbc-ad-label-row {', 1)[1].split('}', 1)[0]
    assert 'justify-content: center;' in ad_label_rule



def test_whatsapp_card(client, monkeypatch):
    from app.utils import og_image
    photo = Image.effect_noise((1200, 630), 100).convert('RGB')
    monkeypatch.setattr(og_image, '_fetch_photo', lambda _: photo)
    response = client.get('/og/site.jpg?style=horizon')
    assert response.mimetype == 'image/jpeg'
    assert len(response.data) <= 280_000
    with Image.open(io.BytesIO(response.data)) as im:
        assert im.format == 'JPEG' and im.size == (1200, 630)
        im.verify()
    assert b'/og/site.jpg' in client.get('/').data


def test_homepage_imole_logo_og_card(client):
    home_html = client.get('/').get_data(as_text=True)
    assert home_html.count('property="og:image"') == 1
    assert '/og/site.jpg?v=6' in home_html

    response = client.get('/og/site.jpg?v=6')
    assert response.status_code == 200
    assert response.mimetype == 'image/jpeg'
    assert len(response.data) <= 80_000
    with Image.open(io.BytesIO(response.data)) as im:
        assert im.format == 'JPEG' and im.size == (1200, 630)
        # Crimson studio background, light lettering on the left, candle crest at right.
        r, g, b = im.getpixel((20, 20))
        assert r > g + 20 and r > b and max(r, g, b) < 80
        assert im.crop((45, 160, 610, 370)).convert('L').getextrema()[1] > 235
        center = im.crop((740, 130, 1110, 500)).convert('RGB')
        extrema = center.getextrema()
        assert extrema[0][1] > 220 and extrema[1][1] > 200


def test_passwordless_only_login_and_ad_video_blocking(client):
    from app.utils.ai_newsroom import (
        _clean_candidate_video_url,
        _extract_editorial_video,
        _verify_playable_editorial_video,
    )

    # 1. Login screen must be 100% passwordless (Email OTP + Google only; no staff password form)
    login_html = client.get('/auth/login').get_data(as_text=True)
    assert 'Staff &amp; Admin password sign in' not in login_html
    assert 'name="password"' not in login_html
    assert 'staff-password' not in login_html
    assert client.post('/auth/login', data={'email': 'editor@example.org', 'password': 'x'}).status_code == 405

    # 2. Desk AI must reject advert videos, linked video ads, and unrelated WordPress upload MP4s
    ad_url = 'https://247ureports.com/wp-content/uploads/2026/06/Artist-Flavour-COSMO-Rollon-ADs.mp4'
    assert _clean_candidate_video_url(ad_url) == ''
    ok, _ = _verify_playable_editorial_video(
        ad_url,
        article_title='First Bank renews Olusegun Alebiosun as managing director',
        check_network=False,
    )
    assert ok is False

    # Unrelated WordPress self-hosted MP4 without "ADs" in name must also be rejected
    unrelated_wp = 'https://247ureports.com/wp-content/uploads/2026/06/Cosmo-Body-Spray-Campaign.mp4'
    ok2, _ = _verify_playable_editorial_video(
        unrelated_wp,
        article_title='First Bank renews Olusegun Alebiosun as managing director',
        check_network=False,
    )
    assert ok2 is False

    # Linked <a href><video> and ad-container videos must be stripped during extraction
    ad_html = (
        '<article>'
        '<div class="ad-banner"><video src="https://example.org/wp-content/uploads/first-bank-clip.mp4"></video></div>'
        '<a href="https://sponsor.example.com"><video src="https://example.org/wp-content/uploads/first-bank-promo.mp4"></video></a>'
        '<video autoplay loop muted src="https://example.org/wp-content/uploads/first-bank-loop.mp4"></video>'
        '</article>'
    )
    assert _extract_editorial_video(
        ad_html, ad_html, 'https://example.org/news',
        article_title='First Bank renews Olusegun Alebiosun', verify_playable=False,
    ) == ''

    # Genuine broadcast CDN MP4 must still pass structural verification
    dw_url = 'https://tvdownloaddw-a.akamaihd.net/vps/webvideos/ENG/2026/DWVG/DWVGENG261208_MerzNew_01SMW_AVC_1920x1080.mp4'
    assert _clean_candidate_video_url(dw_url) == dw_url
    ok3, _ = _verify_playable_editorial_video(
        dw_url, article_title='AfD remigration plans in Saxony-Anhalt', check_network=False,
    )
    assert ok3 is True


