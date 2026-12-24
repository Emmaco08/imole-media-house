"""Hybrid Vision AI + Fast LLM Flyer Director for Smart Ads Automatic Banner.

Two-stage intelligent reader with strict anti-hallucination verification:
1. Vision-Language Model (opportunistic): Reads stylized, dark-background, curved,
   or graphic text directly from the flyer image when NIM multimodal is healthy.
2. Fast AI Flyer Director (sub-second): Cleans multi-pass OCR output, repairs
   obvious OCR typos (e.g. 0/O, 1/l, broken URL spaces, Naira ₦ symbols), removes
   icon/border noise, and structures the ad copy into scannable 1080x360 scenes.

Falls back cleanly and silently to deterministic parsing when no API key is
configured or if upstream endpoints are unavailable.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any

from PIL import Image

NVIDIA_CHAT_URL = 'https://integrate.api.nvidia.com/v1/chat/completions'
VISION_MODELS = (
    'nvidia/nemotron-3.5-super-vl-120b-a12b',
)
TEXT_DIRECTOR_MODELS = (
    'nvidia/nemotron-3.5-lightning-30b-a3b',
    'nvidia/nemotron-3.5-super-vl-120b-a12b',
)

# Short cooldown after a 503/multimodal outage so consecutive uploads stay fast.
_VISION_COOLDOWN_UNTIL = 0.0
_VISION_COOLDOWN_SECONDS = 300.0

_OCR_DIGIT_TRANSLATION = str.maketrans({
    'O': '0', 'o': '0', 'Q': '0', 'D': '0',
    'I': '1', 'l': '1', '|': '1', '!': '1',
    'Z': '2', 'z': '2',
    'S': '5', 's': '5',
    'B': '8',
})


def get_smart_ads_api_key() -> str:
    """Resolve NVIDIA API key from Admin SiteSetting (if in app context) or env."""
    try:
        from flask import has_app_context
        if has_app_context():
            from app.models.setting import SiteSetting
            settings = SiteSetting.get_all()
            key = (settings.get('ai_nvidia_api_key') or '').strip()
            if key:
                return key
    except Exception:
        pass
    return (os.getenv('NVIDIA_API_KEY') or '').strip()


def _encode_flyer_jpeg(art: Image.Image, max_dim: int = 960) -> str:
    copy = art.convert('RGB')
    copy.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    copy.save(buf, format='JPEG', quality=84, optimize=True)
    return base64.b64encode(buf.getvalue()).decode('ascii')


def _extract_json_object(raw_text: str) -> dict[str, Any] | None:
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    cleaned = re.sub(r'^```(?:json)?\s*', '', cleaned, flags=re.I)
    cleaned = re.sub(r'\s*```$', '', cleaned)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        pass
    start = cleaned.find('{')
    end = cleaned.rfind('}')
    if start != -1 and end > start:
        try:
            parsed = json.loads(cleaned[start:end + 1])
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None
    return None


def _call_nvidia_json(
    api_key: str,
    model: str,
    messages: list[dict[str, Any]],
    *,
    timeout: float = 9.0,
    max_tokens: int = 900,
) -> tuple[dict[str, Any] | None, int | None]:
    payload: dict[str, Any] = {
        'model': model,
        'messages': messages,
        'temperature': 0.1,
        'max_tokens': max_tokens,
    }
    if any(tag in model for tag in ('nemotron-3.5', 'qwen4', 'glm-5', 'kimi')):
        payload['chat_template_kwargs'] = {'enable_thinking': False}
    req = urllib.request.Request(
        NVIDIA_CHAT_URL,
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
            'Accept': 'application/json',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode('utf-8', errors='replace'))
        content = ((body.get('choices') or [{}])[0].get('message') or {}).get('content') or ''
        return _extract_json_object(content), 200
    except urllib.error.HTTPError as exc:
        return None, exc.code
    except Exception:
        return None, None


def _digits_only(value: str) -> str:
    return re.sub(r'\D', '', value or '')


def _canonical_phone_key(value: str) -> str:
    digits = _digits_only(value)
    if digits.startswith('234') and len(digits) == 13:
        return '0' + digits[3:]
    return digits


def _phone_is_grounded(phone: str, ocr_lines: list[dict[str, Any]], base_phones: list[str]) -> bool:
    from app.utils.ad_story import _extract_phones
    # Do not concatenate unrelated prices and dates across lines.
    evidence = list(base_phones)
    for line in ocr_lines:
        evidence.extend(_extract_phones(str(line.get('text', ''))))
    return any(_canonical_phone_key(phone) == _canonical_phone_key(num) for num in evidence)


def _site_is_grounded(site: str, ocr_lines: list[dict[str, Any]], base_site: str) -> bool:
    from app.utils.ad_story import _extract_web, _clean_ocr_text

    def core(value):
        return re.sub(r'^(?:https?://)?(?:www\.)?', '', value.strip().lower()).rstrip('/')

    evidence = [base_site]
    for line in ocr_lines:
        evidence.extend(_extract_web(_clean_ocr_text(str(line.get('text', '')))))
    return any(core(site) == core(url) for url in evidence if url)


def _normalize_campaign_url(site: str, phones: list[str]) -> str:
    val = (site or '').strip()
    if not val:
        # Offer WhatsApp click-to-chat URL when only a Nigerian/intl number is found
        for p in phones:
            digits = _digits_only(p)
            if digits.startswith('0') and len(digits) == 11 and digits[1] in '789':
                digits = '234' + digits[1:]
            if 10 <= len(digits) <= 15:
                return f'https://wa.me/{digits}'
        return ''
    if '@' in val and ' ' not in val and not val.startswith('@') and not val.lower().startswith('http'):
        return f'mailto:{val}'
    if val.startswith('@'):
        handle = re.sub(r'[^A-Za-z0-9._-]', '', val[1:])
        return f'https://instagram.com/{handle}' if handle else ''
    if re.match(r'^https?://', val, re.I):
        return val
    if '.' in val and ' ' not in val:
        return f'https://{val}'
    return ''


def _clean_text(value: Any, limit: int = 120) -> str:
    if not isinstance(value, str):
        return ''
    text = re.sub(r'\s+', ' ', value).strip(' \t\n|•_*·-')
    if len(text) > limit:
        text = text[:limit].rsplit(' ', 1)[0].rstrip(' ,;:-') or text[:limit]
    return text


def _clean_cta(value: Any) -> str:
    cta = _clean_text(value, 24).rstrip('.!?:;')
    if not cta:
        return ''
    if cta.isupper() and len(cta) > 4:
        cta = cta.capitalize()
    return cta[:24]


def _clean_pages(raw_pages: Any, site: str, phones: list[str]) -> list[dict[str, Any]]:
    if not isinstance(raw_pages, list):
        return []
    contact_tokens = {_canonical_phone_key(p) for p in phones if len(_digits_only(p)) >= 8}
    site_low = (site or '').strip().lower()
    pages: list[dict[str, Any]] = []
    seen_items: set[str] = set()
    for entry in raw_pages[:5]:
        if not isinstance(entry, dict):
            continue
        title = _clean_text(entry.get('title', ''), 56)
        raw_items = entry.get('items')
        if not title or not isinstance(raw_items, list):
            continue
        items: list[str] = []
        for item in raw_items[:8]:
            clean = _clean_text(item, 118)
            if not clean or len(clean) < 2:
                continue
            key = re.sub(r'\W+', '', clean.lower())
            if not key or key in seen_items:
                continue
            # Do not duplicate the exact website or phone number that already sits on the bottom strip
            item_key = _canonical_phone_key(clean)
            if item_key and len(_digits_only(clean)) >= 8 and item_key in contact_tokens and len(clean) <= 28:
                continue
            if site_low and clean.lower() == site_low:
                continue
            seen_items.add(key)
            items.append(clean)
        if items:
            pages.append({'title': title, 'items': items})
    return pages


def _build_vision_messages(art: Image.Image, ocr_lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    b64 = _encode_flyer_jpeg(art)
    ocr_hint = '\n'.join(
        f'- {line["text"]} (y={round(line["box"][1]*100)}%, conf={round(line.get("confidence", 0))})'
        for line in ocr_lines[:45] if line.get('text')
    )
    prompt = (
        'You are an executive creative director reading a promotional flyer to build an agency-grade 1080x360 animated web banner.\n'
        'Read ALL text directly from the image — including stylized display headlines, white/gold text on dark panels, '
        'badges, prices (preserve ₦/NGN/$/% OFF accurately), dates, venues, handles, websites, and Nigerian/international phone numbers.\n'
        'Return STRICT JSON ONLY with this exact schema:\n'
        '{\n'
        '  "brand": "short brand or organizer name (max 45 chars, empty if none)",\n'
        '  "action": "short CTA button label e.g. Register now, Apply now, Order now, Book today (max 20 chars)",\n'
        '  "site": "single primary website, email, or @handle visible on flyer (empty if none)",\n'
        '  "phones": ["up to 2 verified phone/WhatsApp numbers exactly as shown"],\n'
        '  "pages": [\n'
        '    {"title": "Punchy scene heading (max 42 chars)", "items": ["concise bullet 1 (max 88 chars)", "concise bullet 2"]}\n'
        '  ],\n'
        '  "visual_box": [x0, y0, x1, y1],\n'
        '  "logo_box": [x0, y0, x1, y1],\n'
        '  "visual_kind": "photo | illustration | logo",\n'
        '  "design": "one of: editorial_split | mirror_stage | cinematic_spotlight | swiss_magazine | angled_editorial | bento_cards",\n'
        '  "palette": ["#panel_hex", "#accent_hex", "#detail_hex"],\n'
        '  "campaign_title": "short internal campaign title combining brand + core offer (max 68 chars)",\n'
        '  "all_text": ["clean line-by-line transcription of all readable text on the flyer"]\n'
        '}\n'
        'Rules:\n'
        '- Create 2 to 4 crisp, high-impact animated scenes covering the headline/offer, key highlights/items, and schedule/venue/promo.\n'
        '- NEVER invent details, prices, dates, websites, or phone numbers not visible on the flyer.\n'
        '- Do NOT repeat phone numbers or the primary website inside scene bullets (they already appear on the persistent bottom bar).\n'
        '- Fix obvious OCR errors only when visually confirmed on the flyer.\n'
        '- SMART VISUAL EXTRACTION (CRITICAL): Set "visual_box" as normalized [x0, y0, x1, y1] (0.0 to 1.0) tightly around ONLY the single most important non-text visual on the flyer (product photo, person/portrait, hero graphic, or illustration) — NEVER select the full flyer and EXCLUDE text paragraphs, bullet lists, and phone strips! If the flyer has NO product/photo and is mostly text + a logo, set "visual_box" to the brand logo and set "visual_kind": "logo". Also set "logo_box" tightly around the brand logo/emblem if one is visible (or null if none).\n'
        '- DESIGN SELECTION: Pick the best-fitting layout from the 6 advanced templates (luxury/hospitality/finance -> editorial_split or mirror_stage; events/concerts/food -> cinematic_spotlight; tech/SaaS/education/products -> bento_cards or swiss_magazine; retail/promo/automotive -> angled_editorial).\n'
        '- FLYER-FAITHFUL MULTI-COLOR PALETTE (CRITICAL): Base all 3 colors DIRECTLY on the ACTUAL colors visible in this flyer — NEVER turn a colorful flyer into flat monochrome black/grey! Pick 3 distinct, harmonizing brand tones from the flyer: [panel_hex = rich unmistakable primary brand tone (e.g. Emerald #145236, Royal Cobalt #123872, Crimson #7a1824, Teal #134d59, Terracotta #6e2e14, or warm flyer-tinted ivory #f7f4ee) with >=7:1 contrast against white, accent_hex = vivid secondary flyer brand color (e.g. warm brand gold #f2c44e, amber #f4ae42, bright coral, or flyer primary ink on light paper), detail_hex = 3rd distinct flyer companion tone (e.g. sage mint, sky blue, soft coral, bronze)]. Still NEVER output generic AI-slop neon (no #6366f1/#8b5cf6 indigo-purple, no electric cyan #00ffff, no acid lime #045f00/#edf26d, no hot neon pink).\n'
    )
    if ocr_hint:
        prompt += f'\nOptional noisy local OCR hints (verify visually against the image):\n{ocr_hint}\n'
    return [{
        'role': 'user',
        'content': [
            {'type': 'text', 'text': prompt},
            {'type': 'image_url', 'image_url': {'url': f'data:image/jpeg;base64,{b64}'}},
        ],
    }]


def _build_director_messages(
    ocr_lines: list[dict[str, Any]],
    base_script: dict[str, Any],
) -> list[dict[str, Any]]:
    formatted = []
    for idx, line in enumerate(ocr_lines[:65], 1):
        x0, y0, x1, y1 = line['box']
        formatted.append(
            f'{idx}. [x={int(x0*100)}-{int(x1*100)}%, y={int(y0*100)}-{int(y1*100)}%, '
            f'conf={int(line.get("confidence", 0))}] {line["text"]}'
        )
    lines_block = '\n'.join(formatted)
    pre = {
        'brand': base_script.get('brand', ''),
        'action': base_script.get('action', ''),
        'site': base_script.get('site', ''),
        'phones': base_script.get('phones', []),
        'brand_palette': base_script.get('palette', []),
    }
    prompt = (
        'You are an executive ad copy & art director structuring noisy OCR text from a promotional flyer into an agency-grade 1080x360 animated banner.\n'
        'Input lines include bounding-box coordinates (x%, y% from top-left) and OCR confidence.\n\n'
        f'OCR LINES:\n{lines_block}\n\n'
        f'PRE-EXTRACTED CONTACTS & FLYER MULTI-COLOR PALETTE (preserve these authentic flyer colors!):\n{json.dumps(pre, ensure_ascii=False)}\n\n'
        'Return STRICT JSON ONLY with this schema:\n'
        '{\n'
        '  "brand": "organizer or brand name (max 45 chars, empty if absent)",\n'
        '  "action": "short CTA button label e.g. Register now, Apply now, Shop now (max 20 chars)",\n'
        '  "site": "single primary website, email, or @handle from OCR (empty if absent)",\n'
        '  "phones": ["up to 2 verified phone/WhatsApp numbers from OCR"],\n'
        '  "pages": [\n'
        '    {"title": "Short clear scene heading (max 42 chars)", "items": ["clean concise bullet (max 88 chars)"]}\n'
        '  ],\n'
        '  "design": "one of: editorial_split | mirror_stage | cinematic_spotlight | swiss_magazine | angled_editorial | bento_cards",\n'
        '  "palette": ["#panel_hex", "#accent_hex", "#detail_hex"],\n'
        '  "campaign_title": "Brand — Core Offer (max 68 chars)"\n'
        '}\n\n'
        'Strict Rules:\n'
        '1. GROUNDING ONLY: Use ONLY facts present in the OCR lines. NEVER invent prices, dates, venues, websites, or phone numbers.\n'
        '2. PRESERVE EXACT NUMBERS: Keep all numbers, durations, capacities, percentages, and prices verbatim (e.g. "3-Month Payment Plan", "12-Week", "5kVA", "40% OFF", "₦75,000") — never paraphrase numbers.\n'
        '3. OCR REPAIR: Fix obvious OCR character mistakes (e.g. "lkeja"->"Ikeja", "08O"->"080", "www.site .ng"->"www.site.ng", '
        '"#75,000"/"N75,000"->"₦75,000" when clearly a Naira price, strip leading OCR bullet artifacts like "»"/"e ", join split multi-line headlines cleanly). Discard pure icon/symbol noise.\n'
        '4. SMART SCENES: Group into 2 to 4 balanced scenes (each with 2–5 short points, <= 88 chars per point) using topic-smart headings '
        '(e.g. main offer/headline, services/courses/products, event date & venue, pricing/discounts). Do NOT repeat the brand name inside a scene title because the brand already appears directly above the heading.\n'
        '5. NO DUPLICATION: Do NOT repeat the phone numbers or primary website inside scene bullets — they stay in the persistent footer strip.\n'
        '6. If the flyer has a strong main headline/offer that sits in the center, make sure the offer/discount/tagline is clearly represented in Scene 1.\n'
        '7. DESIGN & FLYER-FAITHFUL MULTI-COLOR PALETTE: Pick the most suitable design layout for the brand category (vary across the 6 options). '
        'For palette, PRESERVE the flyer-extracted multi-color `brand_palette` (3 distinct brand tones matching the flyer — NEVER flatten it to plain black/grey monochrome and NEVER pick AI-slop neon purple/indigo, electric cyan, or acid lime).\n'
    )
    return [{'role': 'user', 'content': prompt}]


def _valid_norm_box(box: Any, *, min_area: float = 0.015, max_area: float = 0.65) -> list[float] | None:
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return None
    try:
        x0, y0, x1, y1 = [float(v) for v in box]
    except Exception:
        return None
    # Tolerate 0..100 percentage coordinates if a model emits percentages
    if max(x0, y0, x1, y1) > 1.5:
        x0, y0, x1, y1 = x0 / 100.0, y0 / 100.0, x1 / 100.0, y1 / 100.0
    x0 = max(0.0, min(0.99, x0))
    y0 = max(0.0, min(0.99, y0))
    x1 = max(x0 + 0.01, min(1.0, x1))
    y1 = max(y0 + 0.01, min(1.0, y1))
    area = (x1 - x0) * (y1 - y0)
    if not (min_area <= area <= max_area):
        return None
    return [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)]


def _merge_ai_result(
    parsed: dict[str, Any],
    base_script: dict[str, Any],
    ocr_lines: list[dict[str, Any]],
    *,
    is_vision: bool,
) -> dict[str, Any] | None:
    """Validate and merge AI output into base_script with strict contact grounding, focal box check & multi-color check."""
    from app.utils import ad_story

    brand = _clean_text(parsed.get('brand', ''), 60) or base_script.get('brand', '')
    action = _clean_cta(parsed.get('action', '')) or base_script.get('action', '')

    # When the local reader found no contacts, use the vision transcript as
    # supporting evidence. Never let it overwrite a contradictory printed value.
    transcript = parsed.get('all_text')
    vision_lines = ([{'text': v} for v in transcript if isinstance(v, str)]
                    if is_vision and isinstance(transcript, list) else [])
    warnings = list(base_script.get('uncertain', []))
    ai_site = _clean_text(parsed.get('site', ''), 100)
    if ai_site:
        evidence = ocr_lines if base_script.get('site') else ocr_lines + vision_lines
        if _site_is_grounded(ai_site, evidence, base_script.get('site', '')):
            site = ai_site
        else:
            warnings.append('Check website or email against original')
            site = base_script.get('site', '')
    else:
        site = base_script.get('site', '')

    raw_phones = parsed.get('phones') if isinstance(parsed.get('phones'), list) else []
    verified_phones: list[str] = []
    seen_keys: set[str] = set()
    for p in raw_phones:
        cleaned = _clean_text(str(p), 30)
        if not cleaned:
            continue
        evidence = ocr_lines if base_script.get('phones') else ocr_lines + vision_lines
        if not _phone_is_grounded(cleaned, evidence, base_script.get('phones', [])):
            warnings.append('Check contact numbers against original')
            continue
        digits = _digits_only(cleaned)
        if len(digits) < 7:
            continue
        pkey = _canonical_phone_key(cleaned)
        if pkey not in seen_keys:
            seen_keys.add(pkey)
            verified_phones.append(cleaned)
    for number in base_script.get('phones', []):
        if _canonical_phone_key(number) not in seen_keys:
            verified_phones.append(number)
    phones = verified_phones[:3]

    pages = _clean_pages(parsed.get('pages'), site, phones)
    if not pages:
        pages = base_script.get('pages', [])
    if not pages:
        return None

    campaign_title = _clean_text(parsed.get('campaign_title', ''), 80)
    if not campaign_title:
        lead = pages[0]['title'] if pages else ''
        campaign_title = f'{brand} — {lead}' if (brand and lead and brand.lower() not in lead.lower()) else (brand or lead)

    result = dict(base_script)
    result['uncertain'] = list(dict.fromkeys(warnings))
    result['brand'] = brand
    result['action'] = action
    result['site'] = site
    result['phones'] = phones
    result['pages'] = pages
    result['campaign_title'] = campaign_title[:80]
    result['campaign_url'] = _normalize_campaign_url(site, phones)

    ai_design = str(parsed.get('design') or '').strip().lower()
    if ai_design in ad_story.DESIGN_IDS:
        result['design'] = ai_design

    # The source pixels are authoritative for colour. AI supplies copy
    # and a candidate crop, never an invented palette.

    if is_vision:
        vis_box = _valid_norm_box(parsed.get('visual_box'), min_area=0.02, max_area=0.62)
        if vis_box is not None:
            result['hero'] = vis_box
        logo_box = _valid_norm_box(parsed.get('logo_box'), min_area=0.008, max_area=0.26)
        if logo_box is not None:
            result['logo_box'] = logo_box
        v_kind = str(parsed.get('visual_kind') or '').strip().lower()
        if v_kind == 'logo':
            result['visual_mode'] = 'logo'
        elif v_kind in ('photo', 'illustration'):
            result['visual_mode'] = 'subject'

        if isinstance(parsed.get('all_text'), list):
            vis_lines = [_clean_text(t, 180) for t in parsed['all_text'] if _clean_text(t, 180)]
            if vis_lines:
                result['original'] = list(dict.fromkeys(base_script.get('original', []) + vis_lines))

    return result


def enhance_flyer_analysis(
    art: Image.Image,
    ocr_lines: list[dict[str, Any]],
    base_script: dict[str, Any],
) -> dict[str, Any]:
    """Run Vision AI (when healthy) or Fast AI Flyer Director on recognized flyer copy."""
    global _VISION_COOLDOWN_UNTIL
    api_key = get_smart_ads_api_key()
    if not api_key:
        return base_script

    # Stage 1: Opportunistic Multimodal Vision AI (sees stylized, curved & graphic text directly).
    now = time.monotonic()
    if now >= _VISION_COOLDOWN_UNTIL:
        vision_messages = _build_vision_messages(art, ocr_lines)
        for model in VISION_MODELS:
            parsed, status = _call_nvidia_json(api_key, model, vision_messages, timeout=7.5, max_tokens=950)
            if parsed:
                merged = _merge_ai_result(parsed, base_script, ocr_lines, is_vision=True)
                if merged:
                    merged['reader_mode'] = 'vision_ai'
                    merged['reader_note'] = 'AI Vision read the flyer image directly and structured the scenes.'
                    return merged
            elif status in (503, 404, 410):
                _VISION_COOLDOWN_UNTIL = now + _VISION_COOLDOWN_SECONDS
                break

    # Stage 2: Fast AI Flyer Director (~0.4-1.5s) over multi-pass OCR lines.
    if not ocr_lines:
        return base_script

    director_messages = _build_director_messages(ocr_lines, base_script)
    for model in TEXT_DIRECTOR_MODELS:
        parsed, _ = _call_nvidia_json(api_key, model, director_messages, timeout=9.0, max_tokens=900)
        if parsed:
            merged = _merge_ai_result(parsed, base_script, ocr_lines, is_vision=False)
            if merged:
                merged['reader_mode'] = 'ai_director'
                merged['reader_note'] = 'Smart AI cleaned OCR text and organised high-impact banner scenes.'
                return merged

    return base_script
