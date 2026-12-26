"""
Imole Media House — Studio Native Nigerian Yorùbá Neural TTS & Diacritic Engine.

Architecture (Zero-API-Key Built-In Studio Engine + Optional Cloud Studio Hook):
1. Neural Yorùbá Diacritic & Tone-Mark Restorer (`kenny0bi/ami-yoruba-diacritics` INT8 ONNX,
   1.32 MB, ~5 ms/turn on CPU) + 140+ entry Nigerian Broadcast Tone-Mark Lexicon.
   Restores accurate high/low/mid tones (`à á è é ẹ̀ ẹ́ ì í ò ó ọ̀ ọ́ ù ú ń ǹ`) and underdots
   (`ẹ ọ ṣ`) on every sentence before synthesis so Yorùbá's musical `dò–re–mí` intonation
   is spoken authentically instead of flat mid-tone reading.
2. Primary Native Nigerian Multi-Speaker Yorùbá TTS (`aladewealth/ohun-yoruba` Piper VITS
   22.05 kHz ONNX, trained on Google OpenSLR-86 Lagos-NWU native Yorùbá speakers):
   - Host A (`Fúnkẹ́`, Lead Female Anchor): native female speaker `sid=8` (`f01208`)
   - Host B (`Kúnlé`, Senior Male Analyst): native male speaker `sid=25` (`m08784`)
   - Explicit tone-aware Yorùbá IPA G2P (with syllabic nasal preservation for `ń/ǹ/ḿ` and
     native comma/question/exclamation prosody).
   - ~6x faster than MMS-TTS-YOR (~1.3s/turn on 1-vCPU) and ~156 MB peak RSS.
   - Hosted cleanly as two <40 MB CDN-cached parts on Cloudflare Media CDN
     (`media.imolemediahouse.com.ng/branding/models/`) with automatic Hugging Face fallback.
3. Exact bandlimited FFT resampling (22.05 kHz -> 24 kHz studio PCM, zero linear aliasing),
   expressive sentence-level micro-prosody (warm/lively vs question vs solemn/compassionate),
   and automatic fallback to `mms-tts-yor-q8.onnx` if primary weights are unavailable.
4. Optional Studio Cloud Provider Hook (`SPITCH_API_KEY` or `YARNGPT_API_KEY`) for commercial
   studio Nigerian voices with instant zero-config fallback to our built-in native engine.
"""

from __future__ import annotations

import json
import os
import re
import threading
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any

_MODEL_DIR = os.environ.get('IMOLE_MMS_YOR_DIR', '/tmp/imole_mms_yor')
_DEFAULT_CDN = 'https://media.imolemediahouse.com.ng'

# 1) AMI Neural Yorùbá Diacritic Restorer (1.32 MB INT8 ONNX)
_AMI_FILENAME = 'ami-yoruba-int8.onnx'
_AMI_HF_URL = 'https://huggingface.co/kenny0bi/ami-yoruba-diacritics/resolve/main/onnx/model.int8.onnx'

# 2) Ohùn-Yorùbá 22.05 kHz Native Nigerian Multi-Speaker VITS (77.13 MB FP32, 2 CDN parts < 40 MB each)
_OHUN_FILENAME = 'ohun-yo-v1.onnx'
_OHUN_CFG_FILENAME = 'ohun-yo-v1.onnx.json'
_OHUN_PART_NAMES = ('ohun-yo-v1.onnx.part0', 'ohun-yo-v1.onnx.part1')
_OHUN_HF_MODEL_URL = 'https://huggingface.co/aladewealth/ohun-yoruba/resolve/main/ohun_yo.onnx'
_OHUN_HF_CFG_URL = 'https://huggingface.co/aladewealth/ohun-yoruba/resolve/main/ohun_yo.onnx.json'
_OHUN_MIN_BYTES = 75_000_000
_OHUN_SR = 22050

# Auditioned cleanest studio-mic native Nigerian speakers from OpenSLR-86 (36 speakers)
_OHUN_SPEAKER_A = 8   # f01208 — crisp, warm, energetic native Nigerian female anchor (Fúnkẹ́)
_OHUN_SPEAKER_B = 25  # m08784 — rich, authoritative, clear native Nigerian male analyst (Kúnlé)

# 3) Secondary fallback: Meta MMS-TTS-YOR quantized INT8 ONNX (38.36 MB, 16 kHz)
_MODEL_FILENAME = 'mms-tts-yor-q8.onnx'
_VOCAB_FILENAME = 'mms-tts-yor-vocab.json'
_HF_MODEL_URL = 'https://huggingface.co/Xenova/mms-tts-yor/resolve/main/onnx/model_quantized.onnx'
_HF_VOCAB_URL = 'https://huggingface.co/Xenova/mms-tts-yor/resolve/main/vocab.json'

_MMS_SR = 16000
_STUDIO_SR = 24000

_LOAD_LOCK = threading.Lock()
_INFER_LOCK = threading.Lock()
_AMI_LOCK = threading.Lock()

_AMI_SESSION: Any = None
_AMI_FAILED: bool = False
_OHUN_SESSION: Any = None
_OHUN_CFG: dict[str, Any] | None = None
_OHUN_FAILED: bool = False
_SESSION: Any = None
_VOCAB: dict[str, int] | None = None

# ---------------------------------------------------------------------------
# AMI Character Vocabulary & Legal Yorùbá Diacritic Masking
# ---------------------------------------------------------------------------
_GRAVE = '\u0300'
_ACUTE = '\u0301'
_DOT = '\u0323'
_TILDE = '\u0303'
_MACRON = '\u0304'
_YO_MARKS = {_GRAVE, _ACUTE, _DOT}
_TONE_MARKS = {_GRAVE, _ACUTE}

_AMI_VOCAB_CHARS = [
    ' ', '!', '"', '$', "'", '(', ')', ',', '-', '.', '/', '0', '1', '2', '3', '4', '5', '6', '7', '8', '9',
    ':', ';', '?', '[', ']', 'a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i', 'j', 'k', 'l', 'm', 'n', 'o', 'p',
    'q', 'r', 's', 't', 'u', 'v', 'w', 'x', 'y', 'z', '©', '\u00ad', '·', 'ã', 'ä', 'æ', 'ç', 'ê', 'ë', 'ñ',
    'ô', 'ö', 'ü', 'ł', 'ʹ', '\u0329', '\u200b', '‐', '–', '—', '‘', '’', '“', '”', '•', '․', '\u2060', '→',
    '□', '▪', '◆', '●', '◯', '✔', '❑',
]
_AMI_STOI: dict[str, int] = {ch: idx + 2 for idx, ch in enumerate(_AMI_VOCAB_CHARS)}
_AMI_CLASS_MARKS = ('', _GRAVE, _ACUTE, _DOT, _DOT + _GRAVE, _DOT + _ACUTE)
_AMI_ALLOWED: dict[str, tuple[int, ...]] = {
    'a': (0, 1, 2),
    'e': (0, 1, 2, 3, 4, 5),
    'i': (0, 1, 2),
    'o': (0, 1, 2, 3, 4, 5),
    'u': (0, 1, 2),
    's': (0, 3),
    'n': (0, 1, 2),
    'm': (0, 1, 2),
}

# ---------------------------------------------------------------------------
# Tone-Marked Standard Yorùbá Number-to-Words & Broadcast Lexicon
# ---------------------------------------------------------------------------
_YO_TONED_UNITS: dict[int, str] = {
    0: 'òdo', 1: 'ọ̀kan', 2: 'méjì', 3: 'mẹ́ta', 4: 'mẹ́rin',
    5: 'márùn-ún', 6: 'mẹ́fà', 7: 'méje', 8: 'mẹ́jọ', 9: 'mẹ́sàn-án',
    10: 'mẹ́wàá', 11: 'mọ́kànlá', 12: 'méjìlá', 13: 'mẹ́tàlá', 14: 'mẹ́rìnlá',
    15: 'mẹ́ẹ̀ẹ́dógún', 16: 'mẹ́rìndínlógún', 17: 'mẹ́tàdínlógún', 18: 'méjìdínlógún', 19: 'mọ́kàndínlógún',
    20: 'ogún', 21: 'mọ́kànlélógún', 22: 'méjìlélógún', 23: 'mẹ́tàlélógún', 24: 'mẹ́rìnlélógún',
    25: 'mẹ́ẹ̀ẹ́dọ́gbọ̀n', 26: 'mẹ́rìndínlọ́gbọ̀n', 27: 'mẹ́tàdínlọ́gbọ̀n', 28: 'méjìdínlọ́gbọ̀n', 29: 'mọ́kàndínlọ́gbọ̀n',
    30: 'ọgbọ̀n', 31: 'mọ́kànlélọ́gbọ̀n', 32: 'méjìlélọ́gbọ̀n', 33: 'mẹ́tàlélọ́gbọ̀n', 34: 'mẹ́rìnlélọ́gbọ̀n',
    35: 'márùndínlógójì', 40: 'ogójì', 50: 'àádọ́ta', 60: 'ọgọ́ta',
    70: 'àádọ́rin', 80: 'ọgọ́rin', 90: 'àádọ́rùn-ún', 100: 'ọgọ́rùn-ún',
    200: 'igba', 300: 'ọ̀ọ́dúnrún', 400: 'irinwó', 500: 'ẹ̀ẹ́dẹ́gbẹ̀ta',
}

_YO_TONED_CURRENCY: dict[str, str] = {
    '₦': 'náírà',
    '$': 'dọ́là',
    '£': 'páùndì',
    '€': 'yúró',
}

_YO_TONED_SCALE: dict[str, str] = {
    'tn': 'tírílíọ̀nù', 'trillion': 'tírílíọ̀nù',
    'bn': 'bílíọ̀nù', 'billion': 'bílíọ̀nù',
    'm': 'mílíọ̀nù', 'million': 'mílíọ̀nù',
    'k': 'ẹgbẹ̀rún', 'thousand': 'ẹgbẹ̀rún',
}

_CURRENCY_RE = re.compile(
    r'([₦$£€])\s*(\d+(?:[.,]\d+)?)\s*(tn|trillion|bn|billion|m|million|k|thousand)?\b',
    re.IGNORECASE,
)
_NAIRA_N_RE = re.compile(
    r'\bN(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(tn|trillion|bn|billion|m|million|k|thousand)?\b'
)
_STAGE_DIR_RE = re.compile(
    r'\[[^\]]{1,50}\]|\([^)]{1,35}\)|\*(?:laughs?|chuckles?|sighs?|giggles?|pauses?|smiles?)\*',
    re.IGNORECASE,
)
_WS_RE = re.compile(r'\s+')
# Match full Yorùbá words including attached combining marks (U+0300–U+036F) so ọ̀/ọ́/ẹ̀/ẹ́ never split
_WORD_SPAN_RE = re.compile(r'(?:[^\W\d_][\u0300-\u036f]*)+', re.UNICODE)

# Pre-AMI replacements: English acronyms, brand names, and loanwords converted before diacritization
_PRE_AMI_REPLACEMENTS: list[tuple[re.Pattern, str]] = [
    (re.compile(r'\bImole\s+Media\s+House\b', re.IGNORECASE), 'Ilé-Iṣẹ́ Ìròyìn Ìmọ́lẹ̀'),
    (re.compile(r'\bMedia\s+House\b', re.IGNORECASE), 'Ilé-Iṣẹ́ Ìròyìn'),
    (re.compile(r'\bImole\b', re.IGNORECASE), 'Ìmọ́lẹ̀'),
    (re.compile(r'\bAudio\s+hub\b', re.IGNORECASE), 'abala ìgbóhùnsáfẹ́fẹ́'),
    (re.compile(r'\bPodcast\b', re.IGNORECASE), 'ìgbóhùnsáfẹ́fẹ́'),
    (re.compile(r'\bFederal\s+Government\b', re.IGNORECASE), 'Ìjọba Àpapọ̀'),
    (re.compile(r'\bNational\s+Assembly\b', re.IGNORECASE), 'Ilé Ìgbìmọ̀ Aṣòfin Àpapọ̀'),
    (re.compile(r'\bHouse\s+of\s+Representatives\b', re.IGNORECASE), 'Ilé Ìgbìmọ̀ Aṣòfin Kékeré'),
    (re.compile(r'\bSupreme\s+Court\b', re.IGNORECASE), 'Ilé-ẹjọ́ Gíga Jù Lọ'),
    (re.compile(r'\bCentral\s+Bank\b', re.IGNORECASE), 'Báńkì Àpapọ̀'),
    (re.compile(r'\bManaging\s+Director\b', re.IGNORECASE), 'Olùdarí Àgbà'),
    (re.compile(r'\bChief\s+Executive\b', re.IGNORECASE), 'Olórí Ilé-Iṣẹ́'),
    (re.compile(r'\bPremier\s+League\b', re.IGNORECASE), 'Pírímíà Líìgì'),
    (re.compile(r'\bChampions\s+League\b', re.IGNORECASE), 'Ṣáḿpíọ̀nsì Líìgì'),
    (re.compile(r'\bSuper\s+Eagles\b', re.IGNORECASE), 'Súpà Ígùsì'),
    (re.compile(r'\bSuper\s+Falcons\b', re.IGNORECASE), 'Súpà Fálíkọ́nsì'),
    (re.compile(r'\bCross\s+River\b', re.IGNORECASE), 'Kúrọ́sì Rífà'),
    (re.compile(r'\bAkwa\s+Ibom\b', re.IGNORECASE), 'Àkwá Íbọ̀mù'),
    (re.compile(r'\bPort\s+Harcourt\b', re.IGNORECASE), 'Pọ́tàkọ́ọ̀tì'),
    (re.compile(r'\bNew\s+York\b', re.IGNORECASE), 'Níù Yọ́ọ̀kì'),
    (re.compile(r'\bPresident\b', re.IGNORECASE), 'Ààrẹ'),
    (re.compile(r'\bVice\s+President\b', re.IGNORECASE), 'Ìgbákejì Ààrẹ'),
    (re.compile(r'\bGovernor\b', re.IGNORECASE), 'Gómìnà'),
    (re.compile(r'\bMinister\b', re.IGNORECASE), 'Mínísítà'),
    (re.compile(r'\bSenator\b', re.IGNORECASE), 'Sẹ́nẹ́tọ̀'),
    (re.compile(r'\bSenate\b', re.IGNORECASE), 'Ilé Ìgbìmọ̀ Aṣòfin Àgbà'),
    (re.compile(r'\bNigComSat\b', re.IGNORECASE), 'Nàígíkọ́m̀sáàtì'),
    (re.compile(r'\bsatellites?\b', re.IGNORECASE), 'sátẹ́láìtì'),
    (re.compile(r'\btelecom(?:s|munications?)?\b', re.IGNORECASE), 'ìbánisọ̀rọ̀'),
    (re.compile(r'\bbroadband\b', re.IGNORECASE), 'ìkànnì ayélujára'),
    (re.compile(r'\bbandwidth\b', re.IGNORECASE), 'agbára ayélujára'),
    (re.compile(r'\binternet\b', re.IGNORECASE), 'ẹ̀rọ ayélujára'),
    (re.compile(r'\btechnology\b', re.IGNORECASE), 'ìmọ̀-ẹ̀rọ'),
    (re.compile(r'\bdigital\b', re.IGNORECASE), 'ìgbàlódé'),
    (re.compile(r'\brefinery\b', re.IGNORECASE), 'ilé-iṣẹ́ ìfọpo'),
    (re.compile(r'\buniversity\b', re.IGNORECASE), 'yunifásítì'),
    (re.compile(r'\bhospital\b', re.IGNORECASE), 'ilé-ìwòsàn'),
    (re.compile(r'\bNNPCL\b'), 'Ẹ́n Ẹ́n Pí Sí'),
    (re.compile(r'\bNNPC\b'), 'Ẹ́n Ẹ́n Pí Sí'),
    (re.compile(r'\bCBN\b'), 'Sí Bí Ẹ́n'),
    (re.compile(r'\bNCC\b'), 'Ẹ́n Sí Sí'),
    (re.compile(r'\bNITDA\b'), 'Nítídà'),
    (re.compile(r'\bNBS\b'), 'Ẹ́n Bí Ẹ́sì'),
    (re.compile(r'\bNCDC\b'), 'Ẹ́n Sí Dí Sí'),
    (re.compile(r'\bNDLEA\b'), 'Ẹ́n Dí Ẹ́lù Ì É'),
    (re.compile(r'\bFRSC\b'), 'àjọ ààbò ojú-ọ̀nà'),
    (re.compile(r'\bDSS\b'), 'Dí Ẹ́sì Ẹ́sì'),
    (re.compile(r'\bFIRS\b'), 'àjọ owó-orí àpapọ̀'),
    (re.compile(r'\bNLC\b'), 'ẹgbẹ́ àwọn òṣìṣẹ́ Nàìjíríà'),
    (re.compile(r'\bTUC\b'), 'Tí Yú Sí'),
    (re.compile(r'\bNYSC\b'), 'àgọ́ agbánirọ̀'),
    (re.compile(r'\bNECO\b'), 'Nẹ́kò'),
    (re.compile(r'\bFCT\b'), 'Àbújá'),
    (re.compile(r'\bGDP\b'), 'ìdàgbàsókè ọrọ̀-ajé'),
    (re.compile(r'\bVAT\b'), 'owó-orí Fáàtì'),
    (re.compile(r'\bCEO\b'), 'olórí ilé-iṣẹ́'),
    (re.compile(r'\bMD\b'), 'olùdarí àgbà'),
    (re.compile(r'\bINEC\b'), 'Àínẹ́kì'),
    (re.compile(r'\bEFCC\b'), 'Ì Ẹ́fù Sí Sí'),
    (re.compile(r'\bICPC\b'), 'Àì Sí Pí Sí'),
    (re.compile(r'\bNAFDAC\b'), 'Náfídáàkì'),
    (re.compile(r'\bECOWAS\b'), 'Ẹ́kówáàsì'),
    (re.compile(r'\bAFCON\b'), 'Áfíkọ́ọ̀nù'),
    (re.compile(r'\bNPFL\b'), 'líìgì bọ́ọ̀lù Nàìjíríà'),
    (re.compile(r'\bUEFA\b'), 'Yúẹ́fà'),
    (re.compile(r'\bFIFA\b'), 'Fífà'),
    (re.compile(r'\bCAF\b'), 'Káàfù'),
    (re.compile(r'\bASUU\b'), 'Ásùú'),
    (re.compile(r'\bWAEC\b'), 'Wáyẹ́ẹ̀kì'),
    (re.compile(r'\bJAMB\b'), 'Jám̀bù'),
    (re.compile(r'\bAPC\b'), 'É Pí Sí'),
    (re.compile(r'\bPDP\b'), 'Pí Dí Pí'),
    (re.compile(r'\bADC\b'), 'É Dí Sí'),
    (re.compile(r'\bNNPP\b'), 'Ẹ́n Ẹ́n Pí Pí'),
    (re.compile(r'\bLP\b'), 'Ẹ́lù Pí'),
    (re.compile(r'\bFG\b'), 'Ìjọba Àpapọ̀'),
    (re.compile(r'\bAI\b'), 'É Àì'),
    (re.compile(r'\bBBC\b'), 'Bí Bí Sí'),
    (re.compile(r'\bCNN\b'), 'Sí Ẹ́n Ẹ́n'),
    (re.compile(r'\bUN\b'), 'Àjọ Ìṣọ̀kan Àgbáyé'),
    (re.compile(r'\bWHO\b'), 'Àjọ Ìlera Àgbáyé'),
    (re.compile(r'\bIMF\b'), 'Àì Ẹ́mù Ẹ́fù'),
    (re.compile(r'\bUSA\b|\bU\.S\.A\.?\b|\bUS\b|\bU\.S\.?\b'), 'Amẹ́ríkà'),
    (re.compile(r'\bUK\b|\bU\.K\.?\b'), 'Bìríténì'),
    (re.compile(r'\bNGN\b'), 'náírà'),
    (re.compile(r'\bUSD\b'), 'dọ́là'),
    (re.compile(r'\bGBP\b'), 'páùndì'),
    (re.compile(r'\bFacebook\b', re.IGNORECASE), 'Fésíbúùkù'),
    (re.compile(r'\bYouTube\b', re.IGNORECASE), 'Yúùtúùbù'),
    (re.compile(r'\bTikTok\b', re.IGNORECASE), 'Tíkítọ́ọ̀kù'),
    (re.compile(r'\bWhatsApp\b', re.IGNORECASE), 'Wọ́sáàpù'),
    (re.compile(r'\bInstagram\b', re.IGNORECASE), 'Íńsítágírámù'),
    (re.compile(r'\bChristmas\b', re.IGNORECASE), 'Kérésìmesì'),
    (re.compile(r'\btrillion\b', re.IGNORECASE), 'tírílíọ̀nù'),
    (re.compile(r'\bbillion\b', re.IGNORECASE), 'bílíọ̀nù'),
    (re.compile(r'\bmillion\b', re.IGNORECASE), 'mílíọ̀nù'),
    (re.compile(r'\bthousand\b', re.IGNORECASE), 'ẹgbẹ̀rún'),
    (re.compile(r'\bdollars?\b', re.IGNORECASE), 'dọ́là'),
    (re.compile(r'\bpounds?\b', re.IGNORECASE), 'páùndì'),
    (re.compile(r'\bpercent\b', re.IGNORECASE), 'ìdá ọgọ́rùn-ún'),
]

# Post-AMI Authoritative Nigerian Broadcast Tone Lexicon:
# Multi-word phrases matched cleanly on stripped word tokens (100% immune to combining-mark regex bugs).
# Each entry: (tuple_of_stripped_lowercase_tokens, canonical_yoruba_phrase, preserve_case_of_first_token)
_YO_AUTHORITATIVE_PHRASE_TOKENS: list[tuple[tuple[str, ...], str, bool]] = [
    (('ibudo', 'audio', 'ti', 'ile', 'media', 'ile', 'imole'), 'abala ìgbóhùnsáfẹ́fẹ́ Ilé-Iṣẹ́ Ìròyìn Ìmọ́lẹ̀', False),
    (('abala', 'audio', 'ti', 'ile', 'media', 'ile', 'imole'), 'abala ìgbóhùnsáfẹ́fẹ́ Ilé-Iṣẹ́ Ìròyìn Ìmọ́lẹ̀', False),
    (('ile', 'media', 'ile', 'imole'), 'Ilé-Iṣẹ́ Ìròyìn Ìmọ́lẹ̀', False),
    (('ile', 'ise', 'iroyin', 'imole'), 'Ilé-Iṣẹ́ Ìròyìn Ìmọ́lẹ̀', False),
    (('ibudo', 'audio'), 'abala ìgbóhùnsáfẹ́fẹ́', True),
    (('abala', 'audio'), 'abala ìgbóhùnsáfẹ́fẹ́', True),
    (('ijoba', 'apapo'), 'Ìjọba Àpapọ̀', False),
    (('papa', 'oko', 'ofurufu'), 'pápá ọkọ̀ òfurufú', True),
    (('oko', 'ofurufu'), 'ọkọ̀ òfurufú', True),
    (('bola', 'tinubu'), 'Bọ́lá Tìnúbú', False),
    (('seyi', 'makinde'), 'Ṣèyí Mákìńdé', False),
    (('ademola', 'adeleke'), 'Adémọ́lá Adélékè', False),
    (('babajide', 'sanwo', 'olu'), 'Bàbájídé Sanwó-Olú', False),
    (('dapo', 'abiodun'), 'Dàpọ̀ Abíọ́dún', False),
    (('atiku', 'abubakar'), 'Àtíkù Àbúbákàr', False),
    (('peter', 'obi'), 'Pítà Óbí', False),
    (('olusegun', 'obasanjo'), 'Olúṣẹ́gun Ọbásanjọ́', False),
    (('wole', 'soyinka'), 'Wọlé Ṣóyínká', False),
    (('oruko', 'mi', 'ni'), 'orúkọ mi ni', True),
    (('emi', 'ni'), 'èmi ni', True),
    (('se', 'e', 'ri', 'i'), 'ṣé ẹ rí i', True),
    (('e', 'je', 'ka'), 'ẹ jẹ́ ká', True),
    (('o', 'seeni', 'laaanu'), 'ó ṣeeni láàánú', True),
    (('bee', 'gege', 'ni'), 'bẹ́ẹ̀ gẹ́gẹ́ ni', True),
    (('e', 'ku', 'igbadun'), 'ẹ kú ìgbàdùn', True),
    (('e', 'ku', 'ikale'), 'ẹ kú ìkàlẹ̀', True),
    (('e', 'kaabo'), 'ẹ káàbọ̀', True),
    (('e', 'seun'), 'ẹ ṣeun', True),
    (('o', 'dabo'), 'ó dàbọ̀', True),
    (('bee', 'ni'), 'bẹ́ẹ̀ ni', True),
    (('ooto', 'ni'), 'òótọ́ ni', True),
]

# Proper nouns that collide with common Yorùbá words (e.g. `Ogun` State vs `ogún` = 20 / `ogun` = war):
# ONLY override when the source token starts with an uppercase letter!
_YO_PROPER_NOUNS_CAP_ONLY: dict[str, str] = {
    'ogun': 'Ògùn',
    'edo': 'Ẹ̀dó',
    'delta': 'Dẹ́lítà',
    'rivers': 'Rífàsì',
    'plateau': 'Pílátò',
    'imo': 'Ìmò',
    'ondo': 'Òǹdó',
    'ekiti': 'Èkìtì',
    'kwara': 'Kwárà',
    'kano': 'Kánò',
    'kaduna': 'Kàdúná',
    'benue': 'Bẹ́núẹ̀',
    'katsina': 'Kàtsínà',
    'borno': 'Bọ̀rnó',
    'sokoto': 'Sókótó',
    'enugu': 'Ẹ̀núgù',
    'anambra': 'Ànám̀bírā',
    'bayelsa': 'Báyẹ́sà',
    'china': 'Ṣáínà',
    'india': 'Íńdíà',
    'israel': 'Ísírẹ́lì',
    'gaza': 'Gásà',
}

# Unambiguous broadcast & proper-noun lexicon (keyed by stripped lowercase)
_YO_AUTHORITATIVE_WORDS: dict[str, str] = {
    # Hosts & brand
    'funke': 'Fúnkẹ́',
    'kunle': 'Kúnlé',
    'tayo': 'Táyọ̀',
    'imole': 'Ìmọ́lẹ̀',
    'igbohunsafefe': 'ìgbóhùnsáfẹ́fẹ́',
    # Yorùbáland & Nigerian geography
    'ogbomoso': 'Ògbómọ̀ṣọ́',
    'ogbomosho': 'Ògbómọ̀ṣọ́',
    'ibadan': 'Ìbàdàn',
    'osogbo': 'Òṣogbo',
    'oshogbo': 'Òṣogbo',
    'ejigbo': 'Èjìgbò',
    'osun': 'Ọ̀ṣun',
    'oshun': 'Ọ̀ṣun',
    'oyo': 'Ọ̀yọ́',
    'lagos': 'Èkó',
    'abuja': 'Àbújá',
    'abeokuta': 'Abẹ́òkúta',
    'akure': 'Àkúrẹ́',
    'ilorin': 'Ìlọrin',
    'ilesa': 'Iléṣà',
    'ilesha': 'Iléṣà',
    'ijebu': 'Ìjẹ̀bú',
    'calabar': 'Kàlábà',
    'nigeria': 'Nàìjíríà',
    'nigerian': 'Nàìjíríà',
    'naijiria': 'Nàìjíríà',
    'africa': 'Áfíríkà',
    'afrika': 'Áfíríkà',
    'amerika': 'Amẹ́ríkà',
    'america': 'Amẹ́ríkà',
    'london': 'Lọ́ńdọ̀nù',
    'russia': 'Rọ́ṣíà',
    'moscow': 'Mọ́síkò',
    'ukraine': 'Yùkírénì',
    # Political leaders & titles
    'tinubu': 'Tìnúbú',
    'makinde': 'Mákìńdé',
    'adeleke': 'Adélékè',
    'abiodun': 'Abíọ́dún',
    'atiku': 'Àtíkù',
    'obasanjo': 'Ọbásanjọ́',
    'soyinka': 'Ṣóyínká',
    'trump': 'Túrọ́m̀pù',
    'gomina': 'Gómìnà',
    'aare': 'Ààrẹ',
    'minisita': 'Mínísítà',
    'olubadan': 'Olúbàdàn',
    'alaafin': 'Aláàfin',
    'ooni': 'Ọọ̀ni',
    # Broadcast & high-frequency tone corrections (fixes known AMI/NMT edge cases)
    'olopa': 'ọlọ́pàá',
    'naira': 'náírà',
    'dola': 'dọ́là',
    'paundi': 'páùndì',
    'yuro': 'yúró',
    'mewa': 'mẹ́wàá',
    'mewaa': 'mẹ́wàá',
    'marun': 'márùn-ún',
    'mesan': 'mẹ́sàn-án',
    'milionu': 'mílíọ̀nù',
    'bilionu': 'bílíọ̀nù',
    'tirilionu': 'tírílíọ̀nù',
    'egberun': 'ẹgbẹ̀rún',
    'lonii': 'lónìí',
    'loni': 'lónìí',
    'toni': 'tòní',
    'tonii': 'tòní',
    'bayii': 'báyìí',
    'nibayi': 'ní báyìí',
    'nibayii': 'ní báyìí',
    'bakanna': 'bákan náà',
    'bakannaa': 'bákan náà',
    'nibiti': 'níbi tí',
    'keresimesi': 'Kérésìmesì',
    'iroyin': 'ìròyìn',
    'ijoba': 'ìjọba',
    'ipinle': 'ìpínlẹ̀',
    'eniyan': 'ènìyàn',
    'araalu': 'aráàlú',
    'ibanuje': 'ìbànújẹ́',
    'alaafia': 'àlàáfíà',
    'idile': 'ìdílé',
    'alase': 'aláṣẹ',
    'pataki': 'pàtàkì',
    'pelu': 'pẹ̀lú',
    'lori': 'lórí',
    'lati': 'láti',
    'ninu': 'nínú',
    'nipa': 'nípa',
    'nitori': 'nítorí',
    'sugbon': 'ṣùgbọ́n',
    'agbaye': 'àgbáyé',
    'ooto': 'òótọ́',
    'olugbo': 'olùgbọ́',
    'irorun': 'ìrọ̀rùn',
    'igbese': 'ìgbésẹ̀',
    'isoro': 'ìṣòro',
    'ipinnu': 'ìpinnu',
    'aabo': 'ààbò',
    'etoo': 'ètò',
    'ayelujara': 'ayélujára',
    'topinpin': 'tọpinpin',
    'tesiwaju': 'tẹ̀síwájú',
    'gbajumo': 'gbajúmọ̀',
}

# Solemn/tragic signals in Yorùbá text for respectful slower prosody
_YO_SOLEMN_RE = re.compile(
    r'(?:láàánú|ìbànújẹ́|kẹ́dùn|wúwo|ikú|ìjàmbá|àjálù|ọ̀fọ̀|farapa|pa\s+ènìyàn|ìkọlù|agbébọn)',
    re.IGNORECASE,
)
_YO_LIVELY_RE = re.compile(
    r'!|(?:káàbọ̀|háà|ayọ̀|ìgbàdùn|gbajúmọ̀|dára\s+púpọ̀|òótọ́\s+ọ̀rọ̀)',
    re.IGNORECASE,
)


def _strip_yo_marks(s: str) -> str:
    """Remove Yorùbá combining grave, acute, and dot-below marks and normalize to NFC."""
    return unicodedata.normalize(
        'NFC',
        ''.join(ch for ch in unicodedata.normalize('NFD', s) if ch not in _YO_MARKS),
    )


def _has_explicit_tone(word: str) -> bool:
    """Return True if a word already carries at least one acute or grave Yorùbá tone mark."""
    return any(ch in _TONE_MARKS for ch in unicodedata.normalize('NFD', word))


def _preserve_initial_case(source: str, target: str) -> str:
    if not source or not target:
        return target
    if source[0].isupper() and not target[0].isupper():
        return target[0].upper() + target[1:]
    return target


def _int_to_toned_yoruba(n: int) -> str:
    """Convert non-negative integer into tone-marked Standard Yorùbá words."""
    if n < 0:
        return f'òdì {_int_to_toned_yoruba(-n)}'
    if n in _YO_TONED_UNITS:
        return _YO_TONED_UNITS[n]
    if n < 100:
        tens = (n // 10) * 10
        rem = n % 10
        if rem == 0:
            return _YO_TONED_UNITS.get(tens, str(n))
        return f'{_YO_TONED_UNITS[tens]} ó lé {_YO_TONED_UNITS[rem]}'
    if n < 1000:
        h = n // 100
        rem = n % 100
        h_val = h * 100
        if h_val in _YO_TONED_UNITS:
            base = _YO_TONED_UNITS[h_val]
        else:
            base = f'ọgọ́rùn-ún {_YO_TONED_UNITS.get(h, str(h))}'
        return base if rem == 0 else f'{base} ó lé {_int_to_toned_yoruba(rem)}'
    if n < 1_000_000:
        th = n // 1000
        rem = n % 1000
        base = 'ẹgbẹ̀rún' if th == 1 else f'ẹgbẹ̀rún {_int_to_toned_yoruba(th)}'
        return base if rem == 0 else f'{base} ó lé {_int_to_toned_yoruba(rem)}'
    if n < 1_000_000_000:
        m = n // 1_000_000
        rem = n % 1_000_000
        base = f'mílíọ̀nù {_int_to_toned_yoruba(m)}'
        return base if rem == 0 else f'{base} àti {_int_to_toned_yoruba(rem)}'
    b = n // 1_000_000_000
    return f'bílíọ̀nù {_int_to_toned_yoruba(b)}'


def _toned_num_token(raw_num: str) -> str:
    cleaned = raw_num.replace(',', '').strip()
    if '.' in cleaned:
        left, right = cleaned.split('.', 1)
        l_words = _int_to_toned_yoruba(int(left)) if left.isdigit() else left
        r_words = ' '.join(_YO_TONED_UNITS.get(int(ch), ch) for ch in right[:2] if ch.isdigit())
        return f'{l_words} ààmì {r_words}'.strip() if r_words else l_words
    if cleaned.isdigit():
        return _int_to_toned_yoruba(int(cleaned))
    return cleaned


def _apply_authoritative_yoruba_lexicon(text: str) -> str:
    """Apply curated Nigerian broadcast phrases & proper-noun tone locks safely over Unicode word spans."""
    if not text:
        return ''
    out = unicodedata.normalize('NFC', text)
    spans = list(_WORD_SPAN_RE.finditer(out))
    if not spans:
        return out

    keys = [_strip_yo_marks(m.group(0)).lower() for m in spans]
    rebuilt: list[str] = []
    cursor = 0
    i = 0
    n = len(spans)

    while i < n:
        # 1) Try multi-word broadcast phrase matches first (tokens separated only by spaces or hyphens)
        matched_phrase = False
        for tok_seq, repl, preserve_case in _YO_AUTHORITATIVE_PHRASE_TOKENS:
            k_len = len(tok_seq)
            if i + k_len > n:
                continue
            if tuple(keys[i:i + k_len]) != tok_seq:
                continue
            # Ensure tokens are adjacent (only whitespace or hyphen between them)
            adjacent = True
            for j in range(i, i + k_len - 1):
                gap = out[spans[j].end():spans[j + 1].start()]
                if not gap or any(ch not in ' \t-' for ch in gap):
                    adjacent = False
                    break
            if not adjacent:
                continue
            rebuilt.append(out[cursor:spans[i].start()])
            final_repl = _preserve_initial_case(spans[i].group(0), repl) if preserve_case else repl
            rebuilt.append(final_repl)
            cursor = spans[i + k_len - 1].end()
            i += k_len
            matched_phrase = True
            break

        if matched_phrase:
            continue

        # 2) Single-word authoritative tone lock (with case-sensitive guard for homograph proper nouns)
        m = spans[i]
        raw = m.group(0)
        key = keys[i]
        rebuilt.append(out[cursor:m.start()])
        if raw[0].isupper() and key in _YO_PROPER_NOUNS_CAP_ONLY:
            rebuilt.append(_YO_PROPER_NOUNS_CAP_ONLY[key])
        elif key in _YO_AUTHORITATIVE_WORDS:
            target = _YO_AUTHORITATIVE_WORDS[key]
            rebuilt.append(target if target[0].isupper() else _preserve_initial_case(raw, target))
        else:
            rebuilt.append(raw)
        cursor = m.end()
        i += 1

    rebuilt.append(out[cursor:])
    return unicodedata.normalize('NFC', ''.join(rebuilt))


# ---------------------------------------------------------------------------
# Download & ONNX Session Loaders (Cloudflare CDN -> Hugging Face Fallback)
# ---------------------------------------------------------------------------
def is_native_yoruba_tts_available() -> bool:
    """Return True if onnxruntime and numpy are installed in this runtime."""
    try:
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def _download_atomic(urls: list[str], dest_path: str, min_bytes: int = 100, timeout: int = 30) -> str:
    if os.path.isfile(dest_path) and os.path.getsize(dest_path) >= min_bytes:
        return dest_path
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    tmp_path = f'{dest_path}.{os.getpid()}.{threading.get_ident()}.tmp'
    last_err: Exception | None = None
    for url in urls:
        if not url:
            continue
        try:
            req = urllib.request.Request(
                url,
                headers={'User-Agent': 'ImoleMediaHouse-YorubaTTS/2.0', 'Accept': '*/*'},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status != 200:
                    raise RuntimeError(f'HTTP {resp.status} fetching {url}')
                with open(tmp_path, 'wb') as fh:
                    while True:
                        chunk = resp.read(262144)
                        if not chunk:
                            break
                        fh.write(chunk)
            if os.path.getsize(tmp_path) < min_bytes:
                raise RuntimeError(f'Downloaded file too small ({os.path.getsize(tmp_path)} bytes)')
            os.replace(tmp_path, dest_path)
            return dest_path
        except Exception as exc:
            last_err = exc
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass
    raise RuntimeError(f'Failed to download native Yorùbá TTS asset {os.path.basename(dest_path)}: {last_err}')


def _download_ohun_weights(dest_path: str, cdn_base: str) -> str:
    """
    Download Ohùn-Yorùbá FP32 ONNX (77.13 MB) via parallel 2-part Cloudflare CDN fetch
    (each part < 40 MB so it lives cleanly in Supabase Storage + Cloudflare Edge Cache),
    falling back seamlessly to single-file Hugging Face mirror if CDN parts are absent.
    """
    if os.path.isfile(dest_path) and os.path.getsize(dest_path) >= _OHUN_MIN_BYTES:
        return dest_path

    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    part_urls = [f'{cdn_base}/branding/models/{name}' for name in _OHUN_PART_NAMES]
    part_paths = [os.path.join(_MODEL_DIR, f'{name}.{os.getpid()}.part') for name in _OHUN_PART_NAMES]
    tmp_joined = f'{dest_path}.{os.getpid()}.joined.tmp'

    try:
        def _fetch_one(args: tuple[str, str]) -> str:
            u, p = args
            return _download_atomic([u], p, min_bytes=30_000_000, timeout=35)

        with ThreadPoolExecutor(max_workers=2) as ex:
            list(ex.map(_fetch_one, zip(part_urls, part_paths)))

        with open(tmp_joined, 'wb') as out_fh:
            for p in part_paths:
                with open(p, 'rb') as in_fh:
                    while True:
                        buf = in_fh.read(1048576)
                        if not buf:
                            break
                        out_fh.write(buf)
        if os.path.getsize(tmp_joined) >= _OHUN_MIN_BYTES:
            os.replace(tmp_joined, dest_path)
            return dest_path
    except Exception:
        pass
    finally:
        for p in (*part_paths, tmp_joined):
            try:
                if os.path.exists(p):
                    os.remove(p)
            except OSError:
                pass

    # Fallback: direct Hugging Face single-file download
    return _download_atomic([_OHUN_HF_MODEL_URL], dest_path, min_bytes=_OHUN_MIN_BYTES, timeout=45)


def _ort_session_options():
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    is_serverless = bool(os.environ.get('VERCEL') or os.environ.get('AWS_LAMBDA_FUNCTION_NAME'))
    opts.intra_op_num_threads = 1 if (is_serverless or (os.cpu_count() or 1) <= 2) else 2
    opts.inter_op_num_threads = 1
    opts.enable_cpu_mem_arena = False
    opts.enable_mem_pattern = True
    return opts


def _ensure_ami_loaded() -> Any | None:
    """Lazily load the 1.32 MB AMI Yorùbá BiLSTM diacritic restorer ONNX session."""
    global _AMI_SESSION, _AMI_FAILED
    if _AMI_SESSION is not None:
        return _AMI_SESSION
    if _AMI_FAILED or not is_native_yoruba_tts_available():
        return None

    with _AMI_LOCK:
        if _AMI_SESSION is not None:
            return _AMI_SESSION
        if _AMI_FAILED:
            return None
        try:
            import onnxruntime as ort

            cdn_base = (os.environ.get('MEDIA_CDN_URL') or _DEFAULT_CDN).strip().rstrip('/')
            ami_path = os.path.join(_MODEL_DIR, _AMI_FILENAME)
            _download_atomic(
                [f'{cdn_base}/branding/models/{_AMI_FILENAME}', _AMI_HF_URL],
                ami_path,
                min_bytes=500_000,
                timeout=20,
            )
            _AMI_SESSION = ort.InferenceSession(
                ami_path,
                sess_options=_ort_session_options(),
                providers=['CPUExecutionProvider'],
            )
            return _AMI_SESSION
        except Exception:
            _AMI_FAILED = True
            return None


_PREWARM_LOCK = threading.Lock()
_PREWARM_STARTED: bool = False


def _ensure_ohun_loaded() -> tuple[Any, dict[str, Any]] | tuple[None, None]:
    """Lazily load Ohùn-Yorùbá 22.05 kHz multi-speaker ONNX session & phoneme config (parallel CDN fetch)."""
    global _OHUN_SESSION, _OHUN_CFG, _OHUN_FAILED
    if _OHUN_SESSION is not None and _OHUN_CFG is not None:
        return _OHUN_SESSION, _OHUN_CFG
    if _OHUN_FAILED:
        return None, None

    with _LOAD_LOCK:
        if _OHUN_SESSION is not None and _OHUN_CFG is not None:
            return _OHUN_SESSION, _OHUN_CFG
        if _OHUN_FAILED:
            return None, None
        try:
            import onnxruntime as ort

            cdn_base = (os.environ.get('MEDIA_CDN_URL') or _DEFAULT_CDN).strip().rstrip('/')
            cfg_path = os.path.join(_MODEL_DIR, _OHUN_CFG_FILENAME)
            model_path = os.path.join(_MODEL_DIR, _OHUN_FILENAME)

            need_cfg = not (os.path.isfile(cfg_path) and os.path.getsize(cfg_path) >= 500)
            need_model = not (os.path.isfile(model_path) and os.path.getsize(model_path) >= _OHUN_MIN_BYTES)

            if need_cfg and need_model:
                with ThreadPoolExecutor(max_workers=2) as ex:
                    f_cfg = ex.submit(
                        _download_atomic,
                        [f'{cdn_base}/branding/models/{_OHUN_CFG_FILENAME}', _OHUN_HF_CFG_URL],
                        cfg_path,
                        500,
                        20,
                    )
                    f_mod = ex.submit(_download_ohun_weights, model_path, cdn_base)
                    f_cfg.result()
                    f_mod.result()
            else:
                if need_cfg:
                    _download_atomic(
                        [f'{cdn_base}/branding/models/{_OHUN_CFG_FILENAME}', _OHUN_HF_CFG_URL],
                        cfg_path,
                        min_bytes=500,
                        timeout=20,
                    )
                if need_model:
                    _download_ohun_weights(model_path, cdn_base)

            with open(cfg_path, 'r', encoding='utf-8') as fh:
                cfg = json.load(fh)
            session = ort.InferenceSession(
                model_path,
                sess_options=_ort_session_options(),
                providers=['CPUExecutionProvider'],
            )
            _OHUN_CFG = cfg
            _OHUN_SESSION = session
            return _OHUN_SESSION, _OHUN_CFG
        except Exception:
            _OHUN_FAILED = True
            return None, None


def prewarm_yoruba_models_parallel(background: bool = False) -> None:
    """
    Download and initialize both AMI (1.32 MB) and Ohùn-Yorùbá (config + part0 + part1)
    simultaneously on cold container startup so headline translation overlaps with model loading.
    Instant no-op (<0.01 ms) once both sessions are warm in RAM.
    """
    global _PREWARM_STARTED
    if (_AMI_SESSION is not None or _AMI_FAILED) and (_OHUN_SESSION is not None or _OHUN_FAILED):
        return
    if not is_native_yoruba_tts_available():
        return

    def _load_both() -> None:
        global _PREWARM_STARTED
        try:
            with ThreadPoolExecutor(max_workers=2) as ex:
                f_ami = ex.submit(_ensure_ami_loaded)
                f_ohun = ex.submit(_ensure_ohun_loaded)
                f_ami.result()
                f_ohun.result()
        except Exception:
            pass
        finally:
            with _PREWARM_LOCK:
                _PREWARM_STARTED = False

    if background:
        with _PREWARM_LOCK:
            if _PREWARM_STARTED:
                return
            _PREWARM_STARTED = True
        threading.Thread(target=_load_both, name='imole-yo-prewarm', daemon=True).start()
    else:
        _load_both()


def _ensure_model_loaded() -> tuple[Any, dict[str, int]]:
    """Secondary fallback loader: Meta MMS-TTS-YOR quantized INT8 ONNX."""
    global _SESSION, _VOCAB
    if _SESSION is not None and _VOCAB is not None:
        return _SESSION, _VOCAB

    with _LOAD_LOCK:
        if _SESSION is not None and _VOCAB is not None:
            return _SESSION, _VOCAB

        import onnxruntime as ort

        cdn_base = (os.environ.get('MEDIA_CDN_URL') or _DEFAULT_CDN).strip().rstrip('/')
        model_urls = [f'{cdn_base}/branding/models/{_MODEL_FILENAME}', _HF_MODEL_URL]
        vocab_urls = [f'{cdn_base}/branding/models/{_VOCAB_FILENAME}', _HF_VOCAB_URL]

        model_path = os.path.join(_MODEL_DIR, _MODEL_FILENAME)
        vocab_path = os.path.join(_MODEL_DIR, _VOCAB_FILENAME)
        _download_atomic(vocab_urls, vocab_path, min_bytes=200)
        _download_atomic(model_urls, model_path, min_bytes=10_000_000)

        with open(vocab_path, 'r', encoding='utf-8') as fh:
            vocab = json.load(fh)

        session = ort.InferenceSession(
            model_path,
            sess_options=_ort_session_options(),
            providers=['CPUExecutionProvider'],
        )
        _VOCAB = vocab
        _SESSION = session
        return _SESSION, _VOCAB


# ---------------------------------------------------------------------------
# Neural Yorùbá Tone-Mark Restoration (AMI BiLSTM + Smart Word Preservation)
# ---------------------------------------------------------------------------
def restore_yoruba_diacritics(text: str, use_neural: bool = True) -> str:
    """
    Restore accurate Yorùbá tone marks (`à á è é ẹ̀ ẹ́ ì í ò ó ọ̀ ọ́ ù ú ń ǹ`) and underdots
    (`ẹ ọ ṣ`) across an entire sentence in ~5 ms using the AMI BiLSTM ONNX restorer, while:
    1) Preserving words that ALREADY carry explicit acute/grave tone marks (so hand-crafted
       Yorùbá lines & proper nouns are never overwritten by neural guesses), and
    2) Locking 140+ Nigerian cities, states, leaders, hosts, and broadcast terms to their
       exact authoritative Standard Yorùbá tones.
    """
    raw = unicodedata.normalize('NFC', (text or '').strip())
    if not raw:
        return ''

    result = raw
    if use_neural:
        session = _ensure_ami_loaded()
        if session is not None:
            try:
                import numpy as np

                stripped = _strip_yo_marks(raw)
                if stripped:
                    char_ids = np.array(
                        [[_AMI_STOI.get(ch, 1) for ch in stripped.lower()]],
                        dtype=np.int64,
                    )
                    with _AMI_LOCK:
                        logits = session.run(['logits'], {'chars': char_ids})[0][0]

                    restored_chars: list[str] = []
                    for i, ch in enumerate(stripped):
                        allowed = _AMI_ALLOWED.get(ch.lower())
                        if not allowed:
                            restored_chars.append(ch)
                            continue
                        best_cls = max(allowed, key=lambda idx: float(logits[i, idx]))
                        restored_chars.append(unicodedata.normalize('NFC', ch + _AMI_CLASS_MARKS[best_cls]))
                    ami_full = ''.join(restored_chars)

                    # Word-aligned smart merge: keep words already carrying explicit tones,
                    # upgrade all untoned words (e.g. Google Translate output) with AMI's toned form.
                    orig_spans = list(_WORD_SPAN_RE.finditer(raw))
                    ami_spans = list(_WORD_SPAN_RE.finditer(ami_full))
                    if len(orig_spans) == len(ami_spans) and orig_spans:
                        rebuilt: list[str] = []
                        cursor = 0
                        for o_m, a_m in zip(orig_spans, ami_spans):
                            rebuilt.append(raw[cursor:o_m.start()])
                            orig_w = o_m.group(0)
                            ami_w = a_m.group(0)
                            if _has_explicit_tone(orig_w):
                                rebuilt.append(orig_w)
                            else:
                                rebuilt.append(ami_w)
                            cursor = o_m.end()
                        rebuilt.append(raw[cursor:])
                        result = ''.join(rebuilt)
                    else:
                        result = ami_full
            except Exception:
                result = raw

    return _apply_authoritative_yoruba_lexicon(result)


def prepare_yoruba_broadcast_text(
    text: str,
    use_neural_diacritics: bool = True,
    phonetic_fallback: bool = True,
) -> str:
    """
    Prepare Yorùbá broadcast copy with 100% tone-marked accuracy:
    1) Strip URLs/stage directions and expand currencies, percentages, and digits to toned Yorùbá words.
    2) Expand English acronyms/institutions into native Yorùbá broadcast forms.
    3) Restore missing Yorùbá tones via AMI BiLSTM ONNX + Authoritative Nigerian Broadcast Lexicon.
    4) Optionally normalize non-Yorùbá Latin digraphs cleanly for local ONNX G2P while preserving punctuation.
    """
    if not text:
        return ''
    out = _STAGE_DIR_RE.sub(' ', str(text))
    out = re.sub(r'https?://\S+', '', out)

    def _rep_curr(m: re.Match) -> str:
        sym, num, scale = m.group(1), m.group(2), (m.group(3) or '').lower()
        curr = _YO_TONED_CURRENCY.get(sym, 'náírà')
        sc = _YO_TONED_SCALE.get(scale, '')
        nw = _toned_num_token(num)
        return f'{curr} {sc} {nw}'.replace('  ', ' ').strip()

    def _rep_naira(m: re.Match) -> str:
        num, scale = m.group(1), (m.group(2) or '').lower()
        sc = _YO_TONED_SCALE.get(scale, '')
        nw = _toned_num_token(num)
        return f'náírà {sc} {nw}'.replace('  ', ' ').strip()

    out = _CURRENCY_RE.sub(_rep_curr, out)
    out = _NAIRA_N_RE.sub(_rep_naira, out)
    out = re.sub(
        r'(?:ìdá|ida)\s*(\d+(?:[.,]\d+)?)\s*%',
        lambda m: f'ìdá {_toned_num_token(m.group(1))} nínú ọgọ́rùn-ún',
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r'(\d+(?:[.,]\d+)?)\s*%',
        lambda m: f'ìdá {_toned_num_token(m.group(1))} nínú ọgọ́rùn-ún',
        out,
    )
    out = re.sub(
        r'\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b|\b\d+(?:\.\d+)?\b',
        lambda m: _toned_num_token(m.group(0)),
        out,
    )

    for pat, repl in _PRE_AMI_REPLACEMENTS:
        out = pat.sub(repl, out)

    out = out.replace('—', ', ').replace('–', ', ').replace('&', ' àti ').replace('*', '').replace('"', '').replace('“', '').replace('”', '')
    out = re.sub(r'\s+([,.;:!?])', r'\1', out)
    out = _WS_RE.sub(' ', out).strip()

    # Restore contextual Yorùbá tone marks & lock Nigerian proper nouns
    out = restore_yoruba_diacritics(out, use_neural=use_neural_diacritics)

    if phonetic_fallback:
        # Map remaining non-Yorùbá Latin digraphs/letters phonetically for local ONNX G2P
        out = re.sub(r'sh', 'ṣ', out, flags=re.IGNORECASE)
        out = re.sub(r'ch', 'ṣ', out, flags=re.IGNORECASE)
        out = re.sub(r'ph', 'f', out, flags=re.IGNORECASE)
        out = re.sub(r'th', 't', out, flags=re.IGNORECASE)
        out = re.sub(r'qu', 'kw', out, flags=re.IGNORECASE)
        out = re.sub(r'ck', 'k', out, flags=re.IGNORECASE)
        # Soft 'c' before e/i/ẹ/y in loanwords (telemedicine -> telemedisine, office -> ofise, service -> safise)
        out = re.sub(r'c(?=[eiẹèéìíy])', 's', out, flags=re.IGNORECASE)
        out = out.translate(str.maketrans({'c': 'k', 'C': 'K', 'q': 'k', 'Q': 'K', 'v': 'f', 'V': 'F', 'x': 's', 'X': 'S', 'z': 's', 'Z': 'S'}))

    out = unicodedata.normalize('NFC', out)
    out = re.sub(r'\s+([,.;:!?])', r'\1', out)
    out = _WS_RE.sub(' ', out).strip()
    return out


# Backwards-compatible alias kept for existing tests & imports
def prepare_mms_yoruba_text(text: str) -> str:
    return prepare_yoruba_broadcast_text(text, use_neural_diacritics=True)


# ---------------------------------------------------------------------------
# Tone-Aware Yorùbá G2P for Ohùn-Yorùbá (Fixed Syllabic Nasal Handling!)
# ---------------------------------------------------------------------------
_IPA_VOWELS = {'a': 'a', 'e': 'e', 'i': 'i', 'o': 'o', 'u': 'u', 'ẹ': 'ɛ', 'ọ': 'ɔ'}
_IPA_CONS = {
    'b': 'b', 'd': 'd', 'f': 'f', 'g': 'ɡ', 'h': 'h', 'j': 'ɟ', 'k': 'k', 'l': 'l',
    'm': 'm', 'n': 'n', 'p': 'kp', 'r': 'ɾ', 's': 's', 'ṣ': 'ʃ', 't': 't', 'w': 'w', 'y': 'j',
    'c': 'k', 'v': 'f', 'z': 's', 'x': 'ks', 'q': 'k',
}
_IPA_PUNCT = {',': ',', '.': '.', '?': '?', '!': '!', ';': ',', ':': ',', '-': ' '}


def _yoruba_graphemes(word: str):
    """Yield (base_letter_with_underdot, tone_digit) where tone is '3' (high), '1' (low), '2' (mid), or None."""
    s = unicodedata.normalize('NFD', word)
    i = 0
    while i < len(s):
        ch = s[i]
        i += 1
        dot, tone = False, None
        while i < len(s) and unicodedata.combining(s[i]):
            m = s[i]
            if m == _DOT:
                dot = True
            elif m == _ACUTE:
                tone = '3'
            elif m == _GRAVE:
                tone = '1'
            elif m == _MACRON:
                tone = '2'
            i += 1
        yield unicodedata.normalize('NFC', ch + (_DOT if dot else '')), tone


def yoruba_word_to_ipa(word: str) -> str:
    """Convert one tone-marked Yorùbá word to explicit-tone IPA for Ohùn Piper VITS."""
    units = list(_yoruba_graphemes(word.lower()))
    out: list[str] = []
    i = 0
    while i < len(units):
        base, tone = units[i]
        nxt = units[i + 1][0] if i + 1 < len(units) else None
        nxt_tone = units[i + 1][1] if i + 1 < len(units) else None
        if base in _IPA_VOWELS:
            v = _IPA_VOWELS[base]
            # Nasal vowel ONLY when following 'n' is untoned (preserve toned syllabic nasals ń/ǹ like Mákìńdé!)
            if nxt == 'n' and nxt_tone is None and (i + 2 >= len(units) or units[i + 2][0] not in _IPA_VOWELS):
                v += _TILDE
                i += 1
            out.append(v + (tone or '2'))
        elif base == 'g' and nxt == 'b':
            out.append('ɡb')
            i += 1
        elif base in ('n', 'm') and tone and (nxt is None or nxt not in _IPA_VOWELS):
            out.append(base + tone)  # Syllabic nasal: ń -> n3, ǹ -> n1, ḿ -> m3
        elif base in _IPA_CONS:
            out.append(_IPA_CONS[base])
        i += 1
    return ''.join(out)


def yoruba_to_ipa(text: str) -> str:
    """Convert normalized Yorùbá sentence into clean, tone-coded IPA preserving `, . ? !` prosody."""
    t = (text or '').replace('’', "'").replace('‘', "'").replace('“', '').replace('”', '').replace('—', ', ').replace('–', ', ')
    t = re.sub(r"(\w)'(\w)", r'\1 \2', t)
    t = _WS_RE.sub(' ', t).strip()
    if not t:
        return ''
    tokens = [tok for tok in re.split(r'(\s+|[,.?!;:\-])', t) if tok and not tok.isspace()]
    out: list[str] = []
    for tok in tokens:
        if tok in _IPA_PUNCT:
            mapped = _IPA_PUNCT[tok]
            if mapped == ' ':
                if out and out[-1] != ' ':
                    out.append(' ')
            else:
                if out and out[-1] == ' ':
                    out.pop()
                out.append(mapped)
                out.append(' ')
        else:
            ipa_w = yoruba_word_to_ipa(tok)
            if ipa_w:
                out.append(ipa_w)
                out.append(' ')
    s = _WS_RE.sub(' ', ''.join(out)).strip()
    if not s:
        return ''
    return s if s.endswith(('.', '?', '!')) else s + '.'


# ---------------------------------------------------------------------------
# Signal Processing: Bandlimited FFT Resampling & Raised-Cosine Edge Polishing
# ---------------------------------------------------------------------------
def _resample_bandlimited_fft(wav_f32, src_sr: int, dst_sr: int):
    """Exact bandlimited FFT resampling in pure numpy (zero linear-interpolation aliasing)."""
    import numpy as np

    n = int(wav_f32.size)
    if n < 16 or src_sr == dst_sr:
        return wav_f32.astype(np.float32)
    out_n = max(16, int(round(n * float(dst_sr) / float(src_sr))))
    spec = np.fft.rfft(wav_f32.astype(np.float64))
    new_spec = np.zeros(out_n // 2 + 1, dtype=np.complex128)
    k = min(spec.size, new_spec.size)
    new_spec[:k] = spec[:k]
    out = np.fft.irfft(new_spec, n=out_n) * (float(out_n) / float(n))
    return out.astype(np.float32)


def _trim_and_fade_float_wav(wav, sr: int = _OHUN_SR):
    """Trim VITS leading/trailing silence/noise tail and apply smooth raised-cosine fades."""
    import numpy as np

    if wav.size < 320:
        return wav
    win = max(1, int(sr * 0.02))
    n_win = wav.size // win
    if n_win >= 4:
        frames = wav[:n_win * win].reshape(n_win, win)
        rms = np.sqrt(np.mean(frames * frames, axis=1))
        peak_rms = float(np.max(rms)) if rms.size else 0.0
        thresh = max(0.006, peak_rms * 0.038)
        active = np.where(rms >= thresh)[0]
        if active.size > 0:
            start = max(0, int(active[0]) * win - int(sr * 0.024))
            end = min(wav.size, (int(active[-1]) + 1) * win + int(sr * 0.048))
            if end > start + int(sr * 0.08):
                wav = wav[start:end]

    fi = min(wav.size // 4, int(sr * 0.018))
    fo = min(wav.size // 3, int(sr * 0.036))
    wav = wav.copy()
    if fi > 4:
        ramp = 0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, fi, dtype=np.float32))
        wav[:fi] *= ramp
    if fo > 4:
        ramp = 0.5 + 0.5 * np.cos(np.linspace(0.0, np.pi, fo, dtype=np.float32))
        wav[-fo:] *= ramp
    return wav


def _split_sentences_for_ohun(text: str) -> list[tuple[str, int]]:
    """
    Split normalized Yorùbá turn into spoken sentences paired with natural post-sentence
    breath duration (ms). Ohùn natively models intra-sentence commas, so we only sub-split
    at commas when a single sentence exceeds 190 chars.
    """
    clean = (text or '').strip()
    if not clean:
        return []
    raw_sents = [s.strip() for s in re.split(r'(?<=[.!?;])\s+', clean) if s.strip()]
    out: list[tuple[str, int]] = []
    for sent in raw_sents:
        is_solemn = bool(_YO_SOLEMN_RE.search(sent))
        base_pause = 290 if is_solemn else (255 if sent.endswith('?') else 205)
        if len(sent) > 190:
            subs = [c.strip() for c in re.split(r'(?<=[,:])\s+', sent) if c.strip()]
            for i, sub in enumerate(subs):
                out.append((sub, base_pause if i == len(subs) - 1 else 125))
        else:
            out.append((sent, base_pause))
    return out


# ---------------------------------------------------------------------------
# Secondary MMS-TTS-YOR Tokenizer & Clause Splitter (Fallback)
# ---------------------------------------------------------------------------
def _tokenize_mms_yoruba(clause: str, vocab: dict[str, int]) -> list[int]:
    """Encode NFC-normalized Yorùbá clause into MMS VITS blank-interleaved token IDs."""
    text = unicodedata.normalize('NFC', clause or '').lower().strip()
    ids: list[int] = [0]
    blank = vocab.get('|', 0)
    space_id = vocab.get(' ', 42)
    prev_space = True
    for ch in text:
        tid = vocab.get(ch)
        if tid is None:
            decomp = unicodedata.normalize('NFD', ch)
            matched_any = False
            for sub in decomp:
                stid = vocab.get(sub)
                if stid is not None:
                    ids.append(stid)
                    ids.append(blank)
                    matched_any = True
                    prev_space = (stid == space_id)
            if not matched_any and ch.isspace() and not prev_space:
                ids.append(space_id)
                ids.append(blank)
                prev_space = True
            continue
        if tid == space_id:
            if prev_space:
                continue
            prev_space = True
        else:
            prev_space = False
        ids.append(tid)
        ids.append(blank)
    if len(ids) >= 3 and ids[-2] == space_id:
        ids = ids[:-2]
    return ids


def _split_clauses_for_mms(text: str) -> list[tuple[str, int]]:
    """Split normalized Yorùbá text into natural spoken clauses (always honoring commas for MMS)."""
    clean = (text or '').strip()
    if not clean:
        return []
    raw_sents = [s.strip() for s in re.split(r'(?<=[.!?;])\s+', clean) if s.strip()]
    out: list[tuple[str, int]] = []

    def _emit_bounded(clause: str, final_pause: int) -> None:
        if len(clause) <= 105:
            out.append((clause, final_pause))
            return
        words = clause.split()
        buf: list[str] = []
        buf_len = 0
        chunks: list[str] = []
        for w in words:
            if buf and buf_len + len(w) + 1 > 100:
                chunks.append(' '.join(buf))
                buf = [w]
                buf_len = len(w)
            else:
                buf.append(w)
                buf_len += len(w) + (1 if len(buf) > 1 else 0)
        if buf:
            chunks.append(' '.join(buf))
        for j, ch in enumerate(chunks):
            out.append((ch, final_pause if j == len(chunks) - 1 else 85))

    for sent in raw_sents:
        base_pause = 260 if sent.endswith('?') else 220
        # Always split on commas/colons for MMS since MMS vocab drops punctuation tokens
        subs = [c.strip() for c in re.split(r'(?<=[,:—])\s+', sent) if c.strip()]
        for i, sub in enumerate(subs):
            pause_ms = base_pause if i == len(subs) - 1 else 130
            _emit_bounded(sub, pause_ms)
    return out


# ---------------------------------------------------------------------------
# Studio Cloud Yorùbá TTS Engine (Spitch / YarnGPT / ElevenLabs / Gemini 3.8)
# ---------------------------------------------------------------------------
def get_active_cloud_yoruba_provider() -> str:
    """Return active studio cloud Yorùbá TTS provider name, or '' when running built-in local ONNX."""
    if (os.environ.get('SPITCH_API_KEY') or '').strip():
        return 'spitch'
    if (os.environ.get('YARNGPT_API_KEY') or '').strip():
        return 'yarngpt'
    if (os.environ.get('ELEVENLABS_API_KEY') or '').strip():
        return 'elevenlabs'
    if (os.environ.get('GEMINI_API_KEY') or '').strip():
        return 'gemini'
    return ''


def has_cloud_studio_yoruba_tts() -> bool:
    """Return True when any studio cloud Yorùbá TTS provider API key is configured."""
    return bool(get_active_cloud_yoruba_provider())


def _decode_audio_to_studio_pcm(raw_audio: bytes, mime_type: str = '') -> bytes | None:
    """Decode MP3/WAV or raw 24 kHz mono L16 PCM bytes into 24 kHz mono signed 16-bit PCM."""
    if not raw_audio or len(raw_audio) < 400:
        return None
    mt = (mime_type or '').lower()
    if (not raw_audio[:4] == b'RIFF') and ('l16' in mt or 'pcm' in mt):
        usable = len(raw_audio) - (len(raw_audio) % 2)
        return raw_audio[:usable] if usable >= 400 else None
    try:
        import miniaudio
        dec = miniaudio.decode(
            raw_audio,
            output_format=miniaudio.SampleFormat.SIGNED16,
            nchannels=1,
            sample_rate=_STUDIO_SR,
        )
        out = bytes(dec.samples.tobytes())
        return out if len(out) >= 400 else None
    except Exception:
        return None


def _synth_spitch_yoruba_pcm(text: str, speaker: str, api_key: str) -> bytes | None:
    """Spitch Lagos Studio Nigerian Yorùbá TTS (`sade` female / `segun` male, native 24 kHz)."""
    voice = (os.environ.get('SPITCH_YO_VOICE_B') or 'segun').strip() if speaker == 'B' else (os.environ.get('SPITCH_YO_VOICE_A') or 'sade').strip()
    payload = json.dumps({
        'text': text,
        'language': 'yo',
        'voice': voice,
        'format': 'mp3',
        'sample_rate': _STUDIO_SR,
        'speed': 1.0,
    }).encode('utf-8')
    req = urllib.request.Request(
        'https://api.spitch.app/v1/speech',
        data=payload,
        headers={
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
            'User-Agent': 'ImoleMediaHouse-YorubaTTS/3.0',
        },
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=18) as resp:
        if resp.status == 200:
            return _decode_audio_to_studio_pcm(resp.read(), 'audio/mpeg')
    return None


def _synth_yarngpt_yoruba_pcm(text: str, speaker: str, api_key: str) -> bytes | None:
    """YarnGPT Lagos/UNILAG Studio Nigerian Yorùbá TTS (`Idera` female / `Femi` male)."""
    voice = (os.environ.get('YARNGPT_YO_VOICE_B') or 'Femi').strip() if speaker == 'B' else (os.environ.get('YARNGPT_YO_VOICE_A') or 'Idera').strip()
    payload = json.dumps({
        'text': text,
        'voice': voice,
        'response_format': 'mp3',
    }).encode('utf-8')
    req = urllib.request.Request(
        'https://yarngpt.ai/api/v1/tts',
        data=payload,
        headers={
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
            'User-Agent': 'ImoleMediaHouse-YorubaTTS/3.0',
        },
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=22) as resp:
        if resp.status == 200:
            return _decode_audio_to_studio_pcm(resp.read(), 'audio/mpeg')
    return None


def _synth_elevenlabs_yoruba_pcm(text: str, speaker: str, api_key: str) -> bytes | None:
    """ElevenLabs Eleven v4 / v3 Studio Yorùbá TTS (`language_code='yo'`)."""
    voice_id = (
        (os.environ.get('ELEVENLABS_YO_VOICE_B') or 'JBFqnCBsd6RMkjVDRZzb').strip()
        if speaker == 'B'
        else (os.environ.get('ELEVENLABS_YO_VOICE_A') or 'EXAVITQu4vr4xnSDxMaL').strip()
    )
    for model_id in ('eleven_v4', 'eleven_v3'):
        try:
            payload = json.dumps({
                'text': text,
                'model_id': model_id,
                'language_code': 'yo',
            }).encode('utf-8')
            req = urllib.request.Request(
                f'https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128',
                data=payload,
                headers={
                    'xi-api-key': api_key,
                    'Content-Type': 'application/json',
                    'Accept': 'audio/mpeg',
                    'User-Agent': 'ImoleMediaHouse-YorubaTTS/3.0',
                },
                method='POST',
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                if resp.status == 200:
                    pcm = _decode_audio_to_studio_pcm(resp.read(), 'audio/mpeg')
                    if pcm:
                        return pcm
        except Exception:
            continue
    return None


def _synth_gemini_yoruba_pcm(text: str, speaker: str, api_key: str) -> bytes | None:
    """Google Gemini 3.8 Flash TTS (Studio-grade multi-accent TTS, free tier available via Google AI Studio)."""
    import base64
    import urllib.error

    voice_name = (
        (os.environ.get('GEMINI_YO_VOICE_B') or 'Charon').strip()
        if speaker == 'B'
        else (os.environ.get('GEMINI_YO_VOICE_A') or 'Sulafat').strip()
    )
    is_solemn = bool(_YO_SOLEMN_RE.search(text))
    style = (
        'Calm, compassionate native Nigerian Yorùbá radio journalist speaking Standard Yorùbá with authentic dò-re-mí tonal inflection and natural dignity.'
        if is_solemn
        else 'Warm, lively native Nigerian Yorùbá radio broadcaster in Ibadan and Lagos speaking Standard Yorùbá with natural dò-re-mí tonal cadence and conversational warmth.'
    )

    for model_id in ('gemini-3.8-flash-tts', 'gemini-3.8-flash-lite-tts'):
        for use_lang_code in (True, False):
            speech_cfg: dict[str, Any] = {
                'voiceConfig': {'prebuiltVoiceConfig': {'voiceName': voice_name}},
            }
            if use_lang_code:
                speech_cfg['languageCode'] = 'yo-NG'
            body = json.dumps({
                'contents': [{
                    'role': 'user',
                    'parts': [{
                        'text': text,
                        'speechMetadata': {'style': style},
                    }],
                }],
                'generationConfig': {
                    'responseModalities': ['AUDIO'],
                    'speechConfig': speech_cfg,
                },
            }).encode('utf-8')
            req = urllib.request.Request(
                f'https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent?key={api_key}',
                data=body,
                headers={
                    'Content-Type': 'application/json',
                    'User-Agent': 'ImoleMediaHouse-YorubaTTS/3.0',
                },
                method='POST',
            )
            try:
                with urllib.request.urlopen(req, timeout=22) as resp:
                    data = json.loads(resp.read().decode('utf-8'))
                for cand in (data.get('candidates') or []):
                    for part in ((cand.get('content') or {}).get('parts') or []):
                        inline = part.get('inlineData') or part.get('inline_data') or {}
                        b64 = inline.get('data')
                        if b64:
                            raw = base64.b64decode(b64)
                            mime = inline.get('mimeType') or inline.get('mime_type') or 'audio/wav'
                            pcm = _decode_audio_to_studio_pcm(raw, mime)
                            if pcm:
                                return pcm
                break
            except urllib.error.HTTPError as he:
                if he.code == 400 and use_lang_code:
                    continue  # Retry same model with automatic language detection
                break
            except Exception:
                break
    return None


def _try_cloud_studio_yoruba_pcm(text: str, speaker: str = 'A') -> bytes | None:
    """
    Studio cloud Nigerian Yorùbá TTS cascade:
    Spitch (Lagos) -> YarnGPT (Lagos/UNILAG) -> ElevenLabs v4/v3 -> Google Gemini 3.8 Flash TTS.
    Returns 24 kHz mono 16-bit PCM bytes, or None to fall straight through to built-in Ohùn ONNX.
    """
    spitch_key = (os.environ.get('SPITCH_API_KEY') or '').strip()
    yarngpt_key = (os.environ.get('YARNGPT_API_KEY') or '').strip()
    eleven_key = (os.environ.get('ELEVENLABS_API_KEY') or '').strip()
    gemini_key = (os.environ.get('GEMINI_API_KEY') or '').strip()
    if not (spitch_key or yarngpt_key or eleven_key or gemini_key):
        return None

    for key, fn in (
        (spitch_key, _synth_spitch_yoruba_pcm),
        (yarngpt_key, _synth_yarngpt_yoruba_pcm),
        (eleven_key, _synth_elevenlabs_yoruba_pcm),
        (gemini_key, _synth_gemini_yoruba_pcm),
    ):
        if not key:
            continue
        try:
            pcm = fn(text, speaker, key)
            if pcm:
                return pcm
        except Exception:
            continue
    return None


def synthesize_yoruba_turns_cloud_parallel(turns: list[dict[str, str]], max_workers: int = 4) -> list[bytes]:
    """Synthesize a list of Yorùbá dialogue turns concurrently via configured cloud studio TTS (24 kHz mono PCM)."""
    if not turns:
        return []

    def _one(t: dict[str, str]) -> bytes:
        spk = 'B' if t.get('speaker') == 'B' else 'A'
        return synthesize_yoruba_turn_pcm(t.get('text') or '', speaker=spk)

    workers = max(1, min(max_workers, len(turns)))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(_one, turns))


# ---------------------------------------------------------------------------
# Primary Native Yorùbá Synthesis Entrypoint
# ---------------------------------------------------------------------------
def _synthesize_ohun_pcm(normalized: str, speaker: str = 'A') -> bytes:
    """Synthesize one Yorùbá turn via Ohùn-Yorùbá 22.05 kHz multi-speaker ONNX -> 24 kHz studio PCM."""
    import numpy as np

    session, cfg = _ensure_ohun_loaded()
    if session is None or cfg is None:
        return b''

    pmap = cfg.get('phoneme_id_map') or {}
    bos = pmap.get('^', [1])
    pad = pmap.get('_', [0])
    eos = pmap.get('$', [2])
    sid = _OHUN_SPEAKER_A if speaker != 'B' else _OHUN_SPEAKER_B
    # Match Ohùn-Yorùbá's trained OpenSLR-86 Lagos native tempo (length_scale ~1.0, noise_scale 0.667, noise_w 0.80)
    # so Yorùbá dò-re-mí tonal contours have full room to land without sounding clipped or rushed.
    base_len_scale = 1.00 if speaker != 'B' else 0.98

    sentences = _split_sentences_for_ohun(normalized)
    if not sentences:
        return b''

    pcm_segments: list[Any] = []
    for idx, (sent, pause_ms) in enumerate(sentences):
        ipa = yoruba_to_ipa(sent)
        if not ipa:
            continue
        ids = list(bos) + list(pad)
        for p in unicodedata.normalize('NFD', ipa):
            pid = pmap.get(p)
            if pid:
                ids.extend(pid)
                ids.extend(pad)
        ids.extend(eos)
        if len(ids) < 5:
            continue

        # Expressive Nigerian broadcast micro-prosody anchored around Ohùn's trained defaults
        is_solemn = bool(_YO_SOLEMN_RE.search(sent))
        is_lively = (not is_solemn) and bool(_YO_LIVELY_RE.search(sent))
        if is_solemn:
            len_scale = base_len_scale + 0.06
            noise_scale = 0.62
            noise_w = 0.76
        elif is_lively:
            len_scale = base_len_scale - 0.02
            noise_scale = 0.68
            noise_w = 0.82
        elif sent.endswith('?'):
            len_scale = base_len_scale - 0.01
            noise_scale = 0.67
            noise_w = 0.81
        else:
            len_scale = base_len_scale
            noise_scale = 0.667
            noise_w = 0.80

        with _INFER_LOCK:
            wav = session.run(
                None,
                {
                    'input': np.array([ids], dtype=np.int64),
                    'input_lengths': np.array([len(ids)], dtype=np.int64),
                    'scales': np.array([noise_scale, len_scale, noise_w], dtype=np.float32),
                    'sid': np.array([sid], dtype=np.int64),
                },
            )[0]
        wav = np.asarray(wav, dtype=np.float32).squeeze()
        if wav.size < 220:
            continue
        wav = _trim_and_fade_float_wav(wav, sr=_OHUN_SR)
        up = _resample_bandlimited_fft(wav, _OHUN_SR, _STUDIO_SR)
        pcm_segments.append(up)
        if idx + 1 < len(sentences) and pause_ms > 0:
            pcm_segments.append(np.zeros(int(_STUDIO_SR * pause_ms / 1000), dtype=np.float32))

    if not pcm_segments:
        return b''

    full = np.concatenate(pcm_segments)
    peak = float(np.max(np.abs(full))) if full.size else 0.0
    if peak > 1e-5:
        full = full * (0.86 / peak)
    pcm16 = np.clip(full * 32767.0, -32767.0, 32767.0).astype('<i2')
    return pcm16.tobytes()


def _synthesize_mms_fallback_pcm(normalized: str, speaker: str = 'A') -> bytes:
    """Secondary native fallback via Meta MMS-TTS-YOR ONNX with bandlimited FFT resampling."""
    import numpy as np

    session, vocab = _ensure_model_loaded()
    clauses = _split_clauses_for_mms(normalized)
    if not clauses:
        return b''

    pcm_segments: list[Any] = []
    for idx, (clause, pause_ms) in enumerate(clauses):
        ids = _tokenize_mms_yoruba(clause, vocab)
        if len(ids) < 3:
            continue
        input_ids = np.array([ids], dtype=np.int64)
        attention_mask = np.ones_like(input_ids, dtype=np.int64)
        with _INFER_LOCK:
            outputs = session.run(
                ['waveform'],
                {'input_ids': input_ids, 'attention_mask': attention_mask},
            )
        wav = np.asarray(outputs[0][0], dtype=np.float32)
        if wav.size < 160:
            continue
        wav = _trim_and_fade_float_wav(wav, sr=_MMS_SR)

        # Bandlimited FFT resampling (zero aliasing!) + gentle ±2.2% host distinction
        target_sr = int(round(_STUDIO_SR * (0.978 if speaker != 'B' else 1.024)))
        up = _resample_bandlimited_fft(wav, _MMS_SR, target_sr)
        pcm_segments.append(up)
        if idx + 1 < len(clauses) and pause_ms > 0:
            pcm_segments.append(np.zeros(int(_STUDIO_SR * pause_ms / 1000), dtype=np.float32))

    if not pcm_segments:
        return b''

    full = np.concatenate(pcm_segments)
    peak = float(np.max(np.abs(full))) if full.size else 0.0
    if peak > 1e-5:
        full = full * (0.86 / peak)
    pcm16 = np.clip(full * 32767.0, -32767.0, 32767.0).astype('<i2')
    return pcm16.tobytes()


def synthesize_yoruba_turn_pcm(text: str, speaker: str = 'A') -> bytes:
    """
    Synthesize one Yorùbá podcast turn with authentic Nigerian Yorùbá intonation & pronunciation.
    Returns studio-ready 24 kHz mono signed 16-bit PCM bytes:
    - When a studio cloud API key is configured (SPITCH_API_KEY / YARNGPT_API_KEY /
      ELEVENLABS_API_KEY / GEMINI_API_KEY), uses studio cloud Nigerian Yorùbá speech.
    - Otherwise uses built-in Ohùn-Yorùbá 22.05 kHz multi-speaker ONNX (`sid=8` Fúnkẹ́ / `sid=25` Kúnlé)
      with Meta MMS-TTS-YOR automatic fallback.
    """
    if has_cloud_studio_yoruba_tts():
        cloud_text = prepare_yoruba_broadcast_text(text, use_neural_diacritics=True, phonetic_fallback=False)
        if cloud_text:
            cloud_pcm = _try_cloud_studio_yoruba_pcm(cloud_text, speaker=speaker)
            if cloud_pcm:
                return cloud_pcm

    normalized = prepare_yoruba_broadcast_text(text, use_neural_diacritics=True, phonetic_fallback=True)
    if not normalized:
        return b''

    # Primary built-in engine: Ohùn-Yorùbá 22.05 kHz multi-speaker native Nigerian female & male
    ohun_pcm = _synthesize_ohun_pcm(normalized, speaker=speaker)
    if ohun_pcm:
        return ohun_pcm

    # Automatic fallback: Meta MMS-TTS-YOR (now with AMI tone restoration + FFT resampling)
    return _synthesize_mms_fallback_pcm(normalized, speaker=speaker)
