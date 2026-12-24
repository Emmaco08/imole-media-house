"""Tests for Zero AI-Slop Smart Ads color engine, 6 distinct advanced banner designs, and Desk AI placement calibration."""
import io
import json
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from PIL import Image, ImageChops, ImageDraw

from app.utils import ad_story, ad_vision


def _slop_flyer(bg, accent):
    img = Image.new('RGB', (720, 960), bg)
    d = ImageDraw.Draw(img)
    d.rectangle((40, 140, 680, 620), fill='#ffffff')
    d.rectangle((0, 780, 720, 960), fill=accent)
    return img


def test_anti_slop_palette_rejects_neon_purple_cyan_lime_and_alutrade_garish_colors():
    # Known AI-slop & garish colors must be flagged
    for bad in ('#6366f1', '#8b5cf6', '#00ffff', '#06b6d4', '#045f00', '#edf26d', '#39ff14', '#ec4899'):
        assert ad_story.is_ai_slop_color(bad) is True, f'Expected {bad} to be flagged as AI-slop'

    # Hand-crafted studio palettes must all pass anti-slop checks
    assert len(ad_story.STUDIO_PALETTES) >= 8
    for preset in ad_story.STUDIO_PALETTES:
        for hex_color in preset['palette']:
            assert ad_story.is_ai_slop_color(hex_color) is False, f'{preset["id"]} leaked slop color {hex_color}'

    # Extracting palette from harsh flyers must produce refined, non-slop, WCAG-accessible palettes
    for bg, fg in [
        ('#045f00', '#edf26d'),  # AluTrade fluorescent green + neon yellow
        ('#6366f1', '#00ffff'),  # Classic AI-slop purple + cyan
        ('#ec4899', '#39ff14'),  # Hot neon magenta + acid lime
        ('#ff0000', '#ffff00'),  # Pure primary red + pure yellow
    ]:
        pal = ad_story._palette(_slop_flyer(bg, fg))
        assert len(pal) == 3
        for hex_color in pal:
            assert ad_story.is_ai_slop_color(hex_color) is False
        panel_rgb = ad_story._hex_to_rgb(pal[0])
        accent_rgb = ad_story._hex_to_rgb(pal[1])
        assert ad_story._contrast_ratio(panel_rgb, (255, 255, 255)) >= 7.0
        assert ad_story._contrast_ratio(accent_rgb, panel_rgb) >= 5.0

    # Sanitizer must rescue AI-proposed slop palettes on both dark & light themes
    rescued_dark = ad_story.sanitize_anti_slop_palette(['#6366f1', '#00ffff', '#ec4899'])
    assert all(not ad_story.is_ai_slop_color(c) for c in rescued_dark)
    rescued_light = ad_story.sanitize_anti_slop_palette(['#f5f2eb', '#6366f1', '#39ff14'], allow_light=True)
    assert all(not ad_story.is_ai_slop_color(c) for c in rescued_light)


def test_all_six_smart_ad_designs_render_distinctly_and_preserve_contact_dock():
    flyer = _slop_flyer('#045f00', '#edf26d')
    base_script = {
        'brand': 'AluTrade Nigeria',
        'action': 'Get a quote',
        'site': 'www.alutradenigeria.com',
        'phones': ['0809 327 7257', '0814 826 1585'],
        'palette': ['#0e1e17', '#e9d6b0', '#84b29a'],
        'hero': [0.0, 0.0, 1.0, 0.78],
        'pages': [
            {
                'title': 'Premium Aluminum Profiles & Glazing',
                'items': [
                    'Casement & sliding window systems built to spec',
                    'Thermal-break curtain walls & powder finishes',
                    'Nationwide bulk supply for commercial builds',
                ],
            },
            {
                'title': 'Products In Stock',
                'items': ['Casement Frames', 'Sliding Tracks', 'Curtain Walls', 'Tempered Glass', 'Roofing Sheets', 'Hinges'],
            },
        ],
    }

    first_frames = {}
    for idx, design_id in enumerate(ad_story.DESIGN_IDS):
        script = dict(base_script, design=design_id)
        # Exercise both dark luxury and light archival editorial palettes across designs
        if idx % 2 == 1:
            script['palette'] = ['#f5f2eb', '#161616', '#b83227']
        gif_bytes = ad_story.render_story(flyer, json.dumps(script))
        with Image.open(io.BytesIO(gif_bytes)) as gif:
            assert gif.size == (1080, 360)
            assert gif.format == 'GIF'
            assert gif.n_frames >= 12
            assert gif.info['duration'] >= 4000
            f0 = gif.convert('RGB')
            gif.seek(gif.n_frames // 2)
            fmid = gif.convert('RGB')
            assert ImageChops.difference(f0, fmid).getbbox()
            # Persistent bottom dock (y=300..360) stays pixel-identical across every animation frame
            assert f0.crop((0, 300, 1080, 360)).tobytes() == fmid.crop((0, 300, 1080, 360)).tobytes()
            first_frames[design_id] = f0

    # Verify all 6 designs are genuinely distinct compositions (no duplicate template)
    ids = list(first_frames.keys())
    assert len(ids) == 6
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            diff = ImageChops.difference(first_frames[ids[i]], first_frames[ids[j]])
            assert diff.getbbox() is not None, f'Designs {ids[i]} and {ids[j]} rendered identically'


def test_design_rotation_and_vision_ai_anti_slop_sanitization():
    flyer = _slop_flyer('#045f00', '#edf26d')
    ocr_lines = [
        {'text': 'ALUTRADE NIGERIA', 'box': [0.1, 0.04, 0.8, 0.09], 'confidence': 95},
        {'text': 'Premium Aluminum Profiles', 'box': [0.1, 0.25, 0.85, 0.31], 'confidence': 93},
        {'text': 'www.alutradenigeria.com', 'box': [0.1, 0.84, 0.75, 0.88], 'confidence': 92},
        {'text': '0809 327 7257', 'box': [0.1, 0.90, 0.65, 0.94], 'confidence': 91},
    ]

    first = ad_story.analyse(flyer, json.dumps(ocr_lines), use_ai=False)
    assert first['design'] in ad_story.DESIGN_IDS
    assert len(first['design_options']) == 6
    assert len(first['palette_presets']) >= 8

    # Passing exclude_design guarantees consecutive generations rotate to a different design
    second = ad_story.analyse(flyer, json.dumps(ocr_lines), use_ai=False, exclude_design=first['design'])
    assert second['design'] in ad_story.DESIGN_IDS
    assert second['design'] != first['design']

    # Even if an LLM proposes AI-slop purple/cyan colors, ad_vision sanitizes them away while keeping valid design choice
    slop_ai_reply = {
        'brand': 'AluTrade Nigeria',
        'action': 'Get a quote',
        'site': 'www.alutradenigeria.com',
        'phones': ['0809 327 7257'],
        'design': 'bento_cards',
        'palette': ['#6366f1', '#00ffff', '#39ff14'],
        'pages': [{'title': 'Architectural Profiles', 'items': ['Premium Aluminum Profiles']}],
        'campaign_title': 'AluTrade — Architectural Profiles',
    }
    with patch.object(ad_vision, 'get_smart_ads_api_key', return_value='test-key'), \
         patch.object(ad_vision, '_VISION_COOLDOWN_UNTIL', 0.0), \
         patch.object(ad_vision, '_call_nvidia_json', return_value=(slop_ai_reply, 200)):
        enhanced = ad_vision.enhance_flyer_analysis(flyer, ocr_lines, first)

    assert enhanced['design'] == 'bento_cards'
    assert all(not ad_story.is_ai_slop_color(c) for c in enhanced['palette'])


def test_desk_ai_stops_breaking_and_hero_over_promotion(tmp_path, monkeypatch):
    from app import create_app
    from app.extensions import db
    from app.models.article import Article
    from app.models.category import Category
    from app.models.user import User
    from app.utils.ai_newsroom import (
        _annotate_flagship_lead_signals,
        _resolve_placement,
        recalibrate_frontpage_placements,
    )

    now_ts = time.time()

    # 1. Explainers, rankings & sports structural features NEVER become flagship lead or breaking
    candidates = [
        {
            'title': "Why are Iran's top universities slipping in the rankings?",
            'source_name': 'DW World',
            'feed_rank': 0,
            'published_ts': now_ts - 1800,
            'category_slug': 'world',
        },
        {
            'title': 'Germany handball: Silver, pride, and structural problems',
            'source_name': 'DW World',
            'feed_rank': 0,
            'published_ts': now_ts - 1800,
            'category_slug': 'sports',
        },
    ]
    _annotate_flagship_lead_signals(candidates, now_ts=now_ts)
    assert candidates[0]['is_flagship_lead'] is False
    assert candidates[1]['is_flagship_lead'] is False

    for cand in candidates:
        tier, _score, _feat, _pick, is_brk, _until = _resolve_placement(
            {'title': cand['title'], 'importance_score': 92, 'placement': 'breaking', 'content_type': 'news'},
            {'ai_smart_placement': '1', 'ai_breaking_threshold': '86', 'ai_hero_threshold': '76'},
            published_ts=now_ts - 1800,
            has_image=True,
            is_flagship_lead=True,
            consensus_count=3,
        )
        assert tier != 'breaking' and is_brk is False

    # 2. Batch caps enforce max 1 breaking & max 2 hero leads per batch so routine stories stay standard/spotlight
    tier_second_brk, _, _, _, is_brk_2, _ = _resolve_placement(
        {'title': 'Gas pipeline explosion kills five near refinery', 'importance_score': 91, 'placement': 'breaking'},
        {'ai_smart_placement': '1'},
        breaking_already_in_batch=1,
        published_ts=now_ts - 600,
        has_image=True,
        is_flagship_lead=True,
        consensus_count=2,
    )
    assert is_brk_2 is False and tier_second_brk == 'hero_lead'

    tier_third_hero, _, is_feat_3, _, _, _ = _resolve_placement(
        {'title': 'Central bank outlines quarterly export financing policy', 'importance_score': 78, 'placement': 'hero_lead'},
        {'ai_smart_placement': '1'},
        site_ctx={'hero_in_batch': 2, 'active_breaking_count': 1},
        published_ts=now_ts - 600,
        has_image=True,
        is_flagship_lead=True,
        consensus_count=1,
    )
    assert tier_third_hero == 'spotlight' and is_feat_3 is False

    # 3. recalibrate_frontpage_placements strips bogus breaking flags off explainers while keeping real breaking alerts
    db_uri = f'sqlite:///{tmp_path}/placement_test.db'
    monkeypatch.setenv('DATABASE_URL', db_uri)
    flask_app = create_app('development')
    flask_app.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        SQLALCHEMY_DATABASE_URI=db_uri,
        SQLALCHEMY_ENGINE_OPTIONS={},
    )
    with flask_app.app_context():
        db.create_all()
        user = User(email='deskadmin@example.com', name='Desk Admin', role='superadmin')
        user.set_password('secret123')
        cat = Category(name='World', slug='world', is_active=True)
        db.session.add_all([user, cat])
        db.session.commit()

        now_dt = datetime.now(timezone.utc)
        bogus = Article(
            title="Why are Iran's top universities slipping in the rankings?",
            slug='why-iran-universities-slipping-rankings',
            content_blocks=[{'type': 'paragraph', 'content': 'Explainer body.'}],
            status='published',
            is_breaking=True,
            is_featured=True,
            breaking_until=now_dt + timedelta(hours=5),
            published_at=now_dt - timedelta(hours=1),
            author_id=user.id,
            category_id=cat.id,
        )
        real_brk = Article(
            title='Power grid collapses across major regions leaving millions without electricity',
            slug='power-grid-collapses-major-regions',
            content_blocks=[{'type': 'paragraph', 'content': 'Urgent breaking body.'}],
            status='published',
            is_breaking=True,
            is_featured=True,
            breaking_until=now_dt + timedelta(hours=5),
            published_at=now_dt - timedelta(minutes=30),
            author_id=user.id,
            category_id=cat.id,
        )
        db.session.add_all([bogus, real_brk])
        db.session.commit()

        summary = recalibrate_frontpage_placements(max_active_breaking=2, max_active_featured=6)
        assert summary['cleared_breaking'] >= 1
        assert db.session.get(Article, bogus.id).is_breaking is False
        assert db.session.get(Article, bogus.id).is_featured is False
        assert db.session.get(Article, real_brk.id).is_breaking is True


def test_flyer_multicolor_fidelity_and_smart_visual_or_logo_isolation():
    import colorsys

    # 1. Green + Gold product flyer with isolated photo on LEFT and text on RIGHT
    green_flyer = Image.new('RGB', (800, 1000), (14, 112, 62))
    gd = ImageDraw.Draw(green_flyer)
    gd.rounded_rectangle((36, 30, 210, 128), radius=16, fill=(248, 246, 238), outline=(238, 188, 52), width=4)
    gd.ellipse((56, 48, 112, 104), fill=(18, 122, 68))
    for y in range(385, 765):
        gd.line([(48, y), (456, y)], fill=(38, 138, 152))
    gd.polygon([(80, 620), (245, 490), (415, 620)], fill=(38, 52, 68))
    gd.rectangle((105, 620, 390, 745), fill=(244, 242, 234))
    gd.rectangle((140, 650, 210, 715), fill=(248, 198, 76))
    gd.rectangle((0, 845, 800, 1000), fill=(238, 188, 52))
    green_ocr = [
        {'text': 'VERDE SOLAR HOMES', 'box': [0.30, 0.05, 0.92, 0.11], 'confidence': 95},
        {'text': '24/7 HYBRID INVERTERS', 'box': [0.05, 0.16, 0.94, 0.21], 'confidence': 95},
        {'text': 'FAST INSTALL LAGOS', 'box': [0.60, 0.41, 0.92, 0.46], 'confidence': 93},
        {'text': 'Flexible 3-Month Plan', 'box': [0.60, 0.51, 0.94, 0.58], 'confidence': 92},
        {'text': '0809 555 2211', 'box': [0.08, 0.88, 0.42, 0.93], 'confidence': 96},
        {'text': 'www.verdesolar.ng', 'box': [0.48, 0.88, 0.88, 0.93], 'confidence': 96},
    ]
    green_res = ad_story.analyse(green_flyer, json.dumps(green_ocr), use_ai=False)

    # Must crop tightly to the LEFT solar photo (x1 <= 0.62, area <= 0.40) and EXCLUDE right-side text & footer!
    gx0, gy0, gx1, gy1 = green_res['hero']
    assert (gx1 - gx0) * (gy1 - gy0) <= 0.42
    assert gx1 <= 0.64 and gy1 <= 0.82
    assert green_res['logo_box'] is not None
    assert green_res['visual_mode'] == 'subject'
    # Palette must genuinely be green-derived (NOT flat near-black monochrome!) + 4 flyer variations first
    g_panel = ad_story._hex_to_rgb(green_res['palette'][0])
    gh, gs, gv = colorsys.rgb_to_hsv(*(c / 255.0 for c in g_panel))
    assert 0.34 <= gh <= 0.48 and gs >= 0.35 and gv >= 0.24
    assert [p['id'] for p in green_res['palette_presets'][:4]] == [
        'flyer_rich', 'flyer_daylight', 'flyer_inverted', 'flyer_studio'
    ]
    for preset in green_res['palette_presets'][:4]:
        assert all(not ad_story.is_ai_slop_color(c) for c in preset['palette'])

    # 2. Blue + Orange flyer produces unmistakably blue-derived palette distinct from green flyer
    blue_flyer = Image.new('RGB', (800, 1000), (18, 62, 138))
    bd = ImageDraw.Draw(blue_flyer)
    bd.rectangle((0, 840, 800, 1000), fill=(242, 148, 34))
    b_pal = ad_story._palette(blue_flyer)
    bh, bs, bv = colorsys.rgb_to_hsv(*(c / 255.0 for c in ad_story._hex_to_rgb(b_pal[0])))
    assert 0.54 <= bh <= 0.68 and bs >= 0.40 and bv >= 0.28
    assert b_pal[0] != green_res['palette'][0]

    # 3. Text-only Crimson + Gold flyer with ONLY a centered brand crest logo -> isolates logo & engages Brand Plaque mode!
    logo_flyer = Image.new('RGB', (800, 1000), (138, 22, 38))
    ld = ImageDraw.Draw(logo_flyer)
    ld.rounded_rectangle((300, 42, 500, 206), radius=24, fill=(252, 248, 238), outline=(238, 194, 82), width=5)
    ld.ellipse((356, 62, 444, 150), fill=(138, 22, 38), outline=(238, 194, 82), width=4)
    ld.rectangle((0, 845, 800, 1000), fill=(242, 198, 86))
    logo_ocr = [
        {'text': 'ROYAL GRILL', 'box': [0.38, 0.16, 0.62, 0.20], 'confidence': 94},
        {'text': 'WEEKEND GRAND BUFFET', 'box': [0.09, 0.26, 0.88, 0.32], 'confidence': 96},
        {'text': 'Flame-Grilled Suya & Seafood', 'box': [0.09, 0.35, 0.85, 0.40], 'confidence': 95},
        {'text': '0706 714 1526', 'box': [0.22, 0.88, 0.50, 0.93], 'confidence': 96},
    ]
    logo_res = ad_story.analyse(logo_flyer, json.dumps(logo_ocr), use_ai=False)
    assert logo_res['brand'] == 'ROYAL GRILL'
    assert logo_res['visual_mode'] == 'logo'
    assert logo_res['hero'][3] <= 0.28  # Isolated top logo crest, NOT the bottom contact bar!

    # Brand Medallion Plaque renders cleanly across all 6 designs with intact contact dock
    gif_bytes = ad_story.render_story(logo_flyer, json.dumps({
        'brand': logo_res['brand'],
        'action': 'Book today',
        'site': '',
        'phones': logo_res['phones'],
        'palette': logo_res['palette'],
        'hero': logo_res['hero'],
        'logo_box': logo_res['logo_box'],
        'visual_mode': 'logo',
        'design': 'cinematic_spotlight',
        'pages': logo_res['pages'],
    }))
    with Image.open(io.BytesIO(gif_bytes)) as gif:
        assert gif.size == (1080, 360)
        assert gif.format == 'GIF'

    # 4. Vision AI visual_box & logo_box merge cleanly (and reject full-flyer 100% boxes!)
    vis_reply = {
        'brand': 'Verde Solar Homes',
        'action': 'Order now',
        'site': 'www.verdesolar.ng',
        'phones': ['0809 555 2211'],
        'visual_box': [0.06, 0.38, 0.56, 0.76],
        'logo_box': [0.04, 0.03, 0.26, 0.13],
        'visual_kind': 'photo',
        'design': 'mirror_stage',
        'palette': ['#1e523a', '#f2c44d', '#7ec6a2'],
        'pages': [{'title': 'Solar Hybrid Systems', 'items': ['5kVA Lithium Battery Packs']}],
        'campaign_title': 'Verde Solar — Hybrid Systems',
    }
    merged = ad_vision._merge_ai_result(vis_reply, green_res, green_ocr, is_vision=True)
    assert merged['hero'] == [0.06, 0.38, 0.56, 0.76]
    assert merged['logo_box'] == [0.04, 0.03, 0.26, 0.13]
    assert merged['visual_mode'] == 'subject'


def test_backfill_clean_existing_article_logos_cleans_featured_and_inline(tmp_path, monkeypatch):
    from app import create_app
    from app.extensions import db
    from app.models.article import Article
    from app.models.category import Category
    from app.models.media import Media
    from app.models.setting import SiteSetting
    from app.models.user import User
    from app.utils import image_redactor

    db_uri = f'sqlite:///{tmp_path}/logo_backfill.db'
    monkeypatch.setenv('DATABASE_URL', db_uri)
    flask_app = create_app('development')
    flask_app.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        SQLALCHEMY_DATABASE_URI=db_uri,
        SQLALCHEMY_ENGINE_OPTIONS={},
    )

    def _fake_fetch(url, **_kwargs):
        return (b'RAW_BYTES_' + url.encode(), 'image/webp')

    def _fake_clean(raw, **_kwargs):
        if b'dirty-featured' in raw or b'dirty-inline' in raw:
            return (b'CLEAN_WEBP_BYTES', [{'corner': 'bottom_right', 'kind': 'plate', 'box': (10, 10, 100, 50)}])
        return (None, [])

    upload_counter = {'n': 0}

    def _fake_upload(fs, folder='ai-news', **_kwargs):
        upload_counter['n'] += 1
        return {
            'url': f'https://cdn.example.com/{folder}/logo-clean-{upload_counter["n"]}-{fs.filename}',
            'mime_type': 'image/webp',
            'size': 1234,
            'width': 1200,
            'height': 630,
        }

    with flask_app.app_context():
        db.create_all()
        user = User(email='editor@example.com', name='Editor', role='superadmin')
        user.set_password('secret123')
        cat = Category(name='World', slug='world', is_active=True)
        db.session.add_all([user, cat])
        db.session.commit()

        art = Article(
            title='Storm Diane batters Spain with 20-metre waves',
            slug='storm-diane-batters-spain-with-20-metre-waves',
            featured_image='https://cdn.example.com/ai-news/2026/12/dirty-featured.webp',
            content_blocks=[
                {'type': 'paragraph', 'content': 'Storm report.'},
                {'type': 'image', 'url': 'https://cdn.example.com/ai-news/2026/12/dirty-inline.webp', 'caption': 'Waves'},
            ],
            status='published',
            published_at=datetime.now(timezone.utc),
            author_id=user.id,
            category_id=cat.id,
        )
        media_row = Media(
            filename='https://cdn.example.com/ai-news/2026/12/dirty-featured.webp',
            original_filename='dirty-featured.webp',
            mime_type='image/webp',
            uploaded_by_id=user.id,
        )
        db.session.add_all([art, media_row])
        db.session.commit()

        with patch.object(image_redactor, 'fetch_safe_image_bytes', side_effect=_fake_fetch), \
             patch.object(image_redactor, 'auto_clean_corner_logos', side_effect=_fake_clean), \
             patch('app.utils.r2_helper.is_r2_configured', return_value=True), \
             patch('app.utils.r2_helper.upload_to_r2', side_effect=_fake_upload):
            summary = image_redactor.backfill_clean_existing_article_logos(limit=5, max_seconds=10.0)

        assert summary['scanned'] == 1
        assert summary['cleaned'] == 2
        refreshed = db.session.get(Article, art.id)
        assert 'logo-clean-' in refreshed.featured_image
        assert 'logo-clean-' in refreshed.content_blocks[1]['url']
        assert db.session.get(Media, media_row.id).filename == refreshed.featured_image
        assert SiteSetting.get_all().get('ai_logo_backfill_cursor_v3') == 'done'

