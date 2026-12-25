import os
from datetime import datetime, timezone

import pytest

from app import create_app
from app.extensions import db
from app.models.article import Article
from app.models.category import Category
from app.models.user import User


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{tmp_path}/audio_studio.db')
    monkeypatch.delenv('R2_ACCESS_KEY_ID', raising=False)
    monkeypatch.delenv('R2_SECRET_ACCESS_KEY', raising=False)
    monkeypatch.delenv('R2_BUCKET_NAME', raising=False)

    application = create_app('development')
    application.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        SQLALCHEMY_DATABASE_URI=f'sqlite:///{tmp_path}/audio_studio.db',
        UPLOAD_FOLDER=str(tmp_path / 'uploads'),
    )
    os.makedirs(application.config['UPLOAD_FOLDER'], exist_ok=True)

    with application.app_context():
        db.create_all()
        admin = User(
            email='editor@psgglobalmedia.com.ng',
            name='PSG Editor',
            role='admin',
            is_active=True,
            email_verified=True,
        )
        admin.set_password('StrongPass123!')
        cat_news = Category(name='News', slug='news', description='Top news', color='#000000', sort_order=1)
        cat_biz = Category(name='Business', slug='business', description='Business', color='#000000', sort_order=2)
        db.session.add_all([admin, cat_news, cat_biz])
        db.session.flush()

        art = Article(
            title='CBN unveils ₦500bn liquidity plan for Nigerian lenders',
            subtitle='Regulators aim to boost market confidence across Lagos and Abuja.',
            slug='cbn-unveils-500bn-liquidity-plan',
            content_type='news',
            content_blocks=[
                {'type': 'paragraph', 'content': 'The CBN announced a ₦500bn support window alongside $2.4m in technical grants.'},
                {'type': 'heading', 'content': 'What banks expect next'},
                {'type': 'quote', 'text': 'Liquidity stability remains our top priority.', 'attribution': 'Ada Okafor'},
                {'type': 'paragraph', 'content': '<em>Reporting compiled and adapted by PSG Global Media Newsroom from BBC News.</em>'},
            ],
            status='published',
            is_featured=True,
            author_id=admin.id,
            category_id=cat_biz.id,
            published_at=datetime.now(timezone.utc),
        )
        art.update_searchable_text()
        db.session.add(art)
        db.session.commit()

    yield application


@pytest.fixture
def client(app):
    return app.test_client()


def test_broadcast_script_pronunciation_and_credit_stripping(app):
    from app.utils.audio_narrator import build_article_narration_script, format_duration, prepare_broadcast_text

    with app.app_context():
        art = Article.query.first()
        script = build_article_narration_script(art, mode='full')
        # Crisp broadcast acronyms WITHOUT slow dotted pauses!
        assert 'CBN' in script and 'C. B. N.' not in script
        assert '500 billion naira' in script
        assert '2.4 million dollars' in script
        assert 'Ada Okafor said: Liquidity stability remains our top priority.' in script
        assert 'Reporting compiled and adapted' not in script
        assert format_duration(165) == '2:45'
        assert format_duration(45) == '0:45'
        # Collapses any dotted acronyms cleanly
        crisp = prepare_broadcast_text('P. S. G. Global Media covers A. I. and U. K. markets.')
        assert 'PSG' in crisp and 'AI' in crisp and 'UK' in crisp
        assert 'P. S. G.' not in crisp and 'A. I.' not in crisp


def test_audio_api_synthesizes_and_caches_two_host_podcast_and_roundup(client, app, monkeypatch):
    from types import SimpleNamespace
    from app.utils import audio_narrator as narrator

    synth_calls = []

    def fake_dialogue(article, duo, mode='full'):
        return [
            {'speaker': 'A', 'text': "Hey everyone, welcome back to PSG Global Media. I'm Maya here with Liam."},
            {'speaker': 'B', 'text': 'This five hundred billion naira window targets commercial lenders.'},
            {'speaker': 'A', 'text': 'People online are debating how quickly businesses feel the relief.'},
            {'speaker': 'B', 'text': 'Analysts expect calmer market conditions within weeks.'},
        ]

    def fake_roundup(articles, duo, desk_label=''):
        return [
            {'speaker': 'A', 'text': "Welcome to the PSG Daily Newsroom Podcast. I'm Maya alongside Liam."},
            {'speaker': 'B', 'text': 'Huge stories to discuss today across Nigeria and the global economy.'},
            {'speaker': 'A', 'text': 'First up is the Central Bank liquidity move everyone on social media is debating.'},
            {'speaker': 'B', 'text': 'Right, and head over to the Audio section on PSG Global Media for more episodes.'},
        ]

    def fake_synth_podcast(turns, duo):
        synth_calls.append((duo['hosts_label'], len(turns)))
        return b'ID3' + (b'\x00' * 18000), 178.4

    monkeypatch.setattr(narrator, 'generate_podcast_dialogue', fake_dialogue)
    monkeypatch.setattr(narrator, 'generate_daily_roundup_dialogue', fake_roundup)
    monkeypatch.setattr(narrator, 'synthesize_podcast_mp3', fake_synth_podcast)

    # Pronunciation rules normalize all-caps Nigerian agencies into natural spoken words
    spoken = narrator.prepare_broadcast_text('LASEMA responded at FESTAC near NIPCO with N20 billion relief.')
    assert 'Lasema' in spoken and 'Festac' in spoken and 'Nipco' in spoken and '20 billion naira' in spoken

    with app.app_context():
        art = Article.query.first()
        # Strictly two voices across the entire site: Maya HD (en-US-AvaMultilingualNeural) + 1 male co-host
        duo = narrator.select_podcast_duo(art)
        assert duo['A']['name'] == 'Maya'
        assert duo['A']['voice'] == 'en-US-AvaMultilingualNeural'
        assert duo['hosts_label'] == 'Maya & Liam'
        assert 'en-NG-' not in duo['A']['voice'] and 'en-NG-' not in duo['B']['voice']
        # Even UK/Premier League stories keep the exact same 2-voice signature duo (no rotating to Clara/Emma)
        uk_art = SimpleNamespace(id=5, title='Premier League: Arsenal beat Chelsea in London', subtitle='', ai_summary='', category=None)
        uk_duo = narrator.select_podcast_duo(uk_art)
        assert uk_duo['A']['voice'] == 'en-US-AvaMultilingualNeural'
        assert uk_duo['B']['voice'] == duo['B']['voice']

    # 1. Single-story deep-dive podcast synthesizes & caches
    r1 = client.get('/api/audio/article/cbn-unveils-500bn-liquidity-plan')
    assert r1.status_code == 200
    d1 = r1.json
    assert d1['ok'] is True
    assert d1['cached'] is False
    assert d1['format'] == 'podcast'
    assert d1['hosts'] == 'Maya & Liam'
    assert d1['audio_url'].startswith('/uploads/audio/podcast/')
    assert d1['duration_label'] == '2:58'
    assert len(synth_calls) == 1

    # Second call serves from cache with ZERO re-synthesis
    r2 = client.get('/api/audio/article/cbn-unveils-500bn-liquidity-plan')
    assert r2.status_code == 200
    assert r2.json['cached'] is True
    assert len(synth_calls) == 1

    # 2. Multi-story Daily Newsroom Roundup Show endpoint synthesizes & caches
    rr1 = client.get('/api/audio/roundup')
    assert rr1.status_code == 200
    rd1 = rr1.json
    assert rd1['ok'] is True
    assert rd1['format'] == 'podcast'
    assert rd1['mode'] == 'roundup'
    assert rd1['hosts'] == 'Maya & Liam'
    assert rd1['stories_covered'] == 1
    assert rd1['cached'] is False
    assert len(synth_calls) == 2

    rr2 = client.get('/api/audio/roundup')
    assert rr2.status_code == 200
    assert rr2.json['cached'] is True
    assert len(synth_calls) == 2

    # 3. Audio briefing endpoint
    brief = client.get('/api/audio/briefing?category=business').json
    assert brief['ok'] is True
    assert brief['count'] == 1
    assert brief['tracks'][0]['duration_label']


def test_bbc_podcast_ui_is_clean_minimal_with_roundup_on_home_and_zero_clutter(client):
    home_html = client.get('/').get_data(as_text=True)
    assert 'data-roundup="1"' in home_html
    assert 'Imole Daily Newsroom Podcast' in home_html
    # Homepage podcast player MUST NOT display a single news article headline link
    assert 'class="voice-title"' not in home_html
    # 'Live' badge removed across entire public website
    assert 'ed-live-tag' not in home_html
    assert 'bbc-live-link' not in home_html
    assert 'bbc-live-ring' not in home_html

    for path in ('/', '/audio', '/article/cbn-unveils-500bn-liquidity-plan'):
        res = client.get(path)
        assert res.status_code == 200
        html = res.get_data(as_text=True)
        assert 'voice-total' in html
        assert 'data-seek="-15"' in html
        assert 'data-seek="15"' in html
        assert 'Two-host discussion' not in html
        assert 'voice-credit' not in html
        assert 'AI presenters' not in html
        assert 'voice-select' not in html
        assert '1 / 1' not in html
        assert '1 / 5' not in html
        assert 'Reporting compiled and adapted' not in html
        assert 'ed-live-tag' not in html
        assert 'bbc-live-ring' not in html

    audio_html = client.get('/audio').get_data(as_text=True)
    assert 'data-roundup="1"' in audio_html
    assert 'data-track="0"' in audio_html
    assert ('Play Daily Show' in audio_html) or ('Daily Newsroom Show' in audio_html) or ('Daily news roundup' in audio_html)
    assert '>All<' in audio_html
