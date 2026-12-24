"""
Imole Media House — Image Logo Removal, Redaction & Cover Engine (Pure Pillow)
=============================================================================
Fast (<50ms), zero-extra-dependency editorial image redaction for Vercel serverless:
  1. `redact_image_regions(image_bytes, regions)` — supports 4 editorial modes:
       - `inpaint`   : Smart Remove (directional boundary-interpolated edge blend)
       - `blur`      : Broadcast Gaussian blur redaction
       - `cover`     : Crisp matte cover (`#0D0E10` or `auto` background-matched tone)
       - `psg_badge` : Official `[P][S][G] NEWS` monochrome broadcast plate cover
  2. `detect_corner_logos(img)` & `auto_clean_corner_logos(image_bytes)` —
       conservative corner broadcast-bug/watermark detector & cleaner for AI photos.
  3. `fetch_safe_image_bytes(image_url)` — SSRF-hardened loader for local/R2/HTTP images.
"""
from __future__ import annotations

import io
import ipaddress
import math
import os
import re
import socket
import urllib.parse
import urllib.request
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageOps, ImageStat

MAX_REDACT_REGIONS = 12
MAX_FETCH_BYTES = 10 * 1024 * 1024  # 10 MB
_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_ALLOWED_MODES = frozenset({"inpaint", "blur", "cover", "psg_badge"})


# ---------------------------------------------------------------------------
# SSRF-SAFE IMAGE LOADER
# ---------------------------------------------------------------------------

def _is_public_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _validate_public_http_url(url: str) -> tuple[str, str]:
    """Validate an HTTP(S) URL against SSRF (blocks localhost, metadata, private IPs)."""
    parsed = urllib.parse.urlsplit((url or "").strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Only http:// and https:// image URLs are allowed.")
    if parsed.username or parsed.password:
        raise ValueError("Image URLs with embedded credentials are not allowed.")
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or hostname in ("localhost", "localhost.localdomain") or hostname.endswith(".local"):
        raise ValueError("Private or local hostnames are blocked.")

    # Direct IP literal check (only reject here if hostname actually parses as an IP literal)
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass  # Domain name — validate resolved A/AAAA addresses via DNS below
    else:
        if not _is_public_ip(hostname):
            raise ValueError("Private, loopback, or metadata IP addresses are blocked.")
        return url, hostname

    # DNS resolution check (all A/AAAA records must be public)
    try:
        infos = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Could not resolve image host: {hostname}") from exc

    if not infos:
        raise ValueError(f"Image host returned no addresses: {hostname}")
    for info in infos:
        sockaddr = info[4]
        ip_addr = sockaddr[0]
        if not _is_public_ip(ip_addr):
            raise ValueError("Image host resolved to a restricted network address.")
    return url, hostname


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_safe_image_bytes(
    image_url: str,
    upload_folder: str | None = None,
    static_folder: str | None = None,
    timeout: int = 12,
) -> tuple[bytes, str]:
    """
    Safely load image bytes from local `/uploads/...`, `/static/...`, or a public HTTP(S) URL.
    Blocks path traversal and SSRF into private/loopback/cloud-metadata networks.
    Returns `(image_bytes, mime_type)`.
    """
    raw_url = (image_url or "").strip()
    if not raw_url:
        raise ValueError("Image URL is required.")

    # 1. Local /uploads/ asset (fallback storage & unit tests)
    if raw_url.startswith("/uploads/"):
        if not upload_folder:
            raise ValueError("Local upload folder is not configured.")
        rel = urllib.parse.unquote(raw_url[len("/uploads/"):]).lstrip("/")
        base_dir = os.path.realpath(upload_folder)
        target = os.path.realpath(os.path.join(base_dir, rel))
        if not (target == base_dir or target.startswith(base_dir + os.sep)) or not os.path.isfile(target):
            raise ValueError("Requested local upload file was not found.")
        with open(target, "rb") as fh:
            data = fh.read(MAX_FETCH_BYTES + 1)
        if len(data) > MAX_FETCH_BYTES:
            raise ValueError("Image exceeds 10 MB limit.")
        return data, _detect_mime_from_bytes(data)

    # 2. Local /static/ asset
    if raw_url.startswith("/static/"):
        if not static_folder:
            raise ValueError("Static folder is not configured.")
        rel = urllib.parse.unquote(raw_url[len("/static/"):]).lstrip("/")
        base_dir = os.path.realpath(static_folder)
        target = os.path.realpath(os.path.join(base_dir, rel))
        if not (target == base_dir or target.startswith(base_dir + os.sep)) or not os.path.isfile(target):
            raise ValueError("Requested static image was not found.")
        with open(target, "rb") as fh:
            data = fh.read(MAX_FETCH_BYTES + 1)
        if len(data) > MAX_FETCH_BYTES:
            raise ValueError("Image exceeds 10 MB limit.")
        return data, _detect_mime_from_bytes(data)

    # 3. Public HTTP(S) asset (Cloudflare R2 or partner news image) with manual redirect SSRF checks
    current_url = raw_url
    opener = urllib.request.build_opener(_NoRedirectHandler())
    for _ in range(4):
        _validate_public_http_url(current_url)
        sp = urllib.parse.urlsplit(current_url)
        referer = f"{sp.scheme}://{sp.netloc}/"
        req = urllib.request.Request(
            current_url,
            headers={
                "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
                "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                "Referer": referer,
            },
        )
        try:
            with opener.open(req, timeout=timeout) as resp:
                data = resp.read(MAX_FETCH_BYTES + 1)
                if len(data) > MAX_FETCH_BYTES:
                    raise ValueError("Remote image exceeds 10 MB limit.")
                return data, _detect_mime_from_bytes(data, resp.headers.get("Content-Type"))
        except urllib.error.HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308):
                loc = exc.headers.get("Location")
                if not loc:
                    raise ValueError("Redirect missing Location header.") from exc
                current_url = urllib.parse.urljoin(current_url, loc)
                continue
            raise ValueError(f"Could not download image (HTTP {exc.code}).") from exc
        except Exception as exc:
            raise ValueError(f"Could not download image: {exc}") from exc

    raise ValueError("Too many redirects while downloading image.")


def _detect_mime_from_bytes(data: bytes, fallback_header: str | None = None) -> str:
    try:
        with Image.open(io.BytesIO(data)) as im:
            fmt = (im.format or "").upper()
            if fmt == "JPEG":
                return "image/jpeg"
            if fmt == "PNG":
                return "image/png"
            if fmt == "WEBP":
                return "image/webp"
            if fmt == "GIF":
                return "image/gif"
    except Exception:
        pass
    if fallback_header and fallback_header.lower().startswith("image/"):
        return fallback_header.split(";")[0].strip().lower()
    raise ValueError("Downloaded data is not a valid image.")


# ---------------------------------------------------------------------------
# CORE REDACTION / REMOVAL / COVER OPERATIONS (PURE PILLOW)
# ---------------------------------------------------------------------------

def _parse_hex_rgb(color: str | None) -> tuple[int, int, int] | None:
    c = (color or "").strip()
    if not c or c.lower() == "auto" or not _HEX_COLOR_RE.match(c):
        return None
    h = c[1:]
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _make_gradient_l(w: int, h: int, vertical: bool) -> Image.Image:
    """Fast 1D->2D linear gradient mask (0..255) using Pillow resize."""
    if vertical:
        col = Image.new("L", (1, max(1, h)))
        if h <= 1:
            col.putpixel((0, 0), 128)
        else:
            col.putdata([int(round(255 * i / (h - 1))) for i in range(h)])
        return col.resize((max(1, w), max(1, h)), Image.Resampling.NEAREST)
    row = Image.new("L", (max(1, w), 1))
    if w <= 1:
        row.putpixel((0, 0), 128)
    else:
        row.putdata([int(round(255 * i / (w - 1))) for i in range(w)])
    return row.resize((max(1, w), max(1, h)), Image.Resampling.NEAREST)


def _make_vh_blend_mask(w: int, h: int, has_top: bool, has_bot: bool, has_left: bool, has_right: bool) -> Image.Image:
    """
    Build a smooth proximity weight map (0..255):
      0   -> favor vertical boundary fill (top/bottom)
      255 -> favor horizontal boundary fill (left/right)
    Computed on a fast 32x32 grid and upscaled bicubically for seamless corner/interior transitions.
    """
    gw, gh = 32, 32
    vals: list[int] = []
    for gy in range(gh):
        ny = (gy + 0.5) / gh
        dv_candidates = []
        if has_top:
            dv_candidates.append(ny)
        if has_bot:
            dv_candidates.append(1.0 - ny)
        dv = min(dv_candidates) if dv_candidates else 1.0

        for gx in range(gw):
            nx = (gx + 0.5) / gw
            dh_candidates = []
            if has_left:
                dh_candidates.append(nx)
            if has_right:
                dh_candidates.append(1.0 - nx)
            dh = min(dh_candidates) if dh_candidates else 1.0

            # Closer to left/right edge => larger horizontal weight
            inv_v = 1.0 / (dv + 0.04)
            inv_h = 1.0 / (dh + 0.04)
            weight_h = inv_h / (inv_v + inv_h)
            vals.append(max(0, min(255, int(round(weight_h * 255)))))

    grid = Image.new("L", (gw, gh))
    grid.putdata(vals)
    return grid.resize((max(1, w), max(1, h)), Image.Resampling.BICUBIC)


def _make_feathered_mask(
    full_w: int,
    full_h: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    feather: int,
) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """
    Build a feathered local alpha mask around `(x0, y0, x1, y1)`.
    The core box `(x0..x1, y0..y1)` stays 100% opaque (255) so zero logo pixels bleed through,
    while edges that sit inside the photograph softly feather outward by `feather` pixels.
    Edges touching the photograph border stay sharp & solid right to the edge.
    Returns `(mask_L, expanded_bbox)`.
    """
    f = max(0, feather)
    pad_l = f if x0 > 1 else 0
    pad_r = f if x1 < full_w - 1 else 0
    pad_t = f if y0 > 1 else 0
    pad_b = f if y1 < full_h - 1 else 0

    ex0 = max(0, x0 - pad_l)
    ey0 = max(0, y0 - pad_t)
    ex1 = min(full_w, x1 + pad_r)
    ey1 = min(full_h, y1 + pad_b)
    ew = max(1, ex1 - ex0)
    eh = max(1, ey1 - ey0)

    if f <= 1 or (pad_l == 0 and pad_r == 0 and pad_t == 0 and pad_b == 0):
        return Image.new("L", (ew, eh), 255), (ex0, ey0, ex1, ey1)

    # Start with a slightly padded white rectangle inside a larger scratch canvas so edges touching
    # image borders stay full 255 after Gaussian blur.
    margin = f * 2 + 2
    scratch = Image.new("L", (ew + margin * 2, eh + margin * 2), 0)
    draw = ImageDraw.Draw(scratch)
    rx0 = margin + (0 if pad_l == 0 else max(1, pad_l // 2))
    ry0 = margin + (0 if pad_t == 0 else max(1, pad_t // 2))
    rx1 = margin + ew - (0 if pad_r == 0 else max(1, pad_r // 2))
    ry1 = margin + eh - (0 if pad_b == 0 else max(1, pad_b // 2))

    # Extend past scratch edge for borders touching photo edge so blur stays 255 there
    if pad_l == 0:
        rx0 = 0
    if pad_t == 0:
        ry0 = 0
    if pad_r == 0:
        rx1 = scratch.width
    if pad_b == 0:
        ry1 = scratch.height

    draw.rectangle([rx0, ry0, rx1, ry1], fill=255)
    blurred = scratch.filter(ImageFilter.GaussianBlur(radius=max(1.0, f * 0.52)))
    mask = blurred.crop((margin, margin, margin + ew, margin + eh))

    # Guarantee the exact inner logo box is 100% opaque so zero watermark ghosts remain
    inner_draw = ImageDraw.Draw(mask)
    inner_draw.rectangle([x0 - ex0, y0 - ey0, x1 - ex0 - 1, y1 - ey0 - 1], fill=255)
    return mask, (ex0, ey0, ex1, ey1)


def _sample_surrounding_mean_rgb(img_rgb: Image.Image, x0: int, y0: int, x1: int, y1: int) -> tuple[int, int, int]:
    """Compute dominant average RGB color from immediate surrounding strips."""
    W, H = img_rgb.size
    rw, rh = max(1, x1 - x0), max(1, y1 - y0)
    strip = max(4, min(16, int(min(rw, rh) * 0.25)))
    samples: list[tuple[float, float, float, int]] = []

    boxes = []
    if y0 > 2:
        boxes.append((x0, max(0, y0 - strip), x1, y0))
    if y1 < H - 2:
        boxes.append((x0, y1, x1, min(H, y1 + strip)))
    if x0 > 2:
        boxes.append((max(0, x0 - strip), y0, x0, y1))
    if x1 < W - 2:
        boxes.append((x1, y0, min(W, x1 + strip), y1))

    for bx0, by0, bx1, by1 in boxes:
        if bx1 > bx0 and by1 > by0:
            crop = img_rgb.crop((bx0, by0, bx1, by1))
            st = ImageStat.Stat(crop)
            count = crop.width * crop.height
            samples.append((st.mean[0], st.mean[1], st.mean[2], count))

    if not samples:
        st = ImageStat.Stat(img_rgb)
        return (int(st.mean[0]), int(st.mean[1]), int(st.mean[2]))

    total = sum(s[3] for s in samples)
    r = sum(s[0] * s[3] for s in samples) / total
    g = sum(s[1] * s[3] for s in samples) / total
    b = sum(s[2] * s[3] for s in samples) / total
    return (int(round(r)), int(round(g)), int(round(b)))


def _apply_inpaint_region(img_rgba: Image.Image, x0: int, y0: int, x1: int, y1: int) -> Image.Image:
    """
    Smart Remove (Directional Boundary-Interpolated Edge Blend):
    Samples surrounding top/bottom/left/right strips, builds a Coons-weighted seamless
    background fill matching lighting gradients on all adjacent edges, and feathers smoothly.
    """
    W, H = img_rgba.size
    rgb = img_rgba.convert("RGB")
    rw = max(1, x1 - x0)
    rh = max(1, y1 - y0)
    feather = max(3, min(22 if rw >= 220 else 14, min(rw, rh) // (6 if rw >= 220 else 8)))
    mask, (ex0, ey0, ex1, ey1) = _make_feathered_mask(W, H, x0, y0, x1, y1, feather=feather)
    ew = max(1, ex1 - ex0)
    eh = max(1, ey1 - ey0)

    # Sample strips strictly OUTSIDE the expanded box so zero compressed logo-edge ringing bleeds in
    strip = max(5, min(20, int(min(rw, rh) * 0.22)))
    sx0, sy0, sx1, sy1 = ex0, ey0, ex1, ey1

    top_strip = rgb.crop((sx0, max(0, sy0 - strip), sx1, sy0)) if sy0 > 2 else None
    bot_strip = rgb.crop((sx0, sy1, sx1, min(H, sy1 + strip))) if sy1 < H - 2 else None
    left_strip = rgb.crop((max(0, sx0 - strip), sy0, sx0, sy1)) if sx0 > 2 else None
    right_strip = rgb.crop((sx1, sy0, min(W, sx1 + strip), sy1)) if sx1 < W - 2 else None

    def _prep_strip(st_img: Image.Image | None, horizontal_axis: bool) -> Image.Image | None:
        if st_img is None or st_img.width <= 0 or st_img.height <= 0:
            return None
        clean_st = st_img
        if clean_st.width >= 3 and clean_st.height >= 3:
            clean_st = clean_st.filter(ImageFilter.MedianFilter(size=3))
        if horizontal_axis:
            line = clean_st.resize((ew, 1), Image.Resampling.BILINEAR)
            stretched = line.resize((ew, eh), Image.Resampling.BILINEAR)
        else:
            line = clean_st.resize((1, eh), Image.Resampling.BILINEAR)
            stretched = line.resize((ew, eh), Image.Resampling.BILINEAR)
        return stretched

    fill_top = _prep_strip(top_strip, horizontal_axis=True)
    fill_bot = _prep_strip(bot_strip, horizontal_axis=True)
    fill_left = _prep_strip(left_strip, horizontal_axis=False)
    fill_right = _prep_strip(right_strip, horizontal_axis=False)

    v_fill = None
    if fill_top is not None and fill_bot is not None:
        v_fill = Image.composite(fill_bot, fill_top, _make_gradient_l(ew, eh, vertical=True))
    elif fill_top is not None:
        v_fill = fill_top
    elif fill_bot is not None:
        v_fill = fill_bot

    h_fill = None
    if fill_left is not None and fill_right is not None:
        h_fill = Image.composite(fill_right, fill_left, _make_gradient_l(ew, eh, vertical=False))
    elif fill_left is not None:
        h_fill = fill_left
    elif fill_right is not None:
        h_fill = fill_right

    if v_fill is not None and h_fill is not None:
        blend_mask = _make_vh_blend_mask(
            ew, eh,
            has_top=fill_top is not None,
            has_bot=fill_bot is not None,
            has_left=fill_left is not None,
            has_right=fill_right is not None,
        )
        patch = Image.composite(h_fill, v_fill, blend_mask)
    elif v_fill is not None:
        patch = v_fill
    elif h_fill is not None:
        patch = h_fill
    else:
        mean_rgb = _sample_surrounding_mean_rgb(rgb, x0, y0, x1, y1)
        patch = Image.new("RGB", (ew, eh), mean_rgb)

    # Smooth any faint gradient inflection lines proportionally to patch size
    soft_r = max(1.8, min(14.0, min(rw, rh) * 0.09))
    patch = patch.filter(ImageFilter.GaussianBlur(radius=soft_r)).convert("RGBA")

    out = img_rgba.copy()
    base_crop = out.crop((ex0, ey0, ex1, ey1))
    composited = Image.composite(patch, base_crop, mask)
    out.paste(composited, (ex0, ey0))
    return out


def _apply_blur_region(img_rgba: Image.Image, x0: int, y0: int, x1: int, y1: int) -> Image.Image:
    """Broadcast Gaussian blur redaction with feathered edges."""
    W, H = img_rgba.size
    rw = max(1, x1 - x0)
    rh = max(1, y1 - y0)
    feather = max(3, min(10, min(rw, rh) // 10))
    mask, (ex0, ey0, ex1, ey1) = _make_feathered_mask(W, H, x0, y0, x1, y1, feather=feather)

    radius = max(12, min(42, int(min(rw, rh) * 0.32)))
    pad = min(radius * 2, 64)
    cx0 = max(0, ex0 - pad)
    cy0 = max(0, ey0 - pad)
    cx1 = min(W, ex1 + pad)
    cy1 = min(H, ey1 + pad)

    blurred_big = img_rgba.crop((cx0, cy0, cx1, cy1)).filter(ImageFilter.GaussianBlur(radius=radius))
    patch = blurred_big.crop((ex0 - cx0, ey0 - cy0, ex1 - cx0, ey1 - cy0))

    out = img_rgba.copy()
    base_crop = out.crop((ex0, ey0, ex1, ey1))
    composited = Image.composite(patch, base_crop, mask)
    out.paste(composited, (ex0, ey0))
    return out


def _apply_cover_region(
    img_rgba: Image.Image,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    color: str | None = None,
) -> Image.Image:
    """Clean matte cover (explicit hex such as #0D0E10, or 'auto' background-matched tone)."""
    W, H = img_rgba.size
    rw = max(1, x1 - x0)
    rh = max(1, y1 - y0)
    parsed_rgb = _parse_hex_rgb(color)
    if parsed_rgb is None:
        if (color or "").strip().lower() == "auto":
            parsed_rgb = _sample_surrounding_mean_rgb(img_rgba.convert("RGB"), x0, y0, x1, y1)
            feather = max(3, min(8, min(rw, rh) // 10))
        else:
            parsed_rgb = (13, 14, 16)  # Crisp BBC obsidian matte black
            feather = 1
    else:
        feather = 1

    mask, (ex0, ey0, ex1, ey1) = _make_feathered_mask(W, H, x0, y0, x1, y1, feather=feather)
    patch = Image.new("RGBA", (max(1, ex1 - ex0), max(1, ey1 - ey0)), (*parsed_rgb, 255))

    out = img_rgba.copy()
    base_crop = out.crop((ex0, ey0, ex1, ey1))
    composited = Image.composite(patch, base_crop, mask)
    out.paste(composited, (ex0, ey0))
    return out


def _apply_psg_badge_region(
    img_rgba: Image.Image,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    label: str = "NEWS",
) -> Image.Image:
    """
    Cover the exact selected region with an official Imole Media House Obsidian + Crimson + Torch Gold
    broadcast crest plate. Automatically scales emblem and typography to fit crisply inside any box.
    """
    from app.utils.og_image import _load_font, _load_imole_emblem

    rw = max(16, x1 - x0)
    rh = max(12, y1 - y0)
    clean_label = (label or "NEWS").strip().upper()[:10] or "NEWS"

    plate = Image.new("RGBA", (rw, rh), (13, 13, 13, 255))
    draw = ImageDraw.Draw(plate)
    # Top crimson + gold broadcast accent bar
    accent_h = max(2, min(4, rh // 14))
    draw.rectangle([0, 0, rw, accent_h], fill=(200, 16, 46, 255))
    draw.rectangle([max(1, int(rw * 0.68)), 0, rw, accent_h], fill=(244, 206, 20, 255))

    pad = max(3, min(10, rh // 6))
    inner_h = max(8, rh - accent_h - pad * 2)
    emblem_d = max(10, min(inner_h, rw - pad * 2))
    emblem = _load_imole_emblem(emblem_d)

    show_text = rw >= int(emblem_d * 2.2) and rh >= 22
    if show_text:
        font_sz = max(9, min(int(inner_h * 0.48), 28))
        font_bold = _load_font("Inter-Bold.ttf", font_sz)
        txt = f"IMOLE {clean_label}"
        tb = draw.textbbox((0, 0), txt, font=font_bold)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        gap = max(4, emblem_d // 5)
        if emblem_d + gap + tw + pad * 2 > rw:
            txt = "IMOLE"
            tb = draw.textbbox((0, 0), txt, font=font_bold)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
        total_w = emblem_d + gap + tw
        start_x = max(pad, (rw - total_w) // 2)
        ey = accent_h + max(1, (rh - accent_h - emblem_d) // 2)
        if emblem is not None:
            plate.alpha_composite(emblem, (start_x, ey))
        else:
            draw.ellipse([start_x, ey, start_x + emblem_d, ey + emblem_d], fill=(244, 206, 20, 255))
        ty = accent_h + max(1, (rh - accent_h - th) // 2) - tb[1]
        draw.text((start_x + emblem_d + gap, ty), txt, font=font_bold, fill=(255, 255, 255, 255))
    else:
        ex = max(1, (rw - emblem_d) // 2)
        ey = accent_h + max(1, (rh - accent_h - emblem_d) // 2)
        if emblem is not None:
            plate.alpha_composite(emblem, (ex, ey))
        else:
            draw.ellipse([ex, ey, ex + emblem_d, ey + emblem_d], fill=(244, 206, 20, 255))

    draw.rectangle([0, 0, rw - 1, rh - 1], outline=(244, 206, 20, 96), width=1)

    out = img_rgba.copy()
    out.alpha_composite(plate, (x0, y0))
    return out


def redact_image_regions(
    image_bytes: bytes,
    regions: list[dict[str, Any]],
    output_format: str = "WEBP",
) -> bytes:
    """
    Apply one or more redaction/removal/cover regions to `image_bytes`.

    Each item in `regions` expects normalized coordinates (`0.0..1.0`):
      `{"x": 0.82, "y": 0.02, "w": 0.16, "h": 0.10, "mode": "inpaint"|"blur"|"cover"|"psg_badge"}`
    Optional keys:
      - `color`: hex color (e.g. `"#0D0E10"`) or `"auto"` for `cover` mode
      - `label`: suffix label (default `"NEWS"`) for `psg_badge` mode
    """
    if not image_bytes:
        raise ValueError("Empty image bytes.")
    if not isinstance(regions, list) or not regions:
        raise ValueError("At least one redaction region is required.")

    img = Image.open(io.BytesIO(image_bytes))
    img = ImageOps.exif_transpose(img).convert("RGBA")
    W, H = img.size
    if W < 16 or H < 16:
        raise ValueError("Image is too small to redact.")

    applied = 0
    for reg in regions[:MAX_REDACT_REGIONS]:
        if not isinstance(reg, dict):
            continue
        try:
            nx = float(reg.get("x", 0.0))
            ny = float(reg.get("y", 0.0))
            nw = float(reg.get("w", 0.0))
            nh = float(reg.get("h", 0.0))
        except (TypeError, ValueError):
            continue

        if nw < 0.005 or nh < 0.005:
            continue

        nx = max(0.0, min(0.995, nx))
        ny = max(0.0, min(0.995, ny))
        nw = max(0.005, min(1.0 - nx, nw))
        nh = max(0.005, min(1.0 - ny, nh))

        x0 = max(0, min(W - 2, int(round(nx * W))))
        y0 = max(0, min(H - 2, int(round(ny * H))))
        x1 = max(x0 + 2, min(W, int(round((nx + nw) * W))))
        y1 = max(y0 + 2, min(H, int(round((ny + nh) * H))))

        mode = str(reg.get("mode") or "inpaint").strip().lower()
        if mode not in _ALLOWED_MODES:
            mode = "inpaint"

        if mode == "inpaint":
            img = _apply_inpaint_region(img, x0, y0, x1, y1)
        elif mode == "blur":
            img = _apply_blur_region(img, x0, y0, x1, y1)
        elif mode == "cover":
            img = _apply_cover_region(img, x0, y0, x1, y1, color=reg.get("color"))
        elif mode == "psg_badge":
            img = _apply_psg_badge_region(img, x0, y0, x1, y1, label=str(reg.get("label") or "NEWS"))
        applied += 1

    if applied == 0:
        raise ValueError("No valid redaction regions were supplied.")

    buf = io.BytesIO()
    fmt = (output_format or "WEBP").upper()
    if fmt == "PNG":
        img.save(buf, format="PNG", optimize=True)
    elif fmt in ("JPG", "JPEG"):
        img.convert("RGB").save(buf, format="JPEG", quality=90, optimize=True)
    else:
        img.convert("RGB").save(buf, format="WEBP", quality=86, method=4)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# CONSERVATIVE AUTO-DETECTOR FOR RIVAL NEWS CORNER LOGOS / TV BUGS
# ---------------------------------------------------------------------------

def _skin_fraction(rgb_patch: Image.Image) -> float:
    """Fast heuristic check to avoid ever touching faces/hands near photo corners."""
    small = rgb_patch.resize((24, 16), Image.Resampling.BILINEAR)
    px = list(small.getdata())
    if not px:
        return 0.0
    skin = 0
    for r, g, b in px:
        if r > 95 and g > 40 and b > 20 and r > g and r > b and (r - g) > 15 and (max(r, g, b) - min(r, g, b)) > 15:
            skin += 1
    return skin / len(px)


def _extreme_bw_fraction(gray_patch: Image.Image) -> float:
    small = gray_patch.resize((32, 20), Image.Resampling.BILINEAR)
    px = list(small.getdata())
    if not px:
        return 0.0
    ext = sum(1 for v in px if v <= 22 or v >= 234)
    return ext / len(px)


def _high_sat_fraction(hsv_patch: Image.Image) -> float:
    small = hsv_patch.resize((32, 20), Image.Resampling.BILINEAR)
    px = list(small.getdata())
    if not px:
        return 0.0
    hi = sum(1 for _, s, v in px if s >= 155 and v >= 65)
    return hi / len(px)


def _tighten_corner_bbox(
    patch_rgb: Image.Image,
    surround_mean: tuple[float, float, float],
    corner_box: tuple[int, int, int, int],
    full_w: int,
    full_h: int,
) -> tuple[int, int, int, int]:
    """
    Tightly locate the actual logo/watermark pixels inside the corner patch so we only
    blend the compact bug footprint instead of over-erasing surrounding scene pixels.
    """
    pw, ph = patch_rgb.size
    gw, gh = 32, 20
    small = patch_rgb.resize((gw, gh), Image.Resampling.BILINEAR)
    edges = patch_rgb.convert("L").filter(ImageFilter.FIND_EDGES).resize((gw, gh), Image.Resampling.BILINEAR)
    sp = list(small.getdata())
    ep = list(edges.getdata())

    sr, sg, sb = surround_mean
    xs: list[int] = []
    ys: list[int] = []
    for gy in range(gh):
        for gx in range(gw):
            idx = gy * gw + gx
            r, g, b = sp[idx]
            dist = math.sqrt((r - sr) ** 2 + (g - sg) ** 2 + (b - sb) ** 2)
            if dist >= 48.0 or ep[idx] >= 34:
                xs.append(gx)
                ys.append(gy)

    bx0, by0, bx1, by1 = corner_box
    if len(xs) < 4:
        return corner_box

    min_gx, max_gx = min(xs), max(xs) + 1
    min_gy, max_gy = min(ys), max(ys) + 1
    pad = max(6, int(min(full_w, full_h) * 0.012))

    tx0 = max(bx0, bx0 + int(min_gx * pw / gw) - pad)
    ty0 = max(by0, by0 + int(min_gy * ph / gh) - pad)
    tx1 = min(bx1, bx0 + int(max_gx * pw / gw) + pad)
    ty1 = min(by1, by0 + int(max_gy * ph / gh) + pad)

    # Keep a reasonable minimum footprint so logo edges are fully covered
    if (tx1 - tx0) < int(pw * 0.28) or (ty1 - ty0) < int(ph * 0.28):
        return corner_box
    return (tx0, ty0, tx1, ty1)


def _rgb_dist(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _luma(rgb: tuple[int, int, int]) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def _is_skin_rgb(rgb: tuple[int, int, int]) -> bool:
    r, g, b = rgb
    return r > 95 and g > 40 and b > 20 and r > g and r > b and (r - g) > 15 and (max(r, g, b) - min(r, g, b)) > 15


def _median_rgb(samples: list[tuple[int, int, int]]) -> tuple[int, int, int]:
    if not samples:
        return (0, 0, 0)
    rs = sorted(c[0] for c in samples)
    gs = sorted(c[1] for c in samples)
    bs = sorted(c[2] for c in samples)
    mid = len(samples) // 2
    return (rs[mid], gs[mid], bs[mid])


def _detect_flush_corner_plates(rgb: Image.Image) -> list[dict[str, Any]]:
    """
    Detect large or medium solid-background rectangular news brand plates anchored flush
    into any corner — e.g. The Guardian (36%x26.5% navy/teal/red/burgundy plate),
    BBC/Sky/CNN/Al Jazeera/Channels/Vanguard/Punch rectangular corner overlays.
    Requires ALL three invariants:
      1. Uniform solid plate fill + crisp straight horizontal & vertical step boundaries
      2. High-contrast typography/wordmark inside (rejects plain walls, skies, curtains)
      3. Reasonable corner plate proportions (7%..45% width, 4%..34% height)
    """
    W, H = rgb.size
    sw = 320
    sh = max(120, int(round(H * sw / float(W))))
    small = rgb.resize((sw, sh), Image.Resampling.BILINEAR)
    s_gray = small.convert("L")
    s_edges = s_gray.filter(ImageFilter.FIND_EDGES)
    px = small.load()
    epx = s_edges.load()

    max_pw = int(sw * 0.45)
    min_pw = max(22, int(sw * 0.07))
    max_ph = int(sh * 0.35)
    min_ph = max(11, int(sh * 0.045))

    results: list[dict[str, Any]] = []
    # (name, x_anchor, x_dir, y_anchor, y_dir)
    specs = [
        ("bottom_right", sw - 1, -1, sh - 1, -1),
        ("bottom_left", 0, 1, sh - 1, -1),
        ("top_right", sw - 1, -1, 0, 1),
        ("top_left", 0, 1, 0, 1),
    ]

    for name, xa, xd, ya, yd in specs:
        # Sample corner seed color from 4x4 patch inset 1px from image edge
        corner_samples = [
            px[xa + xd * dx, ya + yd * dy]
            for dy in range(1, 5)
            for dx in range(1, 5)
        ]
        seed = _median_rgb(corner_samples)
        if _is_skin_rgb(seed):
            continue
        # Ensure corner itself is actually a flat uniform fill (not noisy photo detail)
        if sum(1 for c in corner_samples if _rgb_dist(c, seed) <= 28.0) < 12:
            continue

        # Walk horizontally along outer 3px strip to locate horizontal span of plate
        pw = 0
        misses = 0
        for step in range(1, max_pw + 1):
            x = xa + xd * step
            strip_match = sum(
                1 for dy in range(1, 4) if _rgb_dist(px[x, ya + yd * dy], seed) <= 36.0
            )
            if strip_match >= 2:
                pw = step + 1
                misses = 0
            else:
                misses += 1
                if misses >= 3:
                    break

        # Walk vertically along outer 3px strip to locate vertical span of plate
        ph = 0
        misses = 0
        for step in range(1, max_ph + 1):
            y = ya + yd * step
            strip_match = sum(
                1 for dx in range(1, 4) if _rgb_dist(px[xa + xd * dx, y], seed) <= 36.0
            )
            if strip_match >= 2:
                ph = step + 1
                misses = 0
            else:
                misses += 1
                if misses >= 3:
                    break

        if not (min_pw <= pw <= max_pw and min_ph <= ph <= max_ph):
            continue

        rx0, rx1 = (xa, xa + pw) if xd == 1 else (xa - pw + 1, xa + 1)
        ry0, ry1 = (ya, ya + ph) if yd == 1 else (ya - ph + 1, ya + 1)
        rx0, rx1 = max(0, rx0), min(sw, rx1)
        ry0, ry1 = max(0, ry0), min(sh, ry1)
        rw, rh = rx1 - rx0, ry1 - ry0
        if rw < min_pw or rh < min_ph:
            continue

        # Verify sharp straight axis-aligned step edges facing the photograph!
        # Horizontal interior edge (top of bottom_* plate, or bottom of top_* plate)
        y_in = ry0 + 2 if yd == -1 else ry1 - 3
        y_out = ry0 - 3 if yd == -1 else ry1 + 2
        if not (0 <= y_in < sh and 0 <= y_out < sh):
            continue

        h_in_match = sum(1 for x in range(rx0 + 2, rx1 - 2) if _rgb_dist(px[x, y_in], seed) <= 38.0) / max(1, rw - 4)
        h_out_diff = sum(1 for x in range(rx0 + 2, rx1 - 2) if _rgb_dist(px[x, y_out], seed) >= 28.0) / max(1, rw - 4)

        # Vertical interior edge (left of *_right plate, or right of *_left plate)
        x_in = rx0 + 2 if xd == -1 else rx1 - 3
        x_out = rx0 - 3 if xd == -1 else rx1 + 2
        if not (0 <= x_in < sw and 0 <= x_out < sw):
            continue

        v_in_match = sum(1 for y in range(ry0 + 2, ry1 - 2) if _rgb_dist(px[x_in, y], seed) <= 38.0) / max(1, rh - 4)
        v_out_diff = sum(1 for y in range(ry0 + 2, ry1 - 2) if _rgb_dist(px[x_out, y], seed) >= 28.0) / max(1, rh - 4)

        # Both inside border edges must cleanly hold the flat brand color,
        # and outside pixels must step cleanly into the real photo.
        if h_in_match < 0.72 or v_in_match < 0.72:
            continue
        if not (
            (h_out_diff >= 0.68 and v_out_diff >= 0.68)
            or (max(h_out_diff, v_out_diff) >= 0.88 and min(h_out_diff, v_out_diff) >= 0.45 and min(h_in_match, v_in_match) >= 0.80)
        ):
            continue

        # Verify crisp wordmark / typography inside the plate (rejects plain walls, skies, suits!)
        seed_luma = _luma(seed)
        total = 0
        fill_cnt = 0
        glyph_cnt = 0
        edge_sum = 0.0
        luma_vals: list[float] = []
        for y in range(ry0 + 1, ry1 - 1):
            for x in range(rx0 + 1, rx1 - 1):
                c = px[x, y]
                total += 1
                dist = _rgb_dist(c, seed)
                lum = _luma(c)
                luma_vals.append(lum)
                edge_sum += epx[x, y]
                if dist <= 36.0:
                    fill_cnt += 1
                elif abs(lum - seed_luma) >= 62.0 or dist >= 92.0:
                    glyph_cnt += 1

        if total < 80:
            continue
        fill_ratio = fill_cnt / total
        glyph_ratio = glyph_cnt / total
        edge_mean = edge_sum / total
        mean_l = sum(luma_vals) / total
        luma_std = math.sqrt(sum((v - mean_l) ** 2 for v in luma_vals) / total)

        if not (0.26 <= fill_ratio <= 0.89 and 0.055 <= glyph_ratio <= 0.64):
            continue
        if edge_mean < 9.5 or luma_std < 26.0:
            continue

        # Pad interior edges slightly in full-res space so zero JPEG/WebP color ringing survives
        pad_x = max(5, int(W * 0.008))
        pad_y = max(5, int(H * 0.012))
        fx0 = int(round(rx0 * W / sw))
        fy0 = int(round(ry0 * H / sh))
        fx1 = int(round(rx1 * W / sw))
        fy1 = int(round(ry1 * H / sh))
        if xd == -1:
            fx0 = max(0, fx0 - pad_x)
            fx1 = W
        else:
            fx0 = 0
            fx1 = min(W, fx1 + pad_x)
        if yd == -1:
            fy0 = max(0, fy0 - pad_y)
            fy1 = H
        else:
            fy0 = 0
            fy1 = min(H, fy1 + pad_y)

        results.append({
            "corner": name,
            "kind": "plate",
            "x": round(fx0 / W, 4),
            "y": round(fy0 / H, 4),
            "w": round((fx1 - fx0) / W, 4),
            "h": round((fy1 - fy0) / H, 4),
            "mode": "inpaint",
        })

    return results


def _detect_branded_edge_bars(rgb: Image.Image) -> list[dict[str, Any]]:
    """
    Detect full-width stamped publisher social-card bars along the bottom or top edge
    (e.g. BBC `branded_news` bottom red bar, Sky News / Channels TV / Al Jazeera bars).
    """
    W, H = rgb.size
    sw = 320
    sh = max(120, int(round(H * sw / float(W))))
    small = rgb.resize((sw, sh), Image.Resampling.BILINEAR)
    s_edges = small.convert("L").filter(ImageFilter.FIND_EDGES)
    px = small.load()
    epx = s_edges.load()

    bars: list[dict[str, Any]] = []
    min_h = max(10, int(sh * 0.06))
    max_h = int(sh * 0.19)

    for edge_name, from_bottom in (("bottom_bar", True), ("top_bar", False)):
        y_edge = sh - 2 if from_bottom else 1
        row_samples = [px[x, y_edge] for x in range(6, sw - 6, 4)]
        seed = _median_rgb(row_samples)
        if _is_skin_rgb(seed):
            continue
        # Outer edge row must be digitally flat (rejects natural grass/water/roads with organic shading)
        if sum(1 for c in row_samples if _rgb_dist(c, seed) <= 16.0) / max(1, len(row_samples)) < 0.88:
            continue

        # Walk inward until the bar ends cleanly across >=80% of width
        bh = 0
        for step in range(2, max_h + 1):
            y = (sh - 1 - step) if from_bottom else step
            match_frac = sum(1 for x in range(4, sw - 4, 2) if _rgb_dist(px[x, y], seed) <= 22.0) / max(1, (sw - 8) // 2)
            if match_frac >= 0.65:
                bh = step + 1
            else:
                break

        if not (min_h <= bh <= max_h):
            continue

        ry0, ry1 = (sh - bh, sh) if from_bottom else (0, bh)
        y_in = ry0 + 2 if from_bottom else ry1 - 3
        y_out = ry0 - 3 if from_bottom else ry1 + 2
        if not (0 <= y_in < sh and 0 <= y_out < sh):
            continue

        in_match = sum(1 for x in range(4, sw - 4, 2) if _rgb_dist(px[x, y_in], seed) <= 20.0) / max(1, (sw - 8) // 2)
        out_diff = sum(1 for x in range(4, sw - 4, 2) if _rgb_dist(px[x, y_out], seed) >= 32.0) / max(1, (sw - 8) // 2)
        if in_match < 0.82 or out_diff < 0.86:
            continue

        # Confirm high-contrast brand lettering/logo exists inside the bar (not a plain letterbox strip!)
        seed_luma = _luma(seed)
        total = fill_cnt = glyph_cnt = 0
        edge_sum = 0.0
        for y in range(ry0 + 1, ry1 - 1):
            for x in range(2, sw - 2, 2):
                c = px[x, y]
                total += 1
                dist = _rgb_dist(c, seed)
                edge_sum += epx[x, y]
                if dist <= 22.0:
                    fill_cnt += 1
                elif abs(_luma(c) - seed_luma) >= 72.0 or dist >= 100.0:
                    glyph_cnt += 1

        if total < 60:
            continue
        if fill_cnt / total < 0.58 or not (0.025 <= glyph_cnt / total <= 0.42):
            continue
        if edge_sum / total < 6.5:
            continue

        pad_y = max(4, int(H * 0.01))
        fy0 = max(0, int(round(ry0 * H / sh)) - pad_y) if from_bottom else 0
        fy1 = H if from_bottom else min(H, int(round(ry1 * H / sh)) + pad_y)
        bars.append({
            "corner": edge_name,
            "kind": "edge_bar",
            "x": 0.0,
            "y": round(fy0 / H, 4),
            "w": 1.0,
            "h": round((fy1 - fy0) / H, 4),
            "mode": "inpaint",
        })

    return bars


def detect_corner_logos(img: Image.Image) -> list[dict[str, Any]]:
    """
    Multi-layer pure-Pillow detector for rival news outlet logos, corner plates,
    branded social-card bars, inset corner badges, and photo-credit watermarks.
    Designed for high precision (avoids false positives on faces, crowds, or plain walls).
    Returns normalized region dicts ready for `redact_image_regions`.
    """
    rgb = img.convert("RGB")
    W, H = rgb.size
    if W < 400 or H < 250:
        return []

    found: list[dict[str, Any]] = []
    covered_corners: set[str] = set()

    # Layer 1: Full-width branded publisher bottom/top bars (BBC branded_news, Sky, Channels)
    bars = _detect_branded_edge_bars(rgb)
    for bar in bars:
        found.append(bar)
        if bar["corner"] == "bottom_bar":
            covered_corners.update({"bottom_left", "bottom_right"})
        elif bar["corner"] == "top_bar":
            covered_corners.update({"top_left", "top_right"})

    # Layer 2: Large/medium flush rectangular corner brand plates (The Guardian 36%x26.5%, BBC, CNN, Sky)
    plates = _detect_flush_corner_plates(rgb)
    if len(plates) <= 2:
        for plate in plates:
            if plate["corner"] not in covered_corners:
                found.append(plate)
                covered_corners.add(plate["corner"])

    # Layer 3: Multi-scale corner TV bugs, inset horizontal badges (Nairametrics, Channels),
    # and sharp corner credit watermarks (e.g. "© Name/REUTERS")
    gray = rgb.convert("L")
    edge_map = gray.filter(ImageFilter.FIND_EDGES)
    hsv = rgb.convert("HSV")

    # (scale_name, width_frac, height_frac, band_x_frac, band_y_frac)
    scales = [
        ("bug", 0.16, 0.12, 0.07, 0.06),
        ("wide_badge", 0.24, 0.095, 0.08, 0.06),
        ("credit_strip", 0.21, 0.055, 0.07, 0.055),
    ]

    for name in ("top_left", "top_right", "bottom_left", "bottom_right"):
        if name in covered_corners:
            continue

        matched_region = None
        for scale_name, wf, hf, bxf, byf in scales:
            cw = max(64, int(W * wf))
            ch = max(24 if scale_name == "credit_strip" else 36, int(H * hf))
            band_x = max(24, int(W * bxf))
            band_y = max(16, int(H * byf))

            if name == "top_left":
                cbox = (0, 0, cw, ch)
                sboxes = [(cw, 0, min(W, cw + band_x), ch), (0, ch, cw, min(H, ch + band_y))]
            elif name == "top_right":
                cbox = (W - cw, 0, W, ch)
                sboxes = [(max(0, W - cw - band_x), 0, W - cw, ch), (W - cw, ch, W, min(H, ch + band_y))]
            elif name == "bottom_left":
                cbox = (0, H - ch, cw, H)
                sboxes = [(cw, H - ch, min(W, cw + band_x), H), (0, max(0, H - ch - band_y), cw, H - ch)]
            else:
                cbox = (W - cw, H - ch, W, H)
                sboxes = [(max(0, W - cw - band_x), H - ch, W - cw, H), (W - cw, max(0, H - ch - band_y), W, H - ch)]

            c_rgb = rgb.crop(cbox)
            skin_frac = _skin_fraction(c_rgb)
            if scale_name != "credit_strip" and skin_frac > 0.22:
                continue

            c_gray = gray.crop(cbox)
            c_edge = edge_map.crop(cbox)
            c_hsv = hsv.crop(cbox)

            e_corner = ImageStat.Stat(c_edge).mean[0]
            luma_std_corner = ImageStat.Stat(c_gray).stddev[0]
            sat_corner = ImageStat.Stat(c_hsv).mean[1]
            hi_sat_corner = _high_sat_fraction(c_hsv)
            bw_corner = _extreme_bw_fraction(c_gray)

            e_s_list = []
            luma_std_s_list = []
            sat_s_list = []
            hi_sat_s_list = []
            bw_s_list = []
            rgb_s_means = []
            for sb in sboxes:
                if sb[2] <= sb[0] or sb[3] <= sb[1]:
                    continue
                e_s_list.append(ImageStat.Stat(edge_map.crop(sb)).mean[0])
                luma_std_s_list.append(ImageStat.Stat(gray.crop(sb)).stddev[0])
                sb_hsv = hsv.crop(sb)
                sat_s_list.append(ImageStat.Stat(sb_hsv).mean[1])
                hi_sat_s_list.append(_high_sat_fraction(sb_hsv))
                bw_s_list.append(_extreme_bw_fraction(gray.crop(sb)))
                rgb_s_means.append(ImageStat.Stat(rgb.crop(sb)).mean)

            if not e_s_list:
                continue

            e_surround = sum(e_s_list) / len(e_s_list)
            luma_std_surround = sum(luma_std_s_list) / len(luma_std_s_list)
            sat_surround = sum(sat_s_list) / len(sat_s_list)
            hi_sat_surround = sum(hi_sat_s_list) / len(hi_sat_s_list)
            bw_surround = sum(bw_s_list) / len(bw_s_list)
            mean_rgb_surround = (
                sum(m[0] for m in rgb_s_means) / len(rgb_s_means),
                sum(m[1] for m in rgb_s_means) / len(rgb_s_means),
                sum(m[2] for m in rgb_s_means) / len(rgb_s_means),
            )

            if scale_name == "credit_strip":
                # Thin crisp copyright/agency text strip along bottom corners (e.g. "© Christian Mang/REUTERS")
                if not name.startswith("bottom_"):
                    continue
                if skin_frac > 0.22:
                    # Over warm/blurred foreground bokeh, require an unmistakable ultra-sharp white text spike
                    sig_credit = (
                        e_surround < 10.0
                        and e_corner >= max(18.0, e_surround * 3.0)
                        and luma_std_corner >= 32.0
                    )
                else:
                    sig_credit = (
                        e_surround < 14.0
                        and e_corner >= max(16.0, e_surround * 2.5)
                        and luma_std_corner >= max(30.0, luma_std_surround * 1.55)
                    )
                hit = sig_credit
            else:
                # Signal A: Crisp localized text/graphic bug over calm corner background
                sig_edge_spike = (
                    e_surround < 14.0
                    and e_corner >= max(9.5, e_surround * 2.5)
                    and luma_std_corner >= max(22.0, luma_std_surround * 2.1)
                )
                # Signal B: Bright brand-colored broadcast box (CNN red, Channels yellow/blue, Vanguard red, etc.)
                sig_brand_box = (
                    e_surround < 20.0
                    and sat_corner >= sat_surround + 35.0
                    and (hi_sat_corner - hi_sat_surround) >= 0.20
                    and hi_sat_corner <= 0.90
                    and e_corner >= max(8.0, e_surround * 2.2)
                )
                # Signal C: High-contrast monochrome corner badge (black/white tile box with lettering)
                sig_mono_badge = (
                    e_surround < 16.0
                    and bw_surround < 0.08
                    and bw_corner >= 0.16
                    and e_corner >= max(10.0, e_surround * 2.4)
                    and luma_std_corner >= max(28.0, luma_std_surround * 1.9)
                )
                hit = sig_edge_spike or sig_brand_box or sig_mono_badge

            if hit:
                tx0, ty0, tx1, ty1 = _tighten_corner_bbox(c_rgb, mean_rgb_surround, cbox, W, H)
                matched_region = {
                    "corner": name,
                    "kind": scale_name,
                    "x": round(tx0 / W, 4),
                    "y": round(ty0 / H, 4),
                    "w": round((tx1 - tx0) / W, 4),
                    "h": round((ty1 - ty0) / H, 4),
                    "mode": "inpaint",
                }
                break

        if matched_region:
            found.append(matched_region)
            covered_corners.add(name)

    # Safety guard: if 3+ independent corner bugs triggered (without an edge bar), leave untouched
    corner_only = [r for r in found if r.get("kind") != "edge_bar"]
    if len(corner_only) > 2:
        return []
    return found


def auto_clean_corner_logos(
    image_bytes: bytes,
    ignore_only_corners: set[str] | frozenset[str] | None = None,
) -> tuple[bytes, list[dict[str, Any]]]:
    """
    Inspect `image_bytes` for rival outlet corner plates, branded social-card bars,
    corner TV bugs, and photo-credit watermarks, and seamlessly clean them when
    confidently detected. Returns `(output_bytes, cleaned_regions)`.
    When no rival logo is detected, returns the original `image_bytes` untouched.
    If `ignore_only_corners` is given and EVERY detected region belongs to those
    corners, the image is left untouched (avoids re-processing already-stamped Imole photos).
    """
    if not image_bytes:
        return image_bytes, []
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img = ImageOps.exif_transpose(img)
        if getattr(img, "is_animated", False):
            return image_bytes, []
        regions = detect_corner_logos(img)
        if not regions:
            return image_bytes, []
        if ignore_only_corners:
            if not any(r.get("corner") not in ignore_only_corners for r in regions):
                return image_bytes, []

        # If a full-width stamped publisher bar (e.g. BBC branded_news bottom bar) was detected
        # cleanly, crop it off directly so the resulting photo stays 100% razor-sharp!
        edge_bars = [r for r in regions if r.get("kind") == "edge_bar"]
        other_regions = [r for r in regions if r.get("kind") != "edge_bar"]
        work_bytes = image_bytes
        if edge_bars:
            W, H = img.size
            crop_top = 0
            crop_bot = H
            for bar in edge_bars:
                if bar["corner"] == "bottom_bar":
                    crop_bot = min(crop_bot, max(int(H * 0.78), int(round(bar["y"] * H))))
                elif bar["corner"] == "top_bar":
                    crop_top = max(crop_top, min(int(H * 0.22), int(round((bar["y"] + bar["h"]) * H))))
            if crop_bot - crop_top >= max(200, int(H * 0.72)):
                cropped = img.convert("RGB").crop((0, crop_top, W, crop_bot))
                buf = io.BytesIO()
                cropped.save(buf, format="WEBP", quality=88, method=4)
                work_bytes = buf.getvalue()
                if other_regions:
                    # Remap remaining corner regions to cropped coordinates
                    new_h = crop_bot - crop_top
                    remapped = []
                    for r in other_regions:
                        ry0 = max(0, int(round(r["y"] * H)) - crop_top)
                        ry1 = min(new_h, int(round((r["y"] + r["h"]) * H)) - crop_top)
                        if ry1 - ry0 >= 8:
                            remapped.append({
                                **r,
                                "y": round(ry0 / new_h, 4),
                                "h": round((ry1 - ry0) / new_h, 4),
                            })
                    other_regions = remapped
                if not other_regions:
                    return work_bytes, regions
            else:
                other_regions = regions

        cleaned = redact_image_regions(work_bytes, other_regions, output_format="WEBP")
        return cleaned, regions
    except Exception:
        return image_bytes, []


def backfill_clean_existing_article_logos(
    limit: int = 18,
    max_seconds: float = 14.0,
    cursor_key: str = "ai_logo_backfill_cursor_v3",
) -> dict[str, Any]:
    """
    Bounded automatic background backfill that walks existing published articles from newest
    to oldest, detecting & removing rival outlet corner plates (e.g. The Guardian), BBC bars,
    and agency watermarks on both featured images and inline photo blocks.
    Saves its cursor in SiteSetting so each Cloudflare cron tick advances safely within timeout.
    """
    import time as _time
    from flask import current_app
    from werkzeug.datastructures import FileStorage
    from app.extensions import db
    from app.models.article import Article
    from app.models.media import Media
    from app.models.setting import SiteSetting
    from app.utils.r2_helper import cover_image_badge, is_r2_configured, upload_to_r2
    from app.utils.ttl_cache import ttl_invalidate

    if not is_r2_configured():
        return {"ok": True, "skipped": True, "reason": "r2_not_configured"}

    settings = SiteSetting.get_all()
    if str(settings.get("ai_auto_clean_image_logos", "1")).strip() != "1":
        return {"ok": True, "skipped": True, "reason": "auto_clean_disabled"}

    cursor_raw = (settings.get(cursor_key) or "").strip()
    if cursor_raw == "done":
        return {"ok": True, "done": True, "scanned": 0, "cleaned": 0}

    q = (
        Article.query
        .filter(Article.status == "published", Article.featured_image.isnot(None), Article.featured_image != "")
    )
    if cursor_raw.isdigit():
        q = q.filter(Article.id < int(cursor_raw))
    rows = q.order_by(Article.id.desc()).limit(max(1, min(25, int(limit)))).all()
    if not rows:
        SiteSetting.set_many({cursor_key: "done"})
        return {"ok": True, "done": True, "scanned": 0, "cleaned": 0}

    upload_folder = current_app.config.get("UPLOAD_FOLDER")
    static_folder = current_app.static_folder
    deadline = _time.monotonic() + max(2.0, float(max_seconds))

    scanned = 0
    cleaned_count = 0
    error_count = 0
    last_id = None
    url_replacements: dict[str, str] = {}
    clean_cache: set[str] = set()

    def _clean_single_url(old_url: str, slug_hint: str) -> str | None:
        if not old_url or old_url in clean_cache:
            return None
        if old_url in url_replacements:
            return url_replacements[old_url]
        raw, _mime = fetch_safe_image_bytes(
            old_url,
            upload_folder=upload_folder,
            static_folder=static_folder,
            timeout=6,
        )
        ignore_only = frozenset({"bottom_left"}) if cover_image_badge(old_url) == "embedded" else None
        cleaned_bytes, regions = auto_clean_corner_logos(raw, ignore_only_corners=ignore_only)
        if not regions or not cleaned_bytes:
            clean_cache.add(old_url)
            return None
        fs = FileStorage(
            stream=io.BytesIO(cleaned_bytes),
            filename=f"logo-clean-{slug_hint[:40]}.webp",
            content_type="image/webp",
        )
        res = upload_to_r2(fs, folder="ai-news", max_width=1400, watermark=False)
        new_url = res["url"]
        url_replacements[old_url] = new_url
        for matched_art in Article.query.filter_by(featured_image=old_url).all():
            matched_art.featured_image = new_url
        for matched_media in Media.query.filter_by(filename=old_url).all():
            matched_media.filename = new_url
            matched_media.mime_type = res.get("mime_type", "image/webp")
            matched_media.file_size = res.get("size", len(cleaned_bytes))
            matched_media.width = res.get("width")
            matched_media.height = res.get("height")
        return new_url

    for art in rows:
        if _time.monotonic() >= deadline:
            break
        scanned += 1
        last_id = art.id
        slug_hint = art.slug or f"article-{art.id}"
        try:
            old_hero = (art.featured_image or "").strip()
            if old_hero:
                new_hero = _clean_single_url(old_hero, slug_hint)
                if new_hero:
                    art.featured_image = new_hero
                    cleaned_count += 1

            # Also inspect inline editorial image blocks inside content_blocks
            if isinstance(art.content_blocks, list) and _time.monotonic() < deadline:
                blocks_changed = False
                new_blocks = []
                for blk in art.content_blocks:
                    if isinstance(blk, dict) and blk.get("type") == "image" and blk.get("url"):
                        old_inline = str(blk.get("url") or "").strip()
                        if old_inline and old_inline != old_hero:
                            try:
                                new_inline = _clean_single_url(old_inline, f"{slug_hint}-inline")
                                if new_inline:
                                    blk = {**blk, "url": new_inline}
                                    blocks_changed = True
                                    cleaned_count += 1
                            except Exception as exc:
                                current_app.logger.warning(
                                    "Logo backfill skipped inline image for article %s: %s", art.id, exc
                                )
                    new_blocks.append(blk)
                if blocks_changed:
                    art.content_blocks = new_blocks
        except Exception as exc:
            error_count += 1
            current_app.logger.warning("Logo backfill skipped article %s: %s", art.id, exc)
            continue

    # If every single scanned article errored (e.g. transient network/DNS outage), do NOT advance the cursor!
    should_advance = last_id is not None and (error_count < scanned or scanned == 0)

    try:
        if should_advance:
            has_more = (
                Article.query
                .filter(
                    Article.status == "published",
                    Article.featured_image.isnot(None),
                    Article.featured_image != "",
                    Article.id < last_id,
                )
                .first()
                is not None
            )
            SiteSetting.set_many({cursor_key: str(last_id) if has_more else "done"})
        if cleaned_count > 0:
            db.session.commit()
            ttl_invalidate()
        else:
            db.session.commit()
    except Exception:
        db.session.rollback()

    return {
        "ok": True,
        "scanned": scanned,
        "cleaned": cleaned_count,
        "errors": error_count,
        "cursor": last_id if should_advance else None,
    }

