"""Imole Media House — Persistent Cached Yorùbá Translation Overlay for All Yorùbá Website Mode."""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

from app.extensions import db
from app.models.translation import ArticleTranslation
from app.utils.i18n import normalize_site_language_mode

logger = logging.getLogger(__name__)


class TranslatedArticleProxy:
    """Read-only proxy over an Article ORM object serving its cached Yorùbá or English translation.

    Guarantees that SQLAlchemy never flushes translated fields back over the original `articles` row.
    """

    def __init__(self, article, translation: ArticleTranslation):
        object.__setattr__(self, '_article', article)
        object.__setattr__(self, '_translation', translation)

    def __getattr__(self, name: str):
        return getattr(object.__getattribute__(self, '_article'), name)

    @property
    def language(self) -> str:
        tr = object.__getattribute__(self, '_translation')
        return (getattr(tr, 'language', None) or 'yo').lower()

    @property
    def is_yoruba(self) -> bool:
        return self.language == 'yo'

    @property
    def is_translated_overlay(self) -> bool:
        return True

    @property
    def title(self) -> str:
        tr = object.__getattribute__(self, '_translation')
        art = object.__getattribute__(self, '_article')
        return (tr.title or '').strip() or art.title

    @property
    def display_title(self) -> str:
        from app.utils.story_quality import strip_wire_headline_prefix
        return strip_wire_headline_prefix(self.title)

    @property
    def subtitle(self) -> str:
        tr = object.__getattribute__(self, '_translation')
        art = object.__getattribute__(self, '_article')
        return (tr.subtitle or '').strip() or (art.subtitle or '')

    @property
    def display_subtitle(self) -> str:
        from app.utils.story_quality import scrub_editorial_paragraph
        return scrub_editorial_paragraph(self.subtitle or '')

    @property
    def featured_image_alt(self) -> str:
        return self.display_title

    @property
    def ai_summary(self) -> str:
        tr = object.__getattribute__(self, '_translation')
        art = object.__getattribute__(self, '_article')
        return (tr.ai_summary or '').strip() or (art.ai_summary or '')

    @property
    def ai_bullets(self) -> list:
        tr = object.__getattribute__(self, '_translation')
        art = object.__getattribute__(self, '_article')
        return list(tr.ai_bullets) if tr.ai_bullets else list(art.ai_bullets or [])

    @property
    def content_blocks(self) -> list:
        tr = object.__getattribute__(self, '_translation')
        art = object.__getattribute__(self, '_article')
        if tr.content_blocks:
            return list(tr.content_blocks)
        return list(art.content_blocks or [])

    @property
    def public_content_blocks(self) -> list:
        from app.utils.story_quality import public_story_blocks
        return list(public_story_blocks(self.content_blocks))

    @property
    def clean_at_a_glance(self) -> dict:
        from app.utils.story_quality import build_clean_at_a_glance
        return build_clean_at_a_glance(
            headline=self.title,
            subtitle=self.subtitle,
            raw_summary=self.ai_summary,
            raw_bullets=self.ai_bullets,
            blocks=self.public_content_blocks,
        )

    def get_excerpt(self, length: int = 160) -> str:
        from app.utils.story_quality import scrub_editorial_paragraph

        def shorten(value: str) -> str:
            value = re.sub(r'\s+', ' ', (value or '').strip())
            if len(value) <= length:
                return value
            cut = value[:max(0, length - 1)].rsplit(' ', 1)[0].rstrip('.,;:')
            return (cut or value[:max(0, length - 1)]) + '…'

        if self.ai_summary:
            clean_sum = scrub_editorial_paragraph(self.ai_summary)
            if clean_sum:
                return shorten(clean_sum)
        tr = object.__getattribute__(self, '_translation')
        if tr.content_blocks:
            text_parts = [
                str(b.get('content') or '')
                for b in tr.content_blocks
                if isinstance(b, dict) and b.get('type') == 'paragraph' and b.get('content')
            ]
            if text_parts:
                plain = re.sub(r'<[^>]+>', ' ', ' '.join(text_parts))
                plain = scrub_editorial_paragraph(plain)
                if plain:
                    return shorten(plain)
        return shorten(self.display_subtitle or self.title)

    def get_reading_time(self) -> str:
        art = object.__getattribute__(self, '_article')
        raw = art.get_reading_time()
        if not self.is_yoruba:
            return str(raw or '2 min read')
        m = re.search(r'(\d+)', str(raw or ''))
        mins = int(m.group(1)) if m else 2
        return f'Ìṣẹ́jú {mins}'


def _merge_translated_blocks(original_blocks: list, translated_blocks: list) -> list:
    """Keep all non-text media/video/image blocks from the original article while swapping text blocks."""
    orig = list(original_blocks or [])
    trans = [b for b in (translated_blocks or []) if isinstance(b, dict)]
    if not trans:
        return orig

    # Extract translated text sequence (paragraphs, headings, quotes)
    trans_text_iter = iter([
        b for b in trans
        if b.get('type') in ('paragraph', 'heading', 'quote', 'list') and (b.get('content') or b.get('items'))
    ])
    merged = []
    used_any = False
    for blk in orig:
        if not isinstance(blk, dict):
            continue
        btype = blk.get('type')
        if btype in ('image', 'video', 'embed', 'divider'):
            merged.append(dict(blk))
        elif btype in ('paragraph', 'heading', 'quote', 'list'):
            nxt = next(trans_text_iter, None)
            if nxt is not None:
                merged.append(dict(nxt))
                used_any = True
            else:
                merged.append(dict(blk))
        else:
            merged.append(dict(blk))
    # Append any remaining translated blocks if LLM produced extra paragraphs
    for rem in trans_text_iter:
        merged.append(dict(rem))
        used_any = True
    return merged if used_any else trans


def _translate_nmt_yo_to_en(text: str, timeout: int = 8) -> str:
    """Translate a Yorùbá text block into clear editorial English using fast Google NMT with MyMemory fallback."""
    import json
    import urllib.parse
    import urllib.request

    clean = (text or '').strip()
    if not clean:
        return ''
    try:
        qs = urllib.parse.urlencode({'client': 'gtx', 'sl': 'yo', 'tl': 'en', 'dt': 't', 'q': clean[:1200]})
        req = urllib.request.Request(
            f'https://translate.googleapis.com/translate_a/single?{qs}',
            headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            arr = json.loads(resp.read().decode('utf-8'))
        out = ''.join(str(seg[0]) for seg in (arr[0] or []) if seg and seg[0]).strip()
        if out:
            return out
    except Exception:
        pass
    if len(clean) <= 480:
        try:
            qs = urllib.parse.urlencode({'q': clean, 'langpair': 'yo|en'})
            req = urllib.request.Request(
                f'https://api.mymemory.translated.net/get?{qs}',
                headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode('utf-8'))
            out = str((data.get('responseData') or {}).get('translatedText') or '').strip()
            if out and 'MYMEMORY WARNING' not in out.upper():
                return out
        except Exception:
            pass
    return ''


def translate_article_to_english(article, *, commit: bool = True, force: bool = False) -> ArticleTranslation | None:
    """Translate a Yorùbá Article into clear English and cache in `article_translations(language='en')`."""
    from concurrent.futures import ThreadPoolExecutor
    from html import escape, unescape

    if article is None or (getattr(article, 'language', 'en') or 'en').lower() != 'yo':
        return None
    try:
        existing = ArticleTranslation.query.filter_by(article_id=article.id, language='en').first()
        if existing and not force and (existing.title or '').strip():
            return existing
    except Exception:
        db.session.rollback()
        return None

    blocks = [dict(b) for b in (article.content_blocks or []) if isinstance(b, dict)]
    slots: list[tuple[str, int, str]] = []
    payloads: list[str] = []

    def _q(kind: str, idx: int, field: str, val: str):
        v = unescape(re.sub(r'<[^>]+>', '', str(val or ''))).strip()
        if v:
            slots.append((kind, idx, field))
            payloads.append(v)

    _q('meta', 0, 'title', article.title or '')
    _q('meta', 0, 'subtitle', article.subtitle or '')
    _q('meta', 0, 'summary', article.ai_summary or '')
    bullets_in = [str(b).strip() for b in (article.ai_bullets or []) if str(b).strip()][:5]
    for i, b in enumerate(bullets_in):
        _q('bullet', i, '', b)
    for i, blk in enumerate(blocks[:40]):
        btype = str(blk.get('type') or '').lower()
        if btype in ('paragraph', 'heading'):
            _q('block', i, 'content', blk.get('content') or '')
        elif btype == 'quote':
            _q('block', i, 'text', blk.get('text') or blk.get('content') or '')

    if not payloads:
        return existing

    translated = [''] * len(payloads)
    ex = ThreadPoolExecutor(max_workers=min(5, len(payloads)))
    try:
        for idx, res in enumerate(ex.map(_translate_nmt_yo_to_en, payloads)):
            translated[idx] = res
    except Exception:
        pass
    finally:
        ex.shutdown(wait=False, cancel_futures=True)

    out_meta = {'title': article.title or '', 'subtitle': article.subtitle or '', 'summary': article.ai_summary or ''}
    out_bullets = list(bullets_in)
    out_blocks = [dict(b) for b in blocks]
    got_title = False
    for (kind, idx, field), en_val in zip(slots, translated):
        if not en_val:
            continue
        if kind == 'meta':
            out_meta[field] = en_val
            if field == 'title':
                got_title = True
        elif kind == 'bullet' and idx < len(out_bullets):
            out_bullets[idx] = en_val
        elif kind == 'block' and idx < len(out_blocks):
            out_blocks[idx][field] = escape(en_val, quote=False) if field == 'content' else en_val

    if not got_title:
        return existing

    now = datetime.now(timezone.utc)
    if existing is None:
        existing = ArticleTranslation(article_id=article.id, language='en', created_at=now)
        db.session.add(existing)

    existing.title = str(out_meta['title']).strip()[:350]
    existing.subtitle = str(out_meta['subtitle']).strip()[:500]
    existing.ai_summary = str(out_meta['summary']).strip()
    existing.ai_bullets = [b for b in out_bullets if b][:5]
    existing.content_blocks = _merge_translated_blocks(blocks, out_blocks)
    existing.updated_at = now

    if commit:
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            return None
    return existing


def translate_article_to_yoruba(article, *, commit: bool = True, force: bool = False) -> ArticleTranslation | None:
    """Translate an English Article into BBC-grade tone-marked Yorùbá and cache in `article_translations`."""
    if article is None or (getattr(article, 'language', 'en') or 'en').lower() == 'yo':
        return None
    try:
        existing = ArticleTranslation.query.filter_by(article_id=article.id, language='yo').first()
        if existing and not force and (existing.title or '').strip():
            return existing
    except Exception:
        db.session.rollback()
        return None

    from app.utils.ai_newsroom import translate_draft_to_yoruba

    blocks = list(article.content_blocks or [])
    res = translate_draft_to_yoruba(
        title=article.title or '',
        subtitle=article.subtitle or '',
        blocks=blocks,
        summary=article.ai_summary or '',
        bullets=list(article.ai_bullets or []),
    )
    if not res or not res.get('ok') or not (res.get('title') or '').strip():
        logger.warning('Yoruba translation skipped/failed for article_id=%s: %s', article.id, (res or {}).get('error'))
        return existing

    merged_blocks = _merge_translated_blocks(blocks, res.get('blocks') or [])
    now = datetime.now(timezone.utc)
    if existing is None:
        existing = ArticleTranslation(
            article_id=article.id,
            language='yo',
            created_at=now,
        )
        db.session.add(existing)

    existing.title = str(res.get('title') or article.title).strip()[:350]
    existing.subtitle = str(res.get('subtitle') or '').strip()[:500]
    existing.ai_summary = str(res.get('summary') or '').strip()
    existing.ai_bullets = [str(b).strip() for b in (res.get('bullets') or []) if str(b).strip()][:5]
    existing.content_blocks = merged_blocks
    existing.updated_at = now

    if commit:
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            return None
    return existing


def localize_articles_for_mode(articles: list, lang_mode: str) -> list:
    """Wrap English articles with cached Yorùbá translations in a single batched query when mode == 'yoruba'."""
    if not articles or normalize_site_language_mode(lang_mode) != 'yoruba':
        return articles

    need_ids = [
        a.id for a in articles
        if a is not None and getattr(a, 'id', None) and (getattr(a, 'language', 'en') or 'en').lower() != 'yo'
    ]
    if not need_ids:
        return articles

    by_aid: dict[int, ArticleTranslation] = {}
    try:
        rows = (
            ArticleTranslation.query
            .filter(ArticleTranslation.language == 'yo', ArticleTranslation.article_id.in_(need_ids))
            .all()
        )
        by_aid = {r.article_id: r for r in rows}
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
        return articles

    out = []
    for a in articles:
        if a is not None and getattr(a, 'id', None) in by_aid:
            out.append(TranslatedArticleProxy(a, by_aid[a.id]))
        else:
            out.append(a)
    return out


def localize_article_for_mode(article, lang_mode: str, *, translate_if_missing: bool = False):
    """Wrap a single Article with its cached Yorùbá (when mode=='yoruba') or English (when mode=='english') translation."""
    if article is None:
        return article
    norm_mode = normalize_site_language_mode(lang_mode)
    art_lang = (getattr(article, 'language', 'en') or 'en').lower()

    if norm_mode == 'yoruba' and art_lang != 'yo':
        target_lang = 'yo'
    elif norm_mode == 'english' and art_lang == 'yo':
        target_lang = 'en'
    else:
        return article

    try:
        tr = ArticleTranslation.query.filter_by(article_id=article.id, language=target_lang).first()
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
        return article

    if tr is None and translate_if_missing:
        tr = translate_article_to_yoruba(article, commit=True) if target_lang == 'yo' else translate_article_to_english(article, commit=True)

    return TranslatedArticleProxy(article, tr) if tr is not None else article


def ensure_yoruba_translations_for_recent(limit: int = 8) -> int:
    """Translate up to `limit` newest published English stories lacking a cached Yorùbá translation."""
    from app.models.article import Article

    try:
        translated_ids = [
            r[0] for r in db.session.query(ArticleTranslation.article_id).filter_by(language='yo').all()
        ]
        q = (
            Article.query
            .filter(Article.status == 'published')
            .filter(db.or_(Article.language.is_(None), Article.language != 'yo'))
        )
        if translated_ids:
            q = q.filter(~Article.id.in_(translated_ids))
        missing = q.order_by(Article.published_at.desc(), Article.id.desc()).limit(limit).all()
    except Exception:
        db.session.rollback()
        return 0

    done = 0
    for art in missing:
        tr = translate_article_to_yoruba(art, commit=True)
        if tr is not None:
            done += 1
    return done
