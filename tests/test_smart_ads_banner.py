"""Tests for Smart Ads Automatic Banner OCR cleanup, multi-column ordering, Vision/LLM director & rendering."""
import io
import json
from unittest.mock import patch

from PIL import Image, ImageChops, ImageDraw

from app.utils import ad_story, ad_vision


def _dark_flyer():
    img = Image.new('RGB', (720, 960), '#0a1628')
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 720, 110), fill='#13294b')
    d.rounded_rectangle((40, 150, 680, 420), radius=20, fill='#173663')
    d.rectangle((0, 820, 720, 960), fill='#f5b800')
    return img


def test_smart_ocr_repairs_nigerian_phones_prices_domains_and_two_columns():
    flyer = _dark_flyer()
    ocr_lines = [
        {'text': 'APEX DIGITAL ACADEMY', 'box': [0.15, 0.04, 0.85, 0.09], 'confidence': 95},
        {'text': '||| ===', 'box': [0.02, 0.12, 0.08, 0.14], 'confidence': 32},
        {'text': 'MASTER Al & CLOUD TECH', 'box': [0.08, 0.22, 0.65, 0.28], 'confidence': 91},
        {'text': '40% OFF • #75,000', 'box': [0.68, 0.25, 0.92, 0.31], 'confidence': 88},
        # Two side-by-side columns sharing overlapping Y bands
        {'text': 'COURSES INCLUDED', 'box': [0.06, 0.46, 0.44, 0.49], 'confidence': 94},
        {'text': 'NEXT COHORT', 'box': [0.54, 0.46, 0.88, 0.49], 'confidence': 94},
        {'text': 'Python & Data Science', 'box': [0.06, 0.52, 0.45, 0.55], 'confidence': 93},
        {'text': 'Starts: 18 Jan 2027', 'box': [0.54, 0.52, 0.89, 0.55], 'confidence': 92},
        {'text': 'Full-Stack Web Apps', 'box': [0.06, 0.58, 0.44, 0.61], 'confidence': 92},
        {'text': '14 Allen Ave, lkeja, Lagos', 'box': [0.54, 0.58, 0.92, 0.61], 'confidence': 90},
        {'text': 'REGISTER NOW', 'box': [0.28, 0.74, 0.72, 0.79], 'confidence': 96},
        {'text': 'www. apexdigital .ng | @apexdigitalng', 'box': [0.12, 0.86, 0.88, 0.90], 'confidence': 89},
        {'text': 'WhatsApp: +234 8l4 826 l585 / 0706 714 1526', 'box': [0.08, 0.92, 0.92, 0.96], 'confidence': 85},
    ]

    result = ad_story.analyse(flyer, json.dumps(ocr_lines), use_ai=False)

    assert result['brand'] == 'APEX DIGITAL ACADEMY'
    assert result['action'] == 'Register now'
    assert result['site'] == 'www.apexdigital.ng'
    assert '+234 814 826 1585' in result['phones']
    assert '0706 714 1526' in result['phones']
    assert result['campaign_url'] == 'https://www.apexdigital.ng'
    assert result['reader_mode'] == 'ocr_smart'

    # Full-bleed dark flyer crops cleanly above the footer contact strip
    assert result['hero'][3] < 0.86

    # Verify Naira price repair, Ikeja fix, AI fix, and clean 2-column grouping
    all_items = [item for page in result['pages'] for item in page['items']]
    joined = ' | '.join(all_items)
    assert '₦75,000' in joined
    assert 'Ikeja' in joined
    assert 'MASTER AI & CLOUD TECH' in joined
    assert '||| ===' not in joined

    # Left column & right column headings should stay in separate scenes
    by_title = {p['title']: p['items'] for p in result['pages']}
    assert 'Courses Included' in by_title
    assert 'Python & Data Science' in by_title['Courses Included']
    assert 'Full-Stack Web Apps' in by_title['Courses Included']
    assert 'Next Cohort' in by_title
    assert 'Starts: 18 Jan 2027' in by_title['Next Cohort']


def test_phone_deduplication_preserves_distinct_prefixes_and_merges_country_code():
    phones = ad_story._extract_phones('Call 08012345678 / 07012345678 / +234 801 234 5678')
    assert phones == ['08012345678', '07012345678']


def test_palette_guarantees_accessible_contrast_on_all_flyer_tones():
    for bg, fg in [('#ffffff', '#efefef'), ('#0a1628', '#f5b800'), ('#cc1122', '#ff6677'), ('#204020', '#2e552e')]:
        img = Image.new('RGB', (300, 400), bg)
        ImageDraw.Draw(img).rectangle((30, 80, 270, 260), fill=fg)
        panel_hex, accent_hex, detail_hex = ad_story._palette(img)
        panel_rgb = ad_story._hex_to_rgb(panel_hex)
        accent_rgb = ad_story._hex_to_rgb(accent_hex)
        assert panel_hex != accent_hex
        assert ad_story._contrast_ratio(panel_rgb, (255, 255, 255)) >= 7.0
        assert ad_story._contrast_ratio(accent_rgb, panel_rgb) >= 5.0
        assert len(detail_hex) == 7 and detail_hex.startswith('#')


def test_ai_director_grounds_contacts_and_rejects_hallucinations():
    flyer = _dark_flyer()
    ocr_lines = [
        {'text': 'SUNRISE MOTORS', 'box': [0.1, 0.05, 0.8, 0.1], 'confidence': 95},
        {'text': '20% OFF SERVICING', 'box': [0.1, 0.25, 0.8, 0.32], 'confidence': 92},
        {'text': 'Engine diagnostics & oil change', 'box': [0.1, 0.45, 0.85, 0.5], 'confidence': 90},
        {'text': 'www.sunrisemotors.ng', 'box': [0.1, 0.82, 0.7, 0.86], 'confidence': 91},
        {'text': '0809 555 4433', 'box': [0.1, 0.9, 0.6, 0.94], 'confidence': 90},
    ]
    base = ad_story.analyse(flyer, json.dumps(ocr_lines), use_ai=False)

    # Simulate Vision 503 outage followed by AI Director returning one real phone + one hallucinated phone/site
    director_reply = {
        'brand': 'Sunrise Motors',
        'action': 'Book now',
        'site': 'www.fake-hallucinated.com',
        'phones': ['0809 555 4433', '0909 999 8888'],
        'pages': [
            {'title': '20% Off Servicing', 'items': ['Engine diagnostics & oil change', '0809 555 4433']},
        ],
        'campaign_title': 'Sunrise Motors — 20% Off Servicing',
    }

    calls = []

    def fake_nvidia(api_key, model, messages, **kwargs):
        calls.append(model)
        if isinstance(messages[0]['content'], list):
            return None, 503
        return director_reply, 200

    with patch.object(ad_vision, 'get_smart_ads_api_key', return_value='test-key'), \
         patch.object(ad_vision, '_VISION_COOLDOWN_UNTIL', 0.0), \
         patch.object(ad_vision, '_call_nvidia_json', side_effect=fake_nvidia):
        enhanced = ad_vision.enhance_flyer_analysis(flyer, ocr_lines, base)

    assert enhanced['reader_mode'] == 'ai_director'
    assert enhanced['brand'] == 'Sunrise Motors'
    assert enhanced['action'] == 'Book now'
    # Hallucinated website rejected -> falls back to grounded OCR site
    assert enhanced['site'] == 'www.sunrisemotors.ng'
    # Hallucinated phone rejected -> keeps only grounded phone
    assert enhanced['phones'] == ['0809 555 4433']
    # Phone number stripped from duplicate scene bullets
    assert enhanced['pages'][0]['items'] == ['Engine diagnostics & oil change']
    assert enhanced['campaign_title'] == 'Sunrise Motors — 20% Off Servicing'
    assert enhanced['campaign_url'] == 'https://www.sunrisemotors.ng'


def test_vision_ai_reads_flyer_even_when_client_ocr_is_empty():
    flyer = _dark_flyer()
    base = ad_story.analyse(flyer, '[]', use_ai=False)

    vision_reply = {
        'brand': 'Lagos Jazz Festival',
        'action': 'Get tickets',
        'site': 'lagosjazz.ng',
        'phones': ['+234 802 111 2233'],
        'pages': [
            {'title': 'Live on Victoria Island', 'items': ['12 International Artists', 'VIP & Regular Tables Available']},
            {'title': 'Date & Venue', 'items': ['Saturday 25 April · 6pm', 'Eko Convention Centre']},
        ],
        'campaign_title': 'Lagos Jazz Festival 2027',
        'all_text': ['Lagos Jazz Festival', 'Live on Victoria Island', 'lagosjazz.ng', '+234 802 111 2233'],
    }

    with patch.object(ad_vision, 'get_smart_ads_api_key', return_value='test-key'), \
         patch.object(ad_vision, '_VISION_COOLDOWN_UNTIL', 0.0), \
         patch.object(ad_vision, '_call_nvidia_json', return_value=(vision_reply, 200)):
        enhanced = ad_vision.enhance_flyer_analysis(flyer, [], base)

    assert enhanced['reader_mode'] == 'vision_ai'
    assert enhanced['brand'] == 'Lagos Jazz Festival'
    assert enhanced['site'] == 'lagosjazz.ng'
    assert enhanced['phones'] == ['+234 802 111 2233']
    assert len(enhanced['pages']) == 2
    assert len(enhanced['original']) == 4


def test_render_story_handles_long_heading_single_scene_and_light_custom_panel():
    flyer = _dark_flyer()
    script = {
        'brand': 'Apex Digital Academy',
        'action': 'Register today',
        'site': 'www.apexdigital.ng',
        'phones': ['+234 814 826 1585', '0706 714 1526'],
        'palette': ['#f4f4f2', '#141414', '#b80000'],  # Custom light panel + dark strip
        'hero': [0.0, 0.0, 1.0, 0.8],
        'pages': [
            {
                'title': 'Master Practical AI, Cloud Engineering & Modern Web Development',
                'items': ['40% Off Early Bird — ₦75,000', 'Live weekend classes in Ikeja & online'],
            }
        ],
    }
    gif_bytes = ad_story.render_story(flyer, json.dumps(script))
    with Image.open(io.BytesIO(gif_bytes)) as gif:
        assert gif.size == (1080, 360)
        assert gif.format == 'GIF'
        assert gif.n_frames > 1
        first = gif.convert('RGB')
        gif.seek(gif.n_frames // 2)
        mid = gif.convert('RGB')
        assert ImageChops.difference(first, mid).getbbox()
        # Persistent contact strip (y=300..360) stays pixel-identical
        assert first.crop((0, 300, 1080, 360)).tobytes() == mid.crop((0, 300, 1080, 360)).tobytes()


def test_manage_ads_tour_covers_all_features():
    from pathlib import Path
    studio_js = (Path(__file__).resolve().parents[1] / 'app/static/js/studio.js').read_text(encoding='utf-8')
    block = studio_js.split('manage_ads: [', 1)[1].split('media_library: [', 1)[0]
    for required_token in (
        '[data-async-zone="ads-kpi"] .nr-kpi-grid',
        '.nr-topbar form[action*="activate"] button',
        '#flyer-source',
        '#flyer-layout',
        '#flyer-size',
        '#story-tools',
        '#remix-tools',
        '#flyer-build',
        '.flyer-proof',
        '#flyer-studio > details > summary',
        'ads-slots',
        '#campaign-create .ed-type-switch',
        '#ad-image-url',
        '#ad-mobile-url',
        '#preview-mobile',
        '#ad-link-url',
        '[name=position]',
        '[name=starts_at]',
        '[name=hold]',
        '[data-async-zone="ads-campaigns"] .nr-card-head',
    ):
        assert required_token in block, f'Missing {required_token} in manage_ads page tour'



def test_display_artwork_is_kept_whole_and_colours_stay_grounded():
    art = Image.new('RGB', (600, 800), 'white')
    pen = ImageDraw.Draw(art)
    pen.rectangle((45, 90, 551, 440), fill='#091d52')
    pen.rectangle((190, 387, 512, 460), fill='#f79526')
    lines = [dict(text='Learn new skills', box=[.2,.2,.85,.33]),
             dict(text='This summer', box=[.2,.35,.8,.47]),
             dict(text='Call today', box=[.15,.8,.45,.89])]
    result = ad_story.analyse(art, json.dumps(lines))
    left, top, right, bottom = result['hero']
    assert left < .1 and top < .12 and right > .9 and .57 < bottom < .7
    assert result['alternate_box'][1] < top
    assert result['palette'][0].lower() == '#091d52'
    r,g,b = ad_story._hex_to_rgb(result['palette'][1])
    assert r > g > b
    from app.utils.ad_vision import _merge_ai_result
    director = dict(palette=['#632522','#c6e7d8','#dddddd'], pages=result['pages'])
    assert _merge_ai_result(director, result, lines, is_vision=True)['palette'] == result['palette']


def test_custom_palette_keeps_button_and_secondary_copy_readable():
    for panel in ('#888888', '#4c7b31', '#153048', '#ffffff'):
        tokens = ad_story._theme_tokens(panel, '#737373', '#737373')
        for a,b in [('ink','panel_rgb'), ('ink_muted','panel_rgb'), ('cta_ink','cta_bg')]:
            assert ad_story._contrast_ratio(tokens[a], tokens[b]) >= 4.5
