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
    """Read-only proxy over an Article ORM object serving its cached Yorùbá translation.

    Guarantees that SQLAlchemy never flushes translated fields back over the original English `articles` row.
    """

    def __init__(self, article, translation: ArticleTranslation):
        object.__setattr__(self, '_article', article)
        object.__setattr__(self, '_translation', translation)

    def __getattr__(self, name: str):
        return getattr(object.__getattribute__(self, '_article'), name)

    @property
    def language(self) -> str:
        return 'yo'

    @property
    def is_yoruba(self) -> bool:
        return True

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
        m = re.search(r'(\d+)', str(raw or ''))
        mins = int(m.group(1)) if m else 2
        return f'Ìṣẹ́jú {mins}'


def _merge_translated_blocks(original_blocks: list, translated_blocks: list) -> list:
    """Keep all non-text media/video/image blocks from the original article while swapping text blocks to Yorùbá."""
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
    """Wrap a single Article with its cached Yorùbá translation when mode == 'yoruba'."""
    if article is None or normalize_site_language_mode(lang_mode) != 'yoruba':
        return article
    if (getattr(article, 'language', 'en') or 'en').lower() == 'yo':
        return article

    try:
        tr = ArticleTranslation.query.filter_by(article_id=article.id, language='yo').first()
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
        return article

    if tr is None and translate_if_missing:
        tr = translate_article_to_yoruba(article, commit=True)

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
