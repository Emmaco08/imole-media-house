"""Imole Media House image branding, photo broadcast covers, and OpenGraph social cards."""
from __future__ import annotations

import io
import math
import os
from functools import lru_cache
from urllib.parse import urlsplit
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

OG_W = 1200
OG_H = 630
OG_STYLES = (
    'tilted-light',
    'cyber-dark',
    'bbc-broadcast',
    'editorial-split',
    'crimson-breaking',
    'glass-spotlight',
    'atlas',
    'folio',
    'signal',
    'horizon',
    'dispatch',
    'aperture',
    'sunrise',
)
_AUTO_ROTATE_STYLES = (
    'tilted-light',
    'cyber-dark',
    'bbc-broadcast',
    'editorial-split',
    'glass-spotlight',
    'atlas',
    'folio',
    'signal',
    'horizon',
    'dispatch',
    'aperture',
    'sunrise',
)

_STATIC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'static'))
_FONTS_DIR = os.path.join(_STATIC_DIR, 'fonts')
_IMAGES_DIR = os.path.join(_STATIC_DIR, 'images')

_FONT_MAP = {
    'sans_extrabold': [
        os.path.join(_FONTS_DIR, 'Inter-800-normal.ttf'),
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    ],
    'sans_bold': [
        os.path.join(_FONTS_DIR, 'Inter-700-normal.ttf'),
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    ],
    'sans_semibold': [
        os.path.join(_FONTS_DIR, 'Inter-600-normal.ttf'),
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    ],
    'sans': [
        os.path.join(_FONTS_DIR, 'Inter-400-normal.ttf'),
        '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    ],
    'sans_extrabold_italic': [
        os.path.join(_FONTS_DIR, 'Inter-800-italic.ttf'),
        os.path.join(_FONTS_DIR, 'Inter-700-italic.ttf'),
        '/usr/share/fonts/truetype/liberation/LiberationSans-BoldItalic.ttf',
    ],
    'sans_bold_italic': [
        os.path.join(_FONTS_DIR, 'Inter-700-italic.ttf'),
        '/usr/share/fonts/truetype/liberation/LiberationSans-BoldItalic.ttf',
    ],
    'serif_bold': [
        os.path.join(_FONTS_DIR, 'NotoSerif-700-normal.ttf'),
        '/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf',
    ],
}

IMOLE_OBSIDIAN = (13, 13, 13, 255)
IMOLE_CRIMSON = (200, 16, 46, 255)
IMOLE_GOLD = (244, 206, 20, 255)
IMOLE_WHITE = (255, 255, 255, 255)


def _load_font(kind: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in _FONT_MAP.get(kind, ()):
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


@lru_cache(maxsize=8)
def _load_imole_emblem(size: int) -> Image.Image | None:
    """Load and cache the transparent-corner circular Imole Media House emblem."""
    for fname in ('imole-emblem.png', 'imole-emblem-256.png', 'publisher-logo-square.png'):
        path = os.path.join(_IMAGES_DIR, fname)
        if os.path.isfile(path):
            try:
                with Image.open(path) as src:
                    emblem = src.convert('RGBA')
                    return emblem.resize((size, size), Image.Resampling.LANCZOS)
            except Exception:
                continue
    return None


def _draw_imole_mark(
    img: Image.Image,
    x: int,
    y: int,
    height: int = 52,
    *,
    ink: str | tuple = '#ffffff',
    accent: str | tuple = '#F4CE14',
    suffix: str | None = None,
) -> int:
    """Paste circular Imole emblem + crisp IMOLE wordmark onto `img` and return total width."""
    draw = ImageDraw.Draw(img)
    cx = x
    emblem = _load_imole_emblem(height)
    if emblem is not None:
        if img.mode == 'RGBA':
            img.alpha_composite(emblem, (cx, y))
        else:
            img.paste(emblem, (cx, y), emblem)
        cx += height + max(8, height // 5)
    else:
        # Clean fallback crimson badge
        draw.ellipse((cx, y, cx + height, y + height), fill='#C8102E', outline='#F4CE14', width=2)
        cx += height + 10

    brand_font = _load_font('sans_extrabold', max(14, int(height * 0.56)))
    brand_text = 'IMOLE'
    bb = draw.textbbox((0, 0), brand_text, font=brand_font)
    bh = bb[3] - bb[1]
    bw = bb[2] - bb[0]
    draw.text((cx - bb[0], y + (height - bh) / 2 - bb[1]), brand_text, font=brand_font, fill=ink)
    cx += bw

    if suffix:
        cx += max(8, height // 5)
        s_font = _load_font('sans_extrabold', max(12, int(height * 0.44)))
        sb = draw.textbbox((0, 0), suffix, font=s_font)
        sh = sb[3] - sb[1]
        sw = sb[2] - sb[0]
        draw.text((cx - sb[0], y + (height - sh) / 2 - sb[1]), suffix, font=s_font, fill=accent)
        cx += sw

    return int(cx - x)


def _stamp_imole_cover_on_rgba(img_rgba: Image.Image, label: str = 'NEWS', compact: bool = False) -> Image.Image:
    """Stamp the real circular Imole Media House logo cleanly onto the bottom-left of a photograph."""
    width, height = img_rgba.size
    emblem_d = max(36, min(104, int(min(width, height) * (0.11 if compact else 0.145))))
    inset = max(12, min(28, min(width, height) // 36))

    emblem = _load_imole_emblem(emblem_d)
    result = img_rgba.copy()
    x0 = inset
    y0 = max(0, height - inset - emblem_d)

    # Subtle dark circular drop-shadow ring so the real emblem stays legible on bright or dark photos
    shadow_pad = max(4, emblem_d // 14)
    shadow_d = emblem_d + shadow_pad * 2
    shadow_layer = Image.new('RGBA', (shadow_d, shadow_d), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow_layer)
    sdraw.ellipse((2, 2, shadow_d - 2, shadow_d - 2), fill=(0, 0, 0, 145))
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=max(3, shadow_pad // 2)))
    result.alpha_composite(shadow_layer, (max(0, x0 - shadow_pad), max(0, y0 - shadow_pad)))

    if emblem is not None:
        result.alpha_composite(emblem, (x0, y0))
    else:
        fdraw = ImageDraw.Draw(result)
        fdraw.ellipse((x0, y0, x0 + emblem_d, y0 + emblem_d), fill=IMOLE_OBSIDIAN, outline=IMOLE_GOLD, width=2)
    return result


def apply_imole_cover_watermark(image_bytes: bytes, label: str = 'NEWS') -> bytes:
    """
    Stamp the Imole Media House bottom-left broadcast seal onto image bytes.
    Returns high-quality optimized JPEG bytes.
    """
    img = Image.open(io.BytesIO(image_bytes))
    img = ImageOps.exif_transpose(img).convert('RGBA')
    out = _stamp_imole_cover_on_rgba(img, label=label, compact=False).convert('RGB')
    buf = io.BytesIO()
    out.save(buf, format='JPEG', quality=90, optimize=True)
    return buf.getvalue()


# Backwards-compatible aliases for existing imports
_stamp_psg_cover_on_rgba = _stamp_imole_cover_on_rgba
apply_psg_cover_watermark = apply_imole_cover_watermark


def _fetch_photo(image_url: str | None) -> Image.Image | None:
    from flask import current_app, has_app_context
    from app.utils.image_redactor import fetch_safe_image_bytes

    if not image_url:
        return None
    try:
        url = image_url.strip()
        if url.startswith('//'):
            url = 'https:' + url
        if url.startswith(('/uploads/', '/static/')):
            url = urlsplit(url).path
        app = current_app if has_app_context() else None
        raw, _ = fetch_safe_image_bytes(
            url, upload_folder=app.config.get('UPLOAD_FOLDER') if app else None,
            static_folder=app.static_folder if app else None, timeout=5)
        with Image.open(io.BytesIO(raw)) as image:
            if image.width * image.height > 32_000_000:
                return None
            image.draft('RGB', (1200, 630))
            return ImageOps.exif_transpose(image).convert('RGB')
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
        return None


def _wrap_lines(draw: ImageDraw.ImageDraw, text: str, font, max_w: int, max_lines: int) -> list[str]:
    words = (text or '').strip().split()
    if not words:
        return []
    lines: list[str] = []
    idx = 0
    while idx < len(words) and len(lines) < max_lines:
        if len(lines) == max_lines - 1:
            rem = ' '.join(words[idx:])
            while rem and draw.textbbox((0, 0), rem, font=font)[2] > max_w:
                if ' ' in rem:
                    rem = rem.rsplit(' ', 1)[0].rstrip('.,;:') + '…'
                else:
                    rem = rem[:-2] + '…'
            lines.append(rem)
            break
        cur = words[idx]
        idx += 1
        while idx < len(words):
            trial = f'{cur} {words[idx]}'
            if draw.textbbox((0, 0), trial, font=font)[2] <= max_w:
                cur = trial
                idx += 1
            else:
                break
        lines.append(cur)
    return lines


# Paper, ink, section rule — tuned for Imole Media House (Obsidian, Crimson, Torch Gold, Warm Newsprint).
PALETTES = {
    'tilted-light': ('#faf6ee', '#141210', '#c8102e'),
    'cyber-dark': ('#0d0d0d', '#ffffff', '#ffcc45'),
    'bbc-broadcast': ('#111111', '#ffffff', '#ffcc45'),
    'editorial-split': ('#faf9f6', '#0d0d0d', '#c8102e'),
    'crimson-breaking': ('#b10f26', '#ffffff', '#ffcc45'),
    'sunrise': ('#640d22', '#fffaf0', '#ffcc45'),
    'atlas': ('#131720', '#fefbf4', '#ffcc45'),
    'horizon': ('#0d0d0d', '#ffffff', '#ffcc45'),
    'dispatch': ('#faf9f6', '#141316', '#c8102e'),
    'aperture': ('#161215', '#fffdf9', '#ffcc45'),
    'folio': ('#f8eee1', '#1c120b', '#b91c1c'),
    'signal': ('#ffcc45', '#0d0d0d', '#c8102e'),
    'glass-spotlight': ('#14110f', '#ffffff', '#ffcc45'),
}


def _headline(draw, title, kind, x, width, ink, *, top=150, bottom=506, align_bottom=False):
    # Measure actual ink, including descenders, before committing to a size.
    title = ' '.join(title.split())[:400]
    height = bottom - top
    for size in range(74, 35, -2):
        font = _load_font(kind, size)
        step = round(size * 1.26)
        lines = _wrap_lines(draw, title, font, width, max(1, height // step))
        if not lines:
            return
        if ' '.join(lines) == title and all(font.getlength(v) <= width for v in lines):
            break
    # Balance the final lines without changing the headline or point size.
    for i in range(len(lines) - 1, 0, -1):
        prev, sep, word = lines[i - 1].rpartition(' ')
        if not sep:
            continue
        trial = word + ' ' + lines[i]
        if font.getlength(trial) <= width and font.getlength(prev) > font.getlength(lines[i]):
            lines[i - 1], lines[i] = prev, trial
    y = bottom - len(lines) * step if align_bottom else top + (height - len(lines) * step) // 2
    for line in lines:
        while len(line) > 1 and font.getlength(line) > width:
            line = line[:-2] + '…'
        draw.text((x, y), line, font=font, fill=ink, anchor='lt')
        y += step


def _fit_photo_editorial(photo: Image.Image, target_size: tuple[int, int]) -> Image.Image:
    """
    Fit an editorial photo into `target_size` for 1200x630 OpenGraph cards:
    - Vertical/portrait photos render centered with a blurred darkened ambient backdrop.
    - Landscape photos use face-safe upper-third crop (`centering=(0.5, 0.25)`).
    """
    tw, th = target_size
    rgb = photo.convert('RGB')
    pw, ph = rgb.size
    if pw <= 0 or ph <= 0:
        return Image.new('RGB', (tw, th), '#101114')

    photo_ratio = pw / float(ph)
    target_ratio = tw / float(max(1, th))
    if photo_ratio < 1.15 and (target_ratio / max(0.01, photo_ratio)) >= 1.32:
        bg = ImageOps.fit(rgb, (tw, th), method=Image.Resampling.LANCZOS)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=max(14, min(32, tw // 36))))
        bg = Image.blend(bg, Image.new('RGB', (tw, th), (10, 11, 14)), 0.56)

        fg = ImageOps.contain(rgb, (tw, th), method=Image.Resampling.LANCZOS)
        fx = (tw - fg.width) // 2
        fy = (th - fg.height) // 2

        shadow = Image.new('RGBA', (tw, th), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(shadow)
        pad = max(4, min(14, tw // 90))
        sdraw.rectangle(
            (max(0, fx - pad), max(0, fy - pad), min(tw, fx + fg.width + pad), min(th, fy + fg.height + pad)),
            fill=(0, 0, 0, 160),
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=max(8, pad)))
        composed = Image.alpha_composite(bg.convert('RGBA'), shadow).convert('RGB')
        composed.paste(fg, (fx, fy))
        cdraw = ImageDraw.Draw(composed)
        cdraw.rectangle((fx, fy, fx + fg.width - 1, fy + fg.height - 1), outline=(230, 232, 236), width=1)
        return composed

    return ImageOps.fit(rgb, (tw, th), method=Image.Resampling.LANCZOS, centering=(0.5, 0.25))


def _woven_trim(draw):
    """The masthead's diagonal crimson, ochre and plum bands."""
    for x in range(-64, OG_W + 64, 64):
        for offset, width, color in [(0, 32, '#a5122c'), (32, 9, '#ef5550'),
                                     (41, 13, '#ffcc45'), (54, 10, '#481121')]:
            left = x + offset
            draw.polygon([(left, 0), (left + width, 0), (left + width - 8, 12),
                          (left - 8, 12)], fill=color)


def _crest_panel(img, left, diameter):
    """Sun rays frame the original candle crest when there is no press photo."""
    draw = ImageDraw.Draw(img)
    draw.rectangle((left, 0, OG_W, OG_H), fill='#500f21')
    cx, cy = (left + OG_W) // 2, OG_H // 2
    radius = diameter // 2
    for n in range(60):
        angle = math.tau * n / 60
        dx, dy = math.cos(angle), math.sin(angle)
        length = min((cx - left - 2) / max(abs(dx), .01), OG_H)
        draw.line((cx, cy, cx + dx * length, cy + dy * length), fill='#791731', width=4)
        start = radius + 19
        end = start + (42 if n % 3 == 0 else 19)
        draw.line((cx + dx * start, cy + dy * start, cx + dx * end, cy + dy * end),
                  fill='#ffc955', width=3)
    r = radius + 7
    draw.ellipse((cx-r, cy-r, cx+r, cy+r), fill='#fffaf0', outline='#ffcc45', width=4)
    emblem = _load_imole_emblem(diameter)
    if emblem is not None:
        img.paste(emblem, (cx-radius, cy-radius), emblem)


def render_article_og_card(
    *,
    title: str,
    excerpt: str = '',
    category_name: str = 'News',
    image_url: str | None = None,
    domain: str = 'imolemediahouse.com.ng',
    style: str = 'auto',
    article_id: int = 1,
    is_breaking: bool = False,
    jpeg: bool = False,
) -> bytes:
    """Render a publication-grade 1200x630 OpenGraph card for Imole Media House."""
    chosen = (style or 'auto').strip().lower()
    aliases = {
        'broadcast-dark': 'cyber-dark',
        'bbc-editorial': 'bbc-broadcast',
        'magazine-split': 'editorial-split',
    }
    chosen = aliases.get(chosen, chosen)

    if chosen not in OG_STYLES:
        if is_breaking:
            chosen = 'crimson-breaking'
        else:
            chosen = _AUTO_ROTATE_STYLES[abs(int(article_id or 1)) % len(_AUTO_ROTATE_STYLES)]

    photo = _fetch_photo(image_url)
    if image_url and photo is None:
        from flask import after_this_request, has_request_context
        if has_request_context():
            @after_this_request
            def short_cache(response):
                response.headers['Cache-Control'] = 'public, max-age=60, s-maxage=60'
                return response

    paper, ink, accent = PALETTES[chosen]
    img = Image.new('RGB', (OG_W, OG_H), paper)
    x, width = 54, 1092

    panoramic = photo is not None and chosen in ('bbc-broadcast', 'horizon')
    if panoramic:
        img = _fit_photo_editorial(photo, img.size)
        vertical = chosen == 'horizon'
        mask = Image.new('L', (1, 630) if vertical else (1200, 1))
        mask.putdata([round(242 * (i / 629) ** 0.68) if vertical else
                      round(216 * min(1, (1199 - i) / 590)) for i in range(max(mask.size))])
        img = Image.composite(Image.new('RGB', img.size, '#0d0d0d'), img, mask.resize(img.size))
        if not vertical:
            width = 680
    elif photo:
        frames = {
            'sunrise': (649, 61, 505, 569, 46, 552),
            'folio': (700, 48, 452, 534, 54, 596),
            'atlas': (653, 0, 547, 630, 50, 553),
            'tilted-light': (662, 32, 506, 566, 48, 566),
            'editorial-split': (0, 0, 550, 630, 598, 554),
            'glass-spotlight': (32, 32, 506, 566, 586, 566),
            'dispatch': (0, 0, 586, 630, 628, 530),
            'aperture': (626, 58, 574, 514, 48, 536),
        }
        px, py, pw, ph, x, width = frames.get(chosen, (672, 0, 528, 630, 48, 576))
        fitted = _fit_photo_editorial(photo, (pw, ph))
        if chosen == 'sunrise':
            mask = Image.new('L', fitted.size, 0)
            arch = ImageDraw.Draw(mask)
            arch.ellipse((0, 0, pw-1, pw-1), fill=255)
            arch.rectangle((0, pw//2, pw, ph), fill=255)
            ImageDraw.Draw(img).arc((px-9, py-9, px+pw+8, py+pw+8), 180, 360, fill=accent, width=4)
            img.paste(fitted, (px, py), mask)
        elif chosen == 'aperture':
            mask = Image.new('L', fitted.size, 255)
            ImageDraw.Draw(mask).polygon([(0, 0), (82, 0), (0, ph)], fill=0)
            img.paste(fitted, (px, py), mask)
        else:
            img.paste(fitted, (px, py))
        pen = ImageDraw.Draw(img)
        if chosen == 'dispatch':
            pen.rectangle((586, 0, 1199, 14), fill=accent)
        elif chosen == 'atlas':
            pen.rectangle((px - 7, 0, px - 1, 629), fill=accent)
        elif chosen == 'folio':
            pen.rectangle((px - 7, py - 7, px + pw + 6, py + ph + 6), outline=accent, width=2)

    else:
        width = 635
        _crest_panel(img, 734, 300)

    draw = ImageDraw.Draw(img)
    _woven_trim(draw)
    label = 'BREAKING NEWS' if is_breaking else (category_name or 'News').upper()
    small = _load_font('sans_bold', 22)
    face = 'serif_bold' if chosen in ('sunrise', 'editorial-split', 'tilted-light', 'bbc-broadcast', 'folio', 'atlas', 'dispatch') else 'sans_extrabold'

    if chosen == 'horizon' and photo:
        draw.rounded_rectangle((39, 35, 303, 107), radius=9, fill='#251019')
        mark_w = _draw_imole_mark(img, 52, 46, height=50, ink='#ffffff', accent='#F4CE14')
        label_trim = (_wrap_lines(draw, label, small, max(120, width - mark_w - 60), 1) or ['NEWS'])[0]
        pill_x1 = 52 + mark_w + 18
        pill_w = round(small.getlength(label_trim)) + 28
        draw.rectangle((pill_x1, 52, pill_x1 + pill_w, 90), fill='#C8102E')
        draw.text((pill_x1 + 14, 71), label_trim, font=small, fill='#FFFFFF', anchor='lm')
        _headline(draw, title, face, x, width, ink, top=228, bottom=545, align_bottom=True)
    else:
        mark_w = _draw_imole_mark(img, x, 46, height=50, ink=ink, accent=accent)
        divider = x + mark_w + 17
        draw.line((divider, 53, divider, 89), fill=accent, width=3)
        label_x = divider + 17
        avail_label_w = max(100, width - mark_w - 36)
        label_trim = (_wrap_lines(draw, label, small, avail_label_w, 1) or ['NEWS'])[0]
        draw.text((label_x, 71), label_trim, font=small, fill=accent, anchor='lm')
        draw.rectangle((x, 118, x + width, 123), fill=accent)
        _headline(draw, title, face, x, width, ink)
        draw.line((x, 529, x + width, 529), fill=accent, width=2)

    footer_font = _load_font('sans_semibold', 22)
    draw.text((x, 568), f'{domain}', font=footer_font, fill=ink, anchor='lm')

    buf = io.BytesIO()
    if jpeg:
        for quality in (87, 76, 62, 45, 30):
            buf.seek(0)
            buf.truncate()
            img.convert('RGB').save(buf, format='JPEG', quality=quality, optimize=True)
            if buf.tell() <= 280_000:
                break
    else:
        img.save(buf, format='PNG', optimize=True)
    return buf.getvalue()


def render_site_logo_og_card(
    *,
    site_name: str = 'Imole Media House',
    jpeg: bool = False,
) -> bytes:
    """Imole broadcast cover, with the same woven trim as the web edition."""
    img = Image.new('RGB', (OG_W, OG_H), '#32101b')
    _crest_panel(img, 650, 390)
    draw = ImageDraw.Draw(img)
    _woven_trim(draw)
    gold = '#ffcc45'
    draw.text((58, 85), 'NEWS    /    RADIO    /    TV', font=_load_font('sans_bold', 25),
              fill=gold, anchor='lm')
    name = ' '.join((site_name or 'Imole Media House').split()).upper()
    if name == 'IMOLE MEDIA HOUSE':
        draw.text((48, 165), 'IMOLE', font=_load_font('sans_extrabold', 164), fill='white', anchor='lt')
        draw.text((56, 309), 'MEDIA HOUSE', font=_load_font('sans_extrabold', 73), fill=gold, anchor='lt')
    else:
        _headline(draw, name, 'sans_extrabold', 58, 536, '#ffffff', top=130, bottom=390)
    draw.text((58, 445), 'Ìròyìn Akékàká', font=_load_font('serif_bold', 47), fill='white', anchor='lm')
    draw.line((58, 519, 583, 519), fill='#ab6068', width=2)
    draw.text((58, 560), 'imolemediahouse.com.ng', font=_load_font('sans_semibold', 28),
              fill='#ffeedb', anchor='lm')

    buf = io.BytesIO()
    if jpeg:
        for quality in (80, 74, 68, 62, 56, 50, 44):
            buf.seek(0)
            buf.truncate()
            img.save(buf, format='JPEG', quality=quality, optimize=True)
            if buf.tell() <= 80_000:
                break
    else:
        img.save(buf, format='PNG', optimize=True)
    return buf.getvalue()
