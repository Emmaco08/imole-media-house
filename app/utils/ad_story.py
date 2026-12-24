"""Compose a readable 3:1 campaign from recognised copy and the source artwork."""
import colorsys
import json
import re
from functools import lru_cache
from io import BytesIO

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from app.utils.ad_artwork import FONTS

SIZE = (1080, 360)
PANEL = 402
FOOT = 294

_OCR_DIGIT_MAP = str.maketrans({
    'O': '0', 'o': '0', 'Q': '0',
    'I': '1', 'l': '1', '|': '1',
    'S': '5', 'B': '8',
})

_CTA_PATTERN = re.compile(
    r'^(?:apply|join|call|order|register|shop|book|sign\s+up|enrol[l]?|buy|visit|'
    r'contact|learn|get\s+started|get\s+yours|get\s+tickets?|subscribe|discover|'
    r'reserve|claim|start|try|download|whatsapp\s+us|dm\s+to\s+order|chat\s+with\s+us|'
    r'grab\s+yours)\b.{0,19}$',
    re.I,
)

_SECTION_HEADING_PATTERN = re.compile(
    r'^(?:key\s+highlights|highlights|benefits|features|what\s+you(?:\'ll|\s+will)?\s+(?:get|learn)|'
    r'our\s+services|services|courses(?:\s+included|\s+offered|\s+available)?|'
    r'programmes?(?:\s+available)?|programs?(?:\s+available)?|packages?(?:\s+available)?|'
    r'next\s+cohort|event\s+details|date\s*(?:&|and)\s*venue|schedule|venue|'
    r'pricing|prices|offers?|why\s+choose\s+us|requirements?|eligibility|who\s+should\s+attend|'
    r'menu|specials|new\s+arrivals|featured|agenda|topics)\b[:\s-]*$',
    re.I,
)

_ADDRESS_PATTERN = re.compile(
    r'\b(?:location|address|venue|floor|street|st\.|avenue|ave\.?|road|rd\.?|expressway|'
    r'building|suite|highway|junction|plaza|mall|estate|crescent|close|plot|layout|'
    r'house|tower|complex|chambers|centre|center|hotel|hall|arena|no\.\s*\d+)\b',
    re.I,
)

_URGENCY_PATTERN = re.compile(
    r'\b(?:limited|deadline|ends|early\s+bird|while\s+stocks|offer\s+valid|promo\s+ends|'
    r'hurry|closing\s+soon|register\s+before|slots?\s+left)\b',
    re.I,
)

_DATE_TIME_PATTERN = re.compile(
    r'\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|'
    r'aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|'
    r'mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?|'
    r'starts?:?|date:?|time:?|\d{1,2}\s*(?:am|pm))\b',
    re.I,
)

_PRICE_PATTERN = re.compile(
    r'(?:₦|NGN|\$|£|€)\s?\d[\d,.]*|\b\d{1,3}\s?%\s*off\b|\bfree\s+(?:entry|delivery|consultation|class|trial)\b',
    re.I,
)

_GENERIC_BRAND_SKIP = re.compile(
    r'^(?:welcome|special\s+offer|promo|promotion|advertisement|flyer|announcement|'
    r'breaking|new|sale|discount|hot\s+deal|limited\s+offer|now\s+open|admission\s+open)$',
    re.I,
)


STORY_DESIGNS = (
    {
        'id': 'editorial_split',
        'name': 'Editorial Luxe',
        'desc': 'Serif display typography, framed gallery card & elevated matte dock',
    },
    {
        'id': 'mirror_stage',
        'name': 'Mirror Asymmetric',
        'desc': 'Right-framed artwork, oversized scene numerals & kinetic slide reveal',
    },
    {
        'id': 'cinematic_spotlight',
        'name': 'Cinematic Spotlight',
        'desc': 'Atmospheric blurred stage, floating framed card & cross-dissolve',
    },
    {
        'id': 'swiss_magazine',
        'name': 'Swiss Grid Magazine',
        'desc': 'Architectural hairline grid with numbered 01–03 editorial rows',
    },
    {
        'id': 'angled_editorial',
        'name': 'Diagonal Kinetic',
        'desc': 'Precision diagonal artwork split, angled CTA dock & curtain glide',
    },
    {
        'id': 'bento_cards',
        'name': 'Modern Studio Bento',
        'desc': 'Rounded showcase tile & structured Bento highlight cards',
    },
)

DESIGN_IDS = tuple(d['id'] for d in STORY_DESIGNS)

# Hand-crafted agency-grade editorial colorways — strictly zero AI-slop hues
# (no neon indigo/purple, electric cyan, acid lime, highlighter yellow, or garish gradients).
STUDIO_PALETTES = (
    {'id': 'obsidian_champagne', 'name': 'Obsidian & Champagne', 'palette': ['#111317', '#e4c27a', '#8c96a6']},
    {'id': 'botanical_linen', 'name': 'Forest & Warm Linen', 'palette': ['#0e1d17', '#e8d7b7', '#7fa894']},
    {'id': 'midnight_amber', 'name': 'Midnight & Amber', 'palette': ['#0f1826', '#e8b35a', '#7c9cb8']},
    {'id': 'editorial_ivory', 'name': 'Archival Ivory', 'palette': ['#f5f2eb', '#161616', '#b83227']},
    {'id': 'espresso_cream', 'name': 'Espresso & Cream', 'palette': ['#1b1411', '#ebd4b0', '#c4865c']},
    {'id': 'alabaster_pine', 'name': 'Alabaster & Pine', 'palette': ['#f6f3ec', '#19372b', '#b57b3c']},
    {'id': 'graphite_terracotta', 'name': 'Graphite & Terracotta', 'palette': ['#161b21', '#e89678', '#8aa3b8']},
    {'id': 'bordeaux_gold', 'name': 'Bordeaux & Gold', 'palette': ['#211015', '#ebd09a', '#b87d88']},
    {'id': 'swiss_paper', 'name': 'Swiss Paper', 'palette': ['#f2f2ef', '#121212', '#234b6e']},
    {'id': 'carbon_sage', 'name': 'Carbon & Sage', 'palette': ['#131917', '#b7d6c2', '#d6b984']},
)


def _hex_to_rgb(value):
    s = value.lstrip('#')
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def _rgb_to_hex(rgb):
    return '#%02x%02x%02x' % tuple(max(0, min(255, int(round(v)))) for v in rgb)


def _mix(c1, c2, ratio):
    t = max(0.0, min(1.0, float(ratio)))
    return tuple(int(round(a * (1.0 - t) + b * t)) for a, b in zip(c1, c2))


def _perceived_light(c):
    return (299 * c[0] + 587 * c[1] + 114 * c[2]) / 1000.0


def _rel_luminance(rgb):
    def chan(v):
        s = v / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4
    r, g, b = (chan(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast_ratio(c1, c2):
    l1, l2 = _rel_luminance(c1), _rel_luminance(c2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def is_ai_slop_color(color):
    """Detect cheap AI-slop / blinding neon / fluorescent colors while preserving rich natural brand hues."""
    rgb = _hex_to_rgb(color) if isinstance(color, str) else tuple(color)
    h, s, v = colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
    # 1. Generic AI neon indigo / electric violet / purple slop (#6366f1, #4f46e5, #8b5cf6, #7c3aed, etc.)
    if 0.64 <= h <= 0.87 and s >= 0.34 and v >= 0.36:
        return True
    # 2. Electric cyan / neon aqua / laser teal (#00ffff, #06b6d4, #22d3ee)
    if 0.46 <= h <= 0.57 and s >= 0.44 and v >= 0.40:
        return True
    # 3. Acid lime / fluorescent green / highlighter chartreuse (#045f00, #edf26d, #39ff14, #84cc16)
    if 0.16 <= h <= 0.43 and ((s >= 0.48 and v >= 0.48) or (s >= 0.65 and v >= 0.26)):
        return True
    # 4. Hot neon magenta / fuchsia (#ff00ff, #ec4899)
    if 0.87 < h <= 0.96 and s >= 0.50 and v >= 0.44:
        return True
    # 5. Blinding oversaturated pure primaries (neon red/yellow/blue)
    if s >= 0.86 and v >= 0.82:
        return True
    return False


def _adjust_lightness(rgb, target_v=None, min_contrast_against=None, min_ratio=5.5, lighten=True, max_sat=None):
    h, s, v = colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
    if max_sat is not None:
        s = min(s, max_sat)
    if target_v is not None:
        v = max(0.0, min(1.0, target_v))
    out = tuple(int(round(x * 255)) for x in colorsys.hsv_to_rgb(h, s, v))
    if min_contrast_against is None:
        return out
    for _ in range(32):
        if _contrast_ratio(out, min_contrast_against) >= min_ratio:
            return out
        if lighten:
            v = min(0.98, v + 0.04)
            if v >= 0.94:
                s = max(0.08, s - 0.06)
        else:
            v = max(0.05, v - 0.032)
            if max_sat is not None:
                s = min(s, max_sat)
        out = tuple(int(round(x * 255)) for x in colorsys.hsv_to_rgb(h, s, v))
    return out


def _hue_dist(h1, h2):
    d = abs(h1 - h2)
    return min(d, 1.0 - d)


def _refine_brand_hue(h, s, role='panel'):
    """Preserve the flyer's authentic brand hue while nudging harsh neon/highlighter zones into rich editorial tones."""
    # Harsh acid yellow-green / chartreuse (0.16..0.28): shift gently into warm harvest gold or deep botanical forest
    if 0.16 <= h < 0.28:
        if role == 'panel':
            return 0.39, min(s, 0.58)
        return 0.125, min(s, 0.64)
    # Raw fluorescent Kelly green (0.28..0.43): refine into rich botanical emerald (visibly green, never neon)
    if 0.28 <= h <= 0.43:
        if role == 'panel':
            return max(0.405, h), min(s, 0.60)
        return 0.435, min(s, 0.42)
    # Electric cyan (0.46..0.57): keep rich maritime teal/cerulean at refined saturation
    if 0.46 <= h <= 0.57:
        if role == 'panel':
            return h, min(s, 0.62)
        return max(0.54, h), min(s, 0.42)
    # Neon indigo/violet (0.64..0.87): keep rich deep royal navy/plum (not glowing AI purple)
    if 0.64 <= h <= 0.87:
        if role == 'panel':
            return 0.61 if h < 0.72 else 0.79, min(s, 0.58)
        return 0.115, 0.54  # Warm gold companion for dark blue/plum panels
    # Hot neon magenta (0.87..0.96): refine into rich editorial burgundy/rose
    if 0.87 < h <= 0.96:
        if role == 'panel':
            return 0.965, min(s, 0.62)
        return 0.97, min(s, 0.46)
    return h, min(s, 0.74 if role == 'panel' else 0.66)


def _extract_flyer_clusters(image):
    """Extract the flyer's real top distinct brand colors (ignoring pure paper white / near-black noise)."""
    # Repeated, flat inks at opposite edges are much more likely to belong
    # to the identity than a busy photo or a large patch of skin in the middle.
    sample = image.convert('RGB').resize((160, 160), Image.Resampling.BILINEAR)
    blur = sample.filter(ImageFilter.BoxBlur(2))
    swatch = sample.quantize(colors=48).convert('RGB')
    support = {}
    for i, (ink, px, mean) in enumerate(zip(swatch.getdata(), sample.getdata(), blur.getdata())):
        x, y = i % 160, i // 160
        flat = max(abs(a-b) for a,b in zip(px,mean)) < 10
        edge = min(x, y, 159-x, 159-y) < 20
        support[ink] = support.get(ink, 0) + (1 if flat else .32) * (2.5 if edge else 1)
    raw = sorted(swatch.getcolors(), reverse=True)
    total_px = max(1, sum(n for n, _ in raw))

    light_px = 0
    chromatic = []
    for count, rgb in raw:
        h, s, v = colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
        if v >= 0.86 and s <= 0.14:
            light_px += count
            continue
        if v < 0.08 or s < 0.14:
            continue
        weight = (support[rgb] / total_px) * (0.45 + s * 0.95) * (0.65 + 0.35 * min(1.0, v / 0.6))
        chromatic.append({'count': count, 'weight': weight, 'h': h, 's': s, 'v': v, 'rgb': rgb})

    chromatic.sort(key=lambda c: c['weight'], reverse=True)

    # Merge nearby hues so each cluster represents a genuinely distinct color from the flyer
    clusters = []
    for item in chromatic:
        merged = False
        for cl in clusters:
            if _hue_dist(item['h'], cl['h']) < 0.075:
                cl['weight'] += item['weight']
                cl['count'] += item['count']
                if item['count'] > cl['best_count']:
                    cl['best_count'] = item['count']
                    cl['h'], cl['s'], cl['v'], cl['rgb'] = item['h'], item['s'], item['v'], item['rgb']
                merged = True
                break
        if not merged:
            clusters.append({**item, 'best_count': item['count']})

    clusters.sort(key=lambda c: c['weight'], reverse=True)
    return clusters, (light_px / total_px)


def _make_rich_panel_from_cluster(cl):
    """Convert a flyer brand color into a rich, unmistakably colorful WCAG-AAA background surface."""
    h, s = _refine_brand_hue(cl['h'], max(0.44, cl['s']), role='panel')
    # Target rich visible jewel/editorial color depth (v=0.30..0.44 depending on hue luminance!)
    # Blue/crimson/plum can hold higher value while staying >=7.5:1 contrast with white;
    # green/teal/amber need slightly lower value to keep >=7.5:1 contrast with white.
    if 0.56 <= h <= 0.68:
        target_v, max_sat = 0.44, 0.72   # Vivid Royal Cobalt / Maritime Navy
    elif h < 0.06 or h >= 0.93:
        target_v, max_sat = 0.44, 0.72   # Vivid Editorial Crimson / Wine
    elif 0.06 <= h < 0.115:
        h, target_v, max_sat = 0.045, 0.42, 0.72  # Rich Burnt Terracotta / Copper (warm, never muddy)
    elif 0.115 <= h <= 0.18:
        # Darkening bright yellow turns muddy olive; shift cleanly to rich Deep Ocean Teal pairing!
        h, target_v, max_sat = 0.535, 0.36, 0.64
    elif 0.72 <= h < 0.93:
        target_v, max_sat = 0.34, 0.58   # Deep Royal Plum (stays strictly below neon slop v=0.36)
    elif 0.35 <= h <= 0.46:
        target_v, max_sat = 0.32, 0.60   # Rich Botanical Emerald (unmistakably green, zero neon!)
    elif 0.46 < h < 0.56:
        target_v, max_sat = 0.36, 0.64   # Deep Ocean Teal
    else:
        target_v, max_sat = 0.38, 0.68   # Rich Mahogany / Sienna

    base = tuple(int(round(x * 255)) for x in colorsys.hsv_to_rgb(h, min(s, max_sat), target_v))
    panel = _adjust_lightness(
        base,
        target_v=target_v,
        min_contrast_against=(255, 255, 255),
        min_ratio=7.4,
        lighten=False,
        max_sat=max_sat,
    )
    if is_ai_slop_color(panel):
        panel = _adjust_lightness(panel, target_v=min(0.30, target_v), min_contrast_against=(255, 255, 255), min_ratio=7.8, lighten=False, max_sat=0.48)
    return panel


def _make_vibrant_accent_from_cluster(cl, panel_rgb):
    """Build a crisp, luminous secondary brand color directly from a flyer cluster."""
    h, s = _refine_brand_hue(cl['h'], max(0.38, cl['s']), role='accent')
    target_v = max(0.80, min(0.94, cl['v'] if cl['v'] >= 0.65 else 0.88))
    max_sat = 0.66 if (h < 0.16 or h >= 0.94) else 0.44
    base = tuple(int(round(x * 255)) for x in colorsys.hsv_to_rgb(h, min(s, max_sat), target_v))
    accent = _adjust_lightness(
        base,
        target_v=target_v,
        min_contrast_against=panel_rgb,
        min_ratio=5.6,
        lighten=True,
        max_sat=max_sat,
    )
    if is_ai_slop_color(accent):
        accent = _adjust_lightness(
            tuple(int(round(x * 255)) for x in colorsys.hsv_to_rgb(0.115, 0.54, 0.92)),
            min_contrast_against=panel_rgb,
            min_ratio=5.8,
            lighten=True,
            max_sat=0.54,
        )
    return accent


def _make_companion_detail(primary_h, accent_rgb, panel_rgb, third_cluster=None):
    """Extract or harmonize a distinct 3rd color from the flyer for multi-color visual layering."""
    if third_cluster is not None:
        h, s = _refine_brand_hue(third_cluster['h'], max(0.34, third_cluster['s']), role='accent')
        max_sat = 0.56 if (h < 0.16 or h >= 0.94) else 0.42
        cand = _adjust_lightness(
            tuple(int(round(x * 255)) for x in colorsys.hsv_to_rgb(h, min(s, max_sat), max(0.70, third_cluster['v']))),
            min_contrast_against=panel_rgb,
            min_ratio=4.0,
            lighten=True,
            max_sat=max_sat,
        )
        if not is_ai_slop_color(cand) and _contrast_ratio(cand, panel_rgb) >= 3.8:
            return cand

    # Harmonize a rich 3rd flyer companion hue distinct from both primary and accent
    ah, _, _ = colorsys.rgb_to_hsv(*(x / 255.0 for x in accent_rgb))
    # Choose a refined split-analogous or sky/sage/coral/amber partner depending on primary family
    if 0.25 <= primary_h <= 0.46:
        dh, ds, dv = 0.435, 0.36, 0.80   # Fresh Botanical Mint-Sage
    elif 0.54 <= primary_h <= 0.68:
        dh, ds, dv = 0.575, 0.42, 0.88   # Crisp Cerulean Sky
    elif primary_h < 0.07 or primary_h >= 0.92:
        dh, ds, dv = 0.045, 0.48, 0.88   # Warm Coral Peach
    elif 0.07 <= primary_h < 0.17:
        dh, ds, dv = 0.565, 0.38, 0.82   # Cool Slate Sky contrast for warm flyers
    else:
        dh, ds, dv = (ah + 0.08) % 1.0, 0.36, 0.84
    cand = _adjust_lightness(
        tuple(int(round(x * 255)) for x in colorsys.hsv_to_rgb(dh, ds, dv)),
        min_contrast_against=panel_rgb,
        min_ratio=4.0,
        lighten=True,
        max_sat=0.44,
    )
    if is_ai_slop_color(cand):
        cand = (148, 194, 214)
    return cand


def _editorial_family_palette(hue_val, sat_val=0.4):
    """Map a brand hue into a rich, colorful, zero-slop multi-color palette."""
    if sat_val < 0.12:
        return ((22, 34, 56), (240, 192, 88), (126, 178, 214))
    if hue_val < 0.055 or hue_val >= 0.94:
        return ((122, 24, 36), (244, 196, 88), (236, 142, 126))
    if hue_val < 0.15:
        return ((110, 46, 20), (245, 204, 108), (126, 178, 204))
    if hue_val < 0.45:
        return ((20, 82, 54), (242, 196, 78), (126, 198, 162))
    if hue_val < 0.67:
        return ((18, 56, 114), (244, 174, 66), (126, 190, 236))
    return ((64, 28, 86), (242, 196, 94), (156, 178, 214))


def sanitize_anti_slop_palette(palette, fallback_image=None, allow_light=True):
    """Clean any AI-proposed 3-color palette to eliminate AI-slop while preserving vibrant flyer hues."""
    if (
        not isinstance(palette, (list, tuple))
        or len(palette) != 3
        or not all(isinstance(c, str) and re.fullmatch(r'#[a-fA-F0-9]{6}', c.strip()) for c in palette)
    ):
        return _palette(fallback_image) if fallback_image is not None else list(STUDIO_PALETTES[0]['palette'])

    panel_rgb, accent_rgb, detail_rgb = [_hex_to_rgb(c.strip()) for c in palette]
    is_light = allow_light and _perceived_light(panel_rgb) >= 168

    if is_light:
        ph, ps, pv = colorsys.rgb_to_hsv(*(x / 255.0 for x in panel_rgb))
        if is_ai_slop_color(panel_rgb) or ps > 0.14 or pv < 0.90:
            panel_rgb = (247, 244, 238)
        else:
            panel_rgb = tuple(int(round(x * 255)) for x in colorsys.hsv_to_rgb(ph, min(ps, 0.09), max(0.93, min(0.98, pv))))

        ah, asat, aval = colorsys.rgb_to_hsv(*(x / 255.0 for x in accent_rgb))
        if is_ai_slop_color(accent_rgb):
            accent_rgb = _make_rich_panel_from_cluster({'h': ah, 's': max(0.5, asat), 'v': 0.4})
        elif _contrast_ratio(accent_rgb, panel_rgb) < 5.5:
            accent_rgb = _adjust_lightness(accent_rgb, target_v=min(0.36, aval), min_contrast_against=panel_rgb, min_ratio=6.0, lighten=False, max_sat=0.68)

        dh, dsat, dval = colorsys.rgb_to_hsv(*(x / 255.0 for x in detail_rgb))
        if is_ai_slop_color(detail_rgb) or _contrast_ratio(detail_rgb, panel_rgb) < 3.2:
            nh, ns = _refine_brand_hue(dh, max(0.45, dsat), role='panel')
            detail_rgb = _adjust_lightness(
                tuple(int(round(x * 255)) for x in colorsys.hsv_to_rgb(nh, min(ns, 0.62), 0.52)),
                min_contrast_against=panel_rgb,
                min_ratio=3.8,
                lighten=False,
                max_sat=0.62,
            )
            if is_ai_slop_color(detail_rgb):
                detail_rgb = (184, 58, 42)
        return [_rgb_to_hex(c) for c in (panel_rgb, accent_rgb, detail_rgb)]

    # Rich colored dark ground: preserve authentic flyer hue at vibrant jewel depth (NOT flat black!)
    ph, ps, pv = colorsys.rgb_to_hsv(*(x / 255.0 for x in panel_rgb))
    if is_ai_slop_color(panel_rgb) or _contrast_ratio(panel_rgb, (255, 255, 255)) < 7.0:
        panel_rgb = _make_rich_panel_from_cluster({'h': ph, 's': max(0.45, ps), 'v': pv})

    ah, asat, aval = colorsys.rgb_to_hsv(*(x / 255.0 for x in accent_rgb))
    if is_ai_slop_color(accent_rgb) or _contrast_ratio(accent_rgb, panel_rgb) < 5.2:
        accent_rgb = _make_vibrant_accent_from_cluster({'h': ah, 's': max(0.45, asat), 'v': max(0.78, aval)}, panel_rgb)

    dh, dsat, dval = colorsys.rgb_to_hsv(*(x / 255.0 for x in detail_rgb))
    if is_ai_slop_color(detail_rgb) or _contrast_ratio(detail_rgb, panel_rgb) < 3.6:
        detail_rgb = _make_companion_detail(ph, accent_rgb, panel_rgb, {'h': dh, 's': max(0.38, dsat), 'v': max(0.70, dval)})

    return [_rgb_to_hex(c) for c in (panel_rgb, accent_rgb, detail_rgb)]


def _palette(image):
    """Extract a rich, authentic MULTI-COLOR 3-colour palette directly from the flyer's actual colors."""
    clusters, _ = _extract_flyer_clusters(image)
    if not clusters:
        return ['#14171c', '#ffffff', '#c5cbd4']
    # A yellow or orange strap is often larger than the actual navy wordmark.
    primary = next((c for c in clusters if c['weight'] >= .18*clusters[0]['weight']
                    and _contrast_ratio(c['rgb'], (255,255,255)) >= 7), clusters[0])
    panel = primary['rgb']
    if is_ai_slop_color(panel) or _contrast_ratio(panel, (255,255,255)) < 7:
        panel = _make_rich_panel_from_cluster(primary)
    while _contrast_ratio(panel, (255,255,255)) < 7:
        panel = _mix(panel, (0,0,0), .08)
    secondary = next((c for c in clusters if c is not primary
                      and c['weight'] >= .04*primary['weight']
                      and _hue_dist(c['h'], primary['h']) >= .08), None)
    # Keep the hue of the actual second ink. Lift only as much as required
    # for readability. Single-colour logos get a tint, not a new hue.
    accent = (secondary or primary)['rgb']
    for _ in range(24):
        if _contrast_ratio(accent, panel) >= 5.2 and not is_ai_slop_color(accent):
            break
        accent = _mix(accent, (255,255,255), .12)
    detail = _mix(panel, (255,255,255), .73)
    return [_rgb_to_hex(c) for c in (panel, accent, detail)]


def flyer_palette_variations(image):
    """Build 4 genuinely distinct multi-color themes derived directly from THIS flyer's real colors."""
    clusters, _ = _extract_flyer_clusters(image)
    primary_pal = _palette(image)
    p1, a1, d1 = [_hex_to_rgb(c) for c in primary_pal]
    h1, s1, _ = colorsys.rgb_to_hsv(*(x / 255.0 for x in p1))

    variations = [
        {'id': 'flyer_rich', 'name': 'Original inks', 'palette': list(primary_pal)},
    ]

    # 2. Flyer Daylight Split: clean warm tinted paper + Flyer Primary (rich brand dock/ink) + Flyer Accent/Secondary!
    paper = tuple(int(round(x * 255)) for x in colorsys.hsv_to_rgb(h1, 0.035, 0.97))
    c2 = next((c for c in clusters[1:] if _hue_dist(c['h'], clusters[0]['h']) >= 0.08), None) if len(clusters) >= 2 else None
    c3 = next(
        (
            c for c in clusters[1:]
            if c is not c2 and _hue_dist(c['h'], clusters[0]['h']) >= 0.08
            and (c2 is None or _hue_dist(c['h'], c2['h']) >= 0.08)
        ),
        None,
    ) if len(clusters) >= 3 else None

    if c2 is not None:
        h2, s2 = _refine_brand_hue(c2['h'], max(0.55, c2['s']), role='panel')
        if 0.10 <= h2 <= 0.17:
            h2 = 0.075  # Warm burnished amber-bronze on light paper (never muddy olive!)
        paper_detail = _adjust_lightness(
            tuple(int(round(x * 255)) for x in colorsys.hsv_to_rgb(h2, min(s2, 0.72), 0.56)),
            min_contrast_against=paper,
            min_ratio=4.0,
            lighten=False,
            max_sat=0.72,
        )
    else:
        paper_detail = _adjust_lightness(a1, target_v=0.54, min_contrast_against=paper, min_ratio=4.0, lighten=False, max_sat=0.68)
    if is_ai_slop_color(paper_detail):
        paper_detail = (182, 92, 34)
    variations.append({
        'id': 'flyer_daylight',
        'name': 'Flyer Daylight',
        'palette': [_rgb_to_hex(paper), _rgb_to_hex(p1), _rgb_to_hex(paper_detail)],
    })

    # 3. Flyer Contrast: promote 3rd flyer color (or vivid secondary non-olive tone) to primary + flyer gold/brand accents!
    alt_cl = None
    if c2 is not None and not (0.11 <= c2['h'] <= 0.18):
        alt_cl = c2
    elif c3 is not None and not (0.11 <= c3['h'] <= 0.18):
        alt_cl = c3

    if alt_cl is not None:
        inv_panel = _make_rich_panel_from_cluster(alt_cl)
        inv_accent = a1 if _contrast_ratio(a1, inv_panel) >= 5.2 else _make_vibrant_accent_from_cluster(clusters[0], inv_panel)
        inv_detail = _make_companion_detail(alt_cl['h'], inv_accent, inv_panel, third_cluster=clusters[0])
    else:
        # Clean jewel contrast partner (e.g. Crimson+Gold -> Royal Navy+Gold+Coral; Green+Gold -> Deep Ocean Teal+Gold+Mint)
        inv_h = 0.54 if (0.25 <= h1 <= 0.46) else (0.60 if (h1 < 0.08 or h1 >= 0.90) else 0.04)
        inv_panel = _make_rich_panel_from_cluster({'h': inv_h, 's': 0.62, 'v': 0.38})
        inv_accent = a1 if _contrast_ratio(a1, inv_panel) >= 5.2 else _make_vibrant_accent_from_cluster({'h': 0.115, 's': 0.62, 'v': 0.92}, inv_panel)
        inv_detail = _make_companion_detail(inv_h, inv_accent, inv_panel, third_cluster=clusters[0] if clusters else None)
    variations.append({
        'id': 'flyer_inverted',
        'name': 'Flyer Contrast',
        'palette': [_rgb_to_hex(inv_panel), _rgb_to_hex(inv_accent), _rgb_to_hex(inv_detail)],
    })

    # 4. Flyer Deep Studio: richer moody shade of Flyer Primary + bright Flyer Accent + Flyer 3rd tone
    deep_panel = _mix(p1, (10, 12, 16), 0.42)
    variations.append({
        'id': 'flyer_studio',
        'name': 'Flyer Deep Studio',
        'palette': [_rgb_to_hex(deep_panel), _rgb_to_hex(a1), _rgb_to_hex(d1)],
    })
    return variations


def _border_color(small):
    w, h = small.size
    samples = []
    step_x = max(1, w // 12)
    step_y = max(1, h // 12)
    for x in range(0, w, step_x):
        samples.append(small.getpixel((x, 0)))
        samples.append(small.getpixel((x, h - 1)))
    for y in range(0, h, step_y):
        samples.append(small.getpixel((0, y)))
        samples.append(small.getpixel((w - 1, y)))
    rs = sorted(c[0] for c in samples)
    gs = sorted(c[1] for c in samples)
    bs = sorted(c[2] for c in samples)
    mid = len(samples) // 2
    return (rs[mid], gs[mid], bs[mid])


def _detect_logo_box(art, lines=None):
    """Locate a compact brand logo / emblem in the upper flyer header area (never full-width body text)."""
    small = art.copy()
    small.thumbnail((160, 220))
    w, h = small.size
    top_h = max(20, int(h * 0.28))
    strip = small.crop((0, 0, w, top_h))
    bg = _border_color(strip)
    br, bg_g, bb = bg

    # Build foreground mask of graphic pixels distinct from top header backdrop
    fg = [
        1 if max(abs(c[0] - br), abs(c[1] - bg_g), abs(c[2] - bb)) > 30 else 0
        for c in strip.getdata()
    ]
    # Mask out long multi-word OCR headline text lines (keep short 1-2 word brand badges/logos)
    if lines:
        for entry in lines:
            txt = (entry.get('text') or '').strip()
            bx0, by0, bx1, by1 = entry['box']
            if by0 >= 0.28:
                continue
            words = txt.split()
            if len(words) >= 4 or (bx1 - bx0) > 0.62:
                ix0, iy0 = max(0, int(bx0 * w)), max(0, int(by0 * h))
                ix1, iy1 = min(w, int(bx1 * w) + 1), min(top_h, int(by1 * h) + 1)
                for yy in range(iy0, iy1):
                    row_off = yy * w
                    for xx in range(ix0, ix1):
                        fg[row_off + xx] = 0

    # Find compact bounding cluster in top-left, top-center, or top-right header slots
    best = None
    best_score = 0.0
    zones = [
        (0, int(w * 0.45)),          # top-left logo
        (int(w * 0.22), int(w * 0.78)),  # top-center logo
        (int(w * 0.55), w),          # top-right logo
    ]
    for zx0, zx1 in zones:
        xs, ys = [], []
        for yy in range(top_h):
            off = yy * w
            for xx in range(zx0, zx1):
                if fg[off + xx]:
                    xs.append(xx)
                    ys.append(yy)
        if len(xs) < 28:
            continue
        x0, x1 = min(xs), max(xs) + 1
        y0, y1 = min(ys), max(ys) + 1
        bw, bh = x1 - x0, y1 - y0
        area_frac = (bw * bh) / float(w * h)
        if not (0.012 <= area_frac <= 0.16):
            continue
        aspect = bw / max(1.0, float(bh))
        if not (0.45 <= aspect <= 4.8):
            continue
        density = len(xs) / float(max(1, bw * bh))
        if density < 0.14:
            continue
        score = density * min(0.10, area_frac) * 100.0
        if score > best_score:
            best_score = score
            pad_x = max(2, int(bw * 0.08))
            pad_y = max(2, int(bh * 0.10))
            best = [
                round(max(0.0, (x0 - pad_x) / w), 4),
                round(max(0.0, (y0 - pad_y) / h), 4),
                round(min(1.0, (x1 + pad_x) / w), 4),
                round(min(1.0, (y1 + pad_y) / h), 4),
            ]
    return best


def _find_smart_visual_crop(art, lines=None):
    """
    Isolate ONLY the key visual / product photo / portrait / graphic focal region from a full-bleed
    flyer using fast 2D integral-image saliency minus strong OCR text & footer penalties — never
    dumping the cluttered text-heavy flyer or bottom contact bar into the banner.
    Returns `(box, quality_score)`.
    """
    gw, gh = 84, 112
    small = art.resize((gw, gh), Image.Resampling.BILINEAR).convert('RGB')
    blurred = small.filter(ImageFilter.GaussianBlur(2.2))
    edges = small.convert('L').filter(ImageFilter.FIND_EDGES)

    s_px = list(small.getdata())
    b_px = list(blurred.getdata())
    e_px = list(edges.getdata())
    border = _border_color(small)
    br, bg_g, bb = border

    # 1. Build per-pixel visual richness map (high on photos, products, portraits, illustrations; negative on flat backdrop)
    grid = [0.0] * (gw * gh)
    fg_mask = [0] * (gw * gh)
    for idx in range(gw * gh):
        r, g, b = s_px[idx]
        rb, gb, bb_p = b_px[idx]
        local_detail = (abs(r - rb) + abs(g - gb) + abs(b - bb_p)) / 90.0
        edge_val = e_px[idx] / 70.0
        bg_diff = max(abs(r - br), abs(g - bg_g), abs(b - bb)) / 85.0
        chroma = (max(r, g, b) - min(r, g, b)) / 180.0
        if bg_diff >= 0.24 or local_detail >= 0.20:
            fg_mask[idx] = 1
        # Reward photographic/illustrative visual substance; strongly penalize flat solid flyer background
        if bg_diff < 0.16 and local_detail < 0.14:
            val = -0.75
        else:
            val = min(2.4, local_detail * 0.95 + edge_val * 0.55 + min(1.0, bg_diff) * 0.72 + chroma * 0.42)
        grid[idx] = val

    # 2. Strongly penalize OCR text paragraphs, bullet lists, and bottom contact strips so we NEVER crop text!
    ocr_rects = []
    if lines:
        for entry in lines:
            bx0, by0, bx1, by1 = entry['box']
            txt = (entry.get('text') or '').strip()
            px0 = max(0, int((bx0 - 0.018) * gw))
            py0 = max(0, int((by0 - 0.014) * gh))
            px1 = min(gw, int((bx1 + 0.018) * gw) + 1)
            py1 = min(gh, int((by1 + 0.014) * gh) + 1)
            ocr_rects.append((px0, py0, px1, py1))
            is_contact = bool(_extract_phones(txt) or _extract_web(txt))
            penalty = 4.8 if (is_contact or by0 >= 0.78) else 3.4
            for yy in range(py0, py1):
                off = yy * gw
                for xx in range(px0, px1):
                    grid[off + xx] -= penalty
                    fg_mask[off + xx] = 0

    # Penalize bottom footer strip (y >= 0.80) where flyers place phone/website bars
    foot_row = int(gh * 0.80)
    for yy in range(foot_row, gh):
        off = yy * gw
        for xx in range(gw):
            grid[off + xx] -= 3.0
            fg_mask[off + xx] = 0

    # 3. 2D summed-area table for O(1) candidate window evaluation
    stride = gw + 1
    sat = [0.0] * ((gh + 1) * stride)
    for yy in range(gh):
        row_acc = 0.0
        g_off = yy * gw
        s_cur = (yy + 1) * stride
        s_prev = yy * stride
        for xx in range(gw):
            row_acc += grid[g_off + xx]
            sat[s_cur + xx + 1] = sat[s_prev + xx + 1] + row_acc

    def rect_sum(x0, y0, x1, y1):
        return sat[y1 * stride + x1] - sat[y0 * stride + x1] - sat[y1 * stride + x0] + sat[y0 * stride + x0]

    # Candidate focal windows strictly above footer & <= 52% of flyer area (NEVER the full cluttered flyer!)
    best_score = -1e9
    best_rect = None
    max_y_end = int(gh * 0.82)
    win_specs = [
        (0.36, 0.30), (0.44, 0.34), (0.50, 0.38), (0.54, 0.42),
        (0.42, 0.46), (0.48, 0.48), (0.60, 0.36), (0.68, 0.40),
        (0.34, 0.44), (0.76, 0.34), (0.46, 0.28),
    ]
    for wf, hf in win_specs:
        ww = max(16, int(round(gw * wf)))
        wh = max(16, int(round(gh * hf)))
        if (ww * wh) / float(gw * gh) > 0.52:
            continue
        for y0 in range(0, max(1, max_y_end - wh + 1), 2):
            for x0 in range(0, gw - ww + 1, 2):
                raw_sum = rect_sum(x0, y0, x0 + ww, y0 + wh)
                mean_val = raw_sum / float(ww * wh)
                if mean_val < 0.26:
                    continue
                area_weight = ((ww * wh) / float(gw * gh)) ** 0.35
                # Avoid slicing a subject at the frame edge. Reward whitespace
                # and clean, quiet boundaries around the selected window.
                x1, y1 = x0+ww, y0+wh
                rim = raw_sum - rect_sum(x0+1, y0+1, x1-1, y1-1)
                boundary = max(0, rim/(2*(ww+wh)-4))
                sc = (mean_val - .20*boundary) * area_weight
                if sc > best_score:
                    best_score = sc
                    best_rect = (x0, y0, x0 + ww, y0 + wh)

    if best_rect is None:
        return None, 0.0

    # Tighten the winning focal window to hug the actual non-text visual artwork cleanly
    rx0, ry0, rx1, ry1 = best_rect
    xs, ys = [], []
    for yy in range(ry0, ry1):
        off = yy * gw
        for xx in range(rx0, rx1):
            if fg_mask[off + xx]:
                xs.append(xx)
                ys.append(yy)
    if len(xs) >= 40:
        tx0, tx1 = max(rx0, min(xs) - 1), min(rx1, max(xs) + 2)
        ty0, ty1 = max(ry0, min(ys) - 1), min(ry1, max(ys) + 2)
        if (tx1 - tx0) >= 14 and (ty1 - ty0) >= 14:
            rx0, ry0, rx1, ry1 = tx0, ty0, tx1, ty1

    return [
        round(rx0 / gw, 4),
        round(ry0 / gh, 4),
        round(rx1 / gw, 4),
        round(ry1 / gh, 4),
    ], best_score


def _text_coverage(box, lines):
    x, y, r, b = box
    covered = 0
    for entry in lines or ():
        if entry.get('confidence', 90) < 45:
            continue
        l, t, right, bottom = entry['box']
        covered += max(0, min(r,right)-max(x,l))*max(0, min(b,bottom)-max(y,t))
    return covered/((r-x)*(b-y))


def _hero(art, lines=None):
    """
    Isolate ONLY the key visual artwork, product photo, or brand logo from the flyer —
    avoiding cluttered text paragraphs and bottom contact strips.
    """
    small = art.copy()
    small.thumbnail((300, 380))
    w, h = small.size
    border = _border_color(small)
    light_backdrop = min(border) >= 180

    # Framed-card shortcut ONLY for light-paper flyers with a distinct non-footer middle graphic panel
    if light_backdrop:
        mask = Image.new('L', small.size)
        mask.putdata([255 if min(c) < 180 else 0 for c in small.getdata()])
        levels = list(mask.resize((1, h), Image.Resampling.BOX).getdata())
        busy = [i for i, v in enumerate(levels) if v > 45]
        if busy:
            spans = []
            start = prev = busy[0]
            for y in busy[1:]:
                if y - prev > max(3, 0.018 * h):
                    spans.append((start, prev + 1))
                    start = y
                prev = y
            spans.append((start, prev + 1))
            # Exclude bottom contact footer strips (y >= 0.72) from framed-hero selection
            non_footer_spans = [sp for sp in spans if sp[0] < 0.72 * h]
            if non_footer_spans:
                top, end = max(non_footer_spans, key=lambda span: sum(levels[slice(*span)]))
                if 0.13 * h <= (end - top) <= 0.72 * h:
                    while end < h and levels[end] > 4:
                        end += 1
                    while top and levels[top - 1] > 4:
                        top -= 1
                    band = mask.crop((0, top, w, end)).resize((w, 1), Image.Resampling.BOX)
                    columns = [i for i, val in enumerate(band.getdata()) if val > 12]
                    if columns:
                        cand = [
                            max(0.0, columns[0] / w - 0.02),
                            max(0.0, top / h - 0.003),
                            min(1.0, columns[-1] / w + 0.025),
                            min(1.0, end / h + 0.012),
                        ]
                        # A solid framed wordmark is itself the artwork. Cutting
                        # around its display lettering leaves only a blank corner.
                        density = sum(levels[top:end]) / (255*(end-top))
                        framed = density > .32 and cand[1] < .35
                        if (cand[3]-cand[1] <= .74 and cand[1] < .68 and cand[3] < .84
                                and (framed or _text_coverage(cand, lines) < .16)):
                            return cand

    # Smart non-text visual saliency search to extract ONLY the key product photo / portrait / graphic!
    smart_box, smart_score = _find_smart_visual_crop(art, lines)
    if smart_box and smart_score >= 0.22:
        return smart_box

    # Text-only flyer fallback: isolate ONLY the clean brand logo / top emblem instead of showing dense flyer text!
    logo_box = _detect_logo_box(art, lines)
    if logo_box:
        return logo_box

    if smart_box:
        return smart_box

    # Last-resort footer-trimmed top visual band (never full 100% cluttered flyer)
    if lines:
        footer_ys = [
            entry['box'][1] for entry in lines
            if entry['box'][1] >= 0.72 and (_extract_phones(entry.get('text', '')) or _extract_web(entry.get('text', '')))
        ]
        if footer_ys:
            cut = max(0.42, min(footer_ys) - 0.025)
            return [0.0, 0.0, 1.0, round(min(0.75, cut), 4)]
    return [0.05, 0.05, 0.95, 0.62]


def _wordmark(art, upper):
    """Retain a small printed logo above the main design even when OCR misses it."""
    if not 0.035 < upper < 0.5:
        return None
    strip = art.crop((0, 0, art.width, int(upper * art.height)))
    background = Image.new('RGB', strip.size, strip.getpixel((0, 0)))
    channels = ImageChops.difference(strip, background).split()
    diff = ImageChops.lighter(ImageChops.lighter(*channels[:2]), channels[2])
    box = diff.point(lambda n: 255 if n > 120 else 0).getbbox()
    if not box:
        return None
    mark = strip.crop(box)
    if mark.width < art.width * 0.1 or mark.height < 4 or mark.width < 2 * mark.height:
        return None
    mark.putalpha(diff.crop(box).point(lambda n: min(255, max(0, (n - 64) * 2))))
    return ImageOps.contain(mark, (390, 35), Image.Resampling.LANCZOS)


def _clean_ocr_text(raw_text):
    text = raw_text.replace('\r', ' ').replace('\n', ' ')
    text = re.sub(r'\s+', ' ', text).strip(' \t\n|•_*·~`^—–»«›‹▸▪■●○◆◇✓✔✗>-')
    # Strip OCR bullet-dot misreads where "• Item" becomes "e Item" or "o Item"
    text = re.sub(r'^[eo°•»«›‹*]+\s+(?=[A-Z0-9₦$£€])', '', text)
    if '{' in text and ')' in text and '}' not in text:
        text = text.replace('{', '(')
    text = re.sub(r'^Ist (?=[Ff]loor)', '1st ', text)
    # Repair broken spaces inside obvious URLs and emails
    text = re.sub(r'\b(https?://|www\.)\s+([a-z0-9-])', r'\1\2', text, flags=re.I)
    text = re.sub(r'([a-z0-9-])\s*\.\s*(com\.ng|org\.ng|edu\.ng|gov\.ng|com|ng|org|net|co|io|ai|africa|uk)\b', r'\1.\2', text, flags=re.I)
    text = re.sub(r'([a-z0-9._%+-]+)\s*@\s*([a-z0-9.-]+\.[a-z]{2,})', r'\1@\2', text, flags=re.I)
    # Repair common OCR Naira symbol misreads on clearly comma-formatted amounts (e.g. N75,000 / #75,000 / NGN 75,000)
    text = re.sub(r'(?<!\w)(?:NGN\s*|[#N]\s?)(?=\d{1,3}(?:,\d{3})+(?:\.\d{2})?(?!\d))', '₦', text)
    # Fix common OCR 'lkeja' / 'Al' slip inside uppercase/title words
    text = re.sub(r'\blkeja\b', 'Ikeja', text)
    text = re.sub(r'\bAl\b(?=\s+(?:&|and|Tech|Bootcamp|Course|Training|Summit|Class))', 'AI', text)
    return text.strip(' \t\n|•_*·»«')


def _is_noise(text, confidence):
    if not text or len(text) < 2:
        return True
    non_space = re.sub(r'\s+', '', text)
    if not non_space:
        return True
    alnum = re.findall(r'[A-Za-z0-9₦$£€@]', non_space)
    if not alnum:
        return True
    ratio = len(alnum) / len(non_space)
    if ratio < 0.42 and confidence < 75:
        return True
    if len(non_space) <= 2 and not re.search(r'[₦$£€%]|\d', non_space) and confidence < 85:
        return True
    # Pure repeated characters like "=====", "oooo", "||||"
    if len(set(non_space.lower())) == 1 and len(non_space) >= 3:
        return True
    return False


def _extract_web(text):
    pattern = re.compile(
        r'(?:https?://|www\.)[\w./?=&%-]+|'
        r'[\w.+-]+@[\w.-]+\.[a-z]{2,}|'
        r'\b(?:[a-z0-9-]+\.)+(?:com\.ng|org\.ng|edu\.ng|gov\.ng|co\.uk|com|ng|net|org|co|io|ai|app|africa|store|shop|tech|media|info|biz|tv|edu)\b[\w./?=&%-]*',
        re.I,
    )
    hits = []
    for match in pattern.finditer(text):
        item = match.group(0).rstrip('.,;:!?)]}')
        if len(item) >= 4 and item not in hits:
            hits.append(item)
    return hits


def _canonical_phone_key(value):
    digits = re.sub(r'\D', '', value or '')
    if digits.startswith('234') and len(digits) == 13:
        return '0' + digits[3:]
    return digits


def _extract_phones(text):
    found = []
    seen_keys = set()

    def register(raw_num):
        cleaned = re.sub(r'\s+', ' ', raw_num).strip(' .,-/|')
        digits = re.sub(r'\D', '', cleaned)
        if not (8 <= len(digits) <= 15):
            return
        # Avoid matching years / date ranges like 2026-2027
        if re.fullmatch(r'(?:19|20)\d{2}[\s/-]+(?:19|20)\d{2}', cleaned):
            return
        key = _canonical_phone_key(cleaned)
        if key not in seen_keys:
            seen_keys.add(key)
            found.append(cleaned)

    for match in re.findall(r'(?<!\w)\+?\d[\d() .-]{6,}\d(?!\w)', text):
        register(match)

    # Second pass: repair OCR O/l/I/| confusions inside phone-like runs (e.g. +234 8l4 826 l585 or 08O12345678)
    if not found or re.search(r'(?:\+234|tel|phone|call|whatsapp|hotline|mobile)', text, re.I):
        candidate_re = re.compile(r'(?<!\w)\+?[\dOoIl|][\dOoIl|() .-]{7,}[\dOoIl|](?!\w)')
        for raw in candidate_re.findall(text):
            letters = sum(1 for ch in raw if ch in 'OoIl|')
            digits_raw = sum(1 for ch in raw if ch.isdigit())
            # Require predominantly digits so ordinary words are never converted
            if digits_raw >= 6 and letters <= 4:
                repaired = raw.translate(_OCR_DIGIT_MAP)
                repaired = re.sub(r'\s+', ' ', repaired).strip(' .,-/|')
                register(repaired)
    return found


def _order_entries(entries):
    """Order OCR entries cleanly, preserving 2-column sections and merging split baselines."""
    if len(entries) <= 1:
        return entries
    ordered = sorted(entries, key=lambda e: (round((e['box'][1] + e['box'][3]) / 2, 3), e['box'][0]))

    # Merge tiny horizontal splits on the exact same baseline (only when very close)
    merged = []
    for item in ordered:
        if merged:
            prev = merged[-1]
            px0, py0, px1, py1 = prev['box']
            x0, y0, x1, y1 = item['box']
            p_mid = (py0 + py1) / 2
            c_mid = (y0 + y1) / 2
            p_h = max(0.01, py1 - py0)
            gap = x0 - px1
            same_row = abs(p_mid - c_mid) <= min(0.014, p_h * 0.55)
            # Only merge tight horizontal continuations (never merge distinct 2-column cells or separated contact pairs)
            if same_row and -0.008 <= gap <= 0.028 and not (_extract_phones(prev['text']) or _extract_web(prev['text'])):
                prev['text'] = f"{prev['text']} {item['text']}".strip()
                prev['box'] = [min(px0, x0), min(py0, y0), max(px1, x1), max(py1, y1)]
                prev['confidence'] = (prev['confidence'] + item['confidence']) / 2
                continue
        merged.append(dict(item))

    # Detect clean 2-column zones (left col x1 <= 0.54, right col x0 >= 0.44 in overlapping y band)
    # Group items into vertical clusters separated by full-width spanning lines.
    result = []
    bucket = []

    def flush_bucket():
        if not bucket:
            return
        left_col = [e for e in bucket if e['box'][2] <= 0.54]
        right_col = [e for e in bucket if e['box'][0] >= 0.44 and e not in left_col]
        others = [e for e in bucket if e not in left_col and e not in right_col]
        if len(left_col) >= 2 and len(right_col) >= 2 and not others:
            left_y = (min(e['box'][1] for e in left_col), max(e['box'][3] for e in left_col))
            right_y = (min(e['box'][1] for e in right_col), max(e['box'][3] for e in right_col))
            overlap = min(left_y[1], right_y[1]) - max(left_y[0], right_y[0])
            if overlap > 0.03:
                result.extend(sorted(left_col, key=lambda e: e['box'][1]))
                result.extend(sorted(right_col, key=lambda e: e['box'][1]))
                bucket.clear()
                return
        result.extend(bucket)
        bucket.clear()

    for entry in merged:
        x0, _, x1, _ = entry['box']
        spans_center = x0 < 0.42 and x1 > 0.58
        if spans_center:
            flush_bucket()
            result.append(entry)
        else:
            bucket.append(entry)
    flush_bucket()
    return result


def _clean_cta_label(text):
    cleaned = text.strip(' .!?:;-•')
    if cleaned.isupper() and len(cleaned) > 4:
        return cleaned.capitalize()
    return cleaned


def _suggest_campaign_url(site, phones):
    val = (site or '').strip()
    if val:
        if '@' in val and not val.startswith('@') and not val.lower().startswith('http'):
            return f'mailto:{val}'
        if val.startswith('@'):
            handle = re.sub(r'[^A-Za-z0-9._-]', '', val[1:])
            return f'https://instagram.com/{handle}' if handle else ''
        if re.match(r'^https?://', val, re.I):
            return val
        if '.' in val and ' ' not in val:
            return f'https://{val}'
    for p in phones:
        digits = re.sub(r'\D', '', p)
        if digits.startswith('0') and len(digits) == 11 and digits[1] in '789':
            digits = '234' + digits[1:]
        if 10 <= len(digits) <= 15:
            return f'https://wa.me/{digits}'
    return ''


def analyse(art, raw, use_ai=False, exclude_design=None):
    """Analyse recognised flyer lines (+ optional Vision/LLM Smart Director) into banner scenes."""
    lines = json.loads(raw)
    if not isinstance(lines, list) or len(lines) > 300:
        raise ValueError('Choose a flyer with fewer lines.')

    validated = []
    for line in lines:
        if not isinstance(line, dict) or not isinstance(line.get('text'), str):
            raise ValueError('Invalid recognised text.')
        box = line.get('box')
        if not isinstance(box, (list, tuple)) or len(box) != 4:
            raise ValueError('Invalid text location.')
        x, y, r, b = box
        if not (0 <= x < r <= 1 and 0 <= y < b <= 1):
            raise ValueError('Invalid text location.')
        confidence = float(line.get('confidence', 80))
        cleaned = _clean_ocr_text(line['text'])
        if not 2 <= len(cleaned) <= 180:
            continue
        validated.append({
            'text': cleaned,
            'raw_text': line['text'],
            'box': [float(x), float(y), float(r), float(b)],
            'confidence': confidence,
        })

    ordered = _order_entries(validated)
    hero = _hero(art, ordered)
    small_chk = art.copy()
    small_chk.thumbnail((120, 120))
    light_backdrop = min(_border_color(small_chk)) >= 180
    framed_hero = hero != [0, 0, 1, 1] and hero[1] > 0.03 and hero[3] < 0.85

    brand = action = site = ''
    phones, address, extras, offers, points, headline, unsure = [], [], [], [], [], [], []
    sections = []  # list of (heading, items) when explicit section headers are found
    active_section = None
    heading = ''

    def _add_phone_list(nums):
        existing_keys = {_canonical_phone_key(p) for p in phones}
        for num in nums:
            key = _canonical_phone_key(num)
            if key and key not in existing_keys:
                existing_keys.add(key)
                phones.append(num)

    for entry in ordered:
        text = entry['text']
        x, y, r, b = entry['box']
        middle = (y + b) / 2.0
        confidence = entry['confidence']

        # Mark contact repairs for review. Missing digits cannot be inferred.
        repaired = re.sub(r'\b(www\.[a-z0-9-]{3,})(com|org|net)\b',r'\1.\2',text,flags=re.I)
        if repaired != text:
            unsure.append(text)
            text = repaired
        webs = _extract_web(text)
        numbers = []
        for number in _extract_phones(text):
            key = _canonical_phone_key(number)
            if re.match(r'^(?:0[789]|234[789])', key) and len(key) != 11:
                unsure.append(number)
            else:
                numbers.append(number)
        if not numbers and not webs and re.fullmatch(r'(?:contacts?|mobile|phone|tel)?[:\s+()\d.-]*\d{7,}', text, re.I):
            unsure.append(text)
            continue

        # Handle lines containing website/email + social handle or separator (e.g. "www.apex.ng | @apex")
        if webs:
            if not site:
                site = webs[0]
            for extra_web in webs:
                if extra_web != site and extra_web not in extras:
                    extras.append(extra_web)
            # Also check if a phone number or @handle shares the same footer line
            if numbers:
                _add_phone_list(numbers)
            handles = re.findall(r'(?<!\w)@[A-Za-z0-9._]{2,30}', text)
            for h in handles:
                if h.lower() != site.lower() and h not in extras:
                    extras.append(h)
            continue

        if numbers:
            _add_phone_list(numbers)
            continue

        if re.fullmatch(r'(?:contact[s]?|visit|call|tel|phone|whatsapp|location|address|hotline|email)[:\s-]*', text, re.I):
            continue

        if _is_noise(text, confidence):
            if confidence >= 20 and len(text) >= 2:
                unsure.append(text)
            continue

        if confidence < 36 or (len(text) <= 4 and confidence < 70 and not _PRICE_PATTERN.search(text)):
            unsure.append(text)
            continue

        if _CTA_PATTERN.fullmatch(text):
            if not action:
                action = _clean_cta_label(text)
            continue

        if framed_hero and middle < hero[1] and not brand:
            brand = text
            continue

        if not framed_hero and middle < 0.22 and not brand and len(text) <= 48 and not _GENERIC_BRAND_SKIP.fullmatch(text) and not _PRICE_PATTERN.search(text):
            brand = text
            continue

        if framed_hero and hero[1] <= middle <= hero[3] and x < hero[2] and r > hero[0]:
            headline.append(text)
            # Always keep explicit prices/discounts, and keep multi-word hero offers on dark-card flyers.
            if _PRICE_PATTERN.search(text) or (not light_backdrop and len(text.split()) >= 3):
                offers.append(text)
            continue

        if re.fullmatch(r'[hk]ey\s+highlights[: ]*', text, re.I):
            heading = 'Key highlights'
            continue
        if _SECTION_HEADING_PATTERN.match(text):
            sec_title = text.rstrip(': -').strip()
            if sec_title.isupper():
                sec_title = sec_title.title()
            else:
                sec_title = sec_title[:1].upper() + sec_title[1:]
            heading = sec_title
            active_section = (sec_title, [])
            sections.append(active_section)
            continue

        if _ADDRESS_PATTERN.search(text) or (address and middle > 0.87 and len(text) > 10):
            cleaned_addr = re.sub(r'^(?:location|address|venue)\b[ :]*', '', text, flags=re.I).strip()
            if cleaned_addr:
                if active_section is not None and re.search(r'cohort|event|venue|schedule', active_section[0], re.I):
                    active_section[1].append(cleaned_addr)
                else:
                    address.append(cleaned_addr)
            continue

        if _URGENCY_PATTERN.search(text):
            extras.insert(0, text)
            continue

        if text.startswith('@') or (text.isupper() and len(text) > 5 and middle > 0.78 and active_section is None):
            if (extras and extras[-1].startswith('@') and text.isupper()
                    and re.search(r'\b(?:LTD|LIMITED|LLC|INC|PLC)\.?$', text)):
                extras[-1] += ' ' + text
            else:
                extras.append(text)
            continue

        if active_section is not None:
            active_section[1].append(text)
            continue

        if (len(text) > 33 or len(text.split()) >= 6) and not (middle < 0.42 and len(text) <= 56):
            points.append(text)
        else:
            offers.append(text)

    training = re.search(
        r'\b(training|skills|classes|courses?|internship|programmes?|bootcamp|academy)\b',
        ' '.join([brand] + headline + points + offers + [s[0] for s in sections]),
        re.I,
    )
    pages = []

    def add(title, items):
        deduped = []
        seen = set()
        for it in items:
            s = it.strip()
            if not s:
                continue
            k = s.lower()
            if k not in seen:
                seen.add(k)
                deduped.append(s)
        if deduped:
            pages.append(dict(title=title, items=deduped))

    # Build scenes cleanly while preserving exact deterministic output on standard framed flyers
    # A stacked display title often spans two separate OCR lines. Preserve
    # their wording, and use the title as the heading rather than two bullets.
    display = [e for e in validated if e['text'] in offers and e['box'][1] < .45
               and e['box'][3] - e['box'][1] >= .043]
    display.sort(key=lambda e:e['box'][1])
    title = ' '.join(e['text'] for e in display[:2])
    if title and len(title) <= 64 and len(offers)>min(2,len(display)) and not training:
        add(title, [item for item in offers if item not in [e['text'] for e in display[:2]]])
    elif offers:
        add('Programmes available' if training else 'Featured offer', offers)
    for sec_title, sec_items in sections:
        if sec_items:
            add(sec_title, sec_items)
    if points:
        add(heading if (heading and not sections) else 'Highlights', points)

    if address or extras:
        if not brand and any(t.startswith('&') for t in extras):
            unsure.extend(t for t in extras if t.isupper())
            extras = [t for t in extras if not t.isupper()]
        title = extras.pop(0) if extras and re.search('limited|deadline|offer', extras[0], re.I) else 'Contact details'
        add(title, ([' '.join(address)] if address else []) + extras or [title])

    # If the flyer only had display text inside the hero box, surface it cleanly rather than an empty slide
    if not pages and headline:
        add(brand or 'Featured offer', headline[:5])
    if not pages:
        fallback_item = site or action or brand or ' '.join(phones)
        add('More information', [fallback_item] if fallback_item else ['Review and enter your flyer highlights'])

    # Trim oversized page count to max 6 scenes by keeping richest scenes
    if len(pages) > 6:
        pages = pages[:6]

    lead_title = pages[0]['title'] if pages else ''
    campaign_title = (
        f'{brand} — {lead_title}'
        if (brand and lead_title and brand.lower() not in lead_title.lower() and lead_title not in ('Overview', 'More information', 'Featured offer'))
        else (brand or lead_title or 'Sponsored campaign')
    )[:80]

    brand_palette = _palette(art)
    flyer_themes = flyer_palette_variations(art)
    logo_box = _detect_logo_box(art, ordered)
    if logo_box:
        # Reject a false logo taken from inside the main picture.
        lx, ly, lr, lb = logo_box
        overlap = max(0, min(lr,hero[2])-max(lx,hero[0])) * max(0, min(lb,hero[3])-max(ly,hero[1]))
        if overlap > .5*(lr-lx)*(lb-ly) and hero != logo_box:
            logo_box = None
    hero_area = max(0.0, (hero[2] - hero[0]) * (hero[3] - hero[1]))
    visual_mode = 'logo' if (
        (logo_box and hero == logo_box)
        or (hero_area <= 0.14 and hero[1] < 0.28)
    ) else 'subject'

    # Put THIS flyer's 4 real multi-color variations first, followed by fallback curated studio palettes
    seen_pal = set()
    merged_presets = []
    for preset in flyer_themes + list(STUDIO_PALETTES):
        key = ','.join(c.lower() for c in preset['palette'])
        if key not in seen_pal:
            seen_pal.add(key)
            merged_presets.append(preset)

    # Keep the default stable between edits. Shuffle is explicit.
    picked_design = 'editorial_split' if not exclude_design else pick_design(
        art, brand=brand, title=lead_title, exclude=exclude_design)
    margin_x, margin_y = .17*(hero[2]-hero[0]), .17*(hero[3]-hero[1])
    wider = [max(0,hero[0]-margin_x), max(0,hero[1]-margin_y),
             min(1,hero[2]+margin_x), min(1,hero[3]+margin_y)]
    base = dict(
        alternate_box=wider,
        brand=brand,
        action=action,
        site=site,
        phones=list(dict.fromkeys(phones)),
        pages=pages,
        hero=hero,
        logo_box=logo_box,
        visual_mode=visual_mode,
        palette=list(brand_palette),
        brand_palette=list(brand_palette),
        design=picked_design,
        design_options=list(STORY_DESIGNS),
        palette_presets=merged_presets,
        uncertain=list(dict.fromkeys(unsure)),
        original=[line['raw_text'] for line in validated],
        campaign_title=campaign_title,
        campaign_url=_suggest_campaign_url(site, phones),
        reader_mode='ocr_smart',
        reader_note='Multi-pass contrast OCR extracted and structured the flyer copy.',
    )

    if use_ai:
        try:
            from app.utils.ad_vision import enhance_flyer_analysis
            enhanced = enhance_flyer_analysis(art, ordered, base)
            if enhanced['hero'] != hero:
                enhanced['alternate_box'] = hero
                # Reject a low-information or text-heavy vision selection.
                chosen = enhanced['hero']
                pixels = art.crop(tuple(round(v*art.size[i%2]) for i,v in enumerate(chosen)))
                lo, hi = pixels.convert('L').getextrema() or (0,0)
                if (hi-lo < 25 or _text_coverage(chosen, ordered) > .23
                        and _text_coverage(hero, ordered) < .12):
                    enhanced.update(hero=hero, visual_mode=visual_mode, alternate_box=chosen)
            if exclude_design and enhanced.get('design') == exclude_design:
                enhanced['design'] = pick_design(art, brand=enhanced.get('brand', brand), title=lead_title, exclude=exclude_design)
            return enhanced
        except Exception:
            pass
    return base


def pick_design(art=None, *, brand='', title='', variation=0, exclude=None):
    """Select an advanced layout design deterministically with variety across flyers & generations."""
    import hashlib
    h = hashlib.md5()
    if art is not None:
        tiny = art.resize((24, 24), Image.Resampling.BOX).convert('RGB')
        h.update(tiny.tobytes())
    h.update(f'{brand}|{title}|{variation}'.encode('utf-8', errors='ignore'))
    idx = int.from_bytes(h.digest()[:4], 'big') % len(DESIGN_IDS)
    chosen = DESIGN_IDS[idx]
    if exclude and chosen == exclude:
        chosen = DESIGN_IDS[(idx + 1) % len(DESIGN_IDS)]
    return chosen


def _theme_tokens(panel_hex, accent_hex, detail_hex):
    """Build a complete, WCAG-verified multi-color token set derived from all 3 flyer colours."""
    panel_rgb = _hex_to_rgb(panel_hex)
    accent_rgb = _hex_to_rgb(accent_hex)
    detail_rgb = _hex_to_rgb(detail_hex)
    is_light = _contrast_ratio(panel_rgb, (0,0,0)) > _contrast_ratio(panel_rgb, (255,255,255))

    ink = (18, 22, 28) if is_light else (252, 251, 248)
    if _contrast_ratio(panel_rgb, ink) < 4.5:
        ink = (0,0,0) if is_light else (255,255,255)
    ink_muted = _mix(ink, panel_rgb, 0.19)
    if _contrast_ratio(ink_muted, panel_rgb) < 4.5:
        ink_muted = ink
    hairline = _mix(detail_rgb, panel_rgb, 0.62) if not is_light else _mix(accent_rgb, panel_rgb, 0.72)

    if is_light:
        # Multi-color editorial daylight: warm flyer-tinted paper + rich flyer primary + secondary hue!
        if _contrast_ratio(detail_rgb, panel_rgb) >= 3.3:
            accent_on_panel = detail_rgb
        elif _contrast_ratio(accent_rgb, panel_rgb) >= 3.6:
            accent_on_panel = accent_rgb
        else:
            accent_on_panel = ink

        detail_on_panel = accent_rgb if _contrast_ratio(accent_rgb, panel_rgb) >= 3.4 else accent_on_panel
        grad_start = panel_rgb
        grad_end = _mix(panel_rgb, accent_rgb, 0.10)
        grad_tint = _mix(panel_rgb, detail_rgb, 0.12)
        stage_bg = _mix(panel_rgb, accent_rgb, 0.14)
        surface = _mix(panel_rgb, (255, 255, 255), 0.72)
        surface_alt = _mix(panel_rgb, detail_rgb, 0.09)
        surface_border = _mix(accent_rgb, panel_rgb, 0.62)
        badge_bg = _mix(panel_rgb, detail_rgb, 0.14)
        footer_bg = accent_rgb if _perceived_light(accent_rgb) < 118 else (18, 24, 34)
        footer_ink = (252, 251, 248)
        footer_muted = _mix(footer_ink, footer_bg, 0.22)
        footer_rule = detail_on_panel
        footer_rule_alt = accent_rgb
        # On rich brand-colored footer dock, use bright ivory or high-contrast gold pill
        cta_bg = (252, 250, 244)
        cta_ink = footer_bg
        if _contrast_ratio(cta_ink, cta_bg) < 5.0:
            cta_ink = (16, 20, 26)
    else:
        # Rich colorful dark ground: visibly showcases ALL 3 flyer hues across gradients, cards & accents!
        if _contrast_ratio(accent_rgb, panel_rgb) >= 3.6:
            accent_on_panel = accent_rgb
        elif _contrast_ratio(detail_rgb, panel_rgb) >= 3.6:
            accent_on_panel = detail_rgb
        else:
            accent_on_panel = ink

        if _contrast_ratio(detail_rgb, panel_rgb) >= 3.2:
            detail_on_panel = detail_rgb
        else:
            detail_on_panel = _mix(accent_on_panel, (255, 255, 255), 0.28)

        grad_start = _mix(panel_rgb, (255, 255, 255), 0.08)
        grad_end = _mix(panel_rgb, (0, 0, 0), 0.30)
        # Blend the 3rd flyer color softly into the opposite corner for rich multi-color studio depth
        grad_tint = _mix(_mix(panel_rgb, detail_rgb, 0.24), (0, 0, 0), 0.14)
        if _contrast_ratio(grad_tint, (255, 255, 255)) < 6.0:
            grad_tint = _mix(panel_rgb, detail_rgb, 0.14)
        stage_bg = _mix(_mix(panel_rgb, detail_rgb, 0.16), (0, 0, 0), 0.24)
        surface = _mix(_mix(panel_rgb, detail_rgb, 0.15), (255, 255, 255), 0.08)
        surface_alt = _mix(_mix(panel_rgb, accent_rgb, 0.10), (255, 255, 255), 0.09)
        surface_border = _mix(detail_on_panel, panel_rgb, 0.56)
        badge_bg = _mix(panel_rgb, detail_rgb, 0.24)
        footer_bg = _mix(_mix(panel_rgb, (0, 0, 0), 0.42), detail_rgb, 0.08)
        footer_ink = (250, 249, 245)
        footer_muted = _mix(footer_ink, footer_bg, 0.20)
        footer_rule = accent_on_panel
        footer_rule_alt = detail_on_panel
        cta_bg = accent_on_panel
        cta_ink = (15, 17, 21) if _perceived_light(cta_bg) >= 132 else (255, 255, 255)
        if _contrast_ratio(cta_ink, cta_bg) < 4.5:
            cta_ink = (12, 14, 18) if _rel_luminance(cta_bg) > 0.28 else (255, 255, 255)

    pill_inactive = _mix(ink, panel_rgb, 0.68)
    if _contrast_ratio(cta_ink, cta_bg) < 4.5:
        cta_ink = max(((0,0,0), (255,255,255)), key=lambda c: _contrast_ratio(c,cta_bg))

    return {
        'is_light': is_light,
        'panel_rgb': panel_rgb,
        'accent_rgb': accent_rgb,
        'detail_rgb': detail_rgb,
        'ink': ink,
        'ink_muted': ink_muted,
        'hairline': hairline,
        'grad_start': grad_start,
        'grad_end': grad_end,
        'grad_tint': grad_tint,
        'stage_bg': stage_bg,
        'surface': surface,
        'surface_alt': surface_alt,
        'surface_border': surface_border,
        'badge_bg': badge_bg,
        'accent_on_panel': accent_on_panel,
        'detail_on_panel': detail_on_panel,
        'footer_bg': footer_bg,
        'footer_ink': footer_ink,
        'footer_muted': footer_muted,
        'footer_rule': footer_rule,
        'footer_rule_alt': footer_rule_alt,
        'cta_bg': cta_bg,
        'cta_ink': cta_ink,
        'pill_inactive': pill_inactive,
    }


@lru_cache(maxsize=90)
def _font(size, weight=700):
    return ImageFont.truetype(str(FONTS / f'Inter-{weight}-normal.ttf'), size)


@lru_cache(maxsize=48)
def _serif_font(size):
    path = FONTS / 'NotoSerif-700-normal.ttf'
    if path.exists():
        return ImageFont.truetype(str(path), size)
    return _font(size, 800)


def _fit(text, width, size, minimum=14, weight=700):
    for pt in range(size, minimum - 1, -1):
        font = _font(pt, weight)
        if font.getlength(text) <= width:
            return font
    raise ValueError('Shorten the line “' + text[:36] + '…” or move part to a new line.')


def _fit_soft(text, width, size, minimum=12, weight=700, serif=False):
    """Fit single-line text gracefully, trimming only as a last resort inside narrow tiles."""
    loader = (lambda pt: _serif_font(pt)) if serif else (lambda pt: _font(pt, weight))
    for pt in range(size, minimum - 1, -1):
        font = loader(pt)
        if font.getlength(text) <= width:
            return text, font
    font = loader(minimum)
    trimmed = text
    while len(trimmed) > 4 and font.getlength(trimmed + '…') > width:
        trimmed = trimmed[:-1].rstrip(' ,;:-')
    return (trimmed + '…') if trimmed != text else text, font


def _wrap(text, font, width):
    lines = ['']
    for word in text.split():
        candidate = (lines[-1] + ' ' + word).strip()
        if font.getlength(candidate) <= width:
            lines[-1] = candidate
        else:
            if font.getlength(word) > width:
                raise ValueError('Shorten this word or add a space in “' + word[:30] + '…”.')
            lines.append(word)
    return lines


def _wrap_soft(text, font, width, max_lines=3):
    """Wrap text cleanly without crashing on tight card widths."""
    lines = ['']
    for word in text.split():
        candidate = (lines[-1] + ' ' + word).strip()
        if font.getlength(candidate) <= width:
            lines[-1] = candidate
        else:
            if not lines[-1]:
                piece = word
                while len(piece) > 3 and font.getlength(piece + '…') > width:
                    piece = piece[:-1]
                lines[-1] = piece + ('…' if piece != word else '')
            else:
                lines.append(word)
        if len(lines) > max_lines:
            lines = lines[:max_lines]
            last = lines[-1]
            while len(last) > 3 and font.getlength(last + '…') > width:
                last = last[:-1].rstrip(' ,;:-')
            lines[-1] = last + '…'
            break
    return [ln for ln in lines if ln] or [text[:24]]


def _fit_heading(title, width, *, serif=False, max_pt=36, min_pt=17):
    """Fit a scene heading on 1 crisp line if possible, or wrap cleanly to 2 lines."""
    loader = (lambda pt: _serif_font(pt)) if serif else (lambda pt: _font(pt, 800))
    for pt in range(max_pt, max(min_pt + 4, 21), -1):
        font = loader(pt)
        if font.getlength(title) <= width:
            return [title], font
    for pt in range(min(max_pt - 4, 28), min_pt - 1, -1):
        font = loader(pt)
        try:
            wrapped = _wrap(title, font, width)
        except ValueError:
            continue
        if len(wrapped) <= 2:
            return wrapped, font
    font = loader(min_pt)
    return _wrap_soft(title, font, width, max_lines=2), font


def _pages(pages):
    """Pack variable-length lists without ellipsising any terms."""
    for page in pages:
        if not isinstance(page, dict) or not isinstance(page.get('items'), list):
            raise ValueError('Review each scene before creating the banner.')
        title = page['title'].strip()
        items = [s.strip() for s in page['items'] if s.strip()]
        if 'Review and enter your flyer highlights' in items:
            raise ValueError('Add your own wording under Animated scenes before creating the banner.')
        if not title or not items or len(items) > 40 or any(len(s) > 300 for s in [title] + items):
            raise ValueError('Each scene needs a short heading and at least one detail.')
        if len(items) >= 5 and max(_font(19, 600).getlength(s) for s in items) <= 278:
            for i in range(0, len(items), 6):
                yield title, items[i:i + 6], 2
        else:
            group, count = [], 0
            for item in items:
                length = len(_wrap(item, _font(20, 600), 576))
                if length > 6:
                    raise ValueError('Break long paragraphs into shorter points.')
                if group and (count + length > 6 or len(group) == 4):
                    yield title, group, 1
                    group, count = [], 0
                group.append(item)
                count += length
            if group:
                yield title, group, 1


def _fit_body_layout(items, cols, col_w, avail_h, *, max_pt=23, min_pt=14, weight=600):
    """Choose optimal crisp font size and wrapped line groups for body items."""
    if cols == 2:
        longest = max(items, key=lambda s: _font(20, weight).getlength(s))
        font = _font(min_pt, weight)
        for pt in range(min(max_pt, 20), min_pt - 1, -1):
            cand = _font(pt, weight)
            if cand.getlength(longest) <= col_w:
                font = cand
                break
        groups = [_wrap_soft(s, font, col_w, max_lines=2) for s in items]
        return font, groups

    best_font = _font(min_pt, weight)
    best_groups = [_wrap_soft(s, best_font, col_w, max_lines=3) for s in items]
    for pt in range(max_pt, min_pt - 1, -1):
        cand_font = _font(pt, weight)
        try:
            cand_groups = [_wrap(s, cand_font, col_w) for s in items]
        except ValueError:
            continue
        total_lines = sum(map(len, cand_groups))
        line_h = pt + 5
        min_gaps = max(0, len(items) - 1) * 7
        fits = (total_lines * line_h + min_gaps) <= avail_h and total_lines <= 6
        orphan = any(len(g) > 1 and len(g[-1].split()) == 1 for g in cand_groups)
        best_font, best_groups = cand_font, cand_groups
        if fits and not orphan:
            return best_font, best_groups
        if fits and pt <= 18:
            return best_font, best_groups
    return best_font, best_groups


def _make_multicolor_backdrop(size, t, mode='diag'):
    """Build a silky smooth, multi-color tonal studio canvas showcasing all 3 flyer colors (zero flat paint!)."""
    w, h = size
    gw, gh = 72, 24
    c_start = t['grad_start']
    c_mid = t['panel_rgb']
    c_tint = t['grad_tint']
    c_end = t['grad_end']
    pixels = []
    for y in range(gh):
        fy = y / max(1, gh - 1)
        for x in range(gw):
            fx = x / max(1, gw - 1)
            if mode == 'mirror':
                # Luminous left copy wash transitioning smoothly into secondary-tinted right stage
                a = _mix(c_start, c_tint, fx * 0.72)
                b = _mix(c_mid, c_end, fx * 0.85)
                col = _mix(a, b, fy * 0.78)
            elif mode == 'horiz':
                # Clean architectural horizontal sweep with subtle bottom tonal depth
                top_row = _mix(c_start, c_tint, fx * 0.65)
                bot_row = _mix(c_mid, c_end, fx * 0.72)
                col = _mix(top_row, bot_row, fy * 0.65)
            elif mode == 'bento':
                # Soft corner-to-corner multi-color ambient studio glow behind Bento cards
                diag = (fx * 0.58 + fy * 0.42)
                corner_glow = max(0.0, (fx - 0.35) * (1.0 - fy * 0.7))
                base_col = _mix(c_start, c_end, diag)
                col = _mix(base_col, c_tint, min(0.85, corner_glow * 1.15))
            else:
                # 'diag': rich diagonal editorial studio gradient (primary -> mid -> secondary tint -> deep corner)
                top_mix = _mix(c_start, c_tint, fx * 0.78)
                bot_mix = _mix(c_mid, c_end, 0.25 + fx * 0.75)
                col = _mix(top_mix, bot_mix, fy * 0.82)
            pixels.append(col)
    grid = Image.new('RGB', (gw, gh))
    grid.putdata(pixels)
    return grid.resize((w, h), Image.Resampling.BILINEAR)


def _draw_crown_ribbon(draw, t, *, split_x=660, height=3):
    """Draw a crisp 2-tone top architectural hairline showcasing the flyer's accent + detail colours."""
    draw.rectangle((0, 0, split_x, height - 1), fill=t['accent_on_panel'])
    draw.rectangle((split_x + 1, 0, 1079, height - 1), fill=t['detail_on_panel'])


def _frame_hero_panel(crop, panel_rgb, target_size=(PANEL, FOOT), stage_rgb=None):
    """Compose focal visual cleanly into target_size with crisp full-bleed fit when proportions align or studio blur mat."""
    tw, th = target_size
    tiny = crop.resize((24, 24), Image.Resampling.BOX)
    corner = tiny.getpixel((0, 0))
    uniform = sum(max(abs(a - b) for a, b in zip(px, corner)) < 18 for px in tiny.getdata()) > 160

    crop_ar = crop.width / max(1.0, float(crop.height))
    target_ar = tw / max(1.0, float(th))
    ar_ratio = crop_ar / max(0.01, target_ar)

    # Full-bleed edge-to-edge photo when non-uniform photo has close aspect ratio (no ugly letterbox bars!)
    if not uniform and 0.98 <= ar_ratio <= 1.02 and min(crop.size) >= 120:
        return ImageOps.fit(crop, (tw, th), Image.Resampling.LANCZOS, centering=(0.5, 0.45))

    hero = ImageOps.contain(crop, (tw, th), Image.Resampling.LANCZOS)
    hx, hy = (tw - hero.width) // 2, (th - hero.height) // 2
    if uniform or (hx == 0 and hy == 0):
        frame = Image.new('RGB', (tw, th), corner)
    else:
        # Fill with matching paper or solid ink. Blurred side copies of
        # a face or a wordmark make the subject look artificially duplicated.
        tone = _border_color(tiny)
        frame = Image.new('RGB', (tw, th), tone if min(tone)>185 else stage_rgb or panel_rgb)
    frame.paste(hero, (hx, hy))
    return frame


def _frame_logo_plaque(crop, t, target_size=(PANEL, FOOT)):
    """Frame an extracted brand logo crisp & centered on an executive Brand Medallion Plaque (never stretched blurry)."""
    tw, th = target_size
    corner = _border_color(crop.resize((32, 32), Image.Resampling.BOX))
    logo_is_light_bg = _perceived_light(corner) >= 165

    # Match the plaque mat naturally to the logo's background so it blends seamlessly with zero rough cutout edge
    if logo_is_light_bg:
        mat_top = _mix((253, 252, 249), corner, 0.35)
        mat_bot = _mix(mat_top, t['detail_rgb'], 0.08)
        inner_rule = _mix(t['panel_rgb'], mat_top, 0.55)
    else:
        mat_top = _mix(corner, t['stage_bg'], 0.38)
        mat_bot = _mix(mat_top, (0, 0, 0), 0.20)
        inner_rule = _mix(t['detail_on_panel'], mat_top, 0.55)

    # Smooth subtle plaque backdrop
    plaque = Image.new('RGB', (2, 16))
    for y in range(16):
        c = _mix(mat_top, mat_bot, y / 15.0)
        plaque.putpixel((0, y), c)
        plaque.putpixel((1, y), c)
    frame = plaque.resize((tw, th), Image.Resampling.BILINEAR)

    # Fit logo crisply with generous studio margins & strict <= 2.2x upscale cap
    pad_x = max(24, int(tw * 0.13))
    pad_y = max(22, int(th * 0.14))
    max_lw = max(40, min(tw - pad_x * 2, int(crop.width * 2.2)))
    max_lh = max(40, min(th - pad_y * 2, int(crop.height * 2.2)))
    logo = ImageOps.contain(crop, (max_lw, max_lh), Image.Resampling.LANCZOS)
    lx = (tw - logo.width) // 2
    ly = (th - logo.height) // 2
    frame.paste(logo, (lx, ly))

    # Crisp double architectural accent corners + top/bottom multi-color trim
    d = ImageDraw.Draw(frame)
    d.rounded_rectangle((10, 10, tw - 11, th - 11), radius=8, outline=inner_rule, width=1)
    bar_w = max(44, tw // 4)
    d.rectangle(((tw - bar_w) // 2, 10, (tw + bar_w) // 2, 12), fill=t['accent_on_panel'])
    d.rectangle(((tw - bar_w // 2) // 2, th - 13, (tw + bar_w // 2) // 2, th - 11), fill=t['detail_on_panel'])
    return frame


def _paste_visual_showcase(canvas, crop, box, radius, t, *, visual_mode='subject', border_rgb=None, accent_trim=True, shadow=True):
    """Paste an elevated, multi-color-accented showcase card for either a focal visual photo OR a crisp brand logo."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    is_logo = (visual_mode == 'logo') or (max(crop.size) < 170 and (crop.width / max(1, crop.height) > 2.2))

    if is_logo:
        card = _frame_logo_plaque(crop, t, (w, h)).convert('RGBA')
    else:
        card = _frame_hero_panel(crop, t['panel_rgb'], (w, h), stage_rgb=t['stage_bg']).convert('RGBA')

    # Anti-aliased 2x rounded mask
    mask_hi = Image.new('L', (w * 2, h * 2), 0)
    ImageDraw.Draw(mask_hi).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), radius=radius * 2, fill=255)
    mask = mask_hi.resize((w, h), Image.Resampling.LANCZOS)

    if shadow:
        pad = 16
        sh = Image.new('RGBA', (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
        sh_draw = ImageDraw.Draw(sh)
        sh_draw.rounded_rectangle((pad, pad + 5, pad + w, pad + h + 5), radius=radius, fill=(0, 0, 0, 82))
        sh = sh.filter(ImageFilter.GaussianBlur(7))
        canvas.paste(sh, (x0 - pad, y0 - pad), sh)

    canvas.paste(card, (x0, y0), mask)
    draw = ImageDraw.Draw(canvas)
    outline = border_rgb if border_rgb is not None else t['surface_border']
    if outline is not None:
        draw.rounded_rectangle((x0, y0, x1 - 1, y1 - 1), radius=radius, outline=outline, width=1)
    if accent_trim and not is_logo:
        # Subtle multi-color editorial notch along bottom-left corner of the visual card
        trim_w = min(76, w // 4)
        draw.rounded_rectangle((x0 + 12, y1 - 4, x0 + 12 + trim_w, y1 - 1), radius=2, fill=t['accent_on_panel'])
        draw.rounded_rectangle((x0 + 16 + trim_w, y1 - 4, x0 + 16 + trim_w + 26, y1 - 1), radius=2, fill=t['detail_on_panel'])


def _paste_rounded_card(canvas, crop, box, radius, *, panel_rgb, border_rgb, shadow=True):
    """Backwards-compatible wrapper around _paste_visual_showcase."""
    tokens = _theme_tokens(_rgb_to_hex(panel_rgb), _rgb_to_hex(border_rgb or (232, 196, 108)), _rgb_to_hex(border_rgb or (148, 194, 214)))
    _paste_visual_showcase(canvas, crop, box, radius, tokens, visual_mode='subject', border_rgb=border_rgb, accent_trim=False, shadow=shadow)


def _draw_progress_pills(pen, count, active_idx, x_right, y_mid, active_rgb, inactive_rgb, *, width=96, detail_rgb=None):
    gap = 5
    pill_w = (width - gap * max(0, count - 1)) / max(1, count)
    x0 = x_right - width
    for i in range(count):
        px = x0 + i * (pill_w + gap)
        active = i == active_idx
        fill = active_rgb if active else (detail_rgb if (detail_rgb and i < active_idx) else inactive_rgb)
        pen.rounded_rectangle(
            (px, y_mid - (3 if active else 2), px + pill_w, y_mid + (3 if active else 2)),
            radius=3,
            fill=fill,
        )


def _draw_cta_arrow(d, cx, cy, color, style='diag'):
    if style == 'right':
        d.line([(cx - 8, cy), (cx + 6, cy)], fill=color, width=2)
        d.line([(cx + 1, cy - 5), (cx + 6, cy), (cx + 1, cy + 5)], fill=color, width=2)
    else:
        d.line([(cx - 5, cy + 5), (cx + 5, cy - 5)], fill=color, width=2)
        d.line([(cx - 3, cy - 5), (cx + 5, cy - 5), (cx + 5, cy + 3)], fill=color, width=2)


def _draw_footer(canvas, t, cta, site, phone, variant='standard'):
    """Draw a refined, multi-color persistent bottom contact dock (y=300..360 pixel-identical across frames)."""
    d = ImageDraw.Draw(canvas)
    y_mid = 327
    rule_alt = t.get('footer_rule_alt', t['detail_on_panel'])

    if not (cta or site or phone):
        return
    if variant == 'angled' and cta:
        # Dramatic two-tone angled CTA wedge on the left + deep matte contact strip on the right
        d.rectangle((0, FOOT, 1079, 359), fill=t['footer_bg'])
        cta_txt, cta_font = _fit_soft(cta, 180, 18, 13, 800)
        wedge_top = max(210, min(286, int(cta_font.getlength(cta_txt)) + 82))
        wedge_bot = wedge_top - 22
        # 2x supersampled anti-aliased wedge + secondary-color companion slash
        hi = Image.new('RGBA', (356 * 2, 66 * 2), (0, 0, 0, 0))
        hd = ImageDraw.Draw(hi)
        hd.polygon(
            [(0, 0), (wedge_top * 2, 0), (wedge_bot * 2, 66 * 2), (0, 66 * 2)],
            fill=t['cta_bg'] + (255,),
        )
        hd.polygon(
            [((wedge_top + 4) * 2, 0), ((wedge_top + 10) * 2, 0), ((wedge_bot + 10) * 2, 66 * 2), ((wedge_bot + 4) * 2, 66 * 2)],
            fill=rule_alt + (235,),
        )
        wedge_img = hi.resize((356, 66), Image.Resampling.LANCZOS)
        canvas.paste(wedge_img, (0, FOOT), wedge_img)
        d = ImageDraw.Draw(canvas)
        d.rectangle((wedge_top + 10, FOOT, 1079, FOOT + 1), fill=rule_alt)
        d.text((28, y_mid), cta_txt, font=cta_font, anchor='lm', fill=t['cta_ink'])
        _draw_cta_arrow(d, min(wedge_bot - 18, int(28 + cta_font.getlength(cta_txt) + 20)), y_mid, t['cta_ink'], 'right')
        start = wedge_top + 30
        avail = 1054 - start
        if site and phone:
            site_w = min(360, int(avail * 0.45))
            phone_w = avail - site_w - 24
            st, sf = _fit_soft(site, site_w, 19, 13, 600)
            pt, pf = _fit_soft(phone, phone_w, 18, 13, 600)
            d.text((start, y_mid), st, font=sf, anchor='lm', fill=t['footer_ink'])
            d.text((1054, y_mid), pt, font=pf, anchor='rm', fill=t['footer_muted'])
        elif site:
            st, sf = _fit_soft(site, avail, 20, 13, 600)
            d.text((start, y_mid), st, font=sf, anchor='lm', fill=t['footer_ink'])
        elif phone:
            pt, pf = _fit_soft(phone, avail, 19, 13, 600)
            d.text((1054, y_mid), pt, font=pf, anchor='rm', fill=t['footer_ink'])
        return

    # Base dock fill + crisp two-tone architectural hairline at y=294..295
    d.rectangle((0, FOOT, 1079, 359), fill=t['footer_bg'])
    d.rectangle((0, FOOT, 420, FOOT + 1), fill=t['footer_rule'])
    d.rectangle((421, FOOT, 1079, FOOT + 1), fill=rule_alt)

    if variant == 'mirror':
        # Reversed dock: contacts on left, commanding pill CTA aligned right beneath right-side artwork
        right_limit = 1054
        if cta:
            cta_txt, cta_font = _fit_soft(cta, 185, 18, 13, 700)
            cta_w = max(148, min(240, int(cta_font.getlength(cta_txt)) + 60))
            cta_left = 1056 - cta_w
            d.rounded_rectangle((cta_left, FOOT + 11, 1056, 349), radius=22, fill=t['cta_bg'])
            d.text((cta_left + (cta_w - 22) // 2, y_mid), cta_txt, font=cta_font, anchor='mm', fill=t['cta_ink'])
            _draw_cta_arrow(d, 1056 - 24, y_mid, t['cta_ink'], 'right')
            right_limit = cta_left - 28
        start = 32
        avail = max(120, right_limit - start)
        if site and phone:
            site_w = min(340, int(avail * 0.44))
            phone_w = avail - site_w - 30
            st, sf = _fit_soft(site, site_w, 19, 13, 600)
            pt, pf = _fit_soft(phone, phone_w, 18, 13, 600)
            d.text((start, y_mid), st, font=sf, anchor='lm', fill=t['footer_ink'])
            sep_x = int(start + sf.getlength(st) + 16)
            if sep_x < right_limit - int(pf.getlength(pt)) - 14:
                d.line([(sep_x, y_mid - 10), (sep_x, y_mid + 10)], fill=rule_alt, width=1)
            d.text((right_limit, y_mid), pt, font=pf, anchor='rm', fill=t['footer_muted'])
        elif site:
            st, sf = _fit_soft(site, avail, 20, 13, 600)
            d.text((start, y_mid), st, font=sf, anchor='lm', fill=t['footer_ink'])
        elif phone:
            pt, pf = _fit_soft(phone, avail, 19, 13, 600)
            d.text((start, y_mid), pt, font=pf, anchor='lm', fill=t['footer_ink'])
        return

    if variant == 'swiss':
        # Swiss Grid inverted dock with sharp 4px CTA and vertical structural axis at x=398
        start = 24
        if cta:
            cta_label = cta.upper()
            cta_txt, cta_font = _fit_soft(cta_label, 190, 15, 12, 800)
            cta_w = max(150, min(246, int(cta_font.getlength(cta_txt)) + 56))
            cta_right = 20 + cta_w
            d.rounded_rectangle((20, FOOT + 11, cta_right, 349), radius=4, fill=t['cta_bg'])
            d.text((20 + (cta_w - 20) // 2, y_mid), cta_txt, font=cta_font, anchor='mm', fill=t['cta_ink'])
            _draw_cta_arrow(d, cta_right - 22, y_mid, t['cta_ink'], 'right')
            start = max(422, cta_right + 28)
        else:
            start = 422
        d.line([(398, FOOT + 2), (398, 359)], fill=rule_alt, width=1)
        avail = 1054 - start
        if site and phone:
            site_w = min(310, int(avail * 0.45))
            phone_w = avail - site_w - 20
            st, sf = _fit_soft(site, site_w, 18, 12, 600)
            pt, pf = _fit_soft(phone, phone_w, 17, 12, 600)
            d.text((start, y_mid), st, font=sf, anchor='lm', fill=t['footer_ink'])
            d.text((1054, y_mid), pt, font=pf, anchor='rm', fill=t['footer_muted'])
        elif site:
            st, sf = _fit_soft(site, avail, 19, 13, 600)
            d.text((start, y_mid), st, font=sf, anchor='lm', fill=t['footer_ink'])
        elif phone:
            pt, pf = _fit_soft(phone, avail, 18, 13, 600)
            d.text((1054, y_mid), pt, font=pf, anchor='rm', fill=t['footer_ink'])
        return

    # Standard refined dock (editorial_split, cinematic_spotlight, bento_cards)
    start = 28
    if cta:
        cta_txt, cta_font = _fit_soft(cta, 185, 18, 13, 700)
        cta_w = max(148, min(236, int(cta_font.getlength(cta_txt)) + 60))
        cta_right = 20 + cta_w
        d.rounded_rectangle((20, FOOT + 11, cta_right, 349), radius=22, fill=t['cta_bg'])
        d.text((20 + (cta_w - 22) // 2, y_mid), cta_txt, font=cta_font, anchor='mm', fill=t['cta_ink'])
        _draw_cta_arrow(d, cta_right - 24, y_mid, t['cta_ink'], 'diag')
        start = cta_right + 28
    avail = 1054 - start
    if site and phone:
        site_w = min(360, int(avail * 0.46))
        phone_w = avail - site_w - 24
        st, sf = _fit_soft(site, site_w, 19, 13, 600)
        pt, pf = _fit_soft(phone, phone_w, 18, 13, 600)
        d.text((start, y_mid), st, font=sf, anchor='lm', fill=t['footer_ink'])
        d.text((1054, y_mid), pt, font=pf, anchor='rm', fill=t['footer_muted'])
    elif site:
        st, sf = _fit_soft(site, avail, 20, 13, 600)
        d.text((start, y_mid), st, font=sf, anchor='lm', fill=t['footer_ink'])
    elif phone:
        pt, pf = _fit_soft(phone, avail, 19, 13, 600)
        d.text((1054, y_mid), pt, font=pf, anchor='rm', fill=t['footer_ink'])


def _extract_compact_logo_chip(art, logo_box, hero_box):
    """Crop a distinct brand logo emblem from the flyer header when the main showcase displays a product/photo."""
    if not logo_box or len(logo_box) != 4:
        return None
    lx0, ly0, lx1, ly1 = logo_box
    if not (0 <= lx0 < lx1 <= 1 and 0 <= ly0 < ly1 <= 1):
        return None
    # Skip if logo_box heavily overlaps hero_box (already featured in the main visual showcase)
    if hero_box and len(hero_box) == 4:
        ix0, iy0 = max(lx0, hero_box[0]), max(ly0, hero_box[1])
        ix1, iy1 = min(lx1, hero_box[2]), min(ly1, hero_box[3])
        if ix1 > ix0 and iy1 > iy0:
            inter = (ix1 - ix0) * (iy1 - iy0)
            l_area = max(1e-6, (lx1 - lx0) * (ly1 - ly0))
            if inter / l_area > 0.55:
                return None
    crop = art.crop((int(lx0 * art.width), int(ly0 * art.height), round(lx1 * art.width), round(ly1 * art.height)))
    if min(crop.size) < 12:
        return None
    return ImageOps.contain(crop, (56, 24), Image.Resampling.LANCZOS)


def _draw_brand_mark(canvas, d, art, y_crop, brand, x, y_mid, max_w, color, accent_color, *, badge=False, size=14, detail_color=None, logo_box=None, hero_box=None, visual_mode='subject'):
    chip = None
    if visual_mode != 'logo' and logo_box:
        chip = _extract_compact_logo_chip(art, logo_box, hero_box)

    if not brand and not chip:
        logo = _wordmark(art, y_crop)
        if logo:
            scaled = ImageOps.contain(logo, (min(260, max_w), 28), Image.Resampling.LANCZOS)
            canvas.paste(scaled, (x, y_mid - scaled.height // 2), scaled)
            return

    tx = x
    if chip is not None:
        cw, ch = chip.size
        pad = 3
        bx0, by0 = x, y_mid - ch // 2 - pad
        bx1, by1 = x + cw + pad * 2, y_mid + ch // 2 + pad
        corner = _border_color(chip)
        d.rounded_rectangle((bx0, by0, bx1, by1), radius=5, fill=corner, outline=detail_color or accent_color, width=1)
        canvas.paste(chip, (x + pad, y_mid - ch // 2))
        tx = bx1 + 10
        max_w = max(80, max_w - (tx - x))

    label = (brand or 'SPONSORED').upper()
    txt, font = _fit_soft(label, max_w - (24 if badge else 18), size, 11, 800)
    if badge:
        bw = int(font.getlength(txt)) + 22
        outline_c = detail_color or accent_color
        d.rounded_rectangle((tx, y_mid - 12, tx + bw, y_mid + 12), radius=5, outline=outline_c, width=1)
        d.ellipse((tx + 8, y_mid - 3, tx + 14, y_mid + 3), fill=accent_color)
        d.text((tx + 20, y_mid), txt, font=font, fill=color, anchor='lm')
    else:
        if chip is None:
            d.rectangle((tx, y_mid - 5, tx + 7, y_mid + 5), fill=accent_color)
            if detail_color:
                d.rectangle((tx + 9, y_mid - 5, tx + 12, y_mid + 5), fill=detail_color)
                tx += 19
            else:
                tx += 16
        d.text((tx, y_mid), txt, font=font, fill=color, anchor='lm')


def _render_editorial_split(art, crop, y_crop, t, brand, cta, site, phone, pages, *, visual_mode='subject', logo_box=None, hero_box=None):
    """An unbroken artwork panel and a flexible, typeset offer column."""
    base = Image.new('RGB', SIZE, t['panel_rgb'])
    d = ImageDraw.Draw(base)
    # Let portraits use a narrower stage without losing the subject's head.
    width = max(254, min(418, round(FOOT * crop.width/crop.height))) if visual_mode != 'logo' else 380
    left = width + 34
    stage = (width, FOOT)
    if visual_mode == 'logo':
        hero = _frame_logo_plaque(crop, t, stage)
    else:
        hero = _frame_hero_panel(crop, t['panel_rgb'], stage)
    base.paste(hero, (0, 0))
    d.rectangle((width, 0, width+4, FOOT-1), fill=t['accent_on_panel'])
    _draw_brand_mark(base, d, art, y_crop, brand, left, 32, 488, t['ink'],
                     t['accent_on_panel'], size=17, logo_box=logo_box,
                     hero_box=hero_box, visual_mode=visual_mode)
    d.line((left, 56, 1048, 56), fill=t['hairline'], width=1)
    _draw_footer(base, t, cta, site, phone)
    cards, holds = [], []
    for index,(title, items, cols) in enumerate(pages):
        card = base.copy()
        pen = ImageDraw.Draw(card)
        if len(pages) > 1:
            _draw_progress_pills(pen, len(pages), index, 1048, 32,
                                 t['accent_on_panel'], t['pill_inactive'])
        text_width = 1046-left
        headings, face = _fit_heading(title, text_width, max_pt=58 if len(items)<=2 else 44)
        if len(items)<=2 and face.size < 36:
            for size in range(50, 35, -1):
                try:
                    split = _wrap(title, _font(size, 800), text_width)
                except ValueError:
                    continue
                if len(split)==2:
                    headings, face = split, _font(size, 800)
                    break
        title_height = len(headings)*(face.size+7)
        available = FOOT - 97 - title_height
        col_w = text_width//2-36 if cols==2 else text_width-22
        for pt in range(33 if len(items)<=2 else 27, 11, -1):
            font = _font(pt, 600)
            try:
                groups = [_wrap(item, font, col_w) for item in items]
            except ValueError:
                continue
            rows = (len(groups)+cols-1)//cols
            lines = max(sum(map(len,groups[j:j+rows])) for j in range(0,len(groups),rows))
            if lines*(pt+5) + (rows-1)*5 <= available:
                break
        else:
            raise ValueError('Split the longer details into another scene.')
        gap = min(14,(available-lines*(pt+5))//max(1,rows-1))
        space = available-lines*(pt+5)-gap*(rows-1)
        y = 69 + space//2
        for heading in headings:
            pen.text((left,y),heading,font=face,anchor='lt',fill=t['ink'])
            y += face.size+7
        top = y + 11
        for j,group in enumerate(groups):
            if j % rows == 0:
                y = top
            x = left + (j//rows)*(text_width//2)
            if len(groups)>1:
                pen.ellipse((x,y+pt//2,x+8,y+pt//2+8),fill=t['accent_on_panel'])
                x += 19
            for line in group:
                pen.text((x,y+(pt+5)//2),line,font=font,anchor='lm',fill=t['ink_muted'])
                y += pt+5
            y += gap
        cards.append(card)
        holds.append(max(4200, min(8300, 200*len(' '.join(items).split())+1500)))
    return cards, holds, {'mode':'cascade','zone':(left-5,57,1080,FOOT),'pills':(940,16,1060,48),'bg':base}


def _render_mirror_stage(art, crop, y_crop, t, brand, cta, site, phone, pages, *, visual_mode='subject', logo_box=None, hero_box=None):
    """Design 2: Mirror Asymmetric — Multi-color studio backdrop, copy left, visual right, tinted scene numerals."""
    base = _make_multicolor_backdrop(SIZE, t, mode='mirror')
    d = ImageDraw.Draw(base)
    _draw_crown_ribbon(d, t, split_x=672, height=3)
    d.rectangle((676, 3, 1079, FOOT - 1), fill=t['stage_bg'])
    # Two-tone architectural vertical divider
    d.rectangle((670, 3, 673, FOOT - 1), fill=t['accent_on_panel'])
    d.rectangle((674, 3, 675, FOOT - 1), fill=t['detail_on_panel'])
    _paste_visual_showcase(base, crop, (690, 16, 1064, 280), 8, t, visual_mode=visual_mode, border_rgb=t['surface_border'], shadow=True)
    d = ImageDraw.Draw(base)

    left = 34
    _draw_brand_mark(
        base, d, art, y_crop, brand, left, 32, 430,
        t['ink'], t['accent_on_panel'],
        badge=True, size=12, detail_color=t['detail_on_panel'], logo_box=logo_box, hero_box=hero_box, visual_mode=visual_mode,
    )
    _draw_footer(base, t, cta, site, phone, 'mirror')

    cards, holds = [], []
    # Subtle multi-color tinted ghost scene numeral
    ghost_color = _mix(t['detail_on_panel'], t['panel_rgb'], 0.78 if not t['is_light'] else 0.80)
    for index, (title, items, cols) in enumerate(pages):
        card = base.copy()
        pen = ImageDraw.Draw(card)
        pen.text((650, 76), f'{index + 1:02d}', font=_font(64, 800), fill=ghost_color, anchor='rm')
        _draw_progress_pills(
            pen, len(pages), index, 648, 30, t['accent_on_panel'], t['pill_inactive'],
            width=84, detail_rgb=t['detail_on_panel'],
        )

        heading_lines, heading_font = _fit_heading(title, 520, serif=False, max_pt=33, min_pt=18)
        if len(heading_lines) == 1:
            pen.text((left, 84), heading_lines[0], font=heading_font, fill=t['ink'], anchor='lm')
            copy_top = 122
        else:
            lh = heading_font.size + 4
            pen.text((left, 75), heading_lines[0], font=heading_font, fill=t['ink'], anchor='lm')
            pen.text((left, 75 + lh), heading_lines[1], font=heading_font, fill=t['ink'], anchor='lm')
            copy_top = 75 + lh + heading_font.size // 2 + 18

        avail_h = max(108, FOOT - copy_top - 12)
        col_w = 280 if cols == 2 else 590
        font, groups = _fit_body_layout(items, cols, col_w, avail_h, max_pt=21, min_pt=15, weight=600)
        rows = (len(groups) + cols - 1) // cols
        lh = font.size + 5
        count = sum(map(len, groups)) if cols == 1 else sum(max(1, len(g)) for g in groups[:rows])
        gap = max(6, min(15, (avail_h - count * lh) // max(1, rows - 1)))
        top = copy_top
        for i, group in enumerate(groups):
            px = left + (i // rows) * 310
            if i == rows:
                top = copy_top
            block_h = len(group) * lh
            bar_rgb = t['accent_on_panel'] if i % 2 == 0 else t['detail_on_panel']
            pen.rectangle((px, top + 3, px + 3, top + block_h - 4), fill=bar_rgb)
            for line in group:
                pen.text((px + 16, top + lh // 2), line, font=font, fill=t['ink'], anchor='lm')
                top += lh
            top += gap
        cards.append(card)
        holds.append(max(4200, min(8300, 180 * len(' '.join(items).split()) + 1300)))

    return cards, holds, {'mode': 'slide_x', 'zone': (18, 52, 666, FOOT), 'pills': (548, 16, 656, 48), 'bg': base}


def _render_cinematic_spotlight(art, crop, y_crop, t, brand, cta, site, phone, pages, *, visual_mode='subject', logo_box=None, hero_box=None):
    """Design 3: Cinematic Spotlight — Atmospheric color-rich blur into multi-color backdrop, floating spotlight frame."""
    studio_bg = _make_multicolor_backdrop((1080, FOOT), t, mode='diag')
    blur = ImageOps.fit(crop, (1080, FOOT), Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(24))
    atm = Image.blend(blur, studio_bg, 0.78)
    # Smooth horizontal matte veil transitioning into our multi-color studio wash for crisp AAA legibility
    grad = Image.new('L', (1080, 1))
    grad.putdata([int(min(255, max(0, (x - 270) * 255 / 320))) for x in range(1080)])
    atm.paste(studio_bg, (0, 0), grad.resize((1080, FOOT)))

    base = Image.new('RGB', SIZE, t['panel_rgb'])
    base.paste(atm, (0, 0))
    d = ImageDraw.Draw(base)
    _draw_crown_ribbon(d, t, split_x=420, height=3)
    _paste_visual_showcase(base, crop, (24, 18, 392, 278), 12, t, visual_mode=visual_mode, border_rgb=t['accent_on_panel'], shadow=True)
    d = ImageDraw.Draw(base)

    left = 428
    _draw_brand_mark(
        base, d, art, y_crop, brand, left, 32, 460,
        t['accent_on_panel'], t['accent_on_panel'],
        size=13, detail_color=t['detail_on_panel'], logo_box=logo_box, hero_box=hero_box, visual_mode=visual_mode,
    )
    _draw_footer(base, t, cta, site, phone, 'standard')

    cards, holds = [], []
    for index, (title, items, cols) in enumerate(pages):
        card = base.copy()
        pen = ImageDraw.Draw(card)
        counter = f'{index + 1:02d} / {len(pages):02d}'
        c_font = _font(12, 700)
        cw = int(c_font.getlength(counter)) + 18
        pen.rounded_rectangle((1048 - cw, 20, 1048, 44), radius=12, fill=t['badge_bg'], outline=t['detail_on_panel'], width=1)
        pen.text((1048 - cw // 2, 32), counter, font=c_font, fill=t['detail_on_panel'], anchor='mm')

        heading_lines, heading_font = _fit_heading(title, 618, serif=True, max_pt=35, min_pt=18)
        if len(heading_lines) == 1:
            pen.text((left, 82), heading_lines[0], font=heading_font, fill=t['ink'], anchor='lm')
            copy_top = 122
        else:
            lh = heading_font.size + 4
            pen.text((left, 72), heading_lines[0], font=heading_font, fill=t['ink'], anchor='lm')
            pen.text((left, 72 + lh), heading_lines[1], font=heading_font, fill=t['ink'], anchor='lm')
            copy_top = 72 + lh + heading_font.size // 2 + 16
        pen.line([(left, copy_top - 10), (left + 120, copy_top - 10)], fill=t['accent_on_panel'], width=2)
        pen.line([(left + 124, copy_top - 10), (1048, copy_top - 10)], fill=t['hairline'], width=1)

        avail_h = max(106, FOOT - copy_top - 12)
        col_w = 282 if cols == 2 else 590
        font, groups = _fit_body_layout(items, cols, col_w, avail_h, max_pt=21, min_pt=15, weight=600)
        rows = (len(groups) + cols - 1) // cols
        lh = font.size + 5
        count = sum(map(len, groups)) if cols == 1 else sum(max(1, len(g)) for g in groups[:rows])
        gap = max(6, min(15, (avail_h - count * lh) // max(1, rows - 1)))
        top = copy_top
        for i, group in enumerate(groups):
            px = left + (i // rows) * 314
            if i == rows:
                top = copy_top
            cy = top + lh // 2
            chev_rgb = t['accent_on_panel'] if i % 2 == 0 else t['detail_on_panel']
            pen.line([(px + 2, cy - 4), (px + 7, cy), (px + 2, cy + 4)], fill=chev_rgb, width=2)
            for line in group:
                pen.text((px + 18, top + lh // 2), line, font=font, fill=t['ink'], anchor='lm')
                top += lh
            top += gap
        cards.append(card)
        holds.append(max(4200, min(8300, 180 * len(' '.join(items).split()) + 1300)))

    return cards, holds, {'mode': 'dissolve', 'zone': (416, 16, 1080, FOOT), 'bg': base}


def _render_swiss_magazine(art, crop, y_crop, t, brand, cta, site, phone, pages, *, visual_mode='subject', logo_box=None, hero_box=None):
    """Design 4: Swiss Grid Magazine — Precision multi-color grid rail, tabular counters & numbered 01–03 rows."""
    base = _make_multicolor_backdrop(SIZE, t, mode='horiz')
    d = ImageDraw.Draw(base)
    # Two-tone top architectural metadata rail
    d.rectangle((0, 0, 1079, 48), fill=t['stage_bg'])
    d.rectangle((0, 0, 6, 48), fill=t['accent_on_panel'])
    d.rectangle((6, 0, 398, 2), fill=t['accent_on_panel'])
    d.rectangle((399, 0, 1079, 2), fill=t['detail_on_panel'])
    d.line([(0, 48), (1079, 48)], fill=t['detail_on_panel'], width=1)
    d.line([(398, 0), (398, FOOT - 1)], fill=t['hairline'], width=1)
    _draw_brand_mark(
        base, d, art, y_crop, brand, 22, 24, 354,
        t['ink'], t['accent_on_panel'],
        size=14, detail_color=t['detail_on_panel'], logo_box=logo_box, hero_box=hero_box, visual_mode=visual_mode,
    )
    _paste_visual_showcase(base, crop, (16, 60, 382, 280), 4, t, visual_mode=visual_mode, border_rgb=t['surface_border'], shadow=False)
    _draw_footer(base, t, cta, site, phone, 'swiss')

    left = 424
    cards, holds = [], []
    for index, (title, items, cols) in enumerate(pages):
        card = base.copy()
        pen = ImageDraw.Draw(card)
        pen.text((1052, 24), f'SCENE {index + 1:02d} / {len(pages):02d}', font=_font(12, 700), fill=t['detail_on_panel'], anchor='rm')
        _draw_progress_pills(
            pen, len(pages), index, 938, 24, t['accent_on_panel'], t['pill_inactive'],
            width=86, detail_rgb=t['detail_on_panel'],
        )

        heading_lines, heading_font = _fit_heading(title, 624, serif=False, max_pt=32, min_pt=18)
        if len(heading_lines) == 1:
            pen.text((left, 82), heading_lines[0], font=heading_font, fill=t['ink'], anchor='lm')
            copy_top = 114
        else:
            lh = heading_font.size + 3
            pen.text((left, 72), heading_lines[0], font=heading_font, fill=t['ink'], anchor='lm')
            pen.text((left, 72 + lh), heading_lines[1], font=heading_font, fill=t['ink'], anchor='lm')
            copy_top = 72 + lh + heading_font.size // 2 + 12

        avail_h = max(112, FOOT - copy_top - 10)
        col_w = 266 if cols == 2 else 576
        font, groups = _fit_body_layout(items, cols, col_w, avail_h, max_pt=20, min_pt=14, weight=600)
        rows = (len(groups) + cols - 1) // cols
        lh = font.size + 5
        num_font = _font(max(12, min(15, font.size - 3)), 800)
        count = sum(map(len, groups)) if cols == 1 else sum(max(1, len(g)) for g in groups[:rows])
        gap = max(8, min(16, (avail_h - count * lh) // max(1, rows)))
        top = copy_top
        for i, group in enumerate(groups):
            col_idx = i // rows
            px = left + col_idx * 316
            if i == rows:
                top = copy_top
            rule_end = (px + 296) if cols == 2 else 1052
            pen.line([(px, top - 4), (rule_end, top - 4)], fill=t['hairline'], width=1)
            idx_color = t['accent_on_panel'] if i % 2 == 0 else t['detail_on_panel']
            pen.text((px, top + lh // 2), f'{i + 1:02d}', font=num_font, fill=idx_color, anchor='lm')
            for line in group:
                pen.text((px + 30, top + lh // 2), line, font=font, fill=t['ink'], anchor='lm')
                top += lh
            top += gap
        cards.append(card)
        holds.append(max(4200, min(8300, 180 * len(' '.join(items).split()) + 1300)))

    return cards, holds, {'mode': 'shutter_x', 'zone': (400, 50, 1080, FOOT), 'pills': (840, 6, 1064, 44), 'bg': base}


def _render_angled_editorial(art, crop, y_crop, t, brand, cta, site, phone, pages, *, visual_mode='subject', logo_box=None, hero_box=None):
    """Design 5: Diagonal Kinetic — Multi-color gradient canvas, anti-aliased diagonal visual split, two-tone ribbon."""
    base = _make_multicolor_backdrop(SIZE, t, mode='diag')
    hero_w = 446
    is_logo = (visual_mode == 'logo') or (max(crop.size) < 170 and (crop.width / max(1, crop.height) > 2.2))
    if is_logo:
        hero_img = _frame_logo_plaque(crop, t, (hero_w, FOOT))
    else:
        hero_img = _frame_hero_panel(crop, t['panel_rgb'], (hero_w, FOOT), stage_rgb=t['stage_bg'])

    # 2x supersampled anti-aliased trapezoid mask for razor-smooth diagonal cut
    mask_hi = Image.new('L', (hero_w * 2, FOOT * 2), 0)
    ImageDraw.Draw(mask_hi).polygon([(0, 0), (440 * 2, 0), (380 * 2, FOOT * 2), (0, FOOT * 2)], fill=255)
    mask = mask_hi.resize((hero_w, FOOT), Image.Resampling.LANCZOS)
    base.paste(hero_img, (0, 0), mask)

    # Anti-aliased double multi-color architectural diagonal seam ribbon
    seam_hi = Image.new('RGBA', (1080 * 2, FOOT * 2), (0, 0, 0, 0))
    sd = ImageDraw.Draw(seam_hi)
    sd.polygon([(440 * 2, 0), (447 * 2, 0), (387 * 2, FOOT * 2), (380 * 2, FOOT * 2)], fill=t['accent_on_panel'] + (255,))
    sd.polygon([(451 * 2, 0), (455 * 2, 0), (395 * 2, FOOT * 2), (391 * 2, FOOT * 2)], fill=t['detail_on_panel'] + (235,))
    seam = seam_hi.resize((1080, FOOT), Image.Resampling.LANCZOS)
    base.paste(seam, (0, 0), seam)

    d = ImageDraw.Draw(base)
    left = 468
    _draw_brand_mark(
        base, d, art, y_crop, brand, left, 32, 430,
        t['ink'], t['accent_on_panel'],
        badge=True, size=12, detail_color=t['detail_on_panel'], logo_box=logo_box, hero_box=hero_box, visual_mode=visual_mode,
    )
    _draw_footer(base, t, cta, site, phone, 'angled')

    cards, holds = [], []
    for index, (title, items, cols) in enumerate(pages):
        card = base.copy()
        pen = ImageDraw.Draw(card)
        _draw_progress_pills(
            pen, len(pages), index, 1048, 32, t['accent_on_panel'], t['pill_inactive'],
            width=90, detail_rgb=t['detail_on_panel'],
        )

        heading_lines, heading_font = _fit_heading(title, 580, serif=False, max_pt=33, min_pt=18)
        if len(heading_lines) == 1:
            pen.text((left, 82), heading_lines[0], font=heading_font, fill=t['ink'], anchor='lm')
            copy_top = 120
        else:
            lh = heading_font.size + 4
            pen.text((left, 72), heading_lines[0], font=heading_font, fill=t['ink'], anchor='lm')
            pen.text((left, 72 + lh), heading_lines[1], font=heading_font, fill=t['ink'], anchor='lm')
            copy_top = 72 + lh + heading_font.size // 2 + 16

        avail_h = max(108, FOOT - copy_top - 12)
        col_w = 268 if cols == 2 else 556
        font, groups = _fit_body_layout(items, cols, col_w, avail_h, max_pt=20, min_pt=14, weight=600)
        rows = (len(groups) + cols - 1) // cols
        lh = font.size + 5
        count = sum(map(len, groups)) if cols == 1 else sum(max(1, len(g)) for g in groups[:rows])
        gap = max(8, min(14, (avail_h - count * lh - rows * 10) // max(1, rows - 1)))
        top = copy_top
        for i, group in enumerate(groups):
            px = left + (i // rows) * 296
            if i == rows:
                top = copy_top
            block_h = len(group) * lh
            pad_y = 5
            box_top = top - pad_y
            box_bot = top + block_h + pad_y
            row_w = 282 if cols == 2 else 580
            tab_rgb = t['accent_on_panel'] if i % 2 == 0 else t['detail_on_panel']
            pen.rounded_rectangle((px, box_top, px + row_w, box_bot), radius=6, fill=t['surface'], outline=t['surface_border'], width=1)
            pen.rectangle((px, box_top + 1, px + 4, box_bot - 1), fill=tab_rgb)
            for line in group:
                pen.text((px + 16, top + lh // 2), line, font=font, fill=t['ink'], anchor='lm')
                top += lh
            top += gap + pad_y * 2
        cards.append(card)
        holds.append(max(4200, min(8300, 180 * len(' '.join(items).split()) + 1300)))

    return cards, holds, {'mode': 'slide_x', 'zone': (456, 52, 1080, FOOT), 'pills': (940, 16, 1060, 48), 'bg': base}


def _render_bento_cards(art, crop, y_crop, t, brand, cta, site, phone, pages, *, visual_mode='subject', logo_box=None, hero_box=None):
    """Design 6: Modern Studio Bento — Multi-color ambient backdrop, rounded visual tile + structured Bento highlight cards."""
    base = _make_multicolor_backdrop(SIZE, t, mode='bento')
    _draw_crown_ribbon(ImageDraw.Draw(base), t, split_x=404, height=3)
    _paste_visual_showcase(base, crop, (18, 16, 396, 280), 14, t, visual_mode=visual_mode, border_rgb=t['surface_border'], shadow=True)
    _draw_footer(base, t, cta, site, phone, 'standard')

    cards, holds = [], []
    bx0, bx1 = 412, 1060
    bw = bx1 - bx0
    for index, (title, items, cols) in enumerate(pages):
        card = base.copy()
        pen = ImageDraw.Draw(card)

        # Top Bento Hero Card (y=16..114) with subtle multi-color top edge accent
        pen.rounded_rectangle((bx0, 16, bx1, 114), radius=12, fill=t['surface'], outline=t['surface_border'], width=1)
        pen.rectangle((bx0 + 18, 16, bx0 + 96, 19), fill=t['accent_on_panel'])
        pen.rectangle((bx0 + 100, 16, bx0 + 138, 19), fill=t['detail_on_panel'])
        _draw_brand_mark(
            card, pen, art, y_crop, brand, bx0 + 18, 38, 440,
            t['accent_on_panel'], t['accent_on_panel'],
            size=12, detail_color=t['detail_on_panel'], logo_box=logo_box, hero_box=hero_box, visual_mode=visual_mode,
        )
        _draw_progress_pills(
            pen, len(pages), index, bx1 - 18, 38, t['accent_on_panel'], t['pill_inactive'],
            width=78, detail_rgb=t['detail_on_panel'],
        )

        heading_lines, heading_font = _fit_heading(title, bw - 36, serif=True, max_pt=28, min_pt=16)
        if len(heading_lines) == 1:
            pen.text((bx0 + 18, 82), heading_lines[0], font=heading_font, fill=t['ink'], anchor='lm')
        else:
            lh = heading_font.size + 3
            pen.text((bx0 + 18, 68), heading_lines[0], font=heading_font, fill=t['ink'], anchor='lm')
            pen.text((bx0 + 18, 68 + lh), heading_lines[1], font=heading_font, fill=t['ink'], anchor='lm')

        # Lower Bento Highlight Mini-Cards (y=126..280) alternating accent & detail flyer colors
        grid_top, grid_bot = 126, 280
        grid_h = grid_bot - grid_top
        n = len(items)
        use_two_cols = cols == 2 or (n >= 4 and max(_font(16, 600).getlength(s) for s in items) <= 270)
        grid_cols = 2 if use_two_cols else 1
        grid_rows = (n + grid_cols - 1) // grid_cols
        gap_x, gap_y = 10, 9
        tile_w = (bw - gap_x * (grid_cols - 1)) // grid_cols
        tile_h = max(34, (grid_h - gap_y * (grid_rows - 1)) // max(1, grid_rows))

        inner_w = tile_w - 34
        font_pt = 19 if (grid_cols == 1 and grid_rows <= 2) else (16 if grid_rows <= 3 else 14)
        for i, item in enumerate(items[:grid_cols * grid_rows]):
            if grid_cols == 2:
                r = i // 2
                c = i % 2
            else:
                r, c = i, 0
            tx0 = bx0 + c * (tile_w + gap_x)
            ty0 = grid_top + r * (tile_h + gap_y)
            tx1 = tx0 + tile_w
            ty1 = min(grid_bot, ty0 + tile_h)
            tile_fill = t['surface'] if i % 2 == 0 else t['surface_alt']
            tile_bar = t['accent_on_panel'] if i % 2 == 0 else t['detail_on_panel']
            pen.rounded_rectangle((tx0, ty0, tx1, ty1), radius=10, fill=tile_fill, outline=t['surface_border'], width=1)
            bar_pad = max(8, (ty1 - ty0) // 4)
            pen.rounded_rectangle((tx0 + 10, ty0 + bar_pad, tx0 + 14, ty1 - bar_pad), radius=2, fill=tile_bar)

            f = _font(font_pt, 600)
            lines = _wrap_soft(item, f, inner_w, max_lines=2 if (ty1 - ty0) >= 44 else 1)
            if len(lines) == 2 and (f.size * 2 + 6) > (ty1 - ty0 - 8):
                f = _font(max(13, font_pt - 2), 600)
                lines = _wrap_soft(item, f, inner_w, max_lines=2)
            lh = f.size + 3
            block_h = len(lines) * lh
            cy_start = (ty0 + ty1 - block_h) // 2
            for li, ln in enumerate(lines):
                pen.text((tx0 + 24, cy_start + li * lh + lh // 2), ln, font=f, fill=t['ink'], anchor='lm')

        cards.append(card)
        holds.append(max(4200, min(8300, 180 * len(' '.join(items).split()) + 1300)))

    return cards, holds, {'mode': 'lift', 'zone': (406, 12, 1070, FOOT), 'split_y': 120, 'pills': (960, 18, 1052, 54), 'bg': base}


def _encode_story_gif(cards, holds, t, anim):
    """Build a crisp, palette-optimized animated GIF with per-design signature motion & immutable footer."""
    strip = Image.new('RGB', (SIZE[0], SIZE[1] * min(len(cards), 4)))
    for i, c in enumerate(cards[:4]):
        strip.paste(c, (0, i * SIZE[1]))
    pal = strip.quantize(colors=248)

    encoded, durations = [], []

    def append(frame, delay):
        encoded.append(frame.quantize(palette=pal, dither=Image.Dither.NONE))
        durations.append(delay)

    mode = anim.get('mode', 'lift')
    zx0, zy0, zx1, zy1 = anim.get('zone', (PANEL + 2, 56, 1080, FOOT))
    pills_box = anim.get('pills')
    bg_canvas = anim.get('bg')
    runner_rgb = t['accent_on_panel']
    if runner_rgb == t['footer_bg']:
        runner_rgb = t['detail_on_panel'] if t['detail_on_panel'] != t['footer_bg'] else (245, 200, 86)

    def _clean_bg_slice(box):
        if bg_canvas is not None:
            return bg_canvas.crop(box)
        return Image.new('RGB', (box[2] - box[0], box[3] - box[1]), t['panel_rgb'])

    for index, card in enumerate(cards):
        append(card, holds[index])
        if len(cards) == 1:
            # Animate the type independently of the image. The contact
            # strip always remains readable and the first frame is complete.
            zone = (zx0,zy0,zx1,zy1)
            block = card.crop(zone)
            plain = _clean_bg_slice(zone)
            sheen = Image.new('L',(260,1))
            sheen.putdata([round(48*(1-abs(i-130)/130)**2) for i in range(260)])
            sheen = sheen.resize((260, FOOT))
            white = Image.new('RGB', sheen.size, 'white')
            for step in range(1, 25):
                f = card.copy()
                u = step/25
                envelope = 16*u*u*(1-u)*(1-u)
                offset = max(1, round(7*envelope))
                if offset:
                    shifted = plain.copy()
                    # Scale around the centre, keeping the full copy
                    # inside the clipping box even on dense scenes.
                    inset = offset*2
                    lifted = block.resize((block.width-2*inset, block.height-2*offset),
                                          Image.Resampling.BICUBIC)
                    shifted.paste(lifted,(inset,offset))
                    f.paste(shifted,zone[:2])
                f.paste(white,(int(1340*u)-260,0),sheen)
                append(f,50)
            continue

        next_card = cards[(index+1) % len(cards)]
        for step in range(1, 17):
            f = card.copy()
            if pills_box and step >= 8:
                f.paste(next_card.crop(pills_box), pills_box[:2])

            if mode == 'cascade':
                # A staggered reveal along scan lines, easing out as the
                # headline settles. Only move the type, never the contact row.
                for top in range(zy0, zy1, 6):
                    box = (zx0, top, zx1, min(top+6,zy1))
                    u = min(1,max(0,(step-3*(top-zy0)/(zy1-zy0))/13))
                    src = card if u < .5 else next_card
                    delta = (1-abs(2*u-1))**2
                    plain = _clean_bg_slice(box)
                    strip = Image.blend(src.crop(box), plain, delta)
                    plain.paste(strip, (round(delta*(-48 if u<.5 else 48)),0))
                    f.paste(plain,box[:2])
            elif mode == 'curtain':
                # A slanted leading edge reveals the new scene, without mixing
                # two sets of words or disturbing the campaign contact strip.
                u = step / 16
                eased = u*u*(3-2*u)
                x = round(zx0-60 + (zx1-zx0+60)*eased)
                mask = Image.new('L',SIZE)
                ImageDraw.Draw(mask).polygon([(zx0,zy0),(x+54,zy0),(x,zy1-1),(zx0,zy1-1)],255)
                f.paste(next_card,(0,0),mask)
                if 1 < step < 16:
                    ImageDraw.Draw(f).line((x+54,zy0,x,zy1-1),fill=runner_rgb,width=4)
            elif mode == 'dissolve':
                t_norm = step / 16.0
                eased = t_norm * t_norm * (3.0 - 2.0 * t_norm)
                a_blk = card.crop((zx0, zy0, zx1, zy1))
                b_blk = next_card.crop((zx0, zy0, zx1, zy1))
                blended = Image.blend(a_blk, b_blk, eased)
                f.paste(blended, (zx0, zy0))
            elif mode == 'shutter_x':
                t_norm = step / 16.0
                eased = 1.0 - (1.0 - t_norm) ** 3
                cut = zx0 + max(1, int((zx1 - zx0) * eased))
                f.paste(next_card.crop((zx0, zy0, cut, zy1)), (zx0, zy0))
                if cut < zx1 - 2:
                    ImageDraw.Draw(f).rectangle((cut - 2, zy0, cut, zy1 - 1), fill=t['accent_on_panel'])
            elif mode == 'slide_x':
                t_norm = step / 16.0
                src = card if t_norm < 0.5 else next_card
                amount = (2 * t_norm if t_norm < 0.5 else 2 - 2 * t_norm) ** 2
                zone_box = (zx0, zy0, zx1, zy1)
                blk = src.crop(zone_box)
                plain = _clean_bg_slice(zone_box)
                f.paste(plain, (zx0, zy0))
                dx = round(amount * 34)
                moved = Image.blend(blk, plain, amount)
                if t_norm < 0.5:
                    f.paste(moved.crop((dx, 0, blk.width, blk.height)), (zx0, zy0))
                else:
                    f.paste(moved.crop((0, 0, blk.width - dx, blk.height)), (zx0 + dx, zy0))
            else:
                split_y = anim.get('split_y', 124)
                for delay, top_y, bottom_y in ((0, zy0, split_y), (2, split_y, zy1)):
                    t_norm = max(0.0, min(1.0, (step - delay) / 14.0))
                    src = card if t_norm < 0.5 else next_card
                    amount = (2 * t_norm if t_norm < 0.5 else 2 - 2 * t_norm) ** 2
                    sub_box = (zx0, top_y, zx1, bottom_y)
                    blk = src.crop(sub_box)
                    plain = _clean_bg_slice(sub_box)
                    f.paste(plain, (zx0, top_y))
                    dy = round(amount * 24)
                    moved = Image.blend(blk, plain, amount)
                    if t_norm < 0.5:
                        f.paste(moved.crop((0, dy, blk.width, blk.height)), (zx0, top_y))
                    else:
                        f.paste(moved.crop((0, 0, blk.width, blk.height - dy)), (zx0, top_y + dy))

            # Hairline progress runner strictly on y=294..296 (above y=300 so contact dock stays immutable)
            cursor = int(1080 * step / 16)
            ImageDraw.Draw(f).rectangle((max(0, cursor - 180), FOOT, cursor, FOOT + 2), fill=runner_rgb)
            append(f, 50)

    out = BytesIO()
    encoded[0].save(out, 'GIF', save_all=True, append_images=encoded[1:], loop=0, duration=durations, optimize=False)
    return out.getvalue()


_DESIGN_RENDERERS = {
    'editorial_split': _render_editorial_split,
    'mirror_stage': _render_mirror_stage,
    'cinematic_spotlight': _render_cinematic_spotlight,
    'swiss_magazine': _render_swiss_magazine,
    'angled_editorial': _render_angled_editorial,
    'bento_cards': _render_bento_cards,
}


def render_story(art, raw):
    if not raw or len(raw) > 18000:
        raise ValueError('Review the recognised details before generating the banner.')
    script = json.loads(raw)
    if not isinstance(script, dict):
        raise ValueError('Invalid ad details.')
    palette = script['palette']
    if not isinstance(palette, list) or len(palette) != 3 or not all(re.fullmatch('#[a-fA-F0-9]{6}', c) for c in palette):
        raise ValueError('Select three colours.')
    brand, cta, site = [script[k].strip() for k in ('brand', 'action', 'site')]
    phones = script['phones']
    if not isinstance(phones, list) or not all(isinstance(p, str) for p in phones):
        raise ValueError('Check the contact numbers.')
    phone = '    /    '.join(phones)
    if not isinstance(script['pages'], list) or len(script['pages']) > 8:
        raise ValueError('Choose up to eight scenes.')
    if max(map(len, (brand, cta, site, phone))) > 120:
        raise ValueError('Shorten the brand name, button or contact line.')
    x, y, r, b = script['hero']
    if not (0 <= x < r <= 1 and 0 <= y < b <= 1):
        raise ValueError('Adjust the artwork bounds.')
    crop = art.crop((int(x * art.width), int(y * art.height), round(r * art.width), round(b * art.height)))
    if min(crop.size) < 5:
        raise ValueError('Choose a larger artwork area.')
    pages = list(_pages(script['pages']))
    if not 1 <= len(pages) <= 8:
        raise ValueError('Use one to eight scenes. Group shorter items or remove duplicates.')

    requested_design = str(script.get('design') or '').strip().lower()
    if requested_design in _DESIGN_RENDERERS:
        design_id = requested_design
    elif requested_design == 'auto':
        design_id = pick_design(
            art,
            brand=brand,
            title=pages[0][0],
            variation=script.get('variation', 0),
            exclude=script.get('exclude_design'),
        )
    else:
        design_id = 'editorial_split'

    raw_visual_mode = str(script.get('visual_mode') or '').strip().lower()
    hero_area = max(0.0, (r - x) * (b - y))
    if raw_visual_mode in ('logo', 'subject'):
        visual_mode = raw_visual_mode
    else:
        visual_mode = 'logo' if (hero_area <= 0.14 and y < 0.28) else 'subject'

    logo_box = script.get('logo_box')
    if not (
        isinstance(logo_box, (list, tuple))
        and len(logo_box) == 4
        and all(isinstance(v, (int, float)) for v in logo_box)
        and 0 <= logo_box[0] < logo_box[2] <= 1
        and 0 <= logo_box[1] < logo_box[3] <= 1
    ):
        logo_box = None

    tokens = _theme_tokens(*palette)
    renderer = _DESIGN_RENDERERS[design_id]
    cards, holds, anim = renderer(
        art, crop, y, tokens, brand, cta, site, phone, pages,
        visual_mode=visual_mode,
        logo_box=logo_box,
        hero_box=[x, y, r, b],
    )
    transition = script.get('transition', 'auto')
    if transition in ('curtain','slide_x','dissolve','cascade'):
        anim['mode'] = transition
    timing = script.get('timing','auto')
    if timing in ('5', '7', '9'):
        holds = [int(timing)*1000]*len(cards)
    if not (cta or site or phone):
        # A blank contact bar wastes space on event and product artwork.
        # Fill it using the original brand or title, with the matched accent.
        for card in cards:
            pen = ImageDraw.Draw(card)
            pen.rectangle((0,FOOT,1079,359),fill=tokens['footer_bg'])
            label = next((item for page in script['pages'] for item in page['items']
                          if _DATE_TIME_PATTERN.search(item)), brand or pages[0][0])
            label, font = _fit_soft(label, 1000, 23, 13, 700)
            pen.text((540,327),label,font=font,anchor='mm',fill=tokens['footer_ink'])
    return _encode_story_gif(cards, holds, tokens, anim)
