import re
from datetime import datetime, timezone
from sqlalchemy import String, and_, case, cast, or_
from sqlalchemy.orm import defer, joinedload
from app.extensions import db
from app.models.article import Article
from app.models.category import Category

_SEARCH_STOPWORDS = frozenset({
    'a', 'an', 'and', 'are', 'as', 'at', 'be', 'by', 'for', 'from', 'in', 'is',
    'it', 'of', 'on', 'or', 'that', 'the', 'to', 'was', 'were', 'with',
})


def _card_load_opts():
    return (
        joinedload(Article.category),
        defer(Article.searchable_text),
        defer(Article.content_blocks),
        defer(Article.ai_bullets),
    )


def format_bbc_search_date(dt, lang_mode: str = 'normal') -> str:
    """Format timestamp to match BBC Search ('12 mins ago', '4 hrs ago', '2 days ago', '10 Dec 2026') with Yorùbá support."""
    if dt is None:
        return ''
    from app.utils.i18n import format_timeago_localized, normalize_site_language_mode
    if normalize_site_language_mode(lang_mode) == 'yoruba':
        return format_timeago_localized(dt, 'yoruba')
    now = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    seconds = max(0.0, (now - dt).total_seconds())
    if seconds < 60:
        return 'Just now'
    if seconds < 3600:
        mins = int(seconds // 60)
        return f'{mins} min ago' if mins == 1 else f'{mins} mins ago'
    if seconds < 86400:
        hrs = int(seconds // 3600)
        return f'{hrs} hr ago' if hrs == 1 else f'{hrs} hrs ago'
    if seconds < 604800:
        days = int(seconds // 86400)
        return f'{days} day ago' if days == 1 else f'{days} days ago'
    return f'{dt.day} {dt.strftime("%b %Y")}'


def get_latest_search_feed(limit: int = 9, offset: int = 0):
    """Return latest published stories for BBC's live empty-query /search landing state."""
    base = (
        Article.query
        .filter(Article.status == 'published')
        .filter(Article.published_at.isnot(None))
    )
    total = base.count()
    results = (
        base
        .options(*_card_load_opts())
        .order_by(Article.published_at.desc(), Article.id.desc())
        .limit(limit)
        .offset(offset)
        .all()
    )
    return results, total


def get_latest_search_slice(limit: int = 9, offset: int = 0, lang_mode: str = 'normal') -> tuple[list, bool]:
    """Zero-COUNT(*) latest published slice using LIMIT+1 for seamless infinite scroll."""
    from app.utils.i18n import apply_language_filter

    q = (
        Article.query
        .options(*_card_load_opts())
        .filter(Article.status == 'published')
        .filter(Article.published_at.isnot(None))
    )
    rows = (
        apply_language_filter(q, Article, lang_mode)
        .order_by(Article.published_at.desc(), Article.id.desc())
        .limit(limit + 1)
        .offset(offset)
        .all()
    )
    has_more = len(rows) > limit
    return rows[:limit], has_more


def _token_match_clause(token: str, translation_model=None):
    pat = f'%{token}%'
    clauses = [
        Article.title.ilike(pat),
        Article.subtitle.ilike(pat),
        Article.searchable_text.ilike(pat),
        Article.ai_summary.ilike(pat),
        cast(Article.ai_tags, String).ilike(pat),
        Category.name.ilike(pat),
    ]
    if translation_model is not None:
        clauses.extend([
            translation_model.title.ilike(pat),
            translation_model.subtitle.ilike(pat),
            translation_model.ai_summary.ilike(pat),
        ])
    return or_(*clauses)


def _build_search_relevance(cleaned: str, tokens: list[str], translation_model=None):
    phrase_pat = f'%{cleaned}%'
    score_terms = [
        case((Article.title.ilike(phrase_pat), 100), else_=0),
        case((Article.subtitle.ilike(phrase_pat), 30), else_=0),
        case((Article.ai_summary.ilike(phrase_pat), 20), else_=0),
        case((Category.name.ilike(phrase_pat), 18), else_=0),
    ]
    if translation_model is not None:
        score_terms.extend([
            case((translation_model.title.ilike(phrase_pat), 100), else_=0),
            case((translation_model.subtitle.ilike(phrase_pat), 30), else_=0),
            case((translation_model.ai_summary.ilike(phrase_pat), 20), else_=0),
        ])
    if len(tokens) > 1:
        score_terms.append(
            case((and_(*[Article.title.ilike(f'%{tok}%') for tok in tokens]), 55), else_=0)
        )
        for tok in tokens:
            score_terms.append(case((Article.title.ilike(f'%{tok}%'), 12), else_=0))
            if translation_model is not None:
                score_terms.append(case((translation_model.title.ilike(f'%{tok}%'), 12), else_=0))

    relevance = score_terms[0]
    for expr in score_terms[1:]:
        relevance = relevance + expr
    return relevance


def _prepare_search_tokens(query: str):
    cleaned = re.sub(r'\s+', ' ', query.strip())
    raw_tokens = re.findall(r"[^\W_]{2,}", cleaned, flags=re.UNICODE)
    meaningful = [t for t in raw_tokens if t.lower() not in _SEARCH_STOPWORDS]
    tokens = (meaningful or raw_tokens)[:6]
    return cleaned, tokens


def search_articles_slice(query: str, limit: int = 9, offset: int = 0, lang_mode: str = 'normal') -> tuple[list, bool]:
    """
    Zero-COUNT(*) BBC-grade multi-word search slice using LIMIT+1 for fast infinite scroll
    with minimal PostgreSQL load (searches both English originals and cached Yorùbá translations).
    """
    from app.utils.i18n import apply_language_filter, normalize_site_language_mode

    if not query or len(query.strip()) < 2:
        return [], False

    cleaned, tokens = _prepare_search_tokens(query)
    mode = normalize_site_language_mode(lang_mode)
    tr_model = None
    base = (
        Article.query
        .outerjoin(Category, Article.category_id == Category.id)
        .filter(Article.status == 'published')
        .filter(Article.published_at.isnot(None))
    )
    if mode == 'yoruba':
        try:
            from app.models.translation import ArticleTranslation
            base = base.outerjoin(
                ArticleTranslation,
                and_(ArticleTranslation.article_id == Article.id, ArticleTranslation.language == 'yo'),
            )
            tr_model = ArticleTranslation
        except Exception:
            tr_model = None
    base = apply_language_filter(base, Article, mode)

    if len(tokens) > 1:
        strict_q = base.filter(and_(*[_token_match_clause(tok, tr_model) for tok in tokens]))
        if offset == 0:
            relevance = _build_search_relevance(cleaned, tokens, tr_model)
            rows = (
                strict_q.options(*_card_load_opts())
                .order_by(relevance.desc(), Article.published_at.desc(), Article.id.desc())
                .limit(limit + 1)
                .all()
            )
            if rows:
                return rows[:limit], len(rows) > limit
            filtered = base.filter(or_(*[_token_match_clause(tok, tr_model) for tok in tokens]))
        else:
            has_strict = strict_q.with_entities(Article.id).limit(1).first() is not None
            filtered = strict_q if has_strict else base.filter(or_(*[_token_match_clause(tok, tr_model) for tok in tokens]))
    else:
        tok = tokens[0] if tokens else cleaned
        filtered = base.filter(_token_match_clause(tok, tr_model))

    relevance = _build_search_relevance(cleaned, tokens, tr_model)
    rows = (
        filtered
        .options(*_card_load_opts())
        .order_by(relevance.desc(), Article.published_at.desc(), Article.id.desc())
        .limit(limit + 1)
        .offset(offset)
        .all()
    )
    return rows[:limit], len(rows) > limit


def search_articles(query: str, limit: int = 9, offset: int = 0):
    """
    BBC-grade multi-word news search compatible with both Neon PostgreSQL and SQLite.
    Matches across headline, standfirst, full searchable body, AI summary, tags, and news desk,
    prioritizing exact & headline matches and breaking ties by newest published date.
    """
    if not query or len(query.strip()) < 2:
        return [], 0

    cleaned, tokens = _prepare_search_tokens(query)

    base = (
        Article.query
        .outerjoin(Category, Article.category_id == Category.id)
        .filter(Article.status == 'published')
        .filter(Article.published_at.isnot(None))
    )

    if len(tokens) > 1:
        strict_clause = and_(*[_token_match_clause(tok) for tok in tokens])
        strict_q = base.filter(strict_clause)
        total = strict_q.count()
        if total > 0:
            filtered = strict_q
        else:
            # Graceful OR fallback when strict multi-word AND has zero matches
            broad_clause = or_(*[_token_match_clause(tok) for tok in tokens])
            filtered = base.filter(broad_clause)
            total = filtered.count()
    else:
        single_pat = f'%{tokens[0] if tokens else cleaned}%'
        filtered = base.filter(
            or_(
                Article.title.ilike(single_pat),
                Article.subtitle.ilike(single_pat),
                Article.searchable_text.ilike(single_pat),
                Article.ai_summary.ilike(single_pat),
                cast(Article.ai_tags, String).ilike(single_pat),
                Category.name.ilike(single_pat),
            )
        )
        total = filtered.count()

    if total == 0:
        return [], 0

    relevance = _build_search_relevance(cleaned, tokens)

    results = (
        filtered
        .options(*_card_load_opts())
        .order_by(relevance.desc(), Article.published_at.desc(), Article.id.desc())
        .limit(limit)
        .offset(offset)
        .all()
    )

    return results, total

_RELATED_STOPWORDS = frozenset({
    'the', 'and', 'for', 'with', 'that', 'from', 'this', 'have', 'has', 'had', 'will',
    'into', 'over', 'after', 'amid', 'says', 'said', 'about', 'their', 'they', 'been',
    'were', 'what', 'when', 'where', 'which', 'while', 'over', 'more', 'than', 'also',
    'news', 'report', 'update', 'nigeria', 'nigerian', 'state', 'ahead', 'against', 'after',
})


def _story_keywords(article) -> set[str]:
    import re
    raw = f"{getattr(article, 'title', '') or ''} {getattr(article, 'subtitle', '') or ''}"
    tokens = re.findall(r"[a-zA-Z0-9]{3,}", raw.lower())
    return {t for t in tokens if t not in _RELATED_STOPWORDS}


def _story_tags(article) -> set[str]:
    tags = getattr(article, 'ai_tags', None) or []
    if not isinstance(tags, list):
        return set()
    return {str(t).strip().lower() for t in tags if str(t).strip()}


def get_smart_related_stories(article, limit: int = 6, exclude_ids=None):
    """
    Rank genuinely related stories using shared tags, shared headline/entity keywords,
    same news desk, and recency — strictly deduplicated and never returning self.
    """
    from datetime import datetime, timezone

    if not article:
        return []

    excluded = set(exclude_ids or [])
    excluded.add(article.id)

    pool = (
        Article.query
        .options(*_card_load_opts())
        .filter(Article.status == 'published')
        .filter(~Article.id.in_(excluded))
        .order_by(Article.published_at.desc(), Article.id.desc())
        .limit(60)
        .all()
    )
    if not pool:
        return []

    base_kw = _story_keywords(article)
    base_tags = _story_tags(article)
    now = datetime.now(timezone.utc)

    scored = []
    for cand in pool:
        score = 0.0
        if article.category_id and cand.category_id == article.category_id:
            score += 9.0

        cand_tags = _story_tags(cand)
        if base_tags and cand_tags:
            score += min(28.0, len(base_tags & cand_tags) * 14.0)

        cand_kw = _story_keywords(cand)
        if base_kw and cand_kw:
            score += min(36.0, len(base_kw & cand_kw) * 9.0)

        pub = cand.published_at or cand.created_at
        if pub:
            if pub.tzinfo is None:
                pub = pub.replace(tzinfo=timezone.utc)
            age_h = max(0.0, (now - pub).total_seconds() / 3600.0)
            if age_h <= 48:
                score += 6.0
            elif age_h <= 168:
                score += 3.0

        if cand.featured_image:
            score += 2.0

        ts = pub.timestamp() if pub else 0.0
        scored.append((score, ts, cand))

    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return [row[2] for row in scored[:limit]]


def related_articles(article, limit=4):
    """Find topically related published articles."""
    return get_smart_related_stories(article, limit=limit)


def get_related_by_category(article, limit=4):
    """Get topically related articles preferring the same desk."""
    return get_smart_related_stories(article, limit=limit)


def get_related_by_tags(article, limit=4):
    """Get articles with similar tags & keywords."""
    return get_smart_related_stories(article, limit=limit)
