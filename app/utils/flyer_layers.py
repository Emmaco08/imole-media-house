"""Find visual groups separated by gutters, then recompose their original pixels."""
import json
import math
from io import BytesIO

from PIL import Image, ImageChops, ImageFilter, ImageOps

EFFECTS = ('rise', 'slide', 'reveal', 'zoom', 'still')
MAX_LAYERS = 6


def detect_layers(art):
    # Work on a small edge map. Colour differences also find equal-luminance logos.
    thumb = art.copy()
    thumb.thumbnail((360, 360))
    w, h = thumb.size
    edges = Image.new('L', thumb.size)
    for band in thumb.split():
        diff = ImageChops.subtract(band.filter(ImageFilter.MaxFilter(3)),
                                   band.filter(ImageFilter.MinFilter(3)))
        edges = ImageChops.lighter(edges, diff)
    edges = edges.point(lambda p: 255 if p > 42 else 0)

    def gap(rect, axis):
        x, y, _, _ = rect
        region = edges.crop(rect)
        if axis == 0:
            region = region.transpose(Image.Transpose.TRANSPOSE)
        span, extent = region.size
        # Low-contrast gutters separate aligned lines, photos and branding.
        projection = list(region.resize((1, extent), Image.Resampling.BOX).getdata())
        # A rule across the entire width is usually a coloured panel boundary,
        # not a separate logo or text block. Cut on it, never on both sides.
        dividers = [i for i, v in enumerate(projection) if v >= 248]
        for i in dividers:
            projection[i] = 0
        start, best = 0, (0, 0)
        for i, strength in enumerate(projection):
            if strength <= 3:
                continue
            width = i - start
            at = (i + start) // 2
            if (width >= max(3, extent*.035) and extent*.09 < at < extent*.91
                    and sum(projection[:start]) > 45 and sum(projection[i:]) > 45):
                at = next((d for d in dividers if start <= d < i), at)
                score = width * span * (1 - .55 * abs(2*at/extent - 1))
                best = max(best, (score, at + (x, y)[axis]))
            start = i+1
        return best

    boxes = [(0, 0, w, h)]
    while len(boxes) < MAX_LAYERS:
        (score, at), k, axis = max((gap(rect, axis), k, axis)
                                   for k, rect in enumerate(boxes) for axis in (0, 1))
        if score < w*h*.019:
            break
        left = list(boxes[k])
        right = left.copy()
        left[axis+2] = right[axis] = at
        boxes[k:k+1] = [tuple(left), tuple(right)]

    layers = []
    for i, rect in enumerate(boxes):
        x, y, r, b = rect
        # Retain the entire source region, including legal text and logos.
        fraction = (r-x)*(b-y)/(w*h)
        if fraction > .34:
            name, motion = 'Main visual', 'zoom'
        elif i == 0 and fraction < .18:
            name, motion = 'Brand', 'reveal'
        elif i == len(boxes)-1:
            name, motion = 'Details', 'rise'
        else:
            name, motion = 'Headline' if fraction > .12 else 'Text', 'slide'
        layers.append(dict(name=name, effect=motion, box=[x/w,y/h,r/w,b/h]))
    return layers


def _parts(art, raw):
    try:
        if not raw or len(raw) > 4096:
            raise ValueError
        layers = json.loads(raw)
        if not isinstance(layers, list) or not 2 <= len(layers) <= MAX_LAYERS:
            raise ValueError
        parts = []
        for layer in layers:
            x, y, r, b = layer['box']
            if not (0 <= x < r <= 1 and 0 <= y < b <= 1 and layer['effect'] in EFFECTS):
                raise ValueError
            box = tuple(round(n*d) for n,d in zip((x,y,r,b),art.size*2))
            tile = art.crop(box)
            if min(tile.size) < 2:
                raise ValueError
            parts.append((tile, layer['effect']))
        return parts
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as exc:
        raise ValueError('Review the selection. Use two to six regions inside the flyer.') from exc


def _arrange(tiles, size):
    """Compare row and column groupings for legibility, preserving reading order."""
    best, placement = -math.inf, []
    for transpose in (False, True):
        w, h = size[::-1] if transpose else size
        dims = [tile.size[::-1] if transpose else tile.size for tile in tiles]
        for breaks in range(1 << (len(dims)-1)):
            groups = [[]]
            for i, (tw, th) in enumerate(dims):
                if i and breaks & (1 << (i-1)):
                    groups.append([])
                groups[-1].append((tw,th))
            # Each row has a shared height. Fit the combined rectangle in the slot.
            heights = [w / sum(a/b for a,b in group) for group in groups]
            scale = min(1, h/sum(heights))
            fill = w*sum(heights)*scale**2/(w*h)
            factors = [height*scale/b for group,height in zip(groups, heights) for a,b in group]
            score = fill * (min(factors)/max(factors))**.48
            if score <= best:
                continue
            best, placement = score, []
            y = (h-sum(heights)*scale)/2
            for group, height in zip(groups, heights):
                x = (w-w*scale)/2
                for a,b in group:
                    right, bottom = x + a/b*height*scale, y + height*scale
                    rect = (round(x),round(y),round(right),round(bottom))
                    placement.append((rect[1],rect[0],rect[3],rect[2]) if transpose else rect)
                    x = right
                y += height*scale
    return placement


def remix(art, size, raw, animated):
    parts = _parts(art, raw)
    boxes = _arrange([part[0] for part in parts], size)
    # Carry a flat brand colour out to the edges of wide banners. Use a softened
    # backdrop for photographs where sampling one corner would produce a hard seam.
    swatch = art.resize((36,36), Image.Resampling.BOX)
    colour = swatch.getpixel((0,0))
    matches = sum(max(abs(a-b) for a,b in zip(pixel, colour)) < 16 for pixel in swatch.getdata())
    if matches > 160:
        bg = Image.new('RGB', size, colour)
    else:
        bg = ImageOps.fit(art, size).filter(ImageFilter.GaussianBlur(max(12,max(size)//14)))
    tiles = []
    for (tile, effect), (x,y,r,b) in zip(parts,boxes):
        if min(r-x,b-y) < 2:
            raise ValueError('This region is too small for the chosen size. Enlarge it and retry.')
        tiles.append((tile.resize((r-x,b-y), Image.Resampling.LANCZOS), effect, x, y))

    def frame(step):
        canvas = bg.copy()
        for i, (tile,effect,x,y) in enumerate(tiles):
            t = 1 - (1-max(0, min(1, (step-i*2)/8)))**3
            if effect == 'still' or t >= 1:
                canvas.paste(tile, (x,y))
                continue
            if not t:
                continue
            w,h = tile.size
            if effect == 'reveal':
                canvas.paste(tile.crop((0,0,round(w*t),h)), (x,y))
                continue
            stage = canvas.crop((x,y,x+w,y+h))
            moved = stage.copy()
            if effect == 'zoom':
                delta = .12*(1-t)
                moved = tile.resize((w,h), Image.Resampling.BICUBIC,
                                    (w*delta,h*delta,w*(1-delta),h*(1-delta)))
            else:
                offset = (round(-w*.35*(1-t)),0) if effect == 'slide' else (0,round(h*.4*(1-t)))
                moved.paste(tile, offset)
            canvas.paste(Image.blend(stage, moved, t), (x,y))
        return canvas

    out = BytesIO()
    end = 8 + (len(tiles)-1)*2
    final = frame(end)
    if animated:
        palette = final.quantize(colors=256)
        # Large photo frames can exceed the upload limit. Sample fewer steps on
        # tall versions while still completing every movement.
        stride = 2 if size[0]*size[1] > 400000 else 1
        frames = [frame(i).quantize(palette=palette, dither=Image.Dither.NONE) for i in range(stride,end+1,stride)]
        # Two passes, then leave the whole offer still and legible.
        frames[0].save(out, 'GIF', save_all=True, append_images=frames[1:], optimize=False,
                       duration=[90*stride]*(len(frames)-1)+[3500], loop=1)
    else:
        final.save(out, 'WEBP', quality=93)
    return out.getvalue()
