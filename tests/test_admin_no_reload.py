import os
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app import create_app
from app.extensions import db
from app.models.article import Article
from app.models.auth_otp import NewsletterSubscriber
from app.models.category import Category
from app.models.comment import Comment
from app.models.user import User


REPO_ROOT = Path(__file__).resolve().parent.parent
ADMIN_TEMPLATES_DIR = REPO_ROOT / 'app' / 'templates' / 'admin'
STUDIO_JS = REPO_ROOT / 'app' / 'static' / 'js' / 'studio.js'
STUDIO_CSS = REPO_ROOT / 'app' / 'static' / 'css' / 'studio.css'


@pytest.fixture
def admin_app(tmp_path, monkeypatch):
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{tmp_path}/admin_no_reload.db')
    monkeypatch.delenv('R2_ACCESS_KEY_ID', raising=False)
    monkeypatch.delenv('R2_SECRET_ACCESS_KEY', raising=False)
    monkeypatch.delenv('R2_BUCKET_NAME', raising=False)

    application = create_app('development')
    application.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        SQLALCHEMY_DATABASE_URI=f'sqlite:///{tmp_path}/admin_no_reload.db',
        UPLOAD_FOLDER=str(tmp_path / 'uploads'),
    )
    os.makedirs(application.config['UPLOAD_FOLDER'], exist_ok=True)

    with application.app_context():
        db.create_all()
        admin = User(
            email='chief@psgglobalmedia.com',
            name='Chief Editor',
            role='superadmin',
            is_active=True,
            email_verified=True,
        )
        admin.set_password('StrongPass123!')
        editor = User(
            email='desk@psgglobalmedia.com',
            name='Desk Editor',
            role='editor',
            is_active=True,
            email_verified=True,
        )
        editor.set_password('StrongPass123!')
        cat_news = Category(name='News', slug='news', description='Top news', color='#000000', sort_order=1)
        cat_biz = Category(name='Business', slug='business', description='Markets', color='#111111', sort_order=2)
        db.session.add_all([admin, editor, cat_news, cat_biz])
        db.session.flush()

        draft = Article(
            title='Draft Story For Async Deletion Test',
            subtitle='Testing reload-free workflow.',
            content_type='news',
            content_blocks=[{'type': 'paragraph', 'content': 'Body text for reload-free test.'}],
            status='draft',
            author_id=admin.id,
            category_id=cat_news.id,
        )
        draft.update_searchable_text()

        live = Article(
            title='Published Story For Async Filter Test',
            subtitle='Live story.',
            content_type='news',
            content_blocks=[{'type': 'paragraph', 'content': 'Published body text.'}],
            status='published',
            published_at=datetime.now(timezone.utc),
            author_id=admin.id,
            category_id=cat_biz.id,
        )
        live.update_searchable_text()
        db.session.add_all([draft, live])
        db.session.flush()

        cmt = Comment(article_id=live.id, user_id=editor.id, body='Pending reader note', is_approved=False)
        sub = NewsletterSubscriber(email='reader@example.com', first_name='Reader', is_active=True, source='popup')
        db.session.add_all([cmt, sub])
        db.session.commit()

    yield application


@pytest.fixture
def auth_client(admin_app):
    client = admin_app.test_client()
    with admin_app.app_context():
        admin = User.query.filter_by(email='chief@psgglobalmedia.com').first()
        admin_id = str(admin.id)
    with client.session_transaction() as sess:
        sess['_user_id'] = admin_id
        sess['_fresh'] = True
    return client


def test_zero_reload_or_raw_submit_or_native_confirm_in_admin_templates():
    """No admin template may invoke location.reload(), raw .submit(), or native confirm()."""
    for path in sorted(ADMIN_TEMPLATES_DIR.glob('*.html')):
        src = path.read_text(encoding='utf-8')
        assert 'location.reload(' not in src, f'{path.name} still calls location.reload()'
        assert not re.search(r'\.submit\s*\(', src), f'{path.name} still calls raw .submit()'
        assert not re.search(r'\bconfirm\s*\(', src), f'{path.name} still calls native confirm()'


def test_studio_async_engine_assets_present_and_versioned(auth_client):
    js = STUDIO_JS.read_text(encoding='utf-8')
    css = STUDIO_CSS.read_text(encoding='utf-8')
    for token in (
        'window.psgAdminConfirm',
        'window.psgAdminSubmit',
        'window.psgAdminRefresh',
        'X-PSG-Admin-Async',
        'X-PSG-Return-Url',
        'psg:admin-swapped',
        'data-auto-submit',
    ):
        assert token in js, f'Missing {token} in studio.js'
    for selector in ('.nr-async-bar', '.nr-row-removing', 'dialog.nr-confirm-dialog'):
        assert selector in css, f'Missing {selector} in studio.css'

    resp = auth_client.get('/admin/articles')
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'studio.js?v=8' in html
    assert 'studio.css?v=6' in html
    assert 'id="nr-async-bar"' in html
    assert 'data-async-zone="topbar-actions"' in html


def test_safe_admin_back_preserves_filters_and_blocks_open_redirects(auth_client, admin_app):
    with admin_app.app_context():
        draft_id = Article.query.filter_by(status='draft').first().id
        live_id = Article.query.filter_by(status='published').first().id

    # Same-section return URL preserves active tab & search filter
    res = auth_client.post(
        f'/admin/articles/{draft_id}/publish',
        headers={'X-PSG-Admin-Async': '1', 'X-PSG-Return-Url': '/admin/articles?status=draft&search=Async'},
    )
    assert res.status_code == 302
    assert res.headers['Location'].endswith('/admin/articles?status=draft&search=Async')

    # External or cross-section URLs are rejected and fall back safely to /admin/articles
    res_ext = auth_client.post(
        f'/admin/articles/{live_id}/unpublish',
        headers={'X-PSG-Admin-Async': '1', 'X-PSG-Return-Url': 'https://evil.example/phish'},
    )
    assert res_ext.status_code == 302
    assert res_ext.headers['Location'].endswith('/admin/articles')

    res_cross = auth_client.post(
        f'/admin/articles/{live_id}/delete',
        headers={'X-PSG-Admin-Async': '1', 'X-PSG-Return-Url': '/admin/settings?foo=bar'},
    )
    assert res_cross.status_code == 302
    assert res_cross.headers['Location'].endswith('/admin/articles')


def test_clamped_pagination_recovers_after_deleting_last_page_item(auth_client):
    resp = auth_client.get('/admin/articles?page=99')
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'Draft Story For Async Deletion Test' in html


def test_async_editor_publish_stays_in_editor_while_normal_publish_redirects(auth_client, admin_app):
    # Async publish from /admin/articles/new keeps user in the editor with zero full reload
    res_async = auth_client.post(
        '/admin/articles/new',
        data={
            'title': 'Async Published Story In Place',
            'subtitle': 'Stays in editor',
            'content_type': 'news',
            'content_json': '[{"type":"paragraph","content":"Report body."}]',
            'action': 'publish',
        },
        headers={'X-PSG-Admin-Async': '1'},
    )
    assert res_async.status_code == 302
    assert re.search(r'/admin/articles/\d+/edit$', res_async.headers['Location'])

    # Standard (non-async) publish keeps legacy redirect to /admin/articles for compatibility
    res_std = auth_client.post(
        '/admin/articles/new',
        data={
            'title': 'Standard Published Story',
            'subtitle': 'Legacy redirect',
            'content_type': 'news',
            'content_json': '[{"type":"paragraph","content":"Report body."}]',
            'action': 'publish',
        },
    )
    assert res_std.status_code == 302
    assert res_std.headers['Location'].endswith('/admin/articles')


def test_users_search_and_async_comment_subscriber_return_urls(auth_client, admin_app):
    # users() passes search back to template cleanly
    u_resp = auth_client.get('/admin/users?search=Desk')
    assert u_resp.status_code == 200
    assert 'value="Desk"' in u_resp.get_data(as_text=True)

    with admin_app.app_context():
        cmt_id = Comment.query.first().id
        sub_id = NewsletterSubscriber.query.first().id

    c_res = auth_client.post(
        f'/admin/comments/{cmt_id}/approve',
        headers={'X-PSG-Admin-Async': '1', 'X-PSG-Return-Url': '/admin/comments?status=pending'},
    )
    assert c_res.status_code == 302
    assert c_res.headers['Location'].endswith('/admin/comments?status=pending')

    s_res = auth_client.post(
        f'/admin/subscribers/{sub_id}/toggle',
        headers={'X-PSG-Admin-Async': '1', 'X-PSG-Return-Url': '/admin/subscribers?status=active'},
    )
    assert s_res.status_code == 302
    assert s_res.headers['Location'].endswith('/admin/subscribers?status=active')
