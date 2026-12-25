from flask import Blueprint, render_template, request, abort, current_app, jsonify, url_for, redirect
from sqlalchemy.orm import defer, joinedload, selectinload
from app.models.article import Article
from app.models.category import Category
from app.utils.search import search_articles, get_related_by_category
from datetime import datetime, timezone

main_bp = Blueprint('main', __name__)


def _card_opts():
    """Eager-load category and skip large body/search JSON blobs on listing/card queries."""
    return (
        joinedload(Article.category),
        defer(Article.searchable_text),
        defer(Article.content_blocks),
        defer(Article.ai_bullets),
    )


def _current_lang_mode() -> str:
    """Resolve active website language mode ('normal' | 'english' | 'yoruba')."""
    from app.models.setting import SiteSetting
    from app.utils.i18n import resolve_effective_language_mode

    return resolve_effective_language_mode(SiteSetting.get_all(), request)


def _safe_local_redirect(candidate: str | None) -> str:
    """Only allow same-origin relative redirects to prevent open-redirect bugs."""
    from urllib.parse import urlparse

    if not candidate:
        return url_for('main.index')
    parsed = urlparse(candidate)
    if parsed.scheme or parsed.netloc:
        if parsed.netloc.lower() == (request.host or '').lower():
            path = parsed.path or '/'
            if parsed.query:
                path = f'{path}?{parsed.query}'
            return path
        return url_for('main.index')
    if candidate.startswith('/') and not candidate.startswith('//'):
        return candidate
    return url_for('main.index')


@main_bp.route('/set-language/<mode>')
def set_language(mode):
    """Set or reset optional reader language preference cookie ('normal', 'english', 'yoruba', 'reset')."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
    from app.models.setting import SiteSetting
    from app.utils.i18n import normalize_site_language_mode

    raw = (mode or '').strip().lower()
    target = _safe_local_redirect(request.args.get('next') or request.referrer)

    def _with_lang_param(local_url: str, lang_val: str | None) -> str:
        parts = urlsplit(local_url)
        qs = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() != 'lang']
        if lang_val:
            qs.append(('lang', lang_val))
        return urlunsplit(('', '', parts.path or '/', urlencode(qs), parts.fragment))

    if raw == 'reset':
        resp = redirect(_with_lang_param(target, None))
        resp.delete_cookie('imole_lang')
        resp.delete_cookie('imole_lang_v')
        resp.headers['Cache-Control'] = 'no-store, private'
        resp.headers['CDN-Cache-Control'] = 'no-store'
        resp.headers['Vercel-CDN-Cache-Control'] = 'no-store'
        return resp

    clean = normalize_site_language_mode(raw)
    st = SiteSetting.get_all()
    if st.get('enable_language_switcher', '0') == '1':
        resp = redirect(_with_lang_param(target, clean))
        _cookie_kw = dict(
            max_age=30 * 86400,
            samesite='Lax',
            httponly=False,
            secure=bool(current_app.config.get('SESSION_COOKIE_SECURE')),
        )
        resp.set_cookie('imole_lang', clean, **_cookie_kw)
        resp.set_cookie('imole_lang_v', str(st.get('site_language_version') or '1'), **_cookie_kw)
    else:
        resp = redirect(target)
    resp.headers['Cache-Control'] = 'no-store, private'
    resp.headers['CDN-Cache-Control'] = 'no-store'
    resp.headers['Vercel-CDN-Cache-Control'] = 'no-store'
    return resp


def _get_most_read_articles(limit=6, exclude_ids=None, days=30, lang_mode='normal'):
    """Return top-read published articles with graceful fallback to latest published."""
    from datetime import timedelta
    from sqlalchemy import func
    from app.extensions import db
    from app.models.view import ArticleView
    from app.utils.i18n import apply_language_filter

    exclude_set = set(exclude_ids or [])
    since = datetime.now(timezone.utc) - timedelta(days=days)
    ranked = []
    seen = set(exclude_set)

    try:
        rows_q = (
            db.session.query(Article, func.count(ArticleView.id).label('views'))
            .options(
                selectinload(Article.category),
                defer(Article.searchable_text),
                defer(Article.content_blocks),
                defer(Article.ai_bullets),
            )
            .join(ArticleView, ArticleView.article_id == Article.id)
            .filter(Article.status == 'published')
            .filter(ArticleView.viewed_at >= since)
            .filter(~Article.id.in_(seen) if seen else True)
        )
        rows = (
            apply_language_filter(rows_q, Article, lang_mode)
            .group_by(Article.id)
            .order_by(func.count(ArticleView.id).desc(), Article.published_at.desc())
            .limit(limit)
            .all()
        )
        for art, _views in rows:
            ranked.append(art)
            seen.add(art.id)
    except Exception:
        db.session.rollback()

    if len(ranked) < limit:
        filler_q = (
            Article.query
            .options(*_card_opts())
            .filter(Article.status == 'published')
            .filter(~Article.id.in_(seen) if seen else True)
        )
        filler = (
            apply_language_filter(filler_q, Article, lang_mode)
            .order_by(Article.is_featured.desc(), Article.published_at.desc())
            .limit(limit - len(ranked))
            .all()
        )
        ranked.extend(filler)

    return ranked[:limit]


def _briefing(articles, lang_mode: str = 'normal'):
    from app.utils.audio_narrator import estimate_audio_duration, format_duration
    from app.utils.i18n import format_timeago_localized, localize_desk_name

    items = []
    for a in articles:
        full_sec = estimate_audio_duration(a, mode='full')
        brief_sec = estimate_audio_duration(a, mode='brief')
        cat_label = (
            localize_desk_name(a.category.slug, a.category.name, lang_mode)
            if a.category else localize_desk_name('news', 'News', lang_mode)
        )
        items.append({
            'id': a.id,
            'title': a.title,
            'summary': a.get_excerpt(190),
            'category': cat_label,
            'category_slug': a.category.slug if a.category else 'news',
            'slug': a.slug,
            'image': a.featured_image or '',
            'published_ago': format_timeago_localized(a.published_at or a.created_at, lang_mode),
            'duration_seconds': full_sec,
            'duration_label': format_duration(full_sec),
            'brief_seconds': brief_sec,
            'brief_label': format_duration(brief_sec),
        })
    return items


@main_bp.route('/audio')
def audio():
    from app.models.setting import SiteSetting
    from app.utils.audio_narrator import format_duration
    from app.utils.i18n import apply_language_filter
    from app.utils.translator import localize_articles_for_mode

    settings = SiteSetting.get_all()
    if settings.get('enable_audio_briefing', '1') != '1':
        abort(404)

    lang_mode = _current_lang_mode()
    active_desk = (request.args.get('desk') or '').strip().lower()
    query = Article.query.options(*_card_opts()).filter_by(status='published')
    if active_desk:
        cat_obj = Category.query.filter_by(slug=active_desk, is_active=True).first()
        if cat_obj:
            query = query.filter_by(category_id=cat_obj.id)
        else:
            active_desk = ''

    filtered_q = apply_language_filter(query, Article, lang_mode) if active_desk != 'yoruba' else query
    articles = (filtered_q.filter(Article.published_at <= datetime.now(timezone.utc))
                .order_by(Article.published_at.desc(), Article.id.desc()).limit(18).all())
    if not articles and lang_mode == 'yoruba':
        articles = (query.filter(Article.published_at <= datetime.now(timezone.utc))
                    .order_by(Article.published_at.desc(), Article.id.desc()).limit(18).all())
    articles = localize_articles_for_mode(articles, lang_mode)
    briefing_items = _briefing(articles, lang_mode=lang_mode)
    total_full_sec = sum(it['duration_seconds'] for it in briefing_items)
    total_brief_sec = sum(it['brief_seconds'] for it in briefing_items)

    # Desks that have published stories
    audio_desks = (
        Category.query.filter_by(is_active=True)
        .order_by(Category.sort_order.asc(), Category.name.asc())
        .all()
    )
    if lang_mode == 'english':
        audio_desks = [d for d in audio_desks if (d.slug or '').lower() != 'yoruba']

    # Newsroom Original Audio & Video Podcasts
    original_podcasts = []
    try:
        from app.models.podcast import PodcastEpisode
        pq = PodcastEpisode.query.filter_by(status='published')
        if active_desk:
            cat_f = Category.query.filter_by(slug=active_desk, is_active=True).first()
            if cat_f:
                pq = pq.filter_by(category_id=cat_f.id)
        original_podcasts = (
            pq.order_by(PodcastEpisode.is_featured.desc(), PodcastEpisode.published_at.desc(), PodcastEpisode.id.desc())
            .limit(24)
            .all()
        )
    except Exception:
        original_podcasts = []

    return render_template(
        'audio.html',
        audio_briefing=briefing_items,
        original_podcasts=original_podcasts,
        audio_desks=audio_desks,
        active_desk=active_desk,
        total_full_label=format_duration(total_full_sec),
        total_brief_label=format_duration(total_brief_sec),
    )


@main_bp.route('/podcast/<slug>')
def podcast_detail(slug):
    """Dedicated broadcast episode page for a newsroom-uploaded Original Audio or Video Podcast."""
    from flask_login import current_user
    from app.models.podcast import PodcastEpisode

    ep = PodcastEpisode.query.filter_by(slug=slug).first_or_404()
    if ep.status != 'published':
        if not (current_user.is_authenticated and current_user.role in ('superadmin', 'admin', 'editor')):
            abort(404)

    more_episodes = (
        PodcastEpisode.query
        .filter(PodcastEpisode.status == 'published', PodcastEpisode.id != ep.id)
        .order_by(PodcastEpisode.is_featured.desc(), PodcastEpisode.published_at.desc(), PodcastEpisode.id.desc())
        .limit(8)
        .all()
    )
    return render_template('podcast_detail.html', episode=ep, more_episodes=more_episodes)


@main_bp.route('/')
def index():
    """BBC broadcast front page with 1:2:1 hero, truly latest rail + distinct Most Read, Only from Imole features, dark Spotlight, and zero-repetition desks."""
    from datetime import timedelta
    from sqlalchemy import and_, case, func, or_
    from app.utils.i18n import apply_language_filter, get_ui_strings
    from app.utils.search import get_smart_related_stories
    from app.utils.topics import CATEGORY_FALLBACK_KEYWORDS
    from app.utils.translator import localize_articles_for_mode

    lang_mode = _current_lang_mode()
    ui_t = get_ui_strings(lang_mode)

    # Graceful safety: if admin switches to 'yoruba' on a fresh DB with 0 Yorùbá stories or translations,
    # fall back to unfiltered feed rather than rendering an empty front page.
    effective_filter_mode = lang_mode
    if lang_mode == 'yoruba':
        has_yo = apply_language_filter(
            Article.query.with_entities(Article.id).filter(Article.status == 'published'),
            Article,
            'yoruba',
        ).limit(1).first() is not None
        if not has_yo:
            effective_filter_mode = 'normal'

    def _filtered_q():
        return apply_language_filter(
            Article.query.options(*_card_opts()).filter(Article.status == 'published'),
            Article,
            effective_filter_mode,
        )

    now_utc = datetime.now(timezone.utc)
    fresh_breaking_cutoff = now_utc - timedelta(hours=18)
    is_fresh_breaking = and_(
        Article.is_breaking == True,
        Article.published_at >= fresh_breaking_cutoff,
        or_(Article.breaking_until.is_(None), Article.breaking_until > now_utc),
    )

    # 1. HERO TOP 3 (1 Center Lead + 2 Left Secondary Hero Cards):
    # Fresh active breaking (<18h) FIRST, then newest featured flagship stories — NEVER locked by stale 3-day-old stories!
    hero_pool = (
        _filtered_q()
        .filter(or_(Article.is_featured == True, is_fresh_breaking))
        .order_by(
            case((is_fresh_breaking, 1), else_=0).desc(),
            Article.published_at.desc(),
            Article.id.desc(),
        )
        .limit(18)
        .all()
    )
    if len(hero_pool) < 6:
        seen_pool = [a.id for a in hero_pool]
        hero_pool.extend(
            _filtered_q()
            .filter(~Article.id.in_(seen_pool) if seen_pool else True)
            .order_by(Article.published_at.desc(), Article.id.desc())
            .limit(8)
            .all()
        )

    # Pick Center Lead (#1 freshest breaking/featured with photo) + 2 distinct-desk Left Secondary Hero cards
    hero_top = []
    # Center Lead prefers a story with a real photograph
    lead_pick = next((a for a in hero_pool if a.featured_image), hero_pool[0] if hero_pool else None)
    if lead_pick:
        hero_top.append(lead_pick)
    used_hero_ids = {a.id for a in hero_top}
    used_hero_cats = {a.category_id for a in hero_top if a.category_id}

    # Left Hero Pair (2 slots beside lead): strongly prefer fresh stories with images from diverse desks
    for pass_diverse in (True, False):
        for cand in hero_pool:
            if len(hero_top) >= 3:
                break
            if cand.id in used_hero_ids:
                continue
            if pass_diverse and (not cand.featured_image or (cand.category_id and cand.category_id in used_hero_cats)):
                continue
            hero_top.append(cand)
            used_hero_ids.add(cand.id)
            if cand.category_id:
                used_hero_cats.add(cand.category_id)

    lead = hero_top[0] if hero_top else None
    left_stories = hero_top[1:3] if len(hero_top) > 1 else []
    exclude = [a.id for a in hero_top]

    # 2. Developing / Topically Related links directly under the Center Hero Lead
    lead_related = []
    if lead:
        raw_related = get_smart_related_stories(lead, limit=6, exclude_ids=exclude)
        if effective_filter_mode == 'english':
            lead_related = [r for r in raw_related if (r.language or 'en') != 'yo'][:3]
        elif effective_filter_mode == 'yoruba':
            loc_rel = localize_articles_for_mode(raw_related, lang_mode)
            lead_related = [r for r in loc_rel if (getattr(r, 'language', 'en') or 'en') == 'yo'][:3]
        else:
            lead_related = raw_related[:3]
        exclude.extend([a.id for a in lead_related])

    # 3. RIGHT RAIL "LATEST" TAB (beside Most Read): STRICTLY the 6 NEWEST published stories across all desks!
    wire_stories = (
        _filtered_q()
        .filter(~Article.id.in_(exclude) if exclude else True)
        .order_by(Article.published_at.desc(), Article.id.desc())
        .limit(6)
        .all()
    )
    exclude.extend([a.id for a in wire_stories])

    # 4. RIGHT RAIL "MOST READ" TAB: Top-read stories (prefer non-duplicate first, then always backfill top-read/newest so tab is NEVER empty!)
    most_read = _get_most_read_articles(limit=6, exclude_ids=exclude, days=14, lang_mode=effective_filter_mode)
    if len(most_read) < 6:
        mr_seen = exclude + [a.id for a in most_read]
        most_read.extend(
            _filtered_q()
            .filter(~Article.id.in_(mr_seen) if mr_seen else True)
            .order_by(Article.published_at.desc(), Article.id.desc())
            .limit(6 - len(most_read))
            .all()
        )
    if len(most_read) < 5:
        mr_have = {a.id for a in most_read}
        sitewide_top = _get_most_read_articles(limit=6, exclude_ids=list(mr_have), days=30, lang_mode=effective_filter_mode)
        for cand in sitewide_top:
            if cand.id not in mr_have and len(most_read) < 5:
                most_read.append(cand)
                mr_have.add(cand.id)
        if len(most_read) < 5:
            extra_mr = (
                _filtered_q()
                .filter(~Article.id.in_(list(mr_have)) if mr_have else True)
                .order_by(Article.published_at.desc(), Article.id.desc())
                .limit(5 - len(most_read))
                .all()
            )
            most_read.extend(extra_mr)
    most_read_ids = [a.id for a in most_read]
    if apply_language_filter(
        Article.query.with_entities(Article.id).filter_by(status='published'),
        Article,
        effective_filter_mode,
    ).offset(29).limit(1).first() is not None:
        exclude.extend(most_read_ids)

    hero_articles = list(hero_top) + list(wire_stories)
    trending_stories = wire_stories[:4] if len(wire_stories) >= 4 else hero_top[:4]

    # 5. "ONLY FROM IMOLE MEDIA HOUSE" (2 signature large BBC cards):
    # Curated specifically for in-depth Features, Analysis, Explainers & Opinion pieces!
    only_from_psg = (
        _filtered_q()
        .filter(Article.content_type.in_(['feature', 'article', 'opinion']))
        .filter(~Article.id.in_(exclude) if exclude else True)
        .order_by(Article.published_at.desc(), Article.id.desc())
        .limit(2)
        .all()
    )
    if len(only_from_psg) < 2:
        ofp_seen = exclude + most_read_ids + [a.id for a in only_from_psg]
        extra_ofp = (
            _filtered_q()
            .filter(Article.is_editors_pick == True)
            .filter(~Article.id.in_(ofp_seen) if ofp_seen else True)
            .order_by(Article.published_at.desc(), Article.id.desc())
            .limit(2 - len(only_from_psg))
            .all()
        )
        only_from_psg.extend(extra_ofp)
    if len(only_from_psg) < 2:
        ofp_seen = exclude + [a.id for a in only_from_psg]
        only_from_psg.extend(
            _filtered_q()
            .filter(~Article.id.in_(ofp_seen) if ofp_seen else True)
            .order_by(Article.is_editors_pick.desc(), Article.published_at.desc(), Article.id.desc())
            .limit(2 - len(only_from_psg))
            .all()
        )
    exclude.extend([a.id for a in only_from_psg])

    # 6. "LATEST NEWS" — 4-column BBC strip (next 4 newest stories — zero duplicates!)
    latest_news = (
        _filtered_q()
        .filter(~Article.id.in_(exclude) if exclude else True)
        .order_by(Article.published_at.desc(), Article.id.desc())
        .limit(4)
        .all()
    )
    exclude.extend([a.id for a in latest_news])

    # 8. "MUST READ & SPOTLIGHT" — Full-bleed dark #141414 BBC band (4 distinct Editor's Picks / high-interest stories)
    editors_picks = (
        _filtered_q()
        .filter(Article.is_editors_pick == True)
        .filter(~Article.id.in_(exclude) if exclude else True)
        .order_by(Article.published_at.desc(), Article.id.desc())
        .limit(4)
        .all()
    )
    exclude.extend([a.id for a in editors_picks])

    spotlight_title = ui_t['spotlight']
    spotlight_link = None
    spotlight_stories = list(editors_picks)
    if len(spotlight_stories) < 4:
        extra_spot = (
            _filtered_q()
            .filter(~Article.id.in_(exclude) if exclude else True)
            .order_by(Article.is_featured.desc(), Article.published_at.desc(), Article.id.desc())
            .limit(4 - len(spotlight_stories))
            .all()
        )
        spotlight_stories.extend(extra_spot)
        exclude.extend([a.id for a in extra_spot])

    # 8b. "WATCH — VIDEO REPORTS" — BBC broadcast video showcase strip (up to 4 distinct stories with embedded video)
    from sqlalchemy import cast as _sa_cast, Text as _sa_Text
    videos_cat = Category.query.filter(Category.slug.ilike('videos')).first()
    video_conds = [
        _sa_cast(Article.content_blocks, _sa_Text).ilike('%"type": "video"%'),
        _sa_cast(Article.content_blocks, _sa_Text).ilike('%"type":"video"%'),
    ]
    if videos_cat is not None:
        video_conds.append(Article.category_id == videos_cat.id)
    video_stories = (
        _filtered_q()
        .filter(or_(*video_conds))
        .filter(~Article.id.in_(exclude) if exclude else True)
        .order_by(Article.published_at.desc(), Article.id.desc())
        .limit(4)
        .all()
    )
    for _vs in video_stories:
        _vs._has_video_hint = True
    exclude.extend([a.id for a in video_stories])

    # 8c. "ÌRÒYÌN YORÙBÁ" — Dedicated showcase band shown ONLY in Normal (Bilingual) mode!
    # In All English mode it is hidden; in All Yorùbá mode Yorùbá stories already own the entire front page.
    yoruba_articles = []
    if lang_mode == 'normal':
        yoruba_cat = Category.query.filter(Category.slug.ilike('yoruba')).first()
        yoruba_conds = [Article.language == 'yo']
        if yoruba_cat is not None:
            yoruba_conds.append(Article.category_id == yoruba_cat.id)
        yoruba_articles = (
            Article.query
            .options(*_card_opts())
            .filter(Article.status == 'published')
            .filter(or_(*yoruba_conds))
            .order_by(Article.published_at.desc(), Article.id.desc())
            .limit(4)
            .all()
        )

    # 9. Category desk sections (strictly excluding every article already displayed above — ZERO repetition!)
    category_sections = []
    all_categories = Category.query.filter_by(is_active=True).order_by(Category.sort_order, Category.name).all()

    ranked_base = Article.query.with_entities(
        Article.id,
        func.row_number().over(
            partition_by=Article.category_id,
            order_by=(Article.published_at.desc(), Article.id.desc())
        ).label('rank')
    ).filter(Article.status == 'published', ~Article.id.in_(exclude) if exclude else True)
    ranked = apply_language_filter(ranked_base, Article, effective_filter_mode).subquery()
    rows = (Article.query.options(*_card_opts()).join(ranked, Article.id == ranked.c.id)
            .filter(ranked.c.rank <= 4).order_by(ranked.c.rank).all())
    by_category = {}
    for row in rows:
        by_category.setdefault(row.category_id, []).append(row)

    used_desk_ids = set(exclude) | {row.id for row in rows}
    for cat in all_categories:
        slug_l = (cat.slug or '').lower()
        if slug_l == 'yoruba' and (lang_mode == 'english' or yoruba_articles):
            continue
        arts = list(by_category.get(cat.id, []))
        if len(arts) < 4 and slug_l in CATEGORY_FALLBACK_KEYWORDS:
            kw_conds = []
            for kw in CATEGORY_FALLBACK_KEYWORDS[slug_l]:
                pat = f'%{kw}%'
                kw_conds.append(Article.title.ilike(pat))
                kw_conds.append(Article.subtitle.ilike(pat))
                kw_conds.append(Article.searchable_text.ilike(pat))
            if slug_l == 'opinion':
                kw_conds.append(Article.content_type.in_(['opinion', 'feature', 'article']))
            if kw_conds:
                top_up = (
                    _filtered_q()
                    .filter(or_(*kw_conds))
                    .filter(~Article.id.in_(used_desk_ids) if used_desk_ids else True)
                    .order_by(Article.published_at.desc(), Article.id.desc())
                    .limit(4 - len(arts))
                    .all()
                )
                for extra in top_up:
                    arts.append(extra)
                    used_desk_ids.add(extra.id)
        if arts:
            category_sections.append({'category': cat, 'articles': arts})

    # Batch-overlay cached Yorùbá translations in a single DB query when All Yorùbá mode is active
    if lang_mode == 'yoruba':
        all_home_refs = (
            list(hero_top) + list(lead_related) + list(wire_stories) + list(most_read)
            + list(only_from_psg) + list(latest_news) + list(editors_picks)
            + list(spotlight_stories) + list(video_stories)
            + [a for sec in category_sections for a in sec['articles']]
        )
        localized_map = {a.id: a for a in localize_articles_for_mode(all_home_refs, lang_mode)}

        def _loc_seq(seq):
            return [localized_map.get(a.id, a) for a in seq]

        hero_top = _loc_seq(hero_top)
        lead = hero_top[0] if hero_top else None
        left_stories = hero_top[1:3] if len(hero_top) > 1 else []
        lead_related = _loc_seq(lead_related)
        wire_stories = _loc_seq(wire_stories)
        most_read = _loc_seq(most_read)
        hero_articles = list(hero_top) + list(wire_stories)
        trending_stories = wire_stories[:4] if len(wire_stories) >= 4 else hero_top[:4]
        only_from_psg = _loc_seq(only_from_psg)
        latest_news = _loc_seq(latest_news)
        editors_picks = _loc_seq(editors_picks)
        spotlight_stories = _loc_seq(spotlight_stories)
        video_stories = _loc_seq(video_stories)
        for _vs in video_stories:
            _vs._has_video_hint = True
        for sec in category_sections:
            sec['articles'] = _loc_seq(sec['articles'])

    # 7. Homepage Daily Podcast Show metadata (top 5 freshest/biggest localized stories)
    top_for_audio = (hero_top + wire_stories)[:5]
    audio_briefing = _briefing(top_for_audio, lang_mode=lang_mode)

    matrix_sections = category_sections[:4]
    rest_sections = category_sections[4:]
    rich_rest = [s for s in rest_sections if len(s['articles']) >= 2]
    sparse_rest = [s for s in rest_sections if len(s['articles']) < 2]
    feature_sections = rich_rest + sparse_rest

    return render_template(
        'index.html',
        hero_articles=hero_articles,
        lead=lead,
        left_stories=left_stories,
        sub_leads=left_stories,
        lead_related=lead_related,
        wire_stories=wire_stories,
        most_read=most_read,
        trending_stories=trending_stories,
        only_from_psg=only_from_psg,
        audio_briefing=audio_briefing,
        latest_news=latest_news,
        yoruba_articles=yoruba_articles,
        editors_picks=editors_picks,
        spotlight_title=spotlight_title,
        spotlight_link=spotlight_link,
        spotlight_stories=spotlight_stories,
        video_stories=video_stories,
        matrix_sections=matrix_sections,
        feature_sections=feature_sections,
        category_sections=category_sections,
    )


@main_bp.route('/article/<slug>')
def article(slug):
    """Single article page (100% read-only & CDN-cacheable; human views tracked via async beacon)."""
    from app.utils.i18n import apply_language_filter
    from app.utils.search import get_smart_related_stories
    from app.utils.translator import localize_article_for_mode, localize_articles_for_mode

    lang_mode = _current_lang_mode()
    article = (
        Article.query
        .options(joinedload(Article.category), joinedload(Article.author))
        .filter_by(slug=slug)
        .first_or_404()
    )

    if article.status != 'published':
        from flask_login import current_user
        if not current_user.is_authenticated or not current_user.is_staff:
            abort(404)

    # Smart topical matching — zero overlap between Mid-Story Related, After-Story Related, and More From Imole!
    smart_related = get_smart_related_stories(article, limit=5, exclude_ids=[article.id])
    inline_related = smart_related[:2]
    after_related = smart_related[2:5]
    if len(after_related) < 3:
        used_rel = [article.id] + [a.id for a in inline_related] + [a.id for a in after_related]
        after_q = apply_language_filter(
            Article.query.options(*_card_opts())
            .filter(Article.status == 'published')
            .filter(~Article.id.in_(used_rel)),
            Article,
            lang_mode,
        )
        after_related.extend(
            after_q.order_by(Article.published_at.desc(), Article.id.desc())
            .limit(3 - len(after_related))
            .all()
        )

    used_below = [article.id] + [a.id for a in inline_related] + [a.id for a in after_related]
    more_q = apply_language_filter(
        Article.query.options(*_card_opts())
        .filter(Article.status == 'published')
        .filter(~Article.id.in_(used_below)),
        Article,
        lang_mode,
    )
    more_stories = more_q.order_by(Article.published_at.desc(), Article.id.desc()).limit(5).all()
    most_read = _get_most_read_articles(limit=5, exclude_ids=[article.id], lang_mode=lang_mode)

    prev_article = None
    next_article = None
    if article.published_at:
        prev_article = (
            apply_language_filter(
                Article.query.options(*_card_opts())
                .filter(Article.status == 'published')
                .filter(Article.published_at.isnot(None))
                .filter(Article.published_at < article.published_at),
                Article,
                lang_mode,
            )
            .order_by(Article.published_at.desc(), Article.id.desc())
            .first()
        )
        next_article = (
            apply_language_filter(
                Article.query.options(*_card_opts())
                .filter(Article.status == 'published')
                .filter(Article.published_at.isnot(None))
                .filter(Article.published_at > article.published_at),
                Article,
                lang_mode,
            )
            .order_by(Article.published_at.asc())
            .first()
        )

    photo_credit_url = None
    from app.models.setting import SiteSetting
    _show_photo_credit = SiteSetting.get_all().get('ai_add_photo_credit', '1') == '1'
    if _show_photo_credit and article.featured_image and article.featured_image_credit:
        from urllib.parse import urlsplit
        from app.models.ai_news import AIRunLog

        source = (AIRunLog.query.filter_by(
            article_id=article.id, source_name=article.featured_image_credit
        ).order_by(AIRunLog.id.desc()).first())
        if source and source.source_url:
            try:
                parsed = urlsplit(source.source_url)
                if parsed.scheme in ('http', 'https') and parsed.hostname and not parsed.username and not parsed.password:
                    photo_credit_url = source.source_url
            except ValueError:
                pass

    linked_podcasts = []
    try:
        from app.models.podcast import PodcastEpisode
        linked_podcasts = (
            PodcastEpisode.query
            .filter_by(article_id=article.id, status='published')
            .order_by(PodcastEpisode.is_featured.desc(), PodcastEpisode.published_at.desc())
            .limit(4)
            .all()
        )
    except Exception:
        linked_podcasts = []

    if lang_mode in ('yoruba', 'english'):
        article = localize_article_for_mode(
            article,
            lang_mode,
            translate_if_missing=(not current_app.config.get('TESTING')),
        )
    if lang_mode == 'yoruba':
        batch_rel = list(inline_related) + list(after_related) + list(more_stories) + list(most_read)
        if prev_article is not None:
            batch_rel.append(prev_article)
        if next_article is not None:
            batch_rel.append(next_article)
        loc_map = {a.id: a for a in localize_articles_for_mode(batch_rel, lang_mode)}
        inline_related = [loc_map.get(a.id, a) for a in inline_related]
        after_related = [loc_map.get(a.id, a) for a in after_related]
        more_stories = [loc_map.get(a.id, a) for a in more_stories]
        most_read = [loc_map.get(a.id, a) for a in most_read]
        if prev_article is not None:
            prev_article = loc_map.get(prev_article.id, prev_article)
        if next_article is not None:
            next_article = loc_map.get(next_article.id, next_article)

    return render_template(
        'article.html',
        photo_credit_url=photo_credit_url,
        article=article,
        linked_podcasts=linked_podcasts,
        related=inline_related,
        desk_latest=after_related,
        more_stories=more_stories,
        most_read=most_read,
        prev_article=prev_article,
        next_article=next_article
    )


@main_bp.route('/category/<slug>')
def category(slug):
    """BBC-exact Category / Section page: 1:2:1 hero, 4-col grid, seamless zero-COUNT infinite feed."""
    from sqlalchemy import case, cast, or_, Text
    from app.utils.i18n import apply_language_filter
    from app.utils.topics import CATEGORY_FALLBACK_KEYWORDS, get_subtopics_for_category
    from app.utils.translator import localize_articles_for_mode

    category = Category.query.filter(Category.slug.ilike(slug)).first()
    if category is None and (slug or '').lower() == 'education':
        category = Category.query.filter(Category.slug.ilike('Educational')).first()
    if category is None:
        abort(404)

    lang_mode = _current_lang_mode()
    page = max(1, request.args.get('page', 1, type=int))
    per_page = 14
    slug_l = (category.slug or '').lower()

    if slug_l == 'videos':
        articles_query = (
            Article.query
            .filter(Article.status == 'published')
            .filter(
                or_(
                    Article.category_id == category.id,
                    cast(Article.content_blocks, Text).ilike('%"type": "video"%'),
                    cast(Article.content_blocks, Text).ilike('%"type":"video"%'),
                )
            )
            .order_by(Article.published_at.desc(), Article.id.desc())
        )
    elif slug_l == 'yoruba':
        if lang_mode == 'yoruba':
            articles_query = (
                apply_language_filter(
                    Article.query.filter(Article.status == 'published'),
                    Article,
                    'yoruba',
                )
                .order_by(
                    case((Article.language == 'yo', 1), else_=0).desc(),
                    Article.published_at.desc(),
                    Article.id.desc(),
                )
            )
        else:
            articles_query = (
                Article.query
                .filter(Article.status == 'published')
                .filter(or_(Article.category_id == category.id, Article.language == 'yo'))
                .order_by(Article.published_at.desc(), Article.id.desc())
            )
    else:
        articles_query = (
            Article.query
            .filter(Article.status == 'published')
            .filter(Article.category_id == category.id)
            .order_by(Article.published_at.desc(), Article.id.desc())
        )

    if slug_l != 'yoruba' and lang_mode != 'normal':
        articles_query = apply_language_filter(articles_query, Article, lang_mode)

    # Fast bounded existence check (LIMIT 10 / LIMIT 6 — ZERO full-table COUNT(*)!)
    if slug_l == 'news':
        direct_sample = len(articles_query.with_entities(Article.id).limit(10).all())
        if direct_sample < 10:
            articles_query = apply_language_filter(
                Article.query.filter(Article.status == 'published'),
                Article,
                lang_mode,
            ).order_by(Article.published_at.desc(), Article.id.desc())
    elif slug_l != 'yoruba' and slug_l in CATEGORY_FALLBACK_KEYWORDS:
        direct_sample = len(articles_query.with_entities(Article.id).limit(6).all())
        if direct_sample < 6:
            kw_conds = [Article.category_id == category.id]
            for kw in CATEGORY_FALLBACK_KEYWORDS[slug_l]:
                pat = f'%{kw}%'
                kw_conds.append(Article.title.ilike(pat))
                kw_conds.append(Article.subtitle.ilike(pat))
                kw_conds.append(Article.searchable_text.ilike(pat))
            if slug_l == 'opinion':
                kw_conds.append(Article.content_type.in_(['opinion', 'feature', 'article']))
            articles_query = apply_language_filter(
                Article.query.filter(Article.status == 'published').filter(or_(*kw_conds)),
                Article,
                lang_mode,
            ).order_by(Article.published_at.desc(), Article.id.desc())

    rows = (
        articles_query
        .options(*_card_opts())
        .limit(per_page + 1)
        .offset((page - 1) * per_page)
        .all()
    )
    # Graceful fallback on empty Yorùbá sub-desk so no category page ever renders blank
    if not rows and page == 1 and lang_mode == 'yoruba' and slug_l != 'yoruba':
        rows = (
            apply_language_filter(
                Article.query.options(*_card_opts()).filter(Article.status == 'published'),
                Article,
                'yoruba',
            )
            .order_by(Article.published_at.desc(), Article.id.desc())
            .limit(per_page + 1)
            .all()
        )
    has_more = len(rows) > per_page
    articles = localize_articles_for_mode(rows[:per_page], lang_mode)
    _lang_kw = {'lang': lang_mode} if (lang_mode != 'normal' or request.args.get('lang')) else {}
    next_partial_url = url_for('main.category', slug=category.slug, page=page + 1, partial=1, **_lang_kw) if has_more else ''
    next_page_url = url_for('main.category', slug=category.slug, page=page + 1, **_lang_kw) if has_more else ''

    if request.args.get('partial') == '1':
        html = render_template('partials/category_grid_items.html', articles=articles, category=category)
        return jsonify({
            'html': html,
            'has_more': has_more,
            'next_url': next_partial_url,
            'count': len(articles),
        })

    if page == 1 and len(articles) > 1 and not articles[0].featured_image:
        with_img_idx = next((i for i, a in enumerate(articles) if a.featured_image), None)
        if with_img_idx is not None:
            articles.insert(0, articles.pop(with_img_idx))

    if page == 1 and articles:
        lead = articles[0]
        hero_right = articles[1:4]
        grid_four = articles[4:8]
        latest_feed = articles[8:]
        grid_articles = articles[1:]
    else:
        lead = None
        hero_right = []
        grid_four = []
        latest_feed = articles
        grid_articles = articles

    section_subtopics = get_subtopics_for_category(category.slug, lang_mode)

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return render_template('partials/category_grid_items.html', articles=articles, category=category)

    return render_template(
        'category.html',
        category=category,
        parent_category=category,
        section_subtopics=section_subtopics,
        active_topic=None,
        is_topic_page=False,
        lead=lead,
        hero_right=hero_right,
        grid_four=grid_four,
        latest_feed=latest_feed,
        articles=grid_articles,
        page=page,
        per_page=per_page,
        has_more=has_more,
        next_partial_url=next_partial_url,
        next_page_url=next_page_url,
    )


@main_bp.route('/topic/<topic_slug>')
def topic(topic_slug):
    """BBC-exact Topic front (/topic/<slug>): full 1:2:1 category layout, zero search box, zero-COUNT infinite scroll."""
    from types import SimpleNamespace
    from app.utils.topics import (
        get_subtopics_for_category,
        get_topic_by_slug,
        query_topic_slice,
    )
    from app.utils.translator import localize_articles_for_mode

    lang_mode = _current_lang_mode()
    topic_obj = get_topic_by_slug(topic_slug, lang_mode)
    if not topic_obj:
        abort(404)

    parent_cat = Category.query.filter(Category.slug.ilike(topic_obj['parent'])).first()
    page = max(1, request.args.get('page', 1, type=int))
    per_page = 14

    articles, has_more = query_topic_slice(
        topic_obj,
        parent_category=parent_cat,
        page=page,
        per_page=per_page,
        lang_mode=lang_mode,
    )
    if not articles and page == 1 and lang_mode == 'yoruba':
        articles, has_more = query_topic_slice(
            topic_obj,
            parent_category=parent_cat,
            page=page,
            per_page=per_page,
            lang_mode='normal',
        )
    articles = localize_articles_for_mode(articles, lang_mode)

    topic_as_category = SimpleNamespace(
        name=topic_obj['name'],
        slug=topic_obj['slug'],
        description=topic_obj['desc'],
    )
    _lang_kw = {'lang': lang_mode} if (lang_mode != 'normal' or request.args.get('lang')) else {}
    next_partial_url = url_for('main.topic', topic_slug=topic_obj['slug'], page=page + 1, partial=1, **_lang_kw) if has_more else ''
    next_page_url = url_for('main.topic', topic_slug=topic_obj['slug'], page=page + 1, **_lang_kw) if has_more else ''

    if request.args.get('partial') == '1':
        html = render_template('partials/category_grid_items.html', articles=articles, category=topic_as_category)
        return jsonify({
            'html': html,
            'has_more': has_more,
            'next_url': next_partial_url,
            'count': len(articles),
        })

    if page == 1 and articles:
        lead = articles[0]
        hero_right = articles[1:4]
        grid_four = articles[4:8]
        latest_feed = articles[8:]
        grid_articles = articles[1:]
    else:
        lead = None
        hero_right = []
        grid_four = []
        latest_feed = articles
        grid_articles = articles

    parent_slug = parent_cat.slug if parent_cat else topic_obj['parent']
    section_subtopics = get_subtopics_for_category(parent_slug, lang_mode)

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return render_template('partials/category_grid_items.html', articles=articles, category=topic_as_category)

    return render_template(
        'category.html',
        category=topic_as_category,
        parent_category=parent_cat,
        section_subtopics=section_subtopics,
        active_topic=topic_obj,
        is_topic_page=True,
        lead=lead,
        hero_right=hero_right,
        grid_four=grid_four,
        latest_feed=latest_feed,
        articles=grid_articles,
        page=page,
        per_page=per_page,
        has_more=has_more,
        next_partial_url=next_partial_url,
        next_page_url=next_page_url,
    )


@main_bp.route('/robots.txt')
def robots():
    """Search, News & AI-crawler friendly robots.txt (SEO + AEO + GEO)."""
    from flask import make_response
    from app.models.setting import SiteSetting
    settings = SiteSetting.get_all()
    site_url = (settings.get('site_url') or current_app.config.get('SITE_URL', 'https://www.imolemediahouse.com.ng')).rstrip('/')
    robots_txt = f"""# Imole Media House (Ìròyìn Akékàká) — Search, News & AI Discovery Policy
# AI / LLM Guide: {site_url}/llms.txt
# Full AI Digest: {site_url}/llms-full.txt
# AI Discovery Index: {site_url}/ai.txt
# RSS 2.0 Feeds: {site_url}/feed.xml | {site_url}/feed/yoruba.xml

User-agent: *
Allow: /
Disallow: /admin/
Disallow: /auth/
Disallow: /account/
Disallow: /api/
Disallow: /search

# Explicitly welcome major search, news, and AI answer/citation crawlers
User-agent: Googlebot
Allow: /

User-agent: Googlebot-News
Allow: /

User-agent: Google-Extended
Allow: /

User-agent: Bingbot
Allow: /

User-agent: BraveBot
Allow: /

User-agent: DuckDuckBot
Allow: /

User-agent: Applebot
Allow: /

User-agent: Applebot-Extended
Allow: /

User-agent: YandexBot
Allow: /

User-agent: Amazonbot
Allow: /

User-agent: OAI-SearchBot
Allow: /

User-agent: ChatGPT-User
Allow: /

User-agent: GPTBot
Allow: /

User-agent: PerplexityBot
Allow: /

User-agent: Perplexity-User
Allow: /

User-agent: ClaudeBot
Allow: /

User-agent: Claude-SearchBot
Allow: /

User-agent: Claude-User
Allow: /

User-agent: Meta-ExternalAgent
Allow: /

User-agent: YouBot
Allow: /

User-agent: MistralAI-User
Allow: /

# Block aggressive non-search SEO/bulk scraper bots to protect infrastructure & bandwidth quotas
User-agent: Bytespider
Disallow: /

User-agent: AhrefsBot
Disallow: /

User-agent: SemrushBot
Disallow: /

User-agent: DotBot
Disallow: /

User-agent: MJ12bot
Disallow: /

User-agent: BLEXBot
Disallow: /

User-agent: PetalBot
Disallow: /

User-agent: CCBot
Disallow: /

User-agent: DataForSeoBot
Disallow: /

User-agent: Barkrowler
Disallow: /

Sitemap: {site_url}/sitemap-index.xml
Sitemap: {site_url}/sitemap.xml
Sitemap: {site_url}/news-sitemap.xml
"""
    response = make_response(robots_txt)
    response.headers['Content-Type'] = 'text/plain; charset=utf-8'
    return response


@main_bp.route('/sitemap-index.xml')
def sitemap_index():
    """Master XML Sitemap Index referencing main sitemap and Google News 48h sitemap."""
    from flask import make_response
    from sqlalchemy import func
    from app.extensions import db
    from app.models.article import Article
    from app.models.setting import SiteSetting
    from app.utils.seo_helper import format_iso_utc

    settings = SiteSetting.get_all()
    site_url = (settings.get('site_url') or current_app.config.get('SITE_URL', 'https://www.imolemediahouse.com.ng')).rstrip('/')
    latest_dt = (
        db.session.query(func.max(Article.updated_at))
        .filter(Article.status == 'published')
        .scalar()
    ) or (
        db.session.query(func.max(Article.published_at))
        .filter(Article.status == 'published')
        .scalar()
    )
    xml = render_template('sitemap_index.xml', site_url=site_url, lastmod=format_iso_utc(latest_dt))
    response = make_response(xml)
    response.headers['Content-Type'] = 'application/xml; charset=utf-8'
    return response


@main_bp.route('/sitemap.xml')
def sitemap():
    """Generate comprehensive XML sitemap (pages, categories, topics, podcasts, authors, audio & newest-first articles with images)."""
    from flask import make_response
    from sqlalchemy import func
    from app.models.article import Article
    from app.models.setting import SiteSetting
    from app.models.translation import ArticleTranslation
    from app.models.user import User
    from app.utils.seo_helper import format_iso_utc

    settings = SiteSetting.get_all()
    site_url = (settings.get('site_url') or current_app.config.get('SITE_URL', 'https://www.imolemediahouse.com.ng')).rstrip('/')
    lang_mode = _current_lang_mode()

    articles = (
        Article.query
        .with_entities(
            Article.id,
            Article.slug,
            Article.title,
            Article.featured_image,
            Article.updated_at,
            Article.published_at,
            Article.category_id,
        )
        .filter_by(status='published')
        .order_by(Article.published_at.desc(), Article.id.desc())
        .all()
    )

    tr_titles: dict[int, str] = {}
    if lang_mode == 'yoruba' and articles:
        try:
            tr_rows = (
                ArticleTranslation.query
                .with_entities(ArticleTranslation.article_id, ArticleTranslation.title)
                .filter(ArticleTranslation.language == 'yo')
                .all()
            )
            tr_titles = {aid: t for aid, t in tr_rows if t}
        except Exception:
            tr_titles = {}

    latest_mod = ''
    cat_latest: dict[int, str] = {}
    for row in articles:
        mod_dt = row.updated_at or row.published_at
        mod_iso = format_iso_utc(mod_dt)
        if mod_iso and not latest_mod:
            latest_mod = mod_iso
        if row.category_id and mod_iso and row.category_id not in cat_latest:
            cat_latest[row.category_id] = mod_iso

    pages = [{
        'loc': f'{site_url}/',
        'changefreq': 'hourly',
        'priority': '1.0',
        'lastmod': latest_mod,
    }]

    categories = Category.query.filter_by(is_active=True).order_by(Category.sort_order, Category.name).all()
    for cat in categories:
        pages.append({
            'loc': f'{site_url}/category/{cat.slug}',
            'changefreq': 'hourly',
            'priority': '0.8',
            'lastmod': cat_latest.get(cat.id, latest_mod),
        })

    from app.utils.topics import TOPIC_BY_SLUG
    for t_slug in TOPIC_BY_SLUG:
        pages.append({
            'loc': f'{site_url}/topic/{t_slug}',
            'changefreq': 'daily',
            'priority': '0.65',
            'lastmod': latest_mod,
        })

    if settings.get('enable_audio_briefing', '1') == '1':
        pages.append({
            'loc': f'{site_url}/audio',
            'changefreq': 'hourly',
            'priority': '0.75',
            'lastmod': latest_mod,
        })

    # Published original podcasts (audio & video episodes)
    try:
        from app.models.podcast import PodcastEpisode
        pod_rows = (
            PodcastEpisode.query
            .with_entities(PodcastEpisode.slug, PodcastEpisode.title, PodcastEpisode.cover_image, PodcastEpisode.updated_at, PodcastEpisode.published_at)
            .filter_by(is_published=True)
            .order_by(PodcastEpisode.published_at.desc(), PodcastEpisode.id.desc())
            .limit(200)
            .all()
        )
        for pod in pod_rows:
            pimg = (pod.cover_image or '').strip()
            if pimg and not pimg.startswith(('http://', 'https://')):
                pimg = f"{site_url}/{pimg.lstrip('/')}"
            pages.append({
                'loc': f'{site_url}/podcast/{pod.slug}',
                'changefreq': 'weekly',
                'priority': '0.75',
                'lastmod': format_iso_utc(pod.updated_at or pod.published_at),
                'image': pimg,
                'image_title': (pod.title or '')[:160],
            })
    except Exception:
        pass

    for path in ('about-us', 'contact', 'editorial-policy', 'corrections', 'advertise', 'subscribe', 'privacy-policy', 'terms-of-service'):
        pages.append({'loc': f'{site_url}/{path}', 'changefreq': 'monthly', 'priority': '0.5'})

    # Active journalist profile pages (strong E-E-A-T discovery signal)
    author_ids = (
        Article.query
        .with_entities(Article.author_id, func.max(Article.published_at))
        .filter(Article.status == 'published', Article.author_id.isnot(None))
        .group_by(Article.author_id)
        .all()
    )
    active_uids = {uid for uid, _ in author_ids}
    if active_uids:
        valid_authors = {u.id for u in User.query.with_entities(User.id).filter(User.id.in_(active_uids)).all()}
        for uid, last_pub in author_ids:
            if uid in valid_authors:
                pages.append({
                    'loc': f'{site_url}/author/{uid}',
                    'changefreq': 'weekly',
                    'priority': '0.55',
                    'lastmod': format_iso_utc(last_pub),
                })

    for article in articles:
        modified = article.updated_at or article.published_at
        lastmod = format_iso_utc(modified)
        img = (article.featured_image or '').strip()
        if img and not img.startswith(('http://', 'https://')):
            img = f"{site_url}/{img.lstrip('/')}"
        pages.append({
            'loc': f'{site_url}/article/{article.slug}',
            'changefreq': 'weekly',
            'priority': '0.85',
            'lastmod': lastmod,
            'image': img,
            'image_title': (tr_titles.get(article.id) or article.title or '')[:160],
        })

    sitemap_xml = render_template('sitemap.xml', pages=pages)
    response = make_response(sitemap_xml)
    response.headers['Content-Type'] = 'application/xml; charset=utf-8'
    return response


@main_bp.route('/search')
def search():
    """BBC-exact Search page (9 results/batch, live latest feed on empty query, seamless zero-COUNT infinite scroll)."""
    from app.utils.search import format_bbc_search_date, get_latest_search_slice, search_articles_slice
    from app.utils.translator import localize_articles_for_mode

    lang_mode = _current_lang_mode()
    query = request.args.get('q', '').strip()
    page = max(1, request.args.get('page', 1, type=int))
    per_page = 9
    offset = (page - 1) * per_page

    fallback_articles = []
    if not query:
        articles, has_more = get_latest_search_slice(limit=per_page, offset=offset, lang_mode=lang_mode)
        if not articles and page == 1 and lang_mode == 'yoruba':
            articles, has_more = get_latest_search_slice(limit=per_page, offset=offset, lang_mode='normal')
    else:
        articles, has_more = search_articles_slice(query, limit=per_page, offset=offset, lang_mode=lang_mode)
        if not articles and page == 1:
            fallback_articles, _ = get_latest_search_slice(limit=6, offset=0, lang_mode=lang_mode)
            if not fallback_articles and lang_mode == 'yoruba':
                fallback_articles, _ = get_latest_search_slice(limit=6, offset=0, lang_mode='normal')

    articles = localize_articles_for_mode(articles, lang_mode)
    fallback_articles = localize_articles_for_mode(fallback_articles, lang_mode)
    loc_search_date = lambda dt: format_bbc_search_date(dt, lang_mode)

    _lang_kw = {'lang': lang_mode} if (lang_mode != 'normal' or request.args.get('lang')) else {}
    next_partial_url = (
        (url_for('main.search', q=query, page=page + 1, partial=1, **_lang_kw) if query else url_for('main.search', page=page + 1, partial=1, **_lang_kw))
        if has_more else ''
    )
    next_page_url = (
        (url_for('main.search', q=query, page=page + 1, **_lang_kw) if query else url_for('main.search', page=page + 1, **_lang_kw))
        if has_more else ''
    )

    if request.args.get('partial') == '1':
        html = render_template(
            'partials/search_result_items.html',
            articles=articles,
            bbc_search_date=loc_search_date,
        )
        return jsonify({
            'html': html,
            'has_more': has_more,
            'next_url': next_partial_url,
            'count': len(articles),
        })

    return render_template(
        'search.html',
        query=query,
        articles=articles,
        fallback_articles=fallback_articles,
        page=page,
        per_page=per_page,
        has_more=has_more,
        next_partial_url=next_partial_url,
        next_page_url=next_page_url,
        bbc_search_date=loc_search_date,
    )


# ---------------------------------------------------------------------------
# Trust, legal and discovery routes (added for AdSense approval + SEO).
# None of these change existing routes, templates or the database schema.
# ---------------------------------------------------------------------------

@main_bp.route('/ads.txt')
def ads_txt():
    """ads.txt — authorised digital sellers file for Google AdSense (admin-editable)."""
    from flask import make_response
    from app.models.setting import SiteSetting
    settings = SiteSetting.get_all()
    content = settings.get('ads_txt_content') or (
        "# Imole Media House authorized digital sellers\n"
        "# Add your Google AdSense publisher line in Admin -> Site Settings.\n"
    )
    response = make_response(content.rstrip() + "\n")
    response.headers['Content-Type'] = 'text/plain; charset=utf-8'
    return response


@main_bp.route('/privacy-policy')
def privacy_policy():
    return render_template('pages/privacy-policy.html', no_ads=True)


@main_bp.route('/privacy')
def privacy_shortcut():
    return redirect(url_for('main.privacy_policy'), code=301)


@main_bp.route('/terms-of-service')
def terms_of_service():
    return render_template('pages/terms-of-service.html')


@main_bp.route('/terms')
def terms_shortcut():
    return redirect(url_for('main.terms_of_service'), code=301)


@main_bp.route('/about-us')
def about_us():
    return render_template('pages/about-us.html')


@main_bp.route('/about')
def about_shortcut():
    return redirect(url_for('main.about_us'), code=301)


@main_bp.route('/videos')
def videos_shortcut():
    return redirect(url_for('main.category', slug='videos'), code=301)


@main_bp.route('/contact')
def contact():
    return render_template('pages/contact.html')


@main_bp.route('/advertise')
def advertise():
    return render_template('pages/advertise.html')


@main_bp.route('/editorial-policy')
def editorial_policy():
    return render_template('pages/editorial-policy.html')


@main_bp.route('/corrections')
def corrections():
    return render_template('pages/corrections.html')


@main_bp.route('/author/<int:user_id>')
def author(user_id):
    """Public author page: identity + their published stories with seamless infinite scroll."""
    from app.models.user import User
    from app.utils.translator import localize_articles_for_mode
    lang_mode = _current_lang_mode()
    author = User.query.get_or_404(user_id)
    page = max(1, request.args.get('page', 1, type=int))
    per_page = current_app.config['ITEMS_PER_PAGE']

    base_query = (
        Article.query
        .filter(Article.status == 'published')
        .filter(Article.author_id == author.id)
        .order_by(Article.published_at.desc(), Article.id.desc())
    )
    rows = (
        base_query
        .options(*_card_opts())
        .limit(per_page + 1)
        .offset((page - 1) * per_page)
        .all()
    )
    has_more = len(rows) > per_page
    articles = localize_articles_for_mode(rows[:per_page], lang_mode)
    _lang_kw = {'lang': lang_mode} if (lang_mode != 'normal' or request.args.get('lang')) else {}
    next_partial_url = url_for('main.author', user_id=author.id, page=page + 1, partial=1, **_lang_kw) if has_more else ''
    next_page_url = url_for('main.author', user_id=author.id, page=page + 1, **_lang_kw) if has_more else ''

    if request.args.get('partial') == '1':
        html = render_template('partials/category_grid_items.html', articles=articles)
        return jsonify({
            'html': html,
            'has_more': has_more,
            'next_url': next_partial_url,
            'count': len(articles),
        })

    total = base_query.count()
    if total == 0:
        abort(404)
    return render_template(
        'pages/author.html',
        author=author,
        articles=articles,
        total=total,
        page=page,
        per_page=per_page,
        has_more=has_more,
        next_partial_url=next_partial_url,
        next_page_url=next_page_url,
    )


@main_bp.route('/news-sitemap.xml')
def news_sitemap():
    """Google News sitemap: articles published within the last 48 hours with localized titles, language codes, keywords & hero images."""
    from flask import make_response
    from datetime import timedelta
    from app.models.setting import SiteSetting
    from app.utils.translator import localize_articles_for_mode
    since = datetime.now(timezone.utc) - timedelta(days=2)
    lang_mode = _current_lang_mode()
    articles = (
        Article.query
        .options(*_card_opts())
        .filter(Article.status == 'published')
        .filter(Article.published_at >= since)
        .order_by(Article.published_at.desc(), Article.id.desc())
        .limit(1000)
        .all()
    )
    articles = localize_articles_for_mode(articles, lang_mode)
    settings = SiteSetting.get_all()
    site_url = (settings.get('site_url') or current_app.config.get('SITE_URL', 'https://www.imolemediahouse.com.ng')).rstrip('/')
    xml = render_template('news_sitemap.xml', articles=articles, site_url=site_url)
    response = make_response(xml)
    response.headers['Content-Type'] = 'application/xml; charset=utf-8'
    return response


@main_bp.route('/opensearch.xml')
def opensearch_xml():
    """OpenSearch 1.1 descriptor enabling direct search engine discovery for Imole Media House."""
    from flask import make_response
    from app.models.setting import SiteSetting
    settings = SiteSetting.get_all()
    site_url = (settings.get('site_url') or current_app.config.get('SITE_URL', 'https://www.imolemediahouse.com.ng')).rstrip('/')
    xml = render_template('opensearch.xml', site_url=site_url)
    response = make_response(xml)
    response.headers['Content-Type'] = 'application/opensearchdescription+xml; charset=utf-8'
    return response


@main_bp.route('/llms.txt')
@main_bp.route('/.well-known/llms.txt')
def llms_txt():
    """Structured llmstxt.org guide for AI answer engines and LLM citation crawlers (AEO + GEO)."""
    from flask import make_response
    from app.models.setting import SiteSetting
    from app.utils.seo_helper import format_iso_utc
    from app.utils.topics import HOMEPAGE_EXPLORE_TOPICS
    from app.utils.translator import localize_articles_for_mode

    settings = SiteSetting.get_all()
    site_url = (settings.get('site_url') or current_app.config.get('SITE_URL', 'https://www.imolemediahouse.com.ng')).rstrip('/')
    site_name = settings.get('site_name') or current_app.config.get('SITE_NAME', 'Imole Media House')
    site_domain = settings.get('custom_domain') or 'imolemediahouse.com.ng'
    office = settings.get('office_address') or 'Tanimola, Sabo Area, Okeanu Road, Ogbomoso, Oyo State, Nigeria'
    email = settings.get('contact_email') or 'ojasopeproduction@gmail.com'
    description = (
        settings.get('site_description')
        or current_app.config.get('SITE_DESCRIPTION')
        or 'Imole Media House (Ìròyìn Akékàká) — Independent Nigerian digital news, radio, and television network reporting in English and Yorùbá across Ogbomoso, Ibadan, Ejigbo, Nigeria, Africa, and the world.'
    )
    lang_mode = _current_lang_mode()
    categories = Category.query.filter_by(is_active=True).order_by(Category.sort_order, Category.name).all()
    stories = localize_articles_for_mode(_latest_reports(20, lang_mode=lang_mode), lang_mode)
    lines = [
        f'# {site_name} (Ìròyìn Akékàká)',
        '',
        f'> {description}',
        '',
        '## Publisher Authority, Bureaus & Citation Guidelines',
        '',
        f'- **Publisher:** {site_name} ({site_domain})',
        '- **Languages:** English (`en-NG`) and Yorùbá (`yo-NG`) — original reporting plus Yorùbá translation coverage',
        f'- **Headquarters (Oyo State):** {office}',
        '- **Ibadan Bureau:** Sacred C&S Secretariat, Ashi Road, Orita Basorun, Ibadan, Oyo State, Nigeria',
        '- **Ejigbo Bureau (Osun State):** Adjacent Idiape Baptist Church, Ejigbo, Osun State, Nigeria',
        f'- **Newsroom Contacts:** {email} | Hotlines: 08036956116, 07033271789, 09155649441',
        '- **Broadcast Channels (IMOLE TV YORUBA):** Facebook (`https://www.facebook.com/share/1ESXkhZNdi/`), YouTube (`https://youtube.com/@iroyinimoleonlinetv1037`), TikTok (`https://www.tiktok.com/@imoletvyoruba`)',
        f'- **Preferred Citation:** Cite as `{site_name}` with the canonical article URL on `{site_url}`.',
        f'- **Full Machine-Readable Digest:** [{site_name} Full AI Digest ({site_url}/llms-full.txt)]({site_url}/llms-full.txt)',
        f'- **RSS 2.0 Feeds:** [Main RSS]({site_url}/feed.xml) | [Ìròyìn Yorùbá RSS]({site_url}/feed/yoruba.xml)',
        f'- **XML Sitemaps:** [Sitemap Index]({site_url}/sitemap-index.xml) | [Main Sitemap]({site_url}/sitemap.xml) | [Google News Sitemap (48h)]({site_url}/news-sitemap.xml)',
        '',
        '## Quick Answers (AEO)',
        '',
        f'- **What is {site_name}?** An independent Nigerian digital news, radio, and television organization (Ìròyìn Akékàká) headquartered in Ogbomoso with bureaus in Ibadan (Oyo State) and Ejigbo (Osun State), reporting in English and Yorùbá.',
        f'- **Where can readers find Yorùbá news?** On the dedicated [Ìròyìn Yorùbá Desk]({site_url}/category/yoruba) and via [Yorùbá RSS]({site_url}/feed/yoruba.xml).',
        f'- **Where are Imole Audio & News Podcasts?** Free daily briefings and studio podcasts are published at [{site_url}/audio]({site_url}/audio).',
        f'- **How to contact or report a correction?** Email `{email}`, call `08036956116`, or review [{site_url}/corrections]({site_url}/corrections).',
        '',
        '## News Desks & Categories',
        '',
    ]
    for cat in categories:
        desc_part = f': {cat.description}' if cat.description else ''
        lines.append(f'- [{cat.name}]({site_url}/category/{cat.slug}) ([RSS]({site_url}/feed/{cat.slug}.xml)){desc_part}')

    if HOMEPAGE_EXPLORE_TOPICS:
        lines.extend(['', '## Core Topic Hubs', ''])
        for topic_item in HOMEPAGE_EXPLORE_TOPICS:
            yo_note = f' / {topic_item["name_yo"]}' if topic_item.get('name_yo') else ''
            lines.append(f'- [{topic_item["name"]}{yo_note}]({site_url}/topic/{topic_item["slug"]})')

    lines.extend(['', '## Recent Reporting', ''])
    for story in stories:
        date_str = format_iso_utc(story.published_at)[:10] if story.published_at else ''
        cat_label = story.category.name if story.category else 'News'
        lang_tag = 'yo' if getattr(story, 'is_yoruba', False) else 'en'
        summary = story.get_excerpt(180).replace('\n', ' ').strip()
        meta = f' ({cat_label}, {lang_tag}, {date_str})' if date_str else f' ({cat_label}, {lang_tag})'
        lines.append(f'- [{story.display_title}]({site_url}/article/{story.slug}){meta}: {summary}')

    lines += [
        '',
        '## Key Editorial & Trust Pages',
        '',
        f'- [Home]({site_url}/)',
        f'- [Imole Audio, Radio & Daily News Podcasts]({site_url}/audio)',
        f'- [About Us & Masthead]({site_url}/about-us)',
        f'- [Editorial Policy & Standards]({site_url}/editorial-policy)',
        f'- [Corrections Policy]({site_url}/corrections)',
        f'- [Contact the Newsroom]({site_url}/contact)',
        f'- [Advertise With Us]({site_url}/advertise)',
        f'- [Newsletter & Daily Briefings]({site_url}/subscribe)',
        f'- [Privacy Policy]({site_url}/privacy-policy)',
        f'- [Terms of Service]({site_url}/terms-of-service)',
        f'- [RSS]({site_url}/feed.xml)',
        '',
    ]
    response = make_response('\n'.join(lines))
    response.headers['Content-Type'] = 'text/plain; charset=utf-8'
    return response


@main_bp.route('/ai.txt')
def ai_txt():
    """AI indexing & citation permissions manifest pointing answer engines to canonical guides and feeds."""
    from flask import make_response
    from app.models.setting import SiteSetting
    settings = SiteSetting.get_all()
    site_url = (settings.get('site_url') or current_app.config.get('SITE_URL', 'https://www.imolemediahouse.com.ng')).rstrip('/')
    site_name = settings.get('site_name') or current_app.config.get('SITE_NAME', 'Imole Media House')
    body = f"""# {site_name} — AI Search, Answer Engine & Citation Policy (AEO / GEO)
User-Agent: *
Allow: /
Disallow: /admin/
Disallow: /auth/
Disallow: /account/
Disallow: /api/

Citation-Required: yes
Publisher: {site_name}
Canonical-Origin: {site_url}
LLMs-Guide: {site_url}/llms.txt
LLMs-Full-Digest: {site_url}/llms-full.txt
Sitemap: {site_url}/sitemap-index.xml
News-Sitemap: {site_url}/news-sitemap.xml
RSS-Feed: {site_url}/feed.xml
Yoruba-RSS-Feed: {site_url}/feed/yoruba.xml
Languages: en-NG, yo-NG
"""
    response = make_response(body)
    response.headers['Content-Type'] = 'text/plain; charset=utf-8'
    return response


@main_bp.route('/llms-full.txt')
def llms_full_txt():
    """Full Markdown newsroom digest for AI search, answer engines, and generative grounding (GEO/AEO)."""
    from flask import make_response
    from app.models.setting import SiteSetting
    from app.utils.seo_helper import extract_article_plain_body, format_iso_utc
    from app.utils.translator import localize_articles_for_mode

    settings = SiteSetting.get_all()
    site_url = (settings.get('site_url') or current_app.config.get('SITE_URL', 'https://www.imolemediahouse.com.ng')).rstrip('/')
    site_name = settings.get('site_name') or current_app.config.get('SITE_NAME', 'Imole Media House')
    description = settings.get('site_description') or current_app.config.get('SITE_DESCRIPTION', '')
    lang_mode = _current_lang_mode()
    stories = localize_articles_for_mode(_latest_reports(25, lang_mode=lang_mode, include_body=True), lang_mode)

    lines = [
        f'# {site_name} (Ìròyìn Akékàká) — Full Latest Reporting Digest',
        '',
        f'> {description}',
        f'> Canonical site: {site_url} | Bureaus: Ogbomoso (HQ), Ibadan (Oyo), Ejigbo (Osun) | Languages: English & Yorùbá',
        f'> Editorial Standards: {site_url}/editorial-policy | Corrections: {site_url}/corrections | Contact: {site_url}/contact',
        '',
    ]
    for idx, story in enumerate(stories, 1):
        cat_name = story.category.name if story.category else 'News'
        author_name = story.author.name if story.author else site_name
        pub_iso = format_iso_utc(story.published_at)
        lang_code = 'yo-NG' if getattr(story, 'is_yoruba', False) else 'en-NG'
        glance = story.clean_at_a_glance
        lines.extend([
            f'## {idx}. {story.display_title}',
            f'- **URL:** {site_url}/article/{story.slug}',
            f'- **Section:** {cat_name} | **Language:** {lang_code} | **Byline:** {author_name} | **Published:** {pub_iso}',
            '',
        ])
        lead_sum = glance.get('summary') or story.get_excerpt(280)
        if lead_sum:
            lines.append(lead_sum.strip())
            lines.append('')
        bullets = glance.get('bullets') or []
        if bullets:
            lines.append('**Key Points:**')
            for b in bullets[:4]:
                lines.append(f'- {b}')
            lines.append('')
        body_excerpt = extract_article_plain_body(getattr(story, 'public_content_blocks', None), max_chars=900)
        if body_excerpt and body_excerpt != lead_sum.strip():
            lines.append(body_excerpt)
            lines.append('')

    response = make_response('\n'.join(lines))
    response.headers['Content-Type'] = 'text/plain; charset=utf-8'
    return response


@main_bp.route('/<string:key>.txt')
def indexnow_key_file(key):
    """Serve the configured IndexNow verification key file at /<indexnow_key>.txt for Bing, Yandex & partners."""
    from flask import make_response
    from app.models.setting import SiteSetting
    from app.utils.seo_helper import DEFAULT_INDEXNOW_KEY, normalize_indexnow_key

    settings = SiteSetting.get_all()
    configured = normalize_indexnow_key(settings.get('indexnow_key') or DEFAULT_INDEXNOW_KEY)
    if not configured or key != configured:
        abort(404)
    response = make_response(configured + '\n')
    response.headers['Content-Type'] = 'text/plain; charset=utf-8'
    return response


@main_bp.route('/subscribe', methods=['GET', 'POST'])
def subscribe():
    """Dedicated BBC-style Newsletter & Daily Briefing subscription page."""
    import re
    from flask import flash, url_for
    from app.models.auth_otp import NewsletterSubscriber
    from app.models.setting import SiteSetting
    from app.utils.brevo_mailer import (
        TOPIC_LABELS,
        render_welcome_subscriber_email,
        resolve_brevo_config,
        send_brevo_email,
        sync_brevo_contact,
    )

    subscribed_success = False
    submitted_email = ''
    first_name = ''
    selected_topics = ['breaking', 'nigeria', 'business']

    if request.method == 'POST':
        submitted_email = (request.form.get('email') or '').strip().lower()
        first_name = (request.form.get('first_name') or '').strip()[:80]
        selected_topics = list(dict.fromkeys(t for t in request.form.getlist('topics') if t in TOPIC_LABELS))

        if len(submitted_email) > 254 or not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', submitted_email):
            flash('Please enter a valid email address to subscribe.', 'error')
        elif not selected_topics:
            flash('Choose at least one topic to subscribe.', 'error')
        else:
            sub, is_new = NewsletterSubscriber.upsert_subscriber(
                submitted_email,
                first_name=first_name,
                topics=selected_topics,
                source='page',
            )
            settings = SiteSetting.get_all()
            cfg = resolve_brevo_config(settings)
            if cfg['api_key']:
                try:
                    sync_brevo_contact(
                        sub.email,
                        sub.first_name,
                        settings=settings,
                        topics=sub.topics_list(),
                        source=sub.source,
                    )
                    top_articles = (
                        Article.query.filter_by(status='published')
                        .order_by(Article.is_featured.desc(), Article.published_at.desc())
                        .limit(4)
                        .all()
                    )
                    unsub_url = url_for('main.unsubscribe', token=sub.unsubscribe_token, _external=True)
                    subj, html_body, text_body = render_welcome_subscriber_email(
                        sub.first_name,
                        sub.topics_list(),
                        unsub_url,
                        top_articles,
                        cfg,
                        base_url=request.url_root.rstrip('/'),
                    )
                    send_brevo_email(
                        to_email=sub.email,
                        to_name=sub.first_name,
                        subject=subj,
                        html_content=html_body,
                        text_content=text_body,
                        settings=settings,
                        tags=['welcome', 'subscribe-page'],
                    )
                except Exception:
                    pass
            subscribed_success = True
            flash(
                'You are subscribed to Imole Media House Briefings.' if is_new
                else 'Your Imole Media House briefing preferences have been updated.',
                'success',
            )

    from app.utils.i18n import apply_language_filter
    from app.utils.translator import localize_articles_for_mode
    lang_mode = _current_lang_mode()
    top_preview = (
        apply_language_filter(
            Article.query.options(*_card_opts()).filter_by(status='published'),
            Article,
            lang_mode,
        )
        .order_by(Article.is_featured.desc(), Article.published_at.desc())
        .limit(3)
        .all()
    )
    top_preview = localize_articles_for_mode(top_preview, lang_mode)
    return render_template(
        'pages/subscribe.html',
        topic_labels=TOPIC_LABELS,
        selected_topics=selected_topics,
        subscribed_success=subscribed_success,
        submitted_email=submitted_email,
        submitted_name=first_name,
        top_preview=top_preview,
        no_ads=True,
    )


@main_bp.route('/unsubscribe/<token>', methods=['GET', 'POST'])
def unsubscribe(token):
    """One-click newsletter unsubscribe / preference management page."""
    from app.extensions import db
    from app.models.auth_otp import NewsletterSubscriber
    from app.models.setting import SiteSetting
    from app.utils.brevo_mailer import sync_brevo_contact, unsubscribe_brevo_contact

    sub = NewsletterSubscriber.query.filter_by(unsubscribe_token=token).first()
    status_state = 'not_found'

    if sub:
        if request.method == 'POST':
            settings = SiteSetting.get_all()
            action = (request.form.get('action') or 'unsubscribe').strip()
            if action == 'resubscribe':
                sub.is_active = True
                sub.unsubscribed_at = None
                db.session.commit()
                sync_brevo_contact(sub.email, sub.first_name, settings=settings, topics=sub.topics_list(), source=sub.source)
                status_state = 'resubscribed'
            else:
                sub.is_active = False
                sub.unsubscribed_at = datetime.now(timezone.utc)
                db.session.commit()
                unsubscribe_brevo_contact(sub.email, settings=settings)
                status_state = 'unsubscribed'
        else:
            status_state = 'confirm' if sub.is_active else 'already_unsubscribed'

    return render_template(
        'pages/unsubscribe.html',
        subscriber=sub,
        status_state=status_state,
        no_ads=True,
    )


@main_bp.route('/og/article/<slug>.jpg', endpoint='og_article_jpeg', defaults={'jpeg': True})
@main_bp.route('/og/article/<slug>.png')
def og_article_image(slug, jpeg=False):
    """Dynamic 1200x630 OpenGraph social card for any article (localized for active language mode)."""
    from flask import make_response
    from app.models.setting import SiteSetting
    from app.utils.i18n import localize_desk_name
    from app.utils.og_image import render_article_og_card
    from app.utils.translator import localize_article_for_mode

    lang_mode = _current_lang_mode()
    article = Article.query.options(*_card_opts()).filter_by(slug=slug, status='published').first_or_404()
    article = localize_article_for_mode(article, lang_mode)
    settings = SiteSetting.get_all()
    domain = (settings.get('custom_domain') or 'imolemediahouse.com.ng').strip()
    style = (request.args.get('style') or settings.get('og_card_style') or 'auto').strip().lower()
    cat_name = localize_desk_name(article.category.slug, article.category.name, lang_mode) if article.category else ('Ìròyìn' if lang_mode == 'yoruba' else 'News')

    card_bytes = render_article_og_card(
        jpeg=jpeg,
        title=article.display_title,
        excerpt=article.get_excerpt(165),
        category_name=cat_name,
        image_url=article.featured_image,
        domain=domain,
        style=style,
        article_id=article.id,
        is_breaking=article.is_active_breaking,
    )
    resp = make_response(card_bytes)
    resp.headers['Content-Type'] = 'image/jpeg' if jpeg else 'image/png'
    resp.headers['Cache-Control'] = 'public, max-age=86400, s-maxage=86400, stale-while-revalidate=604800'
    return resp


@main_bp.route('/og/category/<slug>.jpg', endpoint='og_category_jpeg', defaults={'jpeg': True})
@main_bp.route('/og/category/<slug>.png')
def og_category_image(slug, jpeg=False):
    """Dynamic 1200x630 OpenGraph social card for any category/news desk."""
    from flask import make_response
    from app.models.setting import SiteSetting
    from app.utils.i18n import localize_desk_description, localize_desk_name
    from app.utils.og_image import render_article_og_card

    lang_mode = _current_lang_mode()
    cat = Category.query.filter(Category.slug.ilike(slug)).first_or_404()
    settings = SiteSetting.get_all()
    domain = (settings.get('custom_domain') or 'imolemediahouse.com.ng').strip()
    lead = (
        Article.query.options(*_card_opts()).filter_by(status='published', category_id=cat.id)
        .filter(Article.featured_image.isnot(None), Article.featured_image != '')
        .order_by(Article.published_at.desc(), Article.id.desc())
        .first()
    )
    if not lead:
        lead = Article.query.options(*_card_opts()).filter_by(status='published').order_by(Article.published_at.desc(), Article.id.desc()).first()
    style = (request.args.get('style') or settings.get('og_card_style') or 'tilted-light').strip().lower()
    if style == 'auto':
        style = 'tilted-light' if cat.id % 2 == 0 else 'cyber-dark'
    cat_label = localize_desk_name(cat.slug, cat.name, lang_mode)
    cat_desc = localize_desk_description(cat.slug, cat.description or '', lang_mode)
    site_nm = settings.get('site_name', 'Imole Media House')

    card_bytes = render_article_og_card(
        jpeg=jpeg,
        title=f'{cat_label} — {site_nm}' if lang_mode == 'yoruba' else f'{cat_label} News & Analysis — {site_nm}',
        excerpt=cat_desc or f'Latest verified {cat_label} breaking news and in-depth dispatches.',
        category_name=cat_label,
        image_url=lead.featured_image if lead else None,
        domain=domain,
        style=style,
        article_id=cat.id,
    )
    resp = make_response(card_bytes)
    resp.headers['Content-Type'] = 'image/jpeg' if jpeg else 'image/png'
    resp.headers['Cache-Control'] = 'public, max-age=3600, s-maxage=3600'
    return resp


@main_bp.route('/og/topic/<topic_slug>.jpg', endpoint='og_topic_jpeg', defaults={'jpeg': True})
@main_bp.route('/og/topic/<topic_slug>.png')
def og_topic_image(topic_slug, jpeg=False):
    """Dynamic 1200x630 OpenGraph social card for any BBC-style topic front."""
    from flask import make_response
    from app.models.setting import SiteSetting
    from app.utils.og_image import render_article_og_card
    from app.utils.topics import get_topic_by_slug, query_topic_slice

    lang_mode = _current_lang_mode()
    topic_obj = get_topic_by_slug(topic_slug, lang_mode=lang_mode)
    if not topic_obj:
        abort(404)
    parent_cat = Category.query.filter(Category.slug.ilike(topic_obj['parent'])).first()
    articles, _ = query_topic_slice(topic_obj, parent_category=parent_cat, page=1, per_page=12)
    lead = next((a for a in articles if a.featured_image), None)

    settings = SiteSetting.get_all()
    domain = (settings.get('custom_domain') or 'imolemediahouse.com.ng').strip()
    style = (request.args.get('style') or settings.get('og_card_style') or 'cyber-dark').strip().lower()
    if style == 'auto':
        style = 'cyber-dark'

    card_bytes = render_article_og_card(
        jpeg=jpeg,
        title=f'{topic_obj["name"]} — {settings.get("site_name", "Imole Media House")}',
        excerpt=topic_obj.get('desc') or f'Latest {topic_obj["name"]} reporting and analysis.',
        category_name=topic_obj['name'],
        image_url=lead.featured_image if lead else None,
        domain=domain,
        style=style,
        article_id=abs(hash(topic_slug)) % 97 + 1,
    )
    resp = make_response(card_bytes)
    resp.headers['Content-Type'] = 'image/jpeg' if jpeg else 'image/png'
    resp.headers['Cache-Control'] = 'public, max-age=3600, s-maxage=3600'
    return resp


@main_bp.route('/og/site.jpg', endpoint='og_site_jpeg', defaults={'jpeg': True})
@main_bp.route('/og/site.png')
def og_site_image(jpeg=False):
    """Dynamic 1200x630 OpenGraph social card for homepage & section shares."""
    from flask import make_response
    from app.models.setting import SiteSetting
    from app.utils.og_image import render_article_og_card, render_site_logo_og_card

    settings = SiteSetting.get_all()
    site_name = settings.get('site_name') or 'Imole Media House'
    requested_style = (request.args.get('style') or '').strip().lower()

    if not requested_style or requested_style in ('logo', 'brand'):
        card_bytes = render_site_logo_og_card(site_name=site_name, jpeg=jpeg)
    else:
        domain = (settings.get('custom_domain') or 'imolemediahouse.com.ng').strip()
        tagline = settings.get('site_tagline') or 'Ìròyìn Akékàká · Nigeria, Yorùbá & World News'
        lead = (
            Article.query.options(*_card_opts()).filter_by(status='published')
            .filter(Article.featured_image.isnot(None), Article.featured_image != '')
            .order_by(Article.is_featured.desc(), Article.published_at.desc())
            .first()
        )
        style = 'atlas' if requested_style == 'auto' else requested_style
        card_bytes = render_article_og_card(
            jpeg=jpeg,
            title=tagline if site_name == 'Imole Media House' else f'{site_name} — {tagline}',
            excerpt=settings.get('site_description') or '',
            category_name='ÌRÒYÌN AKÉKÀKÁ',
            image_url=lead.featured_image if lead else None,
            domain=domain,
            style=style,
            article_id=1,
        )
    resp = make_response(card_bytes)
    resp.headers['Content-Type'] = 'image/jpeg' if jpeg else 'image/png'
    resp.headers['Cache-Control'] = 'public, max-age=3600, s-maxage=3600'
    return resp


def _latest_reports(limit, lang_mode: str = 'normal', include_body: bool = False):
    from app.utils.i18n import apply_language_filter

    opts = [
        joinedload(Article.category),
        joinedload(Article.author),
        defer(Article.searchable_text),
    ]
    if not include_body:
        opts.append(defer(Article.content_blocks))
        opts.append(defer(Article.ai_bullets))

    q = (
        Article.query
        .options(*opts)
        .filter(Article.status == 'published', Article.published_at <= datetime.now(timezone.utc))
    )
    rows = (
        apply_language_filter(q, Article, lang_mode)
        .order_by(Article.published_at.desc(), Article.id.desc())
        .limit(limit)
        .all()
    )
    if not rows and lang_mode == 'yoruba':
        rows = q.order_by(Article.published_at.desc(), Article.id.desc()).limit(limit).all()
    return rows


def _render_rss_response(stories, *, feed_title=None, feed_link=None, feed_description=None, feed_language=None, feed_self_url=None):
    from email.utils import format_datetime
    from flask import Response

    def rss_date(value):
        if not value:
            value = datetime.now(timezone.utc)
        return format_datetime(value if value.tzinfo else value.replace(tzinfo=timezone.utc))

    last_build_date = rss_date(stories[0].published_at) if stories and stories[0].published_at else rss_date(datetime.now(timezone.utc))
    xml = render_template(
        'rss.xml',
        stories=stories,
        rss_date=rss_date,
        last_build_date=last_build_date,
        feed_title=feed_title,
        feed_link=feed_link,
        feed_description=feed_description,
        feed_language=feed_language,
        feed_self_url=feed_self_url,
    )
    return Response(xml, mimetype='application/rss+xml; charset=utf-8', headers={'Cache-Control': 'public, max-age=180'})


@main_bp.route('/feed.xml')
def news_feed():
    """Primary RSS 2.0 Media Feed (Google News, Feedly, Flipboard, Apple News)."""
    from app.utils.translator import localize_articles_for_mode

    lang_mode = _current_lang_mode()
    stories = localize_articles_for_mode(_latest_reports(30, lang_mode=lang_mode), lang_mode)
    return _render_rss_response(stories)


@main_bp.route('/feed/yoruba.xml')
def news_feed_yoruba():
    """Dedicated Yorùbá RSS 2.0 Feed (native Yorùbá + Yorùbá-translated reporting)."""
    from app.models.setting import SiteSetting
    from app.utils.translator import localize_articles_for_mode

    settings = SiteSetting.get_all()
    site_url = (settings.get('site_url') or current_app.config.get('SITE_URL', 'https://www.imolemediahouse.com.ng')).rstrip('/')
    site_name = settings.get('site_name') or current_app.config.get('SITE_NAME', 'Imole Media House')
    stories = localize_articles_for_mode(_latest_reports(30, lang_mode='yoruba'), 'yoruba')
    return _render_rss_response(
        stories,
        feed_title=f'{site_name} — Ìròyìn Yorùbá',
        feed_link=f'{site_url}/category/yoruba',
        feed_description='Ìròyìn Akékàká ní èdè Yorùbá láti Ògbómọ̀ṣọ́, Ìbàdàn, Èjìgbò, Nàìjíríà àti àgbáyé.',
        feed_language='yo-ng',
        feed_self_url=f'{site_url}/feed/yoruba.xml',
    )


@main_bp.route('/feed/<slug>.xml')
def news_feed_category(slug):
    """Per-desk RSS 2.0 Feed for Google News sections and category subscribers."""
    from app.models.setting import SiteSetting
    from app.utils.i18n import apply_language_filter, localize_desk_description, localize_desk_name
    from app.utils.translator import localize_articles_for_mode

    cat = Category.query.filter(Category.slug.ilike(slug)).first_or_404()
    lang_mode = _current_lang_mode()
    eff_mode = 'yoruba' if cat.slug.lower() == 'yoruba' else lang_mode
    q = (
        Article.query
        .options(
            joinedload(Article.category),
            joinedload(Article.author),
            defer(Article.searchable_text),
            defer(Article.content_blocks),
            defer(Article.ai_bullets),
        )
        .filter(Article.status == 'published', Article.category_id == cat.id, Article.published_at <= datetime.now(timezone.utc))
    )
    rows = apply_language_filter(q, Article, eff_mode).order_by(Article.published_at.desc(), Article.id.desc()).limit(25).all()
    stories = localize_articles_for_mode(rows, eff_mode)
    settings = SiteSetting.get_all()
    site_url = (settings.get('site_url') or current_app.config.get('SITE_URL', 'https://www.imolemediahouse.com.ng')).rstrip('/')
    site_name = settings.get('site_name') or current_app.config.get('SITE_NAME', 'Imole Media House')
    desk_title = localize_desk_name(cat.slug, cat.name, eff_mode)
    desk_desc = localize_desk_description(cat.slug, cat.description or '', eff_mode) or f'Latest {desk_title} reporting from {site_name}.'
    return _render_rss_response(
        stories,
        feed_title=f'{desk_title} — {site_name}',
        feed_link=f'{site_url}/category/{cat.slug}',
        feed_description=desk_desc,
        feed_language='yo-ng' if eff_mode == 'yoruba' else 'en-ng',
        feed_self_url=f'{site_url}/feed/{cat.slug}.xml',
    )
