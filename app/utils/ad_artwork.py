"""Size an uploaded campaign locally. No remote URL fetching or persistence on preview."""
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps, UnidentifiedImageError

# Name, ideal width and height. Shared by scheduling, recommendations and rendering.
SLOTS = {
    'header': ('Top leaderboard', 970, 250),
    'home_lead': ('Homepage · below top stories', 728, 90),
    'sidebar': ('Homepage · side column', 300, 600),
    'between_sections': ('Between sections', 970, 250),
    'category_top': ('Section · below heading', 728, 90),
    'search_results': ('Search · above results', 728, 90),
    'article_inline': ('Inside a story', 600, 338),
    'article_end': ('Story · before reactions', 300, 250),
    'article_bottom': ('Story · below comments', 600, 338),
    'audio': ('Podcast page', 970, 250),
    'footer': ('Above footer', 970, 250),
    'popup': ('Popup · once per session', 540, 960),
}
SIZES = {f'{w}x{h}': (w, h) for _, w, h in SLOTS.values()}
SIZES.update({'1080x360': (1080, 360), '320x100': (320, 100), '600x600': (600, 600)})
FONTS = Path(__file__).resolve().parents[1] / 'static' / 'fonts'


def _label(draw, words, limit, max_size, max_lines):
    for size in range(max_size, 9, -1):
        font = ImageFont.truetype(str(FONTS / 'Inter-700-normal.ttf'), size)
        lines = ['']
        for word in words.split():
            line = (lines[-1] + ' ' + word).strip()
            if draw.textlength(line, font=font) <= limit:
                lines[-1] = line
            else:
                lines.append(word)
        if len(lines) <= max_lines and all(draw.textlength(line, font=font) <= limit for line in lines):
            return lines, font
    raise ValueError('Shorten the headline or choose a larger size.')


def read_art(file):
    try:
        with Image.open(file, formats=['JPEG', 'PNG', 'WEBP', 'GIF']) as src:
            if src.width * src.height > 16_000_000:
                raise ValueError('Choose an image under 16 megapixels.')
            src.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
            rgba = ImageOps.exif_transpose(src).convert('RGBA')
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError('Upload a valid JPEG, PNG, GIF or WebP flyer.') from exc
    art = Image.new('RGB', rgba.size, 'white')
    art.paste(rgba, mask=rgba.getchannel('A'))
    return art


def render_flyer(file, size, layout, title, cta, animated, layers=None):
    if size not in SIZES or layout not in ('fit', 'poster', 'layers'):
        raise ValueError('Select a supported size and layout.')
    if layout == 'poster' and (not title or len(title) > 80 or len(cta) > 22):
        raise ValueError('Use a headline of 1–80 characters and a button label up to 22 characters.')
    art = read_art(file)
    if layout == 'layers':
        from app.utils.flyer_layers import remix
        return remix(art, SIZES[size], layers, animated)
    w, h = SIZES[size]
    vertical = h >= w
    pad = max(8, round(min(w, h) * .06))
    bg = ImageOps.fit(art, (w, h)).filter(ImageFilter.GaussianBlur(max(12, w//24)))
    bg = Image.blend(bg, Image.new('RGB', (w, h), '#08111e'), .76)
    bounds = (w, h)
    if layout == 'poster':
        bounds = (w, int(h*.65)) if vertical else (int(w*.39), h)
        x, y = (pad, bounds[1]) if vertical else (bounds[0]+pad, 0)
        room, height = w-x-pad, h-y
        draw = ImageDraw.Draw(bg)
        button_h = max(21, min(46, height//4)) if cta else 0
        gap = max(4, height//16) if cta else 0
        lines, font = _label(draw, title, room, min(44, height//4), 2 if height <= 100 else 3)
        while len(lines)*round(font.size*1.22)+button_h+gap > height-8:
            lines, font = _label(draw, title, room, font.size-1, 3)
        advance = round(font.size*1.22)
        y += (height-len(lines)*advance-button_h-gap)//2
        for line in lines:
            draw.text((x, y+advance//2), line, font=font, fill='white', anchor='lm')
            y += advance
        if cta:
            label, face = _label(draw, cta, room-20, min(18, button_h//2), 1)
            y += gap
            end = x+int(draw.textlength(label[0],font=face))+20
            draw.rounded_rectangle((x,y,end,y+button_h), radius=button_h//2, fill='white')
            draw.text((x+10,y+button_h//2), label[0], font=face, fill='#111822', anchor='lm')
    placed = ImageOps.contain(art, bounds, Image.Resampling.LANCZOS)
    pos = tuple((outer-inner)//2 for outer,inner in zip(bounds, placed.size))
    bg.paste(placed, pos)
    out = BytesIO()
    if animated:
        # One short reveal, then hold the complete original artwork. A shared
        # palette keeps the text steady and allows GIF frame differencing.
        final = bg.quantize(colors=248)
        frames = []
        for i in range(10):
            t = 1 - (1-i/10)**3
            frame = bg.copy()
            panel = Image.new('RGB', bounds, '#101827')
            panel.paste(placed, (pos[0], pos[1]+round((1-t)*bounds[1]*.12)))
            frame.paste(Image.blend(Image.new('RGB', bounds, '#101827'), panel, .35+.65*t))
            frames.append(frame.quantize(palette=final, dither=Image.Dither.NONE))
        frames[0].save(out, 'GIF', save_all=True, append_images=frames[1:]+[final],
                       duration=[80]*10+[3100], optimize=False)
    else:
        bg.save(out, 'WEBP', quality=92, method=4)
    return out.getvalue()
