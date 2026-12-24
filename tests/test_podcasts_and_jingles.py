"""Tests for Original Audio/Video Podcasts and Mid-Roll Audio Ad Jingles (Upload & AI Generator)."""
import io
from datetime import datetime, timezone
from unittest.mock import patch

import pytest


@pytest.fixture()
def app(tmp_path, monkeypatch):
    db_file = tmp_path / 'test_psg_podcasts.db'
    upload_dir = tmp_path / 'uploads'
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{db_file}')
    monkeypatch.setenv('SECRET_KEY', 'test-secret-psg-pod')
    monkeypatch.setenv('R2_ACCESS_KEY_ID', '')
    monkeypatch.setenv('R2_SECRET_ACCESS_KEY', '')
    monkeypatch.setenv('R2_BUCKET_NAME', '')

    from app import create_app
    from app.extensions import db
    from app.models.article import Article
    from app.models.category import Category
    from app.models.user import User

    flask_app = create_app('development')
    flask_app.config['TESTING'] = True
    flask_app.config['WTF_CSRF_ENABLED'] = False
    flask_app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_file}'
    flask_app.config['UPLOAD_FOLDER'] = str(upload_dir)

    with flask_app.app_context():
        db.drop_all()
        db.create_all()

        admin = User(email='admin@psgglobalmedia.com.ng', name='PSG Editor', role='admin', is_active=True, email_verified=True)
        admin.set_password('AdminPass123!')
        cat = Category(name='Business', slug='business', description='Markets', color='#111111', is_active=True)
        db.session.add_all([admin, cat])
        db.session.commit()

        art = Article(
            title='Central Bank Launches Instant Settlement Upgrade',
            slug='cbn-instant-settlement-upgrade',
            subtitle='Banks prepare for faster regional clearing.',
            content_type='news',
            content_blocks=[
                {'type': 'paragraph', 'content': 'The Central Bank announced a sweeping settlement upgrade designed to speed up cross-border transfers and cut fees for Nigerian businesses.'},
                {'type': 'paragraph', 'content': 'Industry executives welcomed the move, noting that real-time clearing will boost trade volumes across West Africa.'},
            ],
            status='published',
            published_at=datetime.now(timezone.utc),
            author_id=admin.id,
            category_id=cat.id,
        )
        db.session.add(art)
        db.session.commit()

    return flask_app


def _login_admin(client):
    from app.models.user import User
    with client.application.app_context():
        admin = User.query.filter_by(email='admin@psgglobalmedia.com.ng').first()
        uid = str(admin.id)
    with client.session_transaction() as sess:
        sess['_user_id'] = uid
        sess['_fresh'] = True


def _make_valid_test_mp3(duration_sec: float = 1.2) -> bytes:
    """Synthesize a real short stereo MP3 using our own broadcast chime + lameenc."""
    from app.utils.audio_jingles import synthesize_broadcast_chime_pcm
    import lameenc

    pcm = synthesize_broadcast_chime_pcm(ascending=True) * 3
    enc = lameenc.Encoder()
    enc.set_bit_rate(64)
    enc.set_in_sample_rate(24000)
    enc.set_channels(2)
    enc.set_quality(7)
    return bytes(enc.encode(pcm) + enc.flush())


def test_original_audio_and_video_podcasts_end_to_end(app):
    client = app.test_client()
    _login_admin(client)

    # Admin Studio renders cleanly
    r_studio = client.get('/admin/podcasts')
    assert r_studio.status_code == 200
    assert 'Original Audio &amp; Video Podcasts' in r_studio.get_data(as_text=True)
    assert 'Mid-Roll Audio Ad Jingles' in r_studio.get_data(as_text=True)

    # Upload an audio podcast file via server fallback
    sample_mp3 = _make_valid_test_mp3()
    r_up = client.post(
        '/admin/podcasts/upload-file',
        data={'kind': 'audio', 'file': (io.BytesIO(sample_mp3), 'studio-show.mp3')},
        content_type='multipart/form-data',
    )
    assert r_up.status_code == 200
    up_j = r_up.get_json()
    assert up_j['ok'] is True
    assert up_j['url'].startswith('/uploads/')
    assert up_j['duration_seconds'] > 0.5

    # Save Original Audio Podcast linked to article #1
    r_ep1 = client.post('/admin/podcasts/episodes/save', json={
        'title': 'PSG Weekly Business Roundtable',
        'show_name': 'PSG Originals',
        'host_names': 'Ada & Tunde',
        'media_type': 'audio',
        'media_url': up_j['url'],
        'duration_seconds': 640,
        'article_id': 1,
        'status': 'published',
        'is_featured': '1',
    })
    assert r_ep1.status_code == 200
    ep1 = r_ep1.get_json()['episode']
    assert ep1['media_type'] == 'audio'
    assert ep1['slug'] == 'psg-weekly-business-roundtable'

    # Save Original Video Podcast with YouTube URL normalization
    r_ep2 = client.post('/admin/podcasts/episodes/save', json={
        'title': 'Inside Lagos Markets Video Special',
        'media_type': 'video',
        'media_url': 'https://youtu.be/dQw4w9WgXcQ',
        'status': 'published',
    })
    assert r_ep2.status_code == 200
    ep2 = r_ep2.get_json()['episode']
    assert ep2['media_type'] == 'video'
    assert 'youtube-nocookie.com/embed/dQw4w9WgXcQ' in ep2['embed_url']

    # Save Original Direct-Uploaded Video Podcast (MP4)
    r_ep3 = client.post('/admin/podcasts/episodes/save', json={
        'title': 'Studio Newsroom Video Briefing',
        'media_type': 'video',
        'media_url': 'https://cdn.example.com/studio-briefing.mp4',
        'status': 'published',
    })
    assert r_ep3.status_code == 200
    ep3 = r_ep3.get_json()['episode']

    # Public /audio hub shows BOTH Original Audio & Video Podcasts with custom Studio UI (no raw <audio controls>)
    r_hub = client.get('/audio')
    assert r_hub.status_code == 200
    hub_html = r_hub.get_data(as_text=True)
    assert 'Original Audio &amp; Video Podcasts' in hub_html
    assert 'PSG Weekly Business Roundtable' in hub_html
    assert 'Inside Lagos Markets Video Special' in hub_html
    assert 'Studio Newsroom Video Briefing' in hub_html
    assert 'data-orig-audio-btn' in hub_html
    assert 'orig-pod-watchbtn' in hub_html
    assert 'player.js' in hub_html
    assert '<audio controls' not in hub_html
    assert '<video controls' not in hub_html

    # Standalone /podcast/<slug> renders custom 96-bar waveform deck for audio (no raw <audio controls>)
    r_pd_aud = client.get(f"/podcast/{ep1['slug']}")
    assert r_pd_aud.status_code == 200
    pd_aud_html = r_pd_aud.get_data(as_text=True)
    assert 'data-direct-audio' in pd_aud_html
    assert 'voice-waveform' in pd_aud_html
    assert 'player.js' in pd_aud_html
    assert '<audio controls' not in pd_aud_html

    # Standalone /podcast/<slug> renders custom YouTube facade for embedded video
    r_pd = client.get(f"/podcast/{ep2['slug']}")
    assert r_pd.status_code == 200
    pd_yt_html = r_pd.get_data(as_text=True)
    assert 'youtube-nocookie.com/embed/dQw4w9WgXcQ' in pd_yt_html
    assert 'data-studio-video' in pd_yt_html
    assert 'player.js' in pd_yt_html
    assert '<video controls' not in pd_yt_html

    # Standalone /podcast/<slug> renders custom Broadcast Video Theater for direct MP4
    r_pd_mp4 = client.get(f"/podcast/{ep3['slug']}")
    assert r_pd_mp4.status_code == 200
    pd_mp4_html = r_pd_mp4.get_data(as_text=True)
    assert 'data-studio-video' in pd_mp4_html
    assert 'studio-vid-controls' in pd_mp4_html
    assert 'player.js' in pd_mp4_html
    assert '<video controls' not in pd_mp4_html

    # Linked article embeds the newsroom's original podcast with custom waveform deck (no raw <audio controls>)
    r_art = client.get('/article/cbn-instant-settlement-upgrade')
    assert r_art.status_code == 200
    art_html = r_art.get_data(as_text=True)
    assert 'PSG Weekly Business Roundtable' in art_html
    assert 'Original Podcast' in art_html
    assert 'data-direct-audio' in art_html
    assert '<audio controls' not in art_html

    # Public JSON feed & play counter
    r_api = client.get('/api/podcasts')
    assert r_api.status_code == 200
    assert r_api.get_json()['count'] == 3

    r_play = client.post(f"/api/podcasts/{ep1['id']}/play")
    assert r_play.status_code == 204


def test_jingle_upload_ai_generation_and_midroll_blending(app):
    from app.utils.audio_jingles import (
        build_midroll_break_turns,
        decode_audio_to_studio_pcm,
        pick_midroll_jingle,
        synthesize_broadcast_chime_pcm,
        synthesize_music_bed_pcm,
    )
    from app.utils.audio_narrator import _master_podcast_stereo_mp3, select_podcast_duo

    client = app.test_client()
    _login_admin(client)

    # 1. Verify synthesized studio chime & music bed produce real stereo PCM
    chime_in = synthesize_broadcast_chime_pcm(ascending=True)
    bed = synthesize_music_bed_pcm(3.0, style='upbeat_radio')
    assert len(chime_in) > 20000
    assert len(bed) > 100000

    # 2. Verify AI Jingle Generator endpoint (mocking Edge TTS turn with valid stereo MP3)
    sample_mp3 = _make_valid_test_mp3()

    async def _fake_synth_turn(*args, **kwargs):
        return sample_mp3, 1.2

    with patch('app.utils.audio_narrator._synth_one_turn', side_effect=_fake_synth_turn), \
         patch('app.utils.audio_jingles.generate_ai_jingle_script', return_value={
             'turns': [{'speaker': 'A', 'text': 'Fast transfers with Zenith Pay!'}],
             'script_text': 'Fast transfers with Zenith Pay!',
             'lead_in_cue': "Let's take a quick break to hear from Zenith Pay.",
             'return_cue': 'Welcome back to PSG Global Media!',
         }):
        r_gen = client.post('/admin/podcasts/jingles/generate', json={
            'sponsor_name': 'Zenith Pay',
            'brief': 'Zero-fee instant transfers across Nigeria.',
            'cta': 'Download Zenith Pay today.',
            'style_preset': 'upbeat_radio',
            'duration_seconds': 15,
            'music_bed': '1',
        })
        assert r_gen.status_code == 200
        gj = r_gen.get_json()
        assert gj['ok'] is True
        assert gj['audio_url'].startswith('/uploads/')
        assert gj['duration_seconds'] > 1.0

    # 3. Save & activate the AI-generated jingle
    r_save = client.post('/admin/podcasts/jingles/save', json={
        'title': 'Zenith Pay Mid-Roll Spot',
        'sponsor_name': 'Zenith Pay',
        'mode': 'ai_generated',
        'audio_url': gj['audio_url'],
        'duration_seconds': gj['duration_seconds'],
        'script_text': gj['script_text'],
        'lead_in_cue': gj['lead_in_cue'],
        'return_cue': gj['return_cue'],
        'placement': 'both',
        'is_active': '1',
    })
    assert r_save.status_code == 200
    saved_j = r_save.get_json()['jingle']
    assert saved_j['is_active'] is True

    # 4. Verify mid-roll picker + seamless stereo mastering blend with presenter cues
    with app.app_context():
        picked = pick_midroll_jingle(placement='article', category_slug='business', seed_key='art:1')
        assert picked is not None
        assert picked['sponsor_name'] == 'Zenith Pay'

        duo = select_podcast_duo()
        lead_t, ret_t = build_midroll_break_turns(picked, duo, site_name='PSG Global Media', break_speaker='A')
        assert 'Zenith Pay' in lead_t['text']
        assert lead_t.get('_jingle_lead_in') is True
        assert ret_t.get('_jingle_return') is True

        jingle_pcm, j_dur = decode_audio_to_studio_pcm(sample_mp3)
        assert j_dur > 0.5

        base_turns = [
            {'speaker': 'A', 'text': 'Opening line one.'},
            {'speaker': 'B', 'text': 'Opening line two.'},
            {'speaker': 'A', 'text': 'Middle discussion.'},
            lead_t,
            ret_t,
            {'speaker': 'B', 'text': 'Closing takeaway.'},
        ]
        chunks = [sample_mp3 for _ in base_turns]
        no_ad = _master_podcast_stereo_mp3(chunks, base_turns, intro_boundary_idx=1)
        with_ad = _master_podcast_stereo_mp3(
            chunks, base_turns, intro_boundary_idx=1, midroll_insert={'after_idx': 3, 'pcm': jingle_pcm}
        )
        assert no_ad is not None and with_ad is not None
        assert with_ad[1] > no_ad[1] + 1.0  # Blended mid-roll adds chime + jingle + return chime cleanly!


def test_jingle_regression_guards_cache_signature_r2_read_and_csrf(app):
    """Guard against every bug that caused missing jingles, cache-busting storms, or play-beacon 400s."""
    from app.extensions import db
    from app.models.podcast import AudioJingle, PodcastEpisode
    from app.utils.audio_jingles import (
        fetch_jingle_pcm_cached,
        record_jingle_play,
    )
    from app.utils.audio_narrator import _master_podcast_stereo_mp3, _synthesize_with_optional_jingle, select_podcast_duo
    from app.utils.r2_helper import read_bytes_from_r2
    from app.utils.ttl_cache import ttl_get, ttl_invalidate

    sample_mp3 = _make_valid_test_mp3()

    with app.app_context():
        # 1. read_bytes_from_r2 extracts R2 object key from both bare keys and pub-*.r2.dev URLs
        class _FakeBody:
            def read(self, _n=None):
                return sample_mp3

        captured_keys = []

        class _FakeS3:
            def get_object(self, Bucket, Key):
                captured_keys.append((Bucket, Key))
                return {'Body': _FakeBody()}

        app.config['R2_BUCKET_NAME'] = 'psg-media'
        app.config['R2_PUBLIC_URL'] = 'https://pub-59019f0f01a246c89cab816f7e848c58.r2.dev'
        with patch('app.utils.r2_helper.is_r2_configured', return_value=True), \
             patch('app.utils.r2_helper.get_r2_client', return_value=_FakeS3()):
            assert read_bytes_from_r2('podcasts/jingles/2026/12/opay.mp3') == sample_mp3
            assert read_bytes_from_r2(
                'https://pub-59019f0f01a246c89cab816f7e848c58.r2.dev/podcasts/jingles/2026/12/opay.mp3'
            ) == sample_mp3
        assert captured_keys == [
            ('psg-media', 'podcasts/jingles/2026/12/opay.mp3'),
            ('psg-media', 'podcasts/jingles/2026/12/opay.mp3'),
        ]

        j = AudioJingle(
            title='OPay Spot',
            sponsor_name='OPay',
            mode='ai_generated',
            audio_url='https://pub-59019f0f01a246c89cab816f7e848c58.r2.dev/podcasts/jingles/2026/12/opay.mp3',
            storage_key='podcasts/jingles/2026/12/opay.mp3',
            placement='both',
            is_active=True,
        )
        ep = PodcastEpisode(
            title='Test Original Show',
            slug='test-original-show',
            media_type='audio',
            media_url='/uploads/podcasts/test.mp3',
            status='published',
        )
        db.session.add_all([j, ep])
        db.session.commit()
        jid, epid = j.id, ep.id

        # 2. record_jingle_play() increments play_count WITHOUT mutating cache_signature() or updated_at
        sig_before = j.cache_signature()
        updated_before = j.updated_at
        record_jingle_play(jid)
        db.session.expire_all()
        j_after = db.session.get(AudioJingle, jid)
        assert j_after.play_count == 1
        assert j_after.cache_signature() == sig_before
        assert j_after.updated_at == updated_before

        # 3. X-Audio-Prefetch: 1 skips play_count increment
        with app.test_request_context('/api/audio/roundup', headers={'X-Audio-Prefetch': '1'}):
            record_jingle_play(jid)
        db.session.expire_all()
        assert db.session.get(AudioJingle, jid).play_count == 1

        # 4. Direct raw_bytes_override decodes cleanly & failed fetch is NEVER negatively cached
        j_snap = {'id': jid, 'sig': 'test-fail-sig', 'audio_url': 'https://invalid.example.test/fail.mp3', 'storage_key': ''}
        ttl_invalidate('jingle_pcm_v3:test-fail-sig')
        with patch('urllib.request.urlopen', side_effect=OSError('403 forbidden')):
            pcm_fail = fetch_jingle_pcm_cached(j_snap)
        assert pcm_fail == b''
        assert ttl_get('jingle_pcm_v3:test-fail-sig') is None  # Must NOT poison cache!

        pcm_ok = fetch_jingle_pcm_cached(j_snap, raw_bytes_override=sample_mp3)
        assert len(pcm_ok) > 10000

        # 5. _master_podcast_stereo_mp3 records exact _jingle_span timestamps on turns[0]
        mid_info = {'after_idx': 2, 'pcm': pcm_ok}
        turns = [
            {'speaker': 'A', 'text': 'One.'},
            {'speaker': 'B', 'text': 'Two.'},
            {'speaker': 'A', 'text': 'Lead in.', '_jingle_lead_in': True},
            {'speaker': 'B', 'text': 'Return.', '_jingle_return': True},
            {'speaker': 'A', 'text': 'Wrap.'},
        ]
        mastered = _master_podcast_stereo_mp3([sample_mp3] * 5, turns, intro_boundary_idx=1, midroll_insert=mid_info)
        assert mastered is not None
        assert '_jingle_span' in turns[0]
        js, je = turns[0]['_jingle_span']
        assert 1.0 < js < je < mastered[1]

        # 6. _synthesize_with_optional_jingle uses read_bytes_from_r2() and places mid-roll right after Turn 3
        async def _fake_synth_turn(*args, **kwargs):
            return sample_mp3, 1.2

        duo = select_podcast_duo()
        six_turns = [
            {'speaker': 'A', 'text': 'Intro 1.'},
            {'speaker': 'B', 'text': 'Intro 2.'},
            {'speaker': 'A', 'text': 'Story lead.'},
            {'speaker': 'B', 'text': 'Story follow-up.'},
            {'speaker': 'A', 'text': 'Story two.'},
            {'speaker': 'B', 'text': 'Sign off.'},
        ]
        ttl_invalidate('jingle_pcm_v3:test-r2-sig')
        with patch('app.utils.r2_helper.is_r2_configured', return_value=True), \
             patch('app.utils.r2_helper.read_bytes_from_r2', return_value=sample_mp3) as mock_r2_read, \
             patch('app.utils.audio_narrator._synth_one_turn', side_effect=_fake_synth_turn):
            out_turns, out_mp3, out_dur, j_applied = _synthesize_with_optional_jingle(
                lambda: [dict(t) for t in six_turns],
                duo,
                midroll_jingle={
                    'id': jid,
                    'sig': 'test-r2-sig',
                    'sponsor_name': 'OPay',
                    'audio_url': j.audio_url,
                    'storage_key': j.storage_key,
                    'lead_in_cue': "Let's take a quick break for OPay.",
                    'return_cue': 'Welcome back!',
                },
                site_name='PSG Global Media',
                seed_key='test:r2',
            )
        assert mock_r2_read.called
        assert j_applied is True
        assert len(out_mp3) > 10000 and out_dur > 5.0
        assert '_jingle_span' in out_turns[0]
        assert out_turns[0]['_jingle_span'][1] > out_turns[0]['_jingle_span'][0] > 0

    # 7. POST /api/podcasts/<id>/play stays CSRF-exempt even when WTF_CSRF_ENABLED=True
    app.config['WTF_CSRF_ENABLED'] = True
    try:
        client = app.test_client()
        r_beacon = client.post(f'/api/podcasts/{epid}/play')
        assert r_beacon.status_code == 204
    finally:
        app.config['WTF_CSRF_ENABLED'] = False

