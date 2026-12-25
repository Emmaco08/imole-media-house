from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user, login_required
from app.extensions import db
from app.models.article import Article
from app.models.category import Category
from app.models.like import ArticleLike
from app.models.bookmark import Bookmark
from app.models.comment import Comment
from app.utils.moderation import screen_comment
from app.utils.search import search_articles

api_bp = Blueprint('api', __name__)

# --- Public API ---

@api_bp.route('/v1/articles')
def get_articles():
    from sqlalchemy.orm import defer, joinedload
    page = max(1, request.args.get('page', 1, type=int))
    per_page = max(1, min(request.args.get('per_page', 20, type=int), 100))
    category_slug = request.args.get('category')
    
    query = (
        Article.query
        .options(
            joinedload(Article.category),
            joinedload(Article.author),
            defer(Article.searchable_text),
            defer(Article.content_blocks),
            defer(Article.ai_bullets),
        )
        .filter(Article.status == 'published')
    )
    if category_slug:
        category = Category.query.filter_by(slug=category_slug).first()
        if category:
            query = query.filter_by(category_id=category.id)
    
    articles = query.order_by(Article.published_at.desc()).paginate(page=page, per_page=per_page, error_out=False)
    
    return jsonify({
        'articles': [{
            'id': a.public_id,
            'title': a.title,
            'slug': a.slug,
            'excerpt': a.get_excerpt(),
            'featured_image': a.featured_image,
            'category': a.category.name if a.category else None,
            'author': a.author.name,
            'published_at': a.published_at.isoformat() if a.published_at else None,
            'reading_time': a.get_reading_time(),
            'like_count': a.get_like_count(),
        } for a in articles.items],
        'total': articles.total,
        'page': articles.page,
        'pages': articles.pages,
    })

@api_bp.route('/v1/articles/<slug>')
def get_article(slug):
    article = Article.query.filter_by(slug=slug, status='published').first_or_404()
    return jsonify({
        'id': article.public_id,
        'title': article.title,
        'slug': article.slug,
        'content_blocks': article.public_content_blocks,
        'featured_image': article.featured_image,
        'category': article.category.name if article.category else None,
        'author': {'name': article.author.name, 'bio': article.author.bio},
        'published_at': article.published_at.isoformat() if article.published_at else None,
        'reading_time': article.get_reading_time(),
        'like_count': article.get_like_count(),
        'is_liked': article.is_liked_by(current_user),
        'is_bookmarked': article.is_bookmarked_by(current_user),
    })

@api_bp.route('/v1/search')
def search_api():
    query = request.args.get('q', '').strip()
    page = max(1, request.args.get('page', 1, type=int))
    per_page = max(1, min(request.args.get('per_page', 20, type=int), 100))
    
    if not query:
        return jsonify({'articles': [], 'total': 0})
    
    offset = (page - 1) * per_page
    articles, total = search_articles(query, limit=per_page, offset=offset)
    
    return jsonify({
        'articles': [{
            'id': a.public_id,
            'title': a.title,
            'slug': a.slug,
            'excerpt': a.get_excerpt(),
            'category': a.category.name if a.category else None,
            'published_at': a.published_at.isoformat() if a.published_at else None,
        } for a in articles],
        'total': total,
    })


@api_bp.route('/search/suggest')
def search_suggest():
    """Instant headline suggestions for the BBC Command Search overlay."""
    from flask import url_for
    from app.models.setting import SiteSetting
    from app.utils.i18n import (
        format_timeago_localized,
        localize_desk_name,
        resolve_effective_language_mode,
    )
    from app.utils.search import (
        format_bbc_search_date,
        get_latest_search_slice,
        search_articles_slice,
    )
    from app.utils.translator import localize_articles_for_mode

    lang_mode = resolve_effective_language_mode(SiteSetting.get_all(), request)
    query = request.args.get('q', '').strip()
    if len(query) < 2:
        items, _ = get_latest_search_slice(limit=6, offset=0, lang_mode=lang_mode)
        total = len(items)
    else:
        items, _ = search_articles_slice(query, limit=7, offset=0, lang_mode=lang_mode)
        total = len(items)

    items = localize_articles_for_mode(items, lang_mode)

    return jsonify({
        'total': total,
        'results': [{
            'title': a.title,
            'slug': a.slug,
            'url': url_for('main.article', slug=a.slug),
            'category': localize_desk_name(a.category.slug, a.category.name, lang_mode) if a.category else localize_desk_name('news', 'News', lang_mode),
            'image': a.featured_image,
            'published': format_bbc_search_date(a.published_at, lang_mode) if a.published_at else '',
            'time_ago': format_timeago_localized(a.published_at, lang_mode) if a.published_at else '',
            'has_video': bool(a.has_video),
            'is_breaking': bool(a.is_active_breaking),
        } for a in items]
    })
@api_bp.route('/comments/<int:comment_id>', methods=['PUT'])
@login_required
def edit_comment(comment_id):
    """Edit own comment."""
    comment = Comment.query.get_or_404(comment_id)
    
    if comment.user_id != current_user.id:
        return jsonify({'error': 'Not your comment'}), 403
    
    data = request.get_json(silent=True) or {}
    body = str(data.get('body', '')).strip()
    
    if not body or len(body) < 3:
        return jsonify({'error': 'Comment must be at least 3 characters'}), 400
    
    if len(body) > 1000:
        return jsonify(error='Comment must be under 1000 characters'), 400
    verdict = screen_comment(body)
    if verdict == 'discard':
        db.session.delete(comment)
        db.session.commit()
        return jsonify(success=True)
    comment.is_approved = verdict == 'approve'
    comment.body = body
    db.session.commit()
    
    return jsonify({'success': True, 'body': comment.body})

@api_bp.route('/comments/<int:comment_id>', methods=['DELETE'])
@login_required
def delete_comment_api(comment_id):
    """Delete own comment."""
    comment = Comment.query.get_or_404(comment_id)
    
    if comment.user_id != current_user.id:
        return jsonify({'error': 'Not your comment'}), 403
    
    db.session.delete(comment)
    db.session.commit()
    
    return jsonify({'success': True})
@api_bp.route('/v1/categories')
def get_categories():
    categories = Category.query.filter_by(is_active=True).order_by(Category.sort_order).all()
    return jsonify({
        'categories': [{
            'id': c.id,
            'name': c.name,
            'slug': c.slug,
            'description': c.description,
            'color': c.color,
            'article_count': c.article_count,
        } for c in categories]
    })

# --- Likes ---

@api_bp.route('/articles/<int:article_id>/like', methods=['POST'])
@login_required
def toggle_like(article_id):
    if not db.session.query(Article.id).filter_by(id=article_id).first():
        abort(404)
    
    existing = ArticleLike.query.filter_by(user_id=current_user.id, article_id=article_id).first()
    
    if existing:
        db.session.delete(existing)
        db.session.commit()
        count = ArticleLike.query.filter_by(article_id=article_id).count()
        return jsonify({'liked': False, 'count': count})
    else:
        like = ArticleLike(user_id=current_user.id, article_id=article_id)
        db.session.add(like)
        db.session.commit()
        count = ArticleLike.query.filter_by(article_id=article_id).count()
        return jsonify({'liked': True, 'count': count})

# --- Bookmarks ---

@api_bp.route('/articles/<int:article_id>/bookmark', methods=['POST'])
@login_required
def toggle_bookmark(article_id):
    if not db.session.query(Article.id).filter_by(id=article_id).first():
        abort(404)
    
    existing = Bookmark.query.filter_by(user_id=current_user.id, article_id=article_id).first()
    
    if existing:
        db.session.delete(existing)
        db.session.commit()
        return jsonify({'bookmarked': False})
    else:
        bookmark = Bookmark(user_id=current_user.id, article_id=article_id)
        db.session.add(bookmark)
        db.session.commit()
        return jsonify({'bookmarked': True})

# --- Comments ---

@api_bp.route('/articles/<int:article_id>/comments', methods=['GET'])
def get_comments(article_id):
    from sqlalchemy.orm import joinedload
    if not db.session.query(Article.id).filter_by(id=article_id).first():
        abort(404)
    comments = (
        Comment.query
        .options(joinedload(Comment.user))
        .filter_by(article_id=article_id, is_approved=True)
        .order_by(Comment.created_at.desc())
        .limit(50)
        .all()
    )
    
    return jsonify({
        'comments': [{
            'id': c.id,
            'body': c.body,
            'author': c.user.name,
            'author_avatar': c.user.name[:1].upper(),
            'author_avatar_url': c.user.avatar if c.user.avatar else None,
            'is_owner': current_user.is_authenticated and c.user_id == current_user.id,
            'created_at': c.created_at.strftime('%B %d, %Y at %I:%M %p'),
            'time_ago': time_ago_str(c.created_at),
        } for c in comments]
    })
@api_bp.route('/articles/<int:article_id>/comments', methods=['POST'])
@login_required
def add_comment(article_id):
    if not db.session.query(Article.id).filter_by(id=article_id).first():
        abort(404)
    data = request.get_json(silent=True) or {}
    body = str(data.get('body', '')).strip()
    
    if not body or len(body) < 3:
        return jsonify({'error': 'Comment must be at least 3 characters'}), 400
    
    if len(body) > 1000:
        return jsonify({'error': 'Comment must be under 1000 characters'}), 400
    
    verdict = screen_comment(body)
    if verdict == 'discard':
        return jsonify(success=True)
    comment = Comment(
        is_approved=verdict == 'approve',
        article_id=article_id,
        user_id=current_user.id,
        body=body
    )
    db.session.add(comment)
    db.session.commit()
    
    return jsonify({
        'success': True,
        'comment': {
            'id': comment.id,
            'body': comment.body,
            'author': current_user.name,
            'author_avatar': current_user.name[:1].upper(),
            'created_at': comment.created_at.strftime('%B %d, %Y at %I:%M %p'),
            'time_ago': 'just now',
        }
    })

def time_ago_str(dt):
    """Simple time ago string."""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    diff = now - dt
    seconds = diff.total_seconds()
    
    if seconds < 60:
        return 'just now'
    elif seconds < 3600:
        return f'{int(seconds // 60)}m ago'
    elif seconds < 86400:
        return f'{int(seconds // 3600)}h ago'
    elif seconds < 604800:
        return f'{int(seconds // 86400)}d ago'
    return dt.strftime('%b %d')


# --- Lightweight View Beacon & Auth Nav Hydration ---

def _is_automated_bot_request() -> bool:
    ua = (request.headers.get('User-Agent') or '').lower()
    if not ua:
        return False
    return any(tok in ua for tok in (
        'bot', 'spider', 'crawl', 'slurp', 'headless', 'lighthouse',
        'facebookexternalhit', 'whatsapp', 'twitterbot', 'linkedinbot',
        'telegrambot', 'discordbot', 'curl/', 'wget/', 'python-requests', 'scrapy',
    ))


@api_bp.route('/articles/<int:article_id>/view', methods=['POST'])
def track_article_view_beacon(article_id):
    """Deduplicated async view tracker so /article/<slug> HTML stays 100% read-only & CDN-cacheable."""
    from flask import make_response
    from app.utils.tracking import track_article_view

    if not _is_automated_bot_request():
        exists = db.session.query(Article.id).filter_by(id=article_id, status='published').first()
        if exists:
            track_article_view(article_id)
    resp = make_response('', 204)
    resp.headers['Cache-Control'] = 'no-store, private'
    return resp


@api_bp.route('/auth/nav-state', methods=['GET'])
def nav_state():
    """Private auth-state endpoint for hydrating logged-in header & article actions on CDN-cached pages."""
    from flask import current_app, url_for
    from flask_wtf.csrf import generate_csrf

    if not current_user.is_authenticated:
        resp = jsonify({'authenticated': False})
        resp.headers['Cache-Control'] = 'no-store, private'
        resp.headers['CDN-Cache-Control'] = 'no-store'
        resp.headers['Vercel-CDN-Cache-Control'] = 'no-store'
        return resp

    payload = {
        'authenticated': True,
        'name': current_user.name,
        'initial': (current_user.name or 'U')[:1].upper(),
        'avatar': current_user.avatar or '',
        'is_staff': bool(current_user.is_staff),
        'dashboard_url': url_for('admin.dashboard') if current_user.is_staff else '',
        'account_url': url_for('account.dashboard'),
        'logout_url': url_for('auth.logout'),
        'csrf_token': generate_csrf() if current_app.config.get('WTF_CSRF_ENABLED') else '',
    }

    article_id = request.args.get('article_id', type=int)
    if article_id:
        art = db.session.get(Article, article_id)
        if art and art.status == 'published':
            payload['article'] = {
                'id': art.id,
                'liked': bool(art.is_liked_by(current_user)),
                'bookmarked': bool(art.is_bookmarked_by(current_user)),
                'like_count': int(art.get_like_count()),
            }

    resp = jsonify(payload)
    resp.headers['Cache-Control'] = 'no-store, private'
    resp.headers['CDN-Cache-Control'] = 'no-store'
    resp.headers['Vercel-CDN-Cache-Control'] = 'no-store'
    return resp


@api_bp.get('/placements')
def placements():
    """One uncached request for the ad spaces on a cached news page."""
    from flask import current_app
    from app.models.ad import Advertisement
    from app.utils.ad_artwork import SLOTS
    positions = set(request.args.get('slots', '').split(',')) & SLOTS.keys()
    grouped = Advertisement.live_by_position(positions)
    render = current_app.jinja_env.get_template('partials/ad_slot.html').module.render_ad
    response = jsonify({key: str(render(key, 'ad-' + key, ads)).strip()
                        for key, ads in grouped.items()})
    for name in ('Cache-Control', 'CDN-Cache-Control', 'Vercel-CDN-Cache-Control'):
        response.headers[name] = 'no-store'
    return response


# --- Commercial Ad Impression Tracking ---

@api_bp.route('/ads/<int:ad_id>/impression', methods=['POST'])
def ad_impression(ad_id):
    """Lightweight impression counter for BBC advertisement slots."""
    from app.models.ad import Advertisement
    if _is_automated_bot_request():
        return ('', 204)
    ad = db.session.get(Advertisement, ad_id)
    if not ad or not ad.is_live_now() or not Advertisement.enabled():
        return ('', 204)
    try:
        ad.increment_views()
        db.session.commit()
    except Exception:
        db.session.rollback()
    return ('', 204)


# --- Automated AI News Desk Cron Scheduler Endpoint ---

@api_bp.route('/cron/ai-news', methods=['GET', 'POST'])
@api_bp.route('/cron/ai-tick', methods=['GET', 'POST'])
def cron_ai_news():
    """
    24/7 Heartbeat endpoint called every 5 minutes by the Cloudflare Worker Cron Trigger.
    1) Resumes any active background AIBatchJob so batches finish even when the browser closes.
    2) Starts & executes Scheduled Auto-Desk runs when ai_interval_minutes elapses, then emails all Admins.
    """
    import os
    from app.utils.ai_newsroom import run_scheduler_tick, verify_worker_signature

    raw_body = request.get_data(as_text=True) or ''
    sig = request.headers.get('X-Imole-Signature') or request.headers.get('X-PSG-Signature', '')
    sig_ok = bool(sig and verify_worker_signature(raw_body or 'tick', sig))
    is_admin = current_user.is_authenticated and current_user.is_admin

    expected_secret = (os.getenv('CRON_SECRET') or '').strip()
    secret_ok = bool(
        expected_secret and (
            request.headers.get('Authorization', '') == f'Bearer {expected_secret}'
            or request.args.get('secret', '') == expected_secret
        )
    )

    if not (sig_ok or is_admin or secret_ok):
        return jsonify({'ok': False, 'error': 'Unauthorized cron trigger'}), 401

    if sig_ok or secret_ok:
        from app.utils.briefings import evening_tick
        evening_tick()
    force = request.args.get('force') == '1' and is_admin
    result = run_scheduler_tick(force_scheduled=force, site_origin=request.url_root.rstrip('/'))
    is_idle_tick = (
        result.get('action') == 'idle'
        or (result.get('action') == 'waiting' and result.get('seconds_remaining', 0) > 60)
    )
    if (sig_ok or secret_ok) and is_idle_tick:
        from flask import current_app
        from app.models.setting import SiteSetting
        try:
            if SiteSetting.get_all().get('ai_placement_recalibrated_v2') != '1':
                from app.utils.ai_newsroom import recalibrate_frontpage_placements
                recalibrate_frontpage_placements(max_active_breaking=2, max_active_featured=6)
                SiteSetting.set_many({'ai_placement_recalibrated_v2': '1'})
        except Exception:
            db.session.rollback()
            current_app.logger.warning('Placement recalibration deferred', exc_info=True)
        try:
            from app.utils.image_redactor import backfill_clean_existing_article_logos
            backfill_clean_existing_article_logos(limit=18, max_seconds=14.0)
        except Exception:
            db.session.rollback()
            current_app.logger.warning('Logo backfill deferred', exc_info=True)
        try:
            _prepare_next_programme()
        except Exception:
            db.session.rollback()
            current_app.logger.warning('Podcast preparation deferred', exc_info=True)
    return jsonify(result), 200 if result.get('ok') else 500


@api_bp.route('/cron/ai-worker', methods=['POST'])
def cron_ai_worker():
    """Background cloud worker step endpoint invoked by worker `ctx.waitUntil()`."""
    from app.utils.ai_newsroom import process_batch_job_step, verify_worker_signature

    raw_body = request.get_data(as_text=True) or ''
    sig = request.headers.get('X-Imole-Signature') or request.headers.get('X-PSG-Signature', '')
    is_admin = current_user.is_authenticated and current_user.is_admin

    if not (is_admin or (sig and verify_worker_signature(raw_body, sig))):
        return jsonify({'ok': False, 'error': 'Unauthorized worker call'}), 401

    data = request.get_json(silent=True) or {}
    job_id = data.get('job_id')
    if not job_id:
        return jsonify({'ok': False, 'done': True, 'error': 'Missing job_id'}), 400

    res = process_batch_job_step(int(job_id), concurrency=3)
    return jsonify(res), 200 if res.get('ok') else 500


# --- Newsletter & Briefing Subscribe API ---

@api_bp.route('/subscribe', methods=['POST'])
def subscribe_newsletter():
    """AJAX newsletter signup endpoint powering the randomized subscribe popup & inline forms."""
    import re
    from flask import url_for
    from app.models.auth_otp import NewsletterSubscriber
    from app.models.setting import SiteSetting
    from app.utils.brevo_mailer import (
        TOPIC_LABELS,
        render_welcome_subscriber_email,
        resolve_brevo_config,
        send_brevo_email,
        sync_brevo_contact,
    )

    data = request.get_json(silent=True) or {}
    email = str(data.get('email', '')).strip().lower()
    first_name = str(data.get('first_name', '')).strip()[:120]
    source = str(data.get('source', 'popup')).strip()[:40] or 'popup'
    raw_topics = data.get('topics')

    if not email or not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email):
        return jsonify({'ok': False, 'error': 'Please enter a valid email address.'}), 400

    topics = None
    if isinstance(raw_topics, list):
        valid = [str(t).strip().lower() for t in raw_topics if str(t).strip().lower() in TOPIC_LABELS]
        if valid:
            topics = valid

    sub, is_new = NewsletterSubscriber.upsert_subscriber(
        email,
        first_name=first_name,
        topics=topics,
        source=source,
    )

    email_sent = False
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
            res = send_brevo_email(
                to_email=sub.email,
                to_name=sub.first_name,
                subject=subj,
                html_content=html_body,
                text_content=text_body,
                settings=settings,
                tags=['welcome', source],
            )
            email_sent = bool(res.get('ok'))
        except Exception:
            email_sent = False

    greeting = f"Welcome, {sub.first_name}! " if sub.first_name else ""
    msg = (
        f"{greeting}You're subscribed to {cfg['site_name']} Briefings."
        if is_new
        else f"{greeting}Your briefing subscription is active and updated."
    )
    return jsonify({
        'ok': True,
        'message': msg,
        'already_subscribed': not is_new,
        'email_sent': email_sent,
    })


# ---------------------------------------------------------------------------
# Free Studio Neural Audio Endpoints (Edge Neural TTS + Supabase/R2 CDN Cache)
# ---------------------------------------------------------------------------

def _is_audio_prefetch_or_bot() -> bool:
    """Prevent search crawlers & speculative browser prefetches from triggering expensive live TTS synthesis."""
    if _is_automated_bot_request():
        return True
    purpose = (request.headers.get('Sec-Purpose') or request.headers.get('Purpose') or '').lower()
    if 'prefetch' in purpose or 'prerender' in purpose:
        return True
    return False


@api_bp.route('/audio/voices', methods=['GET'])
def api_audio_voices():
    """Return curated Imole Media House neural presenter voices."""
    from app.utils.audio_narrator import DEFAULT_VOICE_ID, VOICE_CATALOG

    return jsonify({
        'ok': True,
        'default_voice': DEFAULT_VOICE_ID,
        'voices': VOICE_CATALOG,
    })


def _resolve_audio_lang(article=None) -> str:
    """Resolve requested podcast audio language ('yo' or 'en') from ?lang=, article, or active site language."""
    from app.models.setting import SiteSetting
    from app.utils.i18n import resolve_effective_language_mode

    raw = (request.args.get('lang') or '').strip().lower()
    if raw in ('yo', 'yoruba', 'yo-ng'):
        return 'yo'
    if raw in ('en', 'english', 'en-ng', 'en-us'):
        return 'en'
    mode = resolve_effective_language_mode(SiteSetting.get_all(), request)
    if mode == 'yoruba':
        return 'yo'
    if mode == 'english':
        return 'en'
    if article is not None and (getattr(article, 'language', '') or '').strip().lower() == 'yo':
        return 'yo'
    return 'en'


@api_bp.route('/audio/article/<slug>', methods=['GET'])
def api_audio_article(slug):
    """Synthesize (or serve cached cloud MP3) natural neural podcast (English or fluent Yorùbá) for any published story."""
    from app.models.setting import SiteSetting
    from app.utils.audio_narrator import get_or_generate_article_audio
    from app.utils.memory_guard import check_memory_headroom
    from app.utils.translator import localize_article_for_mode

    if SiteSetting.get_all().get('enable_audio_briefing', '1') != '1':
        return jsonify({'ok': False, 'error': 'Audio narration is currently disabled.'}), 404

    cache_only = request.args.get('cached') == '1'
    if not cache_only and _is_audio_prefetch_or_bot():
        return jsonify({'ok': False, 'cached': False, 'reason': 'bot_or_prefetch'}), 403

    article = Article.query.filter_by(slug=slug, status='published').first()
    if not article:
        return jsonify({'ok': False, 'error': 'Article not found.'}), 404

    voice_id = (request.args.get('voice') or '').strip() or None
    mode = (request.args.get('mode') or 'full').strip().lower()
    if mode not in ('full', 'brief'):
        mode = 'full'
    audio_lang = _resolve_audio_lang(article=article)

    # Load any already-saved DB translation in 0ms (never block audio startup with live full-article translation)
    try:
        if audio_lang == 'yo' and not getattr(article, 'is_yoruba', False):
            article = localize_article_for_mode(
                article,
                'yoruba',
                translate_if_missing=False,
            )
        elif audio_lang == 'en' and getattr(article, 'is_yoruba', False):
            article = localize_article_for_mode(
                article,
                'english',
                translate_if_missing=False,
            )
    except Exception:
        db.session.rollback()

    try:
        options = {'language': audio_lang}
        chunk_idx = request.args.get('chunk', type=int)
        chunked = (request.args.get('chunked') == '1') or (chunk_idx is not None)
        fresh = request.args.get('fresh') == '1'
        if cache_only:
            options['cache_only'] = True
        elif request.args.get('stage') == 'intro':
            options['intro_only'] = True
            if fresh:
                options['skip_cache_check'] = True
        elif chunked:
            options['chunked'] = True
            if chunk_idx is not None:
                options['chunk_idx'] = chunk_idx
        if not cache_only and not check_memory_headroom():
            options['cache_only'] = True
        result = get_or_generate_article_audio(article, voice_id=voice_id, mode=mode, **options)
        if options.get('cache_only') and not result.get('ok'):
            return jsonify(result)
    except Exception as exc:
        return jsonify({'ok': False, 'error': f'Audio synthesis temporarily unavailable: {str(exc)[:140]}'}), 503

    if not result.get('ok'):
        return jsonify(result), 400

    result.update({
        'slug': article.slug,
        'title': getattr(article, 'display_title', None) or article.title,
        'category': article.category.name if article.category else 'News',
        'image': article.featured_image or '',
        'language': audio_lang,
    })
    resp = jsonify(result)
    if result.get('stage') in ('intro', 'chunk'):
        resp.headers['Cache-Control'] = 'no-store'
    else:
        resp.headers['Cache-Control'] = 'public, max-age=60, must-revalidate'
    return resp


def _roundup_stories(query):
    from datetime import datetime, timezone, timedelta
    from sqlalchemy import and_, case
    now = datetime.now(timezone.utc)
    query = query.filter(Article.published_at <= now)
    priority = case(
        (and_(Article.is_breaking, Article.breaking_until > now), 2),
        (and_(Article.is_featured, Article.published_at >= now - timedelta(hours=8)), 1),
        else_=0,
    )
    return (
        query.order_by(priority.desc(), Article.published_at.desc(), Article.id.desc())
        .limit(5)
        .all()
    )


def _prepare_next_programme():
    """Prepare at most one recording on a quiet, authenticated newsroom tick."""
    from app.models.setting import SiteSetting
    from app.utils.r2_helper import is_r2_configured
    from app.utils.audio_narrator import get_or_generate_daily_roundup_audio, get_or_generate_article_audio

    if SiteSetting.get_all().get('enable_audio_briefing') != '1' or not is_r2_configured():
        return
    stories = _roundup_stories(Article.query.filter_by(status='published'))
    if not stories:
        return
    show = get_or_generate_daily_roundup_audio(stories)
    if show.get('cached'):
        warmed = 0
        recent = (
            Article.query.filter_by(status='published')
            .order_by(Article.published_at.desc(), Article.id.desc())
            .limit(10)
            .all()
        )
        seen_ids = set()
        candidates = []
        for s in list(stories) + recent:
            if s.id not in seen_ids:
                seen_ids.add(s.id)
                candidates.append(s)
        for story in candidates[:10]:
            if not get_or_generate_article_audio(story, cache_only=True).get('cached'):
                get_or_generate_article_audio(story)
                warmed += 1
                if warmed >= 2:
                    break


@api_bp.route('/audio/roundup', methods=['GET'])
def api_audio_roundup():
    """Synthesize (or serve cached cloud MP3) flagship two-host Imole Daily Newsroom Podcast (English or Yorùbá)."""
    from app.models.setting import SiteSetting
    from app.utils.audio_narrator import get_or_generate_daily_roundup_audio
    from app.utils.memory_guard import check_memory_headroom
    from app.utils.translator import localize_articles_for_mode

    if SiteSetting.get_all().get('enable_audio_briefing', '1') != '1':
        return jsonify({'ok': False, 'error': 'Audio podcasts are currently disabled.'}), 404

    cache_only = request.args.get('cached') == '1'
    if not cache_only and _is_audio_prefetch_or_bot():
        return jsonify({'ok': False, 'cached': False, 'reason': 'bot_or_prefetch'}), 403

    desk_slug = (request.args.get('desk') or '').strip().lower()
    desk_name = ''
    query = Article.query.filter_by(status='published')
    if desk_slug:
        cat = Category.query.filter_by(slug=desk_slug, is_active=True).first()
        if cat:
            query = query.filter_by(category_id=cat.id)
            desk_name = cat.name
        else:
            desk_slug = ''

    articles = _roundup_stories(query)
    if not articles:
        return jsonify({'ok': False, 'error': 'No published stories available yet.'}), 404

    audio_lang = _resolve_audio_lang()
    if audio_lang == 'yo':
        articles = localize_articles_for_mode(articles, 'yoruba')

    try:
        options = {'language': audio_lang}
        chunk_idx = request.args.get('chunk', type=int)
        chunked = (request.args.get('chunked') == '1') or (chunk_idx is not None)
        fresh = request.args.get('fresh') == '1'
        if cache_only:
            options['cache_only'] = True
        elif request.args.get('stage') == 'intro':
            options['intro_only'] = True
            if fresh:
                options['skip_cache_check'] = True
        elif chunked:
            options['chunked'] = True
            if chunk_idx is not None:
                options['chunk_idx'] = chunk_idx
        if not cache_only and not check_memory_headroom():
            options['cache_only'] = True
        result = get_or_generate_daily_roundup_audio(articles, desk_slug=desk_slug, desk_name=desk_name, **options)
        if options.get('cache_only') and not result.get('ok'):
            return jsonify(result)
    except Exception as exc:
        return jsonify({'ok': False, 'error': f'Daily podcast temporarily unavailable: {str(exc)[:140]}'}), 503

    if not result.get('ok'):
        return jsonify(result), 400

    result['language'] = audio_lang
    resp = jsonify(result)
    if result.get('stage') in ('intro', 'chunk'):
        resp.headers['Cache-Control'] = 'no-store'
    else:
        resp.headers['Cache-Control'] = 'public, max-age=60, must-revalidate'
    return resp


@api_bp.route('/audio/briefing', methods=['GET'])
def api_audio_briefing():
    """Return latest published audio briefing tracks with durations & cover art."""
    from sqlalchemy.orm import defer, joinedload
    from app.models.setting import SiteSetting
    from app.utils.audio_narrator import DEFAULT_VOICE_ID, VOICE_CATALOG, estimate_audio_duration, format_duration
    from app.utils.i18n import (
        apply_language_filter,
        format_timeago_localized,
        localize_desk_name,
        resolve_effective_language_mode,
    )
    from app.utils.translator import localize_articles_for_mode

    lang_mode = resolve_effective_language_mode(SiteSetting.get_all(), request)
    limit = min(max(request.args.get('limit', 12, type=int), 1), 24)
    category_slug = (request.args.get('category') or '').strip().lower()
    query = (
        Article.query
        .options(
            joinedload(Article.category),
            defer(Article.searchable_text),
            defer(Article.content_blocks),
            defer(Article.ai_bullets),
        )
        .filter_by(status='published')
    )
    if category_slug:
        cat = Category.query.filter_by(slug=category_slug).first()
        if cat:
            query = query.filter_by(category_id=cat.id)

    from datetime import datetime, timezone
    from sqlalchemy import and_, or_
    query = apply_language_filter(query, Article, lang_mode)
    query = query.filter(Article.published_at <= datetime.now(timezone.utc))
    before = request.args.get('before', type=int)
    if before:
        cursor_row = db.session.query(Article.id, Article.published_at).filter_by(id=before).first()
        if cursor_row and cursor_row[1]:
            query = query.filter(or_(
                Article.published_at < cursor_row[1],
                and_(Article.published_at == cursor_row[1], Article.id < cursor_row[0]),
            ))
    articles = query.order_by(Article.published_at.desc(), Article.id.desc()).limit(limit + 1).all()
    more = len(articles) > limit
    articles = localize_articles_for_mode(articles[:limit], lang_mode)
    tracks = []
    total_brief_sec = 0
    for art in articles:
        full_sec = estimate_audio_duration(art, mode='full')
        brief_sec = estimate_audio_duration(art, mode='brief')
        total_brief_sec += brief_sec
        tracks.append({
            'id': art.id,
            'slug': art.slug,
            'title': art.title,
            'summary': art.get_excerpt(190),
            'category': localize_desk_name(art.category.slug, art.category.name, lang_mode) if art.category else localize_desk_name('news', 'News', lang_mode),
            'category_slug': art.category.slug if art.category else 'news',
            'image': art.featured_image or '',
            'published_ago': format_timeago_localized(art.published_at or art.created_at, lang_mode),
            'duration_seconds': full_sec,
            'duration_label': format_duration(full_sec),
            'brief_seconds': brief_sec,
            'brief_label': format_duration(brief_sec),
        })

    return jsonify({
        'ok': True,
        'count': len(tracks),
        'has_more': more,
        'total_brief_seconds': total_brief_sec,
        'total_brief_label': format_duration(total_brief_sec),
        'default_voice': DEFAULT_VOICE_ID,
        'voices': VOICE_CATALOG,
        'tracks': tracks,
    })

@api_bp.post('/audience/<section>')
def device_visit(section):
    from datetime import datetime, timezone
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert
    from app.models.studio import Audience, ensure_studio
    from app.utils.briefings import device_family
    from app.utils.tracking import _is_bot_request

    if (section not in ('article', 'index', 'category', 'audio', 'other')
            or request.headers.get('Sec-Fetch-Site') == 'cross-site' or _is_bot_request()
            or request.headers.get('DNT') == '1' or (current_user.is_authenticated and current_user.is_staff)):
        return '', 204
    ensure_studio()
    insert = pg_insert if db.engine.dialect.name == 'postgresql' else sqlite_insert
    stmt = insert(Audience).values(day=datetime.now(timezone.utc).date(),
                                   device=device_family(request.user_agent.string), section=section, visits=1)
    db.session.execute(stmt.on_conflict_do_update(
        index_elements=['day', 'device', 'section'], set_={'visits': Audience.visits + 1}))
    db.session.commit()
    return '', 204


@api_bp.get('/mail/open/<token>.gif')
def mail_open(token):
    from datetime import datetime, timezone
    from flask import Response
    from app.models.studio import Delivery, ensure_studio
    from app.utils.briefings import device_family
    import base64

    if len(token) == 32 and request.method == 'GET':
        ensure_studio()
        (Delivery.query.filter_by(token=token, opened=None)
         .update({'opened': datetime.now(timezone.utc), 'device': device_family(request.user_agent.string)}))
        db.session.commit()
    gif = base64.b64decode('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7')
    return Response(gif, mimetype='image/gif', headers={'Cache-Control': 'private, no-store'})


@api_bp.route('/podcasts', methods=['GET'])
def api_list_podcasts():
    """Public JSON feed of published Original Audio & Video Podcasts."""
    from app.models.podcast import PodcastEpisode

    media_type = (request.args.get('type') or '').strip().lower()
    cat_slug = (request.args.get('category') or '').strip().lower()
    limit = min(max(request.args.get('limit', 24, type=int), 1), 60)

    q = PodcastEpisode.query.filter_by(status='published')
    if media_type in ('audio', 'video'):
        q = q.filter_by(media_type=media_type)
    if cat_slug:
        cat = Category.query.filter_by(slug=cat_slug).first()
        if cat:
            q = q.filter_by(category_id=cat.id)

    rows = (
        q.order_by(PodcastEpisode.is_featured.desc(), PodcastEpisode.published_at.desc(), PodcastEpisode.id.desc())
        .limit(limit)
        .all()
    )
    return jsonify({'ok': True, 'count': len(rows), 'episodes': [r.to_dict() for r in rows]})


@api_bp.route('/podcasts/<int:episode_id>/play', methods=['POST'])
def api_track_podcast_play(episode_id):
    """Increment play count when a listener starts an original audio or video podcast."""
    from app.models.podcast import PodcastEpisode
    try:
        PodcastEpisode.query.filter_by(id=episode_id, status='published').update(
            {PodcastEpisode.play_count: PodcastEpisode.play_count + 1},
            synchronize_session=False,
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
    return ('', 204)
