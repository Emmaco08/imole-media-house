import os, json
from urllib.parse import urlsplit
from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app, abort, jsonify
from flask_login import login_required, current_user
from slugify import slugify
from datetime import datetime, timezone, timedelta
from werkzeug.utils import secure_filename
from app.extensions import db
from app.models.article import Article
from app.utils.ad_artwork import SLOTS, SIZES
from app.models.category import Category
from app.models.media import Media
from app.models.user import User
from app.models.revision import ArticleRevision
from app.models.ad import Advertisement
from app.models.comment import Comment
from app.models.like import ArticleLike
from app.models.bookmark import Bookmark
from app.models.activity import ActivityLog
from app.models.view import ArticleView
from app.models.auth_otp import AdminInviteToken
from app.utils.decorators import admin_required, editor_required
from app.utils.tracking import (
    log_activity, get_article_stats, get_dashboard_stats,
    get_top_articles, get_top_authors, get_weekly_publishing_trend
)
from app.services.article_service import publish_article, unpublish_article, schedule_article
from PIL import Image as PILImage

admin_bp = Blueprint('admin', __name__)
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'mp4', 'webm', 'pdf'}
STAFF_ROLES = ('superadmin', 'admin', 'editor', 'author', 'reporter')


def _is_async_admin_request():
    return request.headers.get('X-PSG-Admin-Async') == '1'


def _safe_admin_back(endpoint, **values):
    """Preserve active filters/tabs/page on same-section admin mutations safely."""
    fallback = url_for(endpoint, **values)
    fallback_path = urlsplit(fallback).path
    candidate = (request.headers.get('X-PSG-Return-Url') or '').strip()
    if not candidate and request.referrer:
        ref = urlsplit(request.referrer)
        if not ref.netloc or ref.netloc == request.host:
            candidate = ref.path + (f'?{ref.query}' if ref.query else '')
    if candidate:
        parsed = urlsplit(candidate)
        if not parsed.scheme and not parsed.netloc and parsed.path == fallback_path:
            return parsed.path + (f'?{parsed.query}' if parsed.query else '')
    return fallback


def _paginate_clamped(query, page, per_page):
    """Paginate and clamp back to the last non-empty page if items were deleted."""
    page = max(1, page or 1)
    result = query.paginate(page=page, per_page=per_page, error_out=False)
    if page > result.pages >= 1:
        result = query.paginate(page=result.pages, per_page=per_page, error_out=False)
    return result


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def parse_datetime(value):
    """Convert form datetime string to UTC-aware Python datetime object."""
    if not value:
        return None
    for fmt in ('%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M'):
        try:
            return datetime.strptime(value.strip(), fmt).replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            continue
    return None


def _parse_bullets(raw_text):
    """Parse newline-separated key takeaway bullets into a clean list."""
    if not raw_text:
        return []
    lines = []
    for line in raw_text.splitlines():
        cleaned = line.strip().lstrip('•-* ').strip()
        if cleaned:
            lines.append(cleaned)
    return lines[:8]


def _parse_tags(raw_text):
    """Parse comma-separated topic tags into a deduplicated clean list."""
    if not raw_text:
        return []
    seen = set()
    tags = []
    for part in raw_text.split(','):
        tag = part.strip().lstrip('#').strip()
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            tags.append(tag[:60])
    return tags[:12]


@admin_bp.before_request
def _require_staff_role():
    """Block non-staff readers from all Newsroom routes except public ad_click & self avatar upload."""
    if request.method == 'POST' and request.endpoint in ('admin.new_article', 'admin.edit_article'):
        if request.form.get('action') in ('schedule', 'publish') and current_user.is_authenticated and current_user.role == 'reporter':
            abort(403)
        if request.form.get('action') == 'schedule':
            publish_at = parse_datetime(request.form.get('publish_at'))
            if not publish_at or publish_at <= datetime.now(timezone.utc):
                abort(400, description='Choose a future publication time in UTC.')
    if request.endpoint in ('admin.ad_click', 'admin.upload_avatar'):
        return None
    if not current_user.is_authenticated:
        return None  # @login_required will handle redirect to login
    if current_user.role not in STAFF_ROLES:
        abort(403)
    return None


# Give users of the short guide a first visit to the expanded walkthrough.
_TOUR_PREFIX = 'walkthrough:'

@admin_bp.context_processor
def _inject_admin_nav_metrics():
    """Inject lightweight sidebar badges for Newsroom navigation."""
    pending_comments_badge = 0
    review_queue_badge = 0
    try:
        if current_user.is_authenticated and current_user.role in ('superadmin', 'admin', 'editor'):
            pending_comments_badge = Comment.query.filter_by(is_approved=False).count()
            review_queue_badge = Article.query.filter_by(status='review').count()
    except Exception:
        pass
    show_tour = False
    if current_user.is_authenticated and current_user.is_staff and request.method == 'GET':
        from app.models.studio import TourVisit, ensure_studio
        ensure_studio()
        show_tour = db.session.get(TourVisit, (current_user.id, _TOUR_PREFIX + request.endpoint.split('.')[-1])) is None
    return {
        'show_page_tour': show_tour,
        'admin_pending_comments': pending_comments_badge,
        'admin_review_queue': review_queue_badge,
    }


def resize_image(filepath, max_width=400):
    """Resize and crop avatar to square."""
    try:
        img = PILImage.open(filepath)
        if img.width > max_width:
            ratio = max_width / img.width
            img = img.resize((max_width, int(img.height * ratio)), PILImage.LANCZOS)
        size = min(img.width, img.height)
        left = (img.width - size) // 2
        top = (img.height - size) // 2
        img = img.crop((left, top, left + size, top + size))
        img.thumbnail((200, 200), PILImage.LANCZOS)
        img.save(filepath, quality=80, optimize=True)
    except Exception as e:
        print(f"Image resize error: {e}")


# ===================================================================
# DASHBOARD
# ===================================================================

@admin_bp.route('/')
@login_required
def redirect_to_dashboard():
    return redirect(url_for('admin.dashboard'))


@admin_bp.route('/dashboard')
@login_required
def dashboard():
    if current_user.role in ('reporter', 'author'):
        base_query = Article.query.filter_by(author_id=current_user.id)
        stats = {
            'total_articles': base_query.count(),
            'published_articles': base_query.filter_by(status='published').count(),
            'draft_articles': base_query.filter_by(status='draft').count(),
            'review_articles': base_query.filter_by(status='review').count(),
            'total_users': 0,
            'weekly_views': 0,
            'media_count': Media.query.filter_by(uploaded_by_id=current_user.id).count(),
        }
        top_articles = []
        top_authors = []
        recent_activity = ActivityLog.query.filter_by(user_id=current_user.id).order_by(ActivityLog.created_at.desc()).limit(8).all()
        pending_comments = 0
        recent_articles = (
            base_query
            .order_by(db.func.coalesce(Article.published_at, Article.created_at).desc(), Article.id.desc())
            .limit(10)
            .all()
        )
    else:
        stats = get_dashboard_stats()
        stats['review_articles'] = Article.query.filter_by(status='review').count()
        stats['media_count'] = Media.query.count()
        top_articles = get_top_articles(limit=6, days=7)
        top_authors = get_top_authors(limit=5)
        recent_activity = ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(10).all()
        pending_comments = Comment.query.filter_by(is_approved=False).count()
        from sqlalchemy.orm import defer, joinedload
        recent_articles = (
            Article.query
            .options(
                joinedload(Article.category),
                joinedload(Article.author),
                defer(Article.searchable_text),
                defer(Article.content_blocks),
                defer(Article.ai_bullets),
            )
            .order_by(db.func.coalesce(Article.published_at, Article.created_at).desc(), Article.id.desc())
            .limit(10)
            .all()
        )

    trend_days, trend_counts = get_weekly_publishing_trend()

    return render_template(
        'admin/dashboard.html',
        stats=stats,
        top_articles=top_articles,
        top_authors=top_authors,
        trend_days=trend_days,
        trend_counts=trend_counts,
        recent_activity=recent_activity,
        recent_articles=recent_articles,
        pending_comments=pending_comments
    )


# ===================================================================
# ARTICLES
# ===================================================================

@admin_bp.route('/articles')
@login_required
def articles():
    from sqlalchemy.orm import defer, joinedload
    page = max(1, request.args.get('page', 1, type=int))
    status = request.args.get('status', '').strip()
    category_id = request.args.get('category', type=int)
    search = request.args.get('search', '').strip()
    author_id = request.args.get('author', type=int)

    base_query = Article.query
    if current_user.role in ('reporter', 'author'):
        base_query = base_query.filter_by(author_id=current_user.id)

    status_counts = {
        'all': base_query.count(),
        'published': base_query.filter_by(status='published').count(),
        'draft': base_query.filter_by(status='draft').count(),
        'review': base_query.filter_by(status='review').count(),
        'ready': base_query.filter(Article.status.in_(['ready', 'scheduled'])).count(),
    }

    query = base_query.options(
        joinedload(Article.category),
        joinedload(Article.author),
        defer(Article.searchable_text),
        defer(Article.content_blocks),
        defer(Article.ai_bullets),
    )
    if current_user.role in ('superadmin', 'admin', 'editor') and author_id:
        query = query.filter_by(author_id=author_id)
    if status == 'ready':
        query = query.filter(Article.status.in_(['ready', 'scheduled']))
    elif status:
        query = query.filter_by(status=status)
    if category_id:
        query = query.filter_by(category_id=category_id)
    if search:
        query = query.filter(Article.title.ilike(f'%{search}%'))

    articles_page = _paginate_clamped(
        query.order_by(
            db.func.coalesce(Article.published_at, Article.created_at).desc(),
            Article.id.desc(),
        ),
        page=page,
        per_page=15,
    )
    categories = Category.query.order_by(Category.sort_order, Category.name).all()

    article_stats = get_article_stats([a.id for a in articles_page.items])

    authors = []
    if current_user.role in ('superadmin', 'admin', 'editor'):
        authors = User.query.filter(User.role.in_(STAFF_ROLES)).order_by(User.name).all()

    return render_template(
        'admin/articles.html',
        articles=articles_page,
        categories=categories,
        authors=authors,
        article_stats=article_stats,
        status_counts=status_counts,
        current_status=status,
        current_category=category_id,
        current_author=author_id,
        current_search=search
    )


@admin_bp.route('/articles/bulk', methods=['POST'])
@login_required
def bulk_action():
    action = request.form.get('action', '').strip()
    raw_ids = request.form.getlist('article_ids')
    article_ids = [int(i) for i in raw_ids if str(i).isdigit()]

    if not article_ids:
        flash('No articles selected.', 'error')
        return redirect(_safe_admin_back('admin.articles'))

    selected = Article.query.filter(Article.id.in_(article_ids)).all()
    if current_user.role in ('reporter', 'author'):
        selected = [a for a in selected if current_user.can_edit(a)]

    if action == 'publish':
        count = 0
        for article in selected:
            if current_user.can_publish(article) and article.status != 'published':
                publish_article(article, current_user)
                log_activity(current_user.id, 'published', 'article', article.id, f'Published: {article.title}')
                count += 1
        flash(f'{count} story(ies) published.', 'success')

    elif action == 'unpublish':
        count = 0
        for article in selected:
            if current_user.can_publish(article) and article.status == 'published':
                unpublish_article(article)
                log_activity(current_user.id, 'unpublished', 'article', article.id, f'Unpublished: {article.title}')
                count += 1
        flash(f'{count} story(ies) moved to draft.', 'info')

    elif action == 'delete':
        count = 0
        for article in selected:
            if current_user.can_delete(article):
                ArticleView.query.filter_by(article_id=article.id).delete()
                ArticleLike.query.filter_by(article_id=article.id).delete()
                Bookmark.query.filter_by(article_id=article.id).delete()
                Comment.query.filter_by(article_id=article.id).delete()
                ArticleRevision.query.filter_by(article_id=article.id).delete()
                log_activity(current_user.id, 'deleted', 'article', article.id, f'Deleted: {article.title}')
                db.session.delete(article)
                count += 1
        db.session.commit()
        if count > 0:
            from app.utils.edge_cache import purge_article_caches
            purge_article_caches()
        flash(f'{count} story(ies) deleted.', 'info')

    elif action == 'category':
        new_category = request.form.get('new_category', type=int)
        if new_category:
            for article in selected:
                article.category_id = new_category
            db.session.commit()
            from app.utils.edge_cache import purge_article_caches
            purge_article_caches()
            flash(f'Category updated for {len(selected)} story(ies).', 'success')

    return redirect(_safe_admin_back('admin.articles'))


@admin_bp.route('/articles/sanitize-existing', methods=['POST'])
@login_required
@editor_required
def sanitize_existing_articles():
    """
    Fast pure-Python bulk cleaner for stored articles:
    permanently removes leaked publisher promos/WhatsApp CTAs, copyright/casino footers,
    broken JS video fallbacks, raw wire headline prefixes ('JUST IN:', 'BREAKING:'), and
    low-quality tags ('JUST', 'Others', 'Postpone', 'Joint') while preserving article slugs.
    """
    from sqlalchemy.orm import joinedload
    from app.utils.story_quality import (
        is_boilerplate_paragraph, public_story_blocks,
        sanitize_article_tags, strip_wire_headline_prefix,
    )
    from app.utils.ttl_cache import ttl_invalidate

    articles = (
        Article.query
        .options(joinedload(Article.category))
        .order_by(Article.id.desc())
        .limit(400)
        .all()
    )

    scanned = 0
    cleaned_articles = 0
    blocks_removed = 0
    titles_cleaned = 0
    tags_cleaned = 0

    for art in articles:
        scanned += 1
        changed = False

        # 1. Strip raw wire prefixes (keep slug unchanged so live URLs never 404)
        clean_title = strip_wire_headline_prefix(art.title)
        if clean_title and clean_title != (art.title or ''):
            art.title = clean_title
            titles_cleaned += 1
            changed = True

        # 2. Scrub boilerplate / promo / copyright / casino / JS video blocks
        raw_blocks = art.content_blocks if isinstance(art.content_blocks, list) else []
        if raw_blocks:
            clean_blocks = list(public_story_blocks(raw_blocks))
            if clean_blocks != raw_blocks and clean_blocks:
                diff = max(0, len(raw_blocks) - len(clean_blocks))
                blocks_removed += diff
                art.content_blocks = clean_blocks
                changed = True

        # 3. Drop boilerplate subtitle if one leaked in
        if art.subtitle and is_boilerplate_paragraph(art.subtitle):
            art.subtitle = None
            changed = True

        # 4. Sanitize noisy fallback tags (e.g. 'JUST', 'Others', 'Postpone', 'Joint')
        raw_tags = art.ai_tags if isinstance(art.ai_tags, list) else []
        if raw_tags:
            cat_name = art.category.name if art.category else ''
            clean_tags = sanitize_article_tags(raw_tags, category_name=cat_name, title=art.title or '', max_tags=5)
            if clean_tags != raw_tags:
                art.ai_tags = clean_tags
                tags_cleaned += 1
                changed = True

        if changed:
            art.update_searchable_text()
            cleaned_articles += 1

    if cleaned_articles > 0:
        db.session.commit()
        ttl_invalidate()
        from app.utils.edge_cache import purge_site_settings_caches
        purge_site_settings_caches()
        log_activity(
            current_user.id,
            'sanitized_articles',
            'article',
            None,
            f'Cleaned {cleaned_articles} story(ies): {blocks_removed} promo/footer block(s) removed, '
            f'{titles_cleaned} headline prefix(es) stripped, {tags_cleaned} tag set(s) cleaned',
        )

    return jsonify({
        'success': True,
        'scanned': scanned,
        'cleaned_articles': cleaned_articles,
        'blocks_removed': blocks_removed,
        'titles_cleaned': titles_cleaned,
        'tags_cleaned': tags_cleaned,
    })


@admin_bp.route('/articles/new', methods=['GET', 'POST'])
@login_required
def new_article():
    categories = Category.query.filter_by(is_active=True).order_by(Category.sort_order, Category.name).all()

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        if not title:
            flash('Headline is required.', 'error')
            return render_template('admin/editor.html', categories=categories, article=None, revisions=[])

        content_json = request.form.get('content_json', '[]')
        try:
            content_blocks = json.loads(content_json)
            if not isinstance(content_blocks, list):
                content_blocks = []
        except json.JSONDecodeError:
            body = request.form.get('body', '').strip()
            content_blocks = [{"type": "paragraph", "content": body}] if body else []

        breaking_duration = request.form.get('breaking_duration', '180')
        try:
            breaking_minutes = max(15, int(breaking_duration))
        except (ValueError, TypeError):
            breaking_minutes = 180

        is_breaking = request.form.get('is_breaking') == 'on'
        content_type = request.form.get('content_type', 'news').strip() or 'news'
        if content_type == 'live':
            content_type = 'news'

        cat_id = request.form.get('category_id', type=int) or None
        lang_raw = (request.form.get('language') or 'en').strip().lower()
        article_lang = 'yo' if lang_raw in ('yo', 'yoruba') else 'en'
        if cat_id and article_lang == 'en':
            chosen_cat = db.session.get(Category, cat_id)
            if chosen_cat and (chosen_cat.slug or '').lower() == 'yoruba':
                article_lang = 'yo'

        article = Article(
            title=title,
            subtitle=request.form.get('subtitle', '').strip(),
            content_type=content_type,
            language=article_lang,
            content_blocks=content_blocks,
            status='draft',
            author_id=current_user.id,
            category_id=cat_id,
            is_featured=request.form.get('is_featured') == 'on',
            is_editors_pick=request.form.get('is_editors_pick') == 'on',
            featured_image=request.form.get('featured_image', '').strip() or None,
            featured_image_alt=request.form.get('featured_image_alt', '').strip() or None,
            featured_image_caption=request.form.get('featured_image_caption', '').strip() or None,
            featured_image_credit=request.form.get('featured_image_credit', '').strip() or None,
            ai_summary=request.form.get('ai_summary', '').strip() or None,
            ai_bullets=_parse_bullets(request.form.get('ai_bullets', '')),
            ai_tags=_parse_tags(request.form.get('ai_tags', '')),
            publish_at=parse_datetime(request.form.get('publish_at')) if request.form.get('action') == 'schedule' else None,
            is_breaking=is_breaking,
            breaking_until=datetime.now(timezone.utc) + timedelta(minutes=breaking_minutes) if is_breaking else None,
        )
        article.update_searchable_text()
        db.session.add(article)
        db.session.commit()

        log_activity(current_user.id, 'created', 'article', article.id, f'Created: {article.title}')

        action = request.form.get('action', 'save')
        if action == 'publish' and current_user.can_publish(article):
            publish_article(article, current_user)
            log_activity(current_user.id, 'published', 'article', article.id, f'Published: {article.title}')
            flash('Story published live!', 'success')
            if _is_async_admin_request():
                return redirect(url_for('admin.edit_article', article_id=article.id))
            return redirect(url_for('admin.articles'))
        elif action == 'review':
            article.status = 'review'
            db.session.commit()
            log_activity(current_user.id, 'submitted_review', 'article', article.id, f'Submitted for review: {article.title}')
            flash('Story submitted to the Editorial Desk for review.', 'success')
            return redirect(url_for('admin.edit_article', article_id=article.id))
        elif action == 'schedule' and article.publish_at and current_user.can_publish(article):
            schedule_article(article, article.publish_at)
            log_activity(current_user.id, 'scheduled', 'article', article.id, f'Scheduled: {article.title}')
            flash('Story scheduled for publication.', 'success')
            return redirect(url_for('admin.edit_article', article_id=article.id))

        flash('Draft saved.', 'success')
        return redirect(url_for('admin.edit_article', article_id=article.id))

    return render_template('admin/editor.html', categories=categories, article=None, revisions=[])


@admin_bp.route('/articles/<int:article_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_article(article_id):
    article = Article.query.get_or_404(article_id)

    if not current_user.can_edit(article):
        flash('You do not have permission to edit this story.', 'error')
        return redirect(url_for('admin.articles'))

    categories = Category.query.filter_by(is_active=True).order_by(Category.sort_order, Category.name).all()
    revisions = article.revisions.limit(15).all()

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        if not title:
            flash('Headline is required.', 'error')
            return render_template('admin/editor.html', categories=categories, article=article, revisions=revisions)

        revision = article.create_revision(current_user.id, request.form.get('change_summary', '').strip() or 'Editorial update')
        db.session.add(revision)

        content_json = request.form.get('content_json', '[]')
        try:
            parsed = json.loads(content_json)
            content_blocks = parsed if isinstance(parsed, list) else article.content_blocks
        except json.JSONDecodeError:
            content_blocks = article.content_blocks

        breaking_duration = request.form.get('breaking_duration', '180')
        try:
            breaking_minutes = max(15, int(breaking_duration))
        except (ValueError, TypeError):
            breaking_minutes = 180

        content_type = request.form.get('content_type', article.content_type).strip() or article.content_type
        if content_type == 'live':
            content_type = 'news'

        cat_id = request.form.get('category_id', type=int) or None
        lang_raw = (request.form.get('language') or article.language or 'en').strip().lower()
        article_lang = 'yo' if lang_raw in ('yo', 'yoruba') else 'en'

        article.title = title
        article.subtitle = request.form.get('subtitle', '').strip()
        article.content_type = content_type
        article.language = article_lang
        article.content_blocks = content_blocks
        article.category_id = cat_id
        article.is_featured = request.form.get('is_featured') == 'on'
        article.is_editors_pick = request.form.get('is_editors_pick') == 'on'
        article.featured_image = request.form.get('featured_image', '').strip() or None
        article.featured_image_alt = request.form.get('featured_image_alt', '').strip() or None
        article.featured_image_caption = request.form.get('featured_image_caption', '').strip() or None
        article.featured_image_credit = request.form.get('featured_image_credit', '').strip() or None
        article.ai_summary = request.form.get('ai_summary', '').strip() or None
        article.ai_bullets = _parse_bullets(request.form.get('ai_bullets', ''))
        article.ai_tags = _parse_tags(request.form.get('ai_tags', ''))

        article.is_breaking = request.form.get('is_breaking') == 'on'
        if article.is_breaking:
            article.breaking_until = datetime.now(timezone.utc) + timedelta(minutes=breaking_minutes)
        else:
            article.breaking_until = None

        if article.status == 'scheduled' and request.form.get('action') == 'save':
            article.status = 'draft'
        article.publish_at = parse_datetime(request.form.get('publish_at')) if request.form.get('action') == 'schedule' else None
        article.update_searchable_text()
        db.session.commit()

        log_activity(current_user.id, 'edited', 'article', article.id, f'Edited: {article.title}')

        action = request.form.get('action', 'save')
        if action == 'publish' and current_user.can_publish(article):
            publish_article(article, current_user)
            log_activity(current_user.id, 'published', 'article', article.id, f'Published: {article.title}')
            flash('Story published live!', 'success')
            if _is_async_admin_request():
                return redirect(url_for('admin.edit_article', article_id=article.id))
            return redirect(url_for('admin.articles'))
        elif action == 'unpublish' and current_user.can_publish(article):
            unpublish_article(article)
            log_activity(current_user.id, 'unpublished', 'article', article.id, f'Unpublished: {article.title}')
            flash('Story moved back to draft.', 'info')
            return redirect(url_for('admin.edit_article', article_id=article.id))
        elif action == 'review':
            article.status = 'review'
            db.session.commit()
            log_activity(current_user.id, 'submitted_review', 'article', article.id, f'Submitted for review: {article.title}')
            flash('Story submitted for editorial review.', 'success')
            return redirect(url_for('admin.edit_article', article_id=article.id))
        elif action == 'schedule' and article.publish_at and current_user.can_publish(article):
            schedule_article(article, article.publish_at)
            log_activity(current_user.id, 'scheduled', 'article', article.id, f'Scheduled: {article.title}')
            flash('Story scheduled for publication.', 'success')
            return redirect(url_for('admin.edit_article', article_id=article.id))

        if article.status == 'published' and action not in ('publish', 'unpublish'):
            from app.utils.edge_cache import purge_article_caches
            purge_article_caches(article.slug, article.category.slug if article.category else None)

        flash('Story updated.', 'success')
        return redirect(url_for('admin.edit_article', article_id=article.id))

    return render_template('admin/editor.html', categories=categories, article=article, revisions=revisions)


@admin_bp.route('/articles/<int:article_id>/publish', methods=['POST'])
@login_required
def publish(article_id):
    article = Article.query.get_or_404(article_id)
    if not current_user.can_publish(article):
        abort(403)
    publish_article(article, current_user)
    log_activity(current_user.id, 'published', 'article', article.id, f'Published: {article.title}')
    flash('Story published live!', 'success')
    return redirect(_safe_admin_back('admin.articles'))


@admin_bp.route('/articles/<int:article_id>/unpublish', methods=['POST'])
@login_required
def unpublish(article_id):
    article = Article.query.get_or_404(article_id)
    if not current_user.can_publish(article):
        abort(403)
    unpublish_article(article)
    log_activity(current_user.id, 'unpublished', 'article', article.id, f'Unpublished: {article.title}')
    flash('Story unpublished and moved to draft.', 'info')
    return redirect(_safe_admin_back('admin.articles'))


@admin_bp.route('/articles/<int:article_id>/revisions/<int:rev_id>/restore', methods=['POST'])
@login_required
def restore_revision(article_id, rev_id):
    article = Article.query.get_or_404(article_id)
    if not current_user.can_edit(article):
        abort(403)
    rev = ArticleRevision.query.filter_by(id=rev_id, article_id=article.id).first_or_404()

    # Snapshot current state before restoring
    backup = article.create_revision(current_user.id, f'Auto-backup before restoring rev #{rev.revision_number}')
    db.session.add(backup)

    article.title = rev.title
    article.subtitle = rev.subtitle
    article.content_blocks = rev.content_blocks or []
    article.update_searchable_text()
    db.session.commit()
    if article.status == 'published':
        from app.utils.edge_cache import purge_article_caches
        purge_article_caches(article.slug, article.category.slug if article.category else None)

    log_activity(current_user.id, 'restored_revision', 'article', article.id, f'Restored rev #{rev.revision_number} of {article.title}')
    flash(f'Restored Revision #{rev.revision_number}.', 'success')
    return redirect(url_for('admin.edit_article', article_id=article.id))


@admin_bp.route('/articles/<int:article_id>/delete', methods=['POST'])
@login_required
def delete_article(article_id):
    article = Article.query.get_or_404(article_id)
    if not current_user.can_delete(article):
        abort(403)

    del_slug = article.slug
    del_cat_slug = article.category.slug if article.category else None
    was_published = article.status == 'published'

    ArticleView.query.filter_by(article_id=article.id).delete()
    ArticleLike.query.filter_by(article_id=article.id).delete()
    Bookmark.query.filter_by(article_id=article.id).delete()
    Comment.query.filter_by(article_id=article.id).delete()
    ArticleRevision.query.filter_by(article_id=article.id).delete()

    log_activity(current_user.id, 'deleted', 'article', article.id, f'Deleted: {article.title}')
    db.session.delete(article)
    db.session.commit()
    if was_published:
        from app.utils.edge_cache import purge_article_caches
        purge_article_caches(del_slug, del_cat_slug)
    flash('Story deleted permanently.', 'info')
    return redirect(_safe_admin_back('admin.articles'))


# ===================================================================
# MEDIA LIBRARY (CLOUDFLARE R2)
# ===================================================================

@admin_bp.route('/media/search')
@login_required
def search_media():
    """API endpoint for searching media — returns JSON."""
    search = request.args.get('search', '').strip()
    page = max(1, request.args.get('page', 1, type=int))
    per_page = 30

    query = Media.query
    if search:
        query = query.filter(Media.original_filename.ilike(f'%{search}%'))

    media_items = query.order_by(Media.created_at.desc()).paginate(page=page, per_page=per_page, error_out=False)

    return jsonify({
        'media': [{
            'id': m.id,
            'url': m.url,
            'filename': m.filename,
            'original_filename': m.original_filename,
            'width': m.width,
            'height': m.height,
        } for m in media_items.items],
        'has_more': media_items.has_next,
        'total': media_items.total
    })


@admin_bp.route('/media')
@login_required
def media_library():
    page = max(1, request.args.get('page', 1, type=int))
    search = request.args.get('search', '').strip()

    query = Media.query
    if search:
        query = query.filter(Media.original_filename.ilike(f'%{search}%'))

    media_items = _paginate_clamped(query.order_by(Media.created_at.desc()), page=page, per_page=30)
    return render_template('admin/media.html', media=media_items, search=search)


@admin_bp.route('/media/upload', methods=['POST'])
@login_required
def upload_media():
    if 'file' not in request.files:
        return jsonify({'error': 'No file provided'}), 400

    file = request.files['file']
    if not file.filename or not allowed_file(file.filename):
        return jsonify({'error': 'Invalid file'}), 400

    from app.utils.r2_helper import upload_to_r2
    try:
        banner = request.form.get('purpose') == 'advertisement'
        if banner and (not current_user.is_admin or file.filename.rsplit('.', 1)[-1].lower() not in ('jpg', 'jpeg', 'png', 'webp', 'gif')):
            return jsonify({'error': 'Select a valid banner image.'}), 400
        result = upload_to_r2(file, folder='ads' if banner else 'news')

        media = Media(
            filename=result['url'],
            original_filename=secure_filename(file.filename),
            mime_type=result.get('mime_type', f"image/{result.get('format', 'webp')}"),
            file_size=result.get('size', 0),
            width=result.get('width'),
            height=result.get('height'),
            uploaded_by_id=current_user.id
        )
        db.session.add(media)
        db.session.commit()

        return jsonify({
            'success': True,
            'media': {
                'id': media.id,
                'url': result['url'],
                'filename': media.filename,
                'original_filename': media.original_filename,
                'width': media.width,
                'height': media.height,
                'storage': result.get('storage', 'r2'),
            }
        })
    except Exception as e:
        print(f"R2 upload error: {e}")
        return jsonify({'error': f'Media upload failed: {str(e)}'}), 500


def _staff_media_guard():
    if current_user.role not in ('superadmin', 'admin', 'editor', 'reporter'):
        abort(403)


@admin_bp.route('/media/proxy-image', methods=['GET'])
@login_required
def proxy_admin_image():
    """SSRF-safe authenticated image proxy so the Admin Redaction Studio canvas never hits CORS taint."""
    _staff_media_guard()
    image_url = (request.args.get('url') or '').strip()
    if not image_url:
        return jsonify({'error': 'Missing image url.'}), 400
    from flask import Response
    from app.utils.image_redactor import fetch_safe_image_bytes
    try:
        raw, mime = fetch_safe_image_bytes(
            image_url,
            upload_folder=current_app.config.get('UPLOAD_FOLDER'),
            static_folder=current_app.static_folder,
        )
        resp = Response(raw, mimetype=mime)
        resp.headers['Cache-Control'] = 'private, max-age=300'
        resp.headers['X-Content-Type-Options'] = 'nosniff'
        return resp
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400
    except Exception as exc:
        return jsonify({'error': f'Failed to load image: {exc}'}), 502


@admin_bp.route('/media/detect-logos', methods=['POST'])
@login_required
def detect_media_logos():
    """Detect rival news outlet corner logos/watermarks on an image for 1-click redaction preview."""
    _staff_media_guard()
    payload = request.get_json(silent=True) or {}
    image_url = (payload.get('image_url') or '').strip()
    if not image_url:
        return jsonify({'success': False, 'error': 'Image URL is required.'}), 400

    import io as _io
    from PIL import Image, ImageOps
    from app.utils.image_redactor import detect_corner_logos, fetch_safe_image_bytes

    try:
        raw, _mime = fetch_safe_image_bytes(
            image_url,
            upload_folder=current_app.config.get('UPLOAD_FOLDER'),
            static_folder=current_app.static_folder,
        )
        img = ImageOps.exif_transpose(Image.open(_io.BytesIO(raw)))
        regions = detect_corner_logos(img)
        return jsonify({
            'success': True,
            'regions': regions,
            'width': img.width,
            'height': img.height,
        })
    except ValueError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 400
    except Exception as exc:
        return jsonify({'success': False, 'error': f'Logo detection failed: {exc}'}), 500


@admin_bp.route('/media/redact', methods=['POST'])
@login_required
def redact_media_image():
    """
    Remove, blur-redact, matte-cover, or badge-cover selected logo/watermark regions on an image,
    upload the cleaned WebP to Cloudflare R2, and optionally update existing Media / Article references.
    """
    _staff_media_guard()
    payload = request.get_json(silent=True) or {}
    image_url = (payload.get('image_url') or '').strip()
    regions = payload.get('regions') or []
    replace_media_id = payload.get('replace_media_id')
    replace_across_articles = bool(payload.get('replace_across_articles'))

    if not image_url:
        return jsonify({'success': False, 'error': 'Image URL is required.'}), 400
    if not isinstance(regions, list) or not regions:
        return jsonify({'success': False, 'error': 'Draw or select at least one region to clean or cover.'}), 400

    import io as _io
    from werkzeug.datastructures import FileStorage
    from app.utils.image_redactor import fetch_safe_image_bytes, redact_image_regions
    from app.utils.r2_helper import upload_to_r2

    try:
        raw, _mime = fetch_safe_image_bytes(
            image_url,
            upload_folder=current_app.config.get('UPLOAD_FOLDER'),
            static_folder=current_app.static_folder,
        )
        cleaned_webp = redact_image_regions(raw, regions, output_format='WEBP')
    except ValueError as exc:
        return jsonify({'success': False, 'error': str(exc)}), 400
    except Exception as exc:
        return jsonify({'success': False, 'error': f'Image redaction failed: {exc}'}), 500

    try:
        fs = FileStorage(
            stream=_io.BytesIO(cleaned_webp),
            filename='cleaned-editorial.webp',
            content_type='image/webp',
        )
        result = upload_to_r2(fs, folder='news', max_width=1600, watermark=False)
        new_url = result['url']

        media = None
        if replace_media_id and current_user.role in ('superadmin', 'admin', 'editor'):
            existing_media = db.session.get(Media, int(replace_media_id))
            if existing_media:
                existing_media.filename = new_url
                existing_media.mime_type = result.get('mime_type', 'image/webp')
                existing_media.file_size = result.get('size', len(cleaned_webp))
                existing_media.width = result.get('width')
                existing_media.height = result.get('height')
                media = existing_media

        if media is None:
            media = Media(
                filename=new_url,
                original_filename='cleaned-editorial.webp',
                mime_type=result.get('mime_type', 'image/webp'),
                file_size=result.get('size', len(cleaned_webp)),
                width=result.get('width'),
                height=result.get('height'),
                uploaded_by_id=current_user.id,
            )
            db.session.add(media)

        articles_updated = 0
        if replace_across_articles and current_user.role in ('superadmin', 'admin', 'editor') and image_url != new_url:
            matched_featured = Article.query.filter_by(featured_image=image_url).all()
            for art in matched_featured:
                art.featured_image = new_url
                articles_updated += 1
            # Also swap any inline image blocks pointing to the old URL on recent articles
            recent_arts = Article.query.order_by(Article.id.desc()).limit(250).all()
            for art in recent_arts:
                blocks = art.content_blocks
                if not isinstance(blocks, list):
                    continue
                changed = False
                new_blocks = []
                for blk in blocks:
                    if isinstance(blk, dict) and blk.get('type') == 'image' and blk.get('url') == image_url:
                        nb = dict(blk)
                        nb['url'] = new_url
                        new_blocks.append(nb)
                        changed = True
                    else:
                        new_blocks.append(blk)
                if changed:
                    art.content_blocks = new_blocks
                    articles_updated += 1

        db.session.commit()
        if articles_updated:
            from app.utils.edge_cache import purge_article_caches
            purge_article_caches()
        modes_used = ', '.join(sorted({str(r.get('mode') or 'inpaint') for r in regions if isinstance(r, dict)}))
        log_activity(
            current_user.id,
            'redacted_image',
            'media',
            media.id,
            f'Cleaned {len(regions)} region(s) ({modes_used})',
        )

        return jsonify({
            'success': True,
            'url': new_url,
            'width': media.width,
            'height': media.height,
            'regions_applied': len(regions),
            'articles_updated': articles_updated,
            'media': {
                'id': media.id,
                'url': new_url,
                'filename': media.filename,
                'original_filename': media.original_filename,
                'width': media.width,
                'height': media.height,
            },
        })
    except Exception as exc:
        db.session.rollback()
        return jsonify({'success': False, 'error': f'Failed to save cleaned image: {exc}'}), 500


@admin_bp.route('/media/auto-clean-existing', methods=['POST'])
@login_required
@editor_required
def auto_clean_existing_media():
    """
    Scan a small batch of recent live articles' featured photos, detect rival outlet
    corner logos / Guardian plates / branded bars / agency watermarks, upload cleaned
    WebP replacements to Cloudflare R2, and update Article + Media references cleanly.
    """
    payload = request.get_json(silent=True) or {}
    try:
        offset = max(0, int(payload.get('offset', 0)))
    except (TypeError, ValueError):
        offset = 0
    try:
        limit = max(1, min(15, int(payload.get('limit', 8))))
    except (TypeError, ValueError):
        limit = 8

    import io as _io
    from werkzeug.datastructures import FileStorage
    from app.utils.image_redactor import auto_clean_corner_logos, fetch_safe_image_bytes
    from app.utils.r2_helper import cover_image_badge, upload_to_r2
    from app.utils.ttl_cache import ttl_invalidate

    rows = (
        Article.query
        .filter(Article.featured_image.isnot(None), Article.featured_image != '')
        .order_by(Article.id.desc())
        .offset(offset)
        .limit(limit + 1)
        .all()
    )
    has_more = len(rows) > limit
    batch = rows[:limit]

    upload_folder = current_app.config.get('UPLOAD_FOLDER')
    static_folder = current_app.static_folder

    scanned = 0
    cleaned_count = 0
    failed = 0
    details = []
    # Cache cleaned URL replacements within this batch so shared images aren't re-fetched
    url_replacements: dict[str, str] = {}
    scanned_clean_urls: set[str] = set()

    for art in batch:
        old_url = (art.featured_image or '').strip()
        if not old_url:
            continue
        scanned += 1

        if old_url in url_replacements:
            new_url = url_replacements[old_url]
            art.featured_image = new_url
            cleaned_count += 1
            details.append({
                'article_id': art.id,
                'title': art.title,
                'slug': art.slug,
                'new_url': new_url,
                'regions': 1,
                'reused': True,
            })
            continue
        if old_url in scanned_clean_urls:
            continue

        try:
            raw, _mime = fetch_safe_image_bytes(
                old_url,
                upload_folder=upload_folder,
                static_folder=static_folder,
                timeout=8,
            )
            ignore_only = frozenset({'bottom_left'}) if cover_image_badge(old_url) == 'embedded' else None
            cleaned_bytes, regions = auto_clean_corner_logos(raw, ignore_only_corners=ignore_only)
            if not regions or not cleaned_bytes:
                scanned_clean_urls.add(old_url)
                continue

            slug_hint = (art.slug or f'article-{art.id}')[:40]
            fs = FileStorage(
                stream=_io.BytesIO(cleaned_bytes),
                filename=f'logo-clean-{slug_hint}.webp',
                content_type='image/webp',
            )
            res = upload_to_r2(fs, folder='ai-news', max_width=1400, watermark=False)
            new_url = res['url']
            url_replacements[old_url] = new_url

            # Update this article + any other articles or Media entries referencing old_url
            for matched_art in Article.query.filter_by(featured_image=old_url).all():
                matched_art.featured_image = new_url
            for matched_media in Media.query.filter_by(filename=old_url).all():
                matched_media.filename = new_url
                matched_media.mime_type = res.get('mime_type', 'image/webp')
                matched_media.file_size = res.get('size', len(cleaned_bytes))
                matched_media.width = res.get('width')
                matched_media.height = res.get('height')

            cleaned_count += 1
            details.append({
                'article_id': art.id,
                'title': art.title,
                'slug': art.slug,
                'new_url': new_url,
                'regions': len(regions),
                'kinds': sorted({str(r.get('kind') or 'bug') for r in regions}),
            })
        except Exception:
            failed += 1

        # Also clean inline editorial image blocks inside content_blocks
        if isinstance(art.content_blocks, list):
            blocks_changed = False
            updated_blocks = []
            for blk in art.content_blocks:
                if isinstance(blk, dict) and blk.get('type') == 'image' and blk.get('url'):
                    inline_url = str(blk.get('url') or '').strip()
                    if inline_url in url_replacements:
                        blk = {**blk, 'url': url_replacements[inline_url]}
                        blocks_changed = True
                    elif inline_url and inline_url not in scanned_clean_urls and inline_url != old_url:
                        try:
                            i_raw, _ = fetch_safe_image_bytes(
                                inline_url,
                                upload_folder=upload_folder,
                                static_folder=static_folder,
                                timeout=6,
                            )
                            i_clean, i_regs = auto_clean_corner_logos(i_raw)
                            if i_regs and i_clean:
                                slug_hint = (art.slug or f'article-{art.id}')[:36]
                                i_fs = FileStorage(
                                    stream=_io.BytesIO(i_clean),
                                    filename=f'logo-clean-{slug_hint}-in.webp',
                                    content_type='image/webp',
                                )
                                i_res = upload_to_r2(i_fs, folder='ai-news', max_width=1400, watermark=False)
                                url_replacements[inline_url] = i_res['url']
                                blk = {**blk, 'url': i_res['url']}
                                blocks_changed = True
                                cleaned_count += 1
                            else:
                                scanned_clean_urls.add(inline_url)
                        except Exception:
                            pass
                updated_blocks.append(blk)
            if blocks_changed:
                art.content_blocks = updated_blocks

    if cleaned_count > 0:
        try:
            db.session.commit()
            from app.utils.edge_cache import purge_article_caches
            purge_article_caches()
            log_activity(
                current_user.id,
                'auto_cleaned_logos',
                'media',
                None,
                f'Bulk-cleaned rival logos on {cleaned_count} live story photo(s) (batch offset {offset})',
            )
        except Exception as exc:
            db.session.rollback()
            return jsonify({'success': False, 'error': f'Database update failed: {exc}'}), 500

    return jsonify({
        'success': True,
        'scanned': scanned,
        'cleaned': cleaned_count,
        'failed': failed,
        'offset': offset,
        'next_offset': offset + len(batch),
        'has_more': has_more,
        'details': details,
    })


@admin_bp.route('/media/<int:media_id>/delete', methods=['POST'])
@login_required
def delete_media(media_id):
    media = Media.query.get_or_404(media_id)
    if current_user.role not in ('superadmin', 'admin', 'editor') and media.uploaded_by_id != current_user.id:
        abort(403)

    from app.utils.r2_helper import delete_from_r2
    try:
        r2_base = (current_app.config.get('R2_PUBLIC_URL') or '').rstrip('/')
        if r2_base and media.filename and media.filename.startswith(r2_base):
            object_key = media.filename[len(r2_base):].lstrip('/')
            if object_key:
                delete_from_r2(object_key)
    except Exception as e:
        print(f"R2 delete warning: {e}")

    name = media.original_filename or media.filename
    db.session.delete(media)
    db.session.commit()
    log_activity(current_user.id, 'deleted', 'media', media_id, f'Deleted media: {name}')
    flash(f'Media "{name}" deleted.', 'info')
    return redirect(_safe_admin_back('admin.media_library'))


# ===================================================================
# COMMENTS
# ===================================================================

@admin_bp.route('/comments')
@login_required
def comments():
    if not current_user.can_moderate_comments():
        abort(403)
    page = max(1, request.args.get('page', 1, type=int))
    status_filter = request.args.get('status', '').strip()

    query = Comment.query
    if status_filter == 'pending':
        query = query.filter_by(is_approved=False)
    elif status_filter == 'approved':
        query = query.filter_by(is_approved=True)

    counts = {
        'all': Comment.query.count(),
        'pending': Comment.query.filter_by(is_approved=False).count(),
        'approved': Comment.query.filter_by(is_approved=True).count(),
    }

    comments_page = _paginate_clamped(query.order_by(Comment.created_at.desc()), page=page, per_page=20)
    return render_template('admin/comments.html', comments=comments_page, status_filter=status_filter, counts=counts)


@admin_bp.route('/comments/<int:comment_id>/delete', methods=['POST'])
@login_required
def delete_comment(comment_id):
    if not current_user.can_moderate_comments():
        abort(403)
    comment = Comment.query.get_or_404(comment_id)
    log_activity(current_user.id, 'deleted', 'comment', comment.id, 'Deleted comment')
    db.session.delete(comment)
    db.session.commit()
    flash('Comment deleted.', 'info')
    return redirect(_safe_admin_back('admin.comments'))


@admin_bp.route('/comments/<int:comment_id>/approve', methods=['POST'])
@login_required
def approve_comment(comment_id):
    if not current_user.can_moderate_comments():
        abort(403)
    comment = Comment.query.get_or_404(comment_id)
    comment.is_approved = True
    db.session.commit()
    flash('Comment approved.', 'success')
    return redirect(_safe_admin_back('admin.comments'))


# ===================================================================
# USERS & ONE-TIME INVITE LINKS
# ===================================================================

@admin_bp.route('/users')
@login_required
@admin_required
def users():
    search = request.args.get('search', '').strip()
    role_filter = request.args.get('role', '').strip()
    page = max(1, request.args.get('page', 1, type=int))

    query = User.query
    if search:
        query = query.filter(
            User.name.ilike(f'%{search}%') | User.email.ilike(f'%{search}%')
        )
    if role_filter:
        query = query.filter_by(role=role_filter)

    users_page = _paginate_clamped(query.order_by(User.created_at.desc()), page=page, per_page=25)

    invites = []
    try:
        invites = AdminInviteToken.query.order_by(AdminInviteToken.created_at.desc()).limit(20).all()
    except Exception:
        invites = []

    return render_template(
        'admin/users.html',
        users=users_page,
        invites=invites,
        role_filter=role_filter,
        search=search,
    )


@admin_bp.route('/users/<int:user_id>/role', methods=['POST'])
@login_required
@admin_required
def update_user_role(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash('You cannot change your own role.', 'error')
        return redirect(_safe_admin_back('admin.users'))

    if user.role == 'superadmin' and not current_user.is_superadmin:
        flash('Only a Super Administrator can modify another Super Administrator.', 'error')
        return redirect(_safe_admin_back('admin.users'))

    new_role = request.form.get('role', 'reader').strip().lower()
    allowed_roles = (
        ('superadmin', 'admin', 'editor', 'author', 'reporter', 'reader')
        if current_user.is_superadmin
        else ('admin', 'editor', 'author', 'reporter', 'reader')
    )
    if user.role == 'reader' and new_role != 'reader':
        flash('Invite this reader by email to grant newsroom access.', 'info')
        return redirect(_safe_admin_back('admin.users'))
    if new_role in allowed_roles:
        old_role = user.role
        user.role = new_role
        db.session.commit()
        log_activity(current_user.id, 'updated_role', 'user', user.id, f'Changed {user.name} from {old_role} to {new_role}')
        flash(f'{user.name} role updated to {user.get_role_display()}.', 'success')
    else:
        flash('You do not have permission to assign that role.', 'error')
    return redirect(_safe_admin_back('admin.users'))


@admin_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    from app.blueprints.account.routes import edit_profile
    return edit_profile('admin/profile.html', 'admin.profile')


@admin_bp.route('/users/<int:user_id>/profile', methods=['POST'])
@login_required
@admin_required
def update_user_profile(user_id):
    """Update a staff member's display name, editorial bio, and optional profile photo."""
    user = User.query.get_or_404(user_id)
    if user.role == 'superadmin' and not current_user.is_superadmin and user.id != current_user.id:
        flash('Only a Super Administrator can edit another Super Administrator profile.', 'error')
        return redirect(_safe_admin_back('admin.users'))

    name = request.form.get('name', '').strip()[:120]
    bio = request.form.get('bio', '').strip()[:500]
    if name:
        user.name = name
    user.bio = bio or None

    avatar_file = request.files.get('avatar')
    if avatar_file and avatar_file.filename:
        if allowed_file(avatar_file.filename):
            from app.utils.r2_helper import upload_to_r2
            try:
                result = upload_to_r2(avatar_file, folder='avatars', max_width=400, watermark=False)
                user.avatar = result['url']
            except Exception as e:
                print(f"Avatar upload during profile update failed: {e}")
                flash('Profile details saved, but photo upload failed.', 'warning')
        else:
            flash('Unsupported image type for profile photo.', 'warning')

    db.session.commit()
    log_activity(current_user.id, 'updated_profile', 'user', user.id, f'Updated profile for {user.name}')
    flash(f'Profile updated for {user.name}.', 'success')
    return redirect(_safe_admin_back('admin.users'))


@admin_bp.route('/users/<int:user_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash('You cannot delete yourself.', 'error')
        return redirect(_safe_admin_back('admin.users'))

    if user.role == 'superadmin' and not current_user.is_superadmin:
        flash('Only a Super Administrator can delete another Super Administrator.', 'error')
        return redirect(_safe_admin_back('admin.users'))

    Comment.query.filter_by(user_id=user.id).delete()
    ArticleLike.query.filter_by(user_id=user.id).delete()
    Bookmark.query.filter_by(user_id=user.id).delete()
    ActivityLog.query.filter_by(user_id=user.id).delete()
    Article.query.filter_by(author_id=user.id).update({'author_id': current_user.id})

    log_activity(current_user.id, 'deleted', 'user', user.id, f'Deleted user: {user.name}')
    db.session.delete(user)
    db.session.commit()

    flash(f'User {user.name} deleted. Their articles have been reassigned to you.', 'info')
    return redirect(_safe_admin_back('admin.users'))


@admin_bp.route('/users/<int:user_id>/avatar', methods=['POST'])
@login_required
def upload_avatar(user_id):
    """Upload user avatar to Cloudflare R2 (or local fallback) without news watermark."""
    user = User.query.get_or_404(user_id)

    if user.is_superadmin and not current_user.is_superadmin:
        abort(403)
    if not current_user.can_manage_users() and current_user.id != user.id:
        abort(403)

    if 'avatar' not in request.files:
        flash('No file selected.', 'error')
        return redirect(_safe_admin_back('admin.users'))

    file = request.files['avatar']
    if not file.filename or not allowed_file(file.filename):
        flash('Invalid file type.', 'error')
        return redirect(_safe_admin_back('admin.users'))

    from app.utils.r2_helper import upload_to_r2
    try:
        result = upload_to_r2(file, folder='avatars', max_width=400, watermark=False)
        user.avatar = result['url']
        db.session.commit()
        flash(f'Profile photo updated for {user.name}!', 'success')
    except Exception as e:
        print(f"R2 avatar upload error: {e}")
        flash('Upload failed. Please try again.', 'error')

    return redirect(_safe_admin_back('admin.users'))


@admin_bp.route('/users/invites/create', methods=['POST'])
@login_required
@admin_required
def create_invite_link():
    from app.blueprints.auth.routes import EMAIL_RE
    from app.utils.brevo_mailer import send_staff_invitation

    role = request.form.get('role', '').strip().lower()
    email = request.form.get('email', '').strip().lower()
    if role not in STAFF_ROLES or (role == 'superadmin' and not current_user.is_superadmin):
        abort(403)
    if not EMAIL_RE.fullmatch(email) or len(email) > 155:
        flash('Enter a valid email address.', 'error')
        return redirect(_safe_admin_back('admin.users'))
    existing = User.query.filter_by(email=email).first()
    if existing and (existing.is_staff or not existing.is_active):
        flash('This address already belongs to staff or a disabled account.', 'error')
        return redirect(_safe_admin_back('admin.users'))

    label = 'mail:' + email
    invite, raw = AdminInviteToken.create_invite(
        role=role, label=label, created_by_id=current_user.id, expires_hours=72,
    )
    from app.models.setting import SiteSetting
    settings = SiteSetting.get_all()
    origin = (settings.get('site_url') or current_app.config['SITE_URL']).rstrip('/')
    link = origin + url_for('auth.redeem_invite', token=raw)
    try:
        sent = send_staff_invitation(email, invite.role_display, link, settings).get('ok')
    except Exception:
        sent = False
    if sent:
        # Supersede earlier pending offers only when the replacement was sent.
        AdminInviteToken.query.filter_by(label=label, is_used=False).filter(
            AdminInviteToken.id < invite.id
        ).delete()
        db.session.commit()
        log_activity(current_user.id, 'created_invite', 'user', current_user.id, f'Invited {email} as {role}')
        flash(f'Invitation sent to {email}. Valid for 72 hours.', 'success')
    else:
        db.session.delete(invite)
        db.session.commit()
        flash('Invitation was not sent. Check your email provider settings and retry.', 'error')
    return redirect(_safe_admin_back('admin.users'))


@admin_bp.route('/users/invites/<int:invite_id>/revoke', methods=['POST'])
@login_required
@admin_required
def revoke_invite_link(invite_id):
    """Revoke an unused one-time invitation link."""
    invite = AdminInviteToken.query.get_or_404(invite_id)
    if invite.role == 'superadmin' and not current_user.is_superadmin:
        flash('Only a Super Administrator can revoke a Super Administrator invite.', 'error')
        return redirect(_safe_admin_back('admin.users'))

    if invite.is_used:
        flash('This link was already redeemed and cannot be revoked.', 'info')
        return redirect(_safe_admin_back('admin.users'))

    lbl = invite.label or invite.role
    db.session.delete(invite)
    db.session.commit()
    log_activity(current_user.id, 'revoked_invite', 'user', current_user.id, f'Revoked one-time invite: {lbl}')
    flash('One-time invite link revoked.', 'info')
    return redirect(_safe_admin_back('admin.users'))


# ===================================================================
# CATEGORIES
# ===================================================================

@admin_bp.route('/categories')
@login_required
@admin_required
def manage_categories():
    """Manage news desks / categories."""
    from sqlalchemy import func
    categories = Category.query.order_by(Category.sort_order, Category.name).all()
    counts_raw = db.session.query(Article.category_id, func.count(Article.id)).group_by(Article.category_id).all()
    category_counts = {cid: cnt for cid, cnt in counts_raw if cid is not None}
    return render_template('admin/categories.html', categories=categories, category_counts=category_counts)


@admin_bp.route('/categories/add', methods=['POST'])
@login_required
@admin_required
def add_category():
    name = request.form.get('name', '').strip()
    slug = request.form.get('slug', '').strip()
    description = request.form.get('description', '').strip()
    color = request.form.get('color', '#CC0000').strip()

    if not name:
        flash('Category name is required.', 'error')
        return redirect(url_for('admin.manage_categories'))

    if not slug:
        slug = slugify(name, max_length=100)

    if Category.query.filter_by(slug=slug).first():
        flash('A category with this slug already exists.', 'error')
        return redirect(url_for('admin.manage_categories'))

    category = Category(
        name=name,
        slug=slug,
        description=description,
        color=color,
        is_active=True
    )
    db.session.add(category)
    db.session.commit()
    from app.utils.edge_cache import purge_site_settings_caches
    purge_site_settings_caches()

    log_activity(current_user.id, 'created', 'category', category.id, f'Created category: {category.name}')
    flash(f'Category "{category.name}" added!', 'success')
    return redirect(url_for('admin.manage_categories'))


@admin_bp.route('/categories/<int:category_id>/edit', methods=['POST'])
@login_required
@admin_required
def edit_category(category_id):
    category = Category.query.get_or_404(category_id)
    category.name = request.form.get('name', category.name).strip()
    new_slug = request.form.get('slug', category.slug).strip()

    if new_slug and new_slug != category.slug:
        if Category.query.filter_by(slug=new_slug).first():
            flash('Slug already in use.', 'error')
            return redirect(url_for('admin.manage_categories'))
        category.slug = new_slug

    category.description = request.form.get('description', '').strip()
    category.color = request.form.get('color', category.color).strip()
    category.is_active = request.form.get('is_active') == 'on'
    category.sort_order = request.form.get('sort_order', category.sort_order, type=int)

    db.session.commit()
    from app.utils.edge_cache import purge_site_settings_caches
    purge_site_settings_caches()
    log_activity(current_user.id, 'edited', 'category', category.id, f'Edited category: {category.name}')
    flash(f'Category "{category.name}" updated!', 'success')
    return redirect(url_for('admin.manage_categories'))


@admin_bp.route('/categories/<int:category_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_category(category_id):
    category = Category.query.get_or_404(category_id)
    article_count = Article.query.filter_by(category_id=category_id).count()
    if article_count > 0:
        flash(f'Cannot delete "{category.name}", it has {article_count} articles. Reassign them first.', 'error')
        return redirect(url_for('admin.manage_categories'))

    name = category.name
    db.session.delete(category)
    db.session.commit()
    from app.utils.edge_cache import purge_site_settings_caches
    purge_site_settings_caches()
    log_activity(current_user.id, 'deleted', 'category', category_id, f'Deleted category: {name}')
    flash(f'Category "{name}" deleted.', 'info')
    return redirect(url_for('admin.manage_categories'))


# ===================================================================
# ADVERTISEMENTS
# ===================================================================

@admin_bp.route('/ads')
@login_required
@admin_required
def manage_ads():
    ads = Advertisement.query.order_by(Advertisement.created_at.desc()).all()
    return render_template('admin/ads.html', ads=ads, live_ads=[ad for ad in ads if ad.is_live_now()],
                           slots=SLOTS, sizes=SIZES, delivery_enabled=Advertisement.enabled())


@admin_bp.post('/ads/artwork')
@login_required
@admin_required
def ad_artwork():
    # Preview only. Applying a design saves it to the media library.
    from flask import Response
    from app.utils.ad_artwork import render_flyer
    flyer = request.files.get('file')
    if not flyer:
        return jsonify(error='Select your original flyer.'), 400
    animated = request.form.get('output') == 'gif'
    size = request.form.get('size', '')
    try:
        if request.form.get('layout') == 'story':
            from app.utils.ad_artwork import read_art
            from app.utils.ad_story import analyse, render_story
            art = read_art(flyer.stream)
            if request.form.get('output') == 'analyse':
                ai_flag = (request.form.get('ai_assist') or '').strip().lower()
                use_ai = (
                    ai_flag == 'force'
                    or (ai_flag in ('1', 'true', 'yes', 'on') and not current_app.config.get('TESTING'))
                )
                exclude_design = (request.form.get('exclude_design') or '').strip().lower() or None
                result = analyse(art, request.form.get('lines', '[]'), use_ai=use_ai, exclude_design=exclude_design)
                return jsonify(result), 200, {'Cache-Control': 'private, no-store'}
            if size != '1080x360' or not animated:
                raise ValueError('Choose animated GIF at 1080 × 360 for automatic layout.')
            data = render_story(art, request.form.get('story'))
        elif request.form.get('output') == 'detect':
            from app.utils.ad_artwork import read_art
            from app.utils.flyer_layers import detect_layers
            return jsonify(layers=detect_layers(read_art(flyer.stream)))
        else:
            data = render_flyer(flyer.stream, size, request.form.get('layout'),
                                request.form.get('headline', '').strip(), request.form.get('cta', '').strip(), animated,
                                request.form.get('layers'))
    except (KeyError, AttributeError, TypeError, RecursionError, OverflowError):
        return jsonify(error='Check the artwork and recognised details.'), 400
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    ext = 'gif' if animated else 'webp'
    if len(data) > 4_000_000:
        return jsonify(error='Use a smaller format or a still image for this flyer.'), 413
    return Response(data, mimetype='image/' + ext, headers={
        'Cache-Control': 'private, no-store',
        'Content-Disposition': f'inline; filename="campaign-{size}.{ext}"',
    })


def _parse_optional_dt(val: str):
    val = (val or '').strip()
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(val)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _web_url(url):
    from urllib.parse import urlsplit
    parsed = urlsplit(url)
    return parsed.scheme in ('http', 'https') and parsed.hostname and len(url) <= 500


def _campaign_fields(ad):
    form = request.form
    ad.title = form.get('title', '').strip()
    ad.position = form.get('position', 'header')
    ad.ad_type = form.get('ad_type', 'image')
    ad.priority = form.get('priority', 0, type=int)
    ad.image_url = form.get('image_url', '').strip()
    ad.mobile_image_url = form.get('mobile_image_url', '').strip() or None
    ad.link_url = form.get('link_url', '').strip()
    ad.html_code = form.get('html_code', '').strip() or None
    if not ad.title or len(ad.title) > 255:
        raise ValueError('Enter a title up to 255 characters.')
    if ad.position not in SLOTS:
        raise ValueError('Select an available placement.')
    if ad.ad_type not in ('image', 'motion', 'html') or (ad.ad_type == 'html' and not ad.html_code):
        raise ValueError('Enter the ad code or choose an image.')
    if ad.ad_type in ('image', 'motion'):
        if not _web_url(ad.link_url) or not ad.image_url:
            raise ValueError('Add a banner and a valid sponsor link.')
        for image in (ad.image_url, ad.mobile_image_url):
            if image and not (_web_url(image) or (image.startswith('/uploads/') and len(image) <= 500)):
                raise ValueError('Use a valid image URL or upload a banner.')
    for field in ('starts_at', 'ends_at'):
        if field in form:
            value = _parse_optional_dt(form[field])
            if form[field] and not value:
                raise ValueError('Enter a valid schedule in UTC.')
            setattr(ad, field, value)
    if ad.starts_at and ad.ends_at and ad.ends_at.replace(tzinfo=timezone.utc) <= ad.starts_at.replace(tzinfo=timezone.utc):
        raise ValueError('The end time must be after the start time.')


@admin_bp.route('/ads/add', methods=['POST'])
@login_required
@admin_required
def add_ad():
    ad = Advertisement(is_active='hold' not in request.form)
    try:
        _campaign_fields(ad)
    except ValueError as error:
        flash(str(error), 'error')
        return redirect(url_for('admin.manage_ads'))
    db.session.add(ad)
    db.session.commit()
    from app.utils.edge_cache import purge_ad_caches
    purge_ad_caches()

    flash(f'Ad campaign "{ad.title}" saved.', 'success')
    return redirect(url_for('admin.manage_ads'))


@admin_bp.route('/ads/<int:ad_id>/edit', methods=['POST'])
@login_required
@admin_required
def edit_ad(ad_id):
    ad = Advertisement.query.get_or_404(ad_id)
    try:
        _campaign_fields(ad)
    except ValueError as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(url_for('admin.manage_ads'))
    db.session.commit()
    from app.utils.edge_cache import purge_ad_caches
    purge_ad_caches()
    flash(f'Ad campaign "{ad.title}" updated!', 'success')
    return redirect(url_for('admin.manage_ads'))


@admin_bp.route('/ads/<int:ad_id>/toggle', methods=['POST'])
@login_required
@admin_required
def toggle_ad(ad_id):
    ad = Advertisement.query.get_or_404(ad_id)
    ad.is_active = not ad.is_active
    db.session.commit()
    from app.utils.edge_cache import purge_ad_caches
    purge_ad_caches()
    status = 'activated' if ad.is_active else 'paused'
    flash(f'Ad "{ad.title}" {status}.', 'info')
    return redirect(url_for('admin.manage_ads'))


@admin_bp.route('/ads/activate-all', methods=['POST'])
@login_required
@admin_required
def activate_all_ads():
    count = Advertisement.query.filter_by(is_active=False).update({'is_active': True})
    db.session.commit()
    from app.utils.edge_cache import purge_ad_caches
    purge_ad_caches()
    flash(f'{count} ad campaign(s) activated live!', 'success')
    return redirect(url_for('admin.manage_ads'))


@admin_bp.route('/ads/pause-all', methods=['POST'])
@login_required
@admin_required
def pause_all_ads():
    count = Advertisement.query.filter_by(is_active=True).update({'is_active': False})
    db.session.commit()
    from app.utils.edge_cache import purge_ad_caches
    purge_ad_caches()
    flash(f'{count} ad(s) paused.', 'info')
    return redirect(url_for('admin.manage_ads'))


@admin_bp.route('/ads/<int:ad_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_ad(ad_id):
    ad = Advertisement.query.get_or_404(ad_id)
    title = ad.title
    db.session.delete(ad)
    db.session.commit()
    from app.utils.edge_cache import purge_ad_caches
    purge_ad_caches()
    flash(f'Ad "{title}" deleted.', 'info')
    return redirect(url_for('admin.manage_ads'))


@admin_bp.route('/ads/<int:ad_id>/click')
def ad_click(ad_id):
    """Track ad click and redirect."""
    ad = Advertisement.query.get_or_404(ad_id)
    if not Advertisement.enabled() or not ad.is_live_now() or ad.ad_type not in ('image', 'motion') or not _web_url(ad.link_url):
        abort(404)
    ad.increment_clicks()
    db.session.commit()
    return redirect(ad.link_url)


# ===================================================================
# SITE SETTINGS (100% ADMIN-AMENDABLE DOMAIN, CONTACTS, SOCIALS, ADS)
# ===================================================================

@admin_bp.route('/settings', methods=['GET', 'POST'])
@login_required
@admin_required
def site_settings():
    """Manage site brand, domain (imolemediahouse.com.ng), contacts, bureaus, social links, Brevo email, Google OAuth, and subscribe popup."""
    import os
    from app.models.setting import SiteSetting

    if request.method == 'POST':
        text_keys = [
            'site_name', 'site_tagline', 'site_tagline_yo', 'site_motto',
            'site_description', 'site_description_yo',
            'custom_domain', 'site_url',
            'site_language_mode',
            'phone_primary', 'phone_secondary', 'phone_tertiary', 'email',
            'office_address', 'office_address_2', 'office_address_3', 'whatsapp_number',
            'social_x', 'social_facebook', 'social_instagram', 'social_youtube',
            'social_tiktok', 'social_linkedin', 'social_whatsapp_channel', 'social_telegram',
            'breaking_alert_text', 'breaking_alert_url',
            'ads_txt_content', 'google_analytics_id', 'og_card_style', 'footer_note',
            # Search Engine Verification & IndexNow
            'google_site_verification', 'bing_site_verification', 'yandex_site_verification', 'indexnow_key',
            # Brevo & Subscribe Popup non-secret settings
            'brevo_sender_email', 'brevo_sender_name', 'brevo_reply_to', 'brevo_list_id',
            'google_client_id',
            'subscribe_popup_delay_sec', 'subscribe_popup_headline', 'subscribe_popup_subtext',
        ]
        # Secret fields: only overwrite if admin explicitly typed a new value or checked clear
        secret_keys = [
            ('brevo_api_key', 'clear_brevo_api_key'),
            ('google_client_secret', 'clear_google_client_secret'),
        ]
        toggle_keys = [
            'enable_audio_briefing', 'enable_dark_mode', 'enable_comments', 'ads_enabled',
            'enable_language_switcher',
            'show_article_advertise_card', 'show_article_follow_card',
            'ai_auto_clean_image_logos', 'ai_add_photo_credit', 'ai_add_video_credit',
            'subscribe_popup_enabled',
        ]
        updates = {}
        for k in text_keys:
            if k in request.form:
                updates[k] = request.form.get(k, '').strip()
        if 'site_language_mode' in updates:
            from app.utils.i18n import normalize_site_language_mode
            mode_clean = normalize_site_language_mode(updates['site_language_mode'])
            updates['site_language_mode'] = mode_clean
            # Keep Desk AI default language aligned when admin locks the site to English or Yorùbá
            if mode_clean in ('english', 'yoruba'):
                updates['ai_language_mode'] = mode_clean
            else:
                updates['ai_language_mode'] = 'bilingual'
        for sk, clear_flag in secret_keys:
            if request.form.get(clear_flag) == 'on':
                updates[sk] = ''
            elif sk in request.form and request.form.get(sk, '').strip():
                updates[sk] = request.form.get(sk, '').strip()

        from app.utils.seo_helper import (
            DEFAULT_INDEXNOW_KEY,
            normalize_indexnow_key,
            normalize_verification_token,
        )
        for vk in ('google_site_verification', 'bing_site_verification', 'yandex_site_verification'):
            if vk in updates:
                updates[vk] = normalize_verification_token(updates[vk])
        if 'indexnow_key' in updates:
            updates['indexnow_key'] = normalize_indexnow_key(updates['indexnow_key']) or DEFAULT_INDEXNOW_KEY

        # Clamp subscribe popup delay between 8 and 180 seconds
        if 'subscribe_popup_delay_sec' in updates:
            try:
                d = int(updates['subscribe_popup_delay_sec'] or 18)
                updates['subscribe_popup_delay_sec'] = str(max(8, min(180, d)))
            except ValueError:
                updates['subscribe_popup_delay_sec'] = '18'

        # Normalize site_url to include https:// if user entered bare domain
        if updates.get('site_url') and not updates['site_url'].startswith(('http://', 'https://')):
            updates['site_url'] = 'https://' + updates['site_url']
        for tk in toggle_keys:
            updates[tk] = '1' if request.form.get(tk) == 'on' else '0'

        SiteSetting.set_many(updates)
        from app.utils.ttl_cache import ttl_invalidate
        ttl_invalidate('site_settings', 'breaking_strip', 'active_categories')
        if updates.get('site_language_mode') == 'yoruba' and not current_app.config.get('TESTING'):
            try:
                from app.utils.translator import ensure_yoruba_translations_for_recent
                ensure_yoruba_translations_for_recent(limit=4)
            except Exception:
                pass
        log_activity(current_user.id, 'updated_settings', 'settings', 0, 'Updated site settings, language mode, SEO & auth channels')
        flash('Site settings updated live across the entire website!', 'success')
        resp = redirect(url_for('admin.site_settings'))
        if 'site_language_mode' in updates:
            resp.delete_cookie('imole_lang', path='/')
            resp.delete_cookie('imole_lang_v', path='/')
        return resp

    settings = SiteSetting.get_all()
    brevo_env_set = bool((os.getenv('BREVO_API_KEY') or '').strip())
    brevo_db_set = bool((settings.get('brevo_api_key') or '').strip())
    google_secret_env_set = bool((os.getenv('GOOGLE_CLIENT_SECRET') or '').strip())
    google_secret_db_set = bool((settings.get('google_client_secret') or '').strip())
    google_id_effective = (settings.get('google_client_id') or '').strip() or (os.getenv('GOOGLE_CLIENT_ID') or '').strip()
    return render_template(
        'admin/settings.html',
        settings=settings,
        brevo_env_set=brevo_env_set,
        brevo_db_set=brevo_db_set,
        google_secret_env_set=google_secret_env_set,
        google_secret_db_set=google_secret_db_set,
        google_id_effective=google_id_effective,
    )


@admin_bp.route('/settings/language-mode', methods=['POST'])
@login_required
@admin_required
def set_site_language_mode():
    """Instant 1-click admin toggle for general website language mode (normal / english / yoruba) & reader switcher."""
    from app.models.setting import SiteSetting
    from app.utils.i18n import normalize_site_language_mode
    from app.utils.ttl_cache import ttl_invalidate

    payload = request.get_json(silent=True) or request.form or {}
    updates = {}
    if 'mode' in payload or 'site_language_mode' in payload:
        mode = normalize_site_language_mode(payload.get('mode') or payload.get('site_language_mode'))
        updates['site_language_mode'] = mode
        updates['ai_language_mode'] = mode if mode in ('english', 'yoruba') else 'bilingual'
    if 'enable_language_switcher' in payload:
        raw_sw = str(payload.get('enable_language_switcher')).strip().lower()
        updates['enable_language_switcher'] = '1' if raw_sw in ('1', 'true', 'yes', 'on') else '0'
    if not updates:
        return jsonify({'ok': False, 'error': 'No language setting supplied.'}), 400

    SiteSetting.set_many(updates)
    ttl_invalidate('site_settings', 'breaking_strip', 'active_categories')
    translated_now = 0
    if updates.get('site_language_mode') == 'yoruba' and not current_app.config.get('TESTING'):
        try:
            from app.utils.translator import ensure_yoruba_translations_for_recent
            translated_now = ensure_yoruba_translations_for_recent(limit=4)
            if translated_now > 0:
                from app.utils.edge_cache import purge_site_settings_caches
                purge_site_settings_caches()
        except Exception:
            translated_now = 0
    log_activity(current_user.id, 'updated_language_mode', 'settings', 0, f"Language mode updated: {updates}")
    st = SiteSetting.get_all()
    resp = jsonify({
        'ok': True,
        'site_language_mode': st.get('site_language_mode', 'normal'),
        'enable_language_switcher': st.get('enable_language_switcher', '0') == '1',
        'translated_now': translated_now,
    })
    if 'site_language_mode' in updates:
        resp.delete_cookie('imole_lang', path='/')
        resp.delete_cookie('imole_lang_v', path='/')
    return resp


@admin_bp.route('/settings/ping-indexnow', methods=['POST'])
@login_required
@admin_required
def ping_indexnow():
    """Submit homepage, audio hub, and latest 20 published stories to IndexNow (Bing, Yandex, Naver, Seznam)."""
    from app.models.setting import SiteSetting
    from app.utils.seo_helper import DEFAULT_INDEXNOW_KEY, normalize_indexnow_key, submit_indexnow_urls

    settings = SiteSetting.get_all()
    site_url = (settings.get('site_url') or current_app.config.get('SITE_URL', 'https://www.imolemediahouse.com.ng')).rstrip('/')
    key = normalize_indexnow_key(settings.get('indexnow_key') or DEFAULT_INDEXNOW_KEY)
    latest = (
        Article.query
        .with_entities(Article.slug)
        .filter_by(status='published')
        .order_by(Article.published_at.desc(), Article.id.desc())
        .limit(20)
        .all()
    )
    urls = [f'{site_url}/', f'{site_url}/audio', f'{site_url}/news-sitemap.xml'] + [
        f'{site_url}/article/{row.slug}' for row in latest
    ]
    ok, _code, msg = submit_indexnow_urls(urls, site_url=site_url, key=key, timeout=6.0)
    flash(msg, 'success' if ok else 'error')
    return redirect(url_for('admin.site_settings'))


@admin_bp.route('/settings/test-brevo', methods=['POST'])
@login_required
@admin_required
def test_brevo_email():
    """Send a 1-click live Brevo verification receipt to confirm sender & API key."""
    from app.models.setting import SiteSetting
    from app.utils.brevo_mailer import render_test_email, resolve_brevo_config, send_brevo_email

    to_email = (request.form.get('test_email') or current_user.email or '').strip().lower()
    if not to_email or '@' not in to_email:
        flash('Please enter a valid recipient email address for the test.', 'error')
        return redirect(url_for('admin.site_settings'))

    settings = SiteSetting.get_all()
    cfg = resolve_brevo_config(settings)
    subj, html_body, text_body = render_test_email(to_email, cfg)
    res = send_brevo_email(
        to_email=to_email,
        to_name=current_user.name,
        subject=subj,
        html_content=html_body,
        text_content=text_body,
        settings=settings,
        tags=['test-delivery'],
    )
    if res.get('ok'):
        flash(f'Brevo test email delivered to {to_email} (Sender: {cfg["sender_email"]})!', 'success')
    else:
        flash(f'Brevo test failed: {res.get("error")}', 'error')
    return redirect(url_for('admin.site_settings'))


# ===================================================================
# LIVE FRONT-PAGE & BREAKING TICKER CURATOR (BBC OPTIMO DESK)
# ===================================================================

@admin_bp.route('/frontpage')
@login_required
@editor_required
def frontpage_curator():
    """Curate homepage hero slots, spotlight band, and live breaking news alerts."""
    now = datetime.now(timezone.utc)
    hero_pool = (
        Article.query
        .filter(Article.status == 'published', Article.is_featured == True)
        .order_by(Article.published_at.desc())
        .limit(10)
        .all()
    )
    spotlight_pool = (
        Article.query
        .filter(Article.status == 'published', Article.is_editors_pick == True)
        .order_by(Article.published_at.desc())
        .limit(6)
        .all()
    )
    breaking_pool = (
        Article.query
        .filter(Article.status == 'published', Article.is_breaking == True)
        .order_by(Article.published_at.desc())
        .limit(8)
        .all()
    )
    recent_published = (
        Article.query
        .filter(Article.status == 'published')
        .order_by(Article.published_at.desc())
        .limit(25)
        .all()
    )
    return render_template(
        'admin/frontpage.html',
        hero_pool=hero_pool,
        spotlight_pool=spotlight_pool,
        breaking_pool=breaking_pool,
        recent_published=recent_published,
        now_utc=now,
    )


@admin_bp.route('/frontpage/<int:article_id>/toggle', methods=['POST'])
@login_required
@editor_required
def frontpage_toggle(article_id):
    """Toggle Hero Featured, Spotlight Pick, or Breaking Ticker status in 1 click."""
    article = Article.query.get_or_404(article_id)
    slot = request.form.get('slot', '').strip()

    if slot == 'featured':
        article.is_featured = not article.is_featured
        label = 'added to Hero Pool' if article.is_featured else 'removed from Hero Pool'
    elif slot == 'spotlight':
        article.is_editors_pick = not article.is_editors_pick
        label = 'added to Spotlight Band' if article.is_editors_pick else 'removed from Spotlight Band'
    elif slot == 'breaking':
        hours = request.form.get('hours', 3, type=int)
        if hours <= 0 or (article.is_breaking and request.form.get('force') != 'on'):
            article.is_breaking = False
            article.breaking_until = None
            label = 'removed from Breaking Ticker'
        else:
            article.is_breaking = True
            article.breaking_until = datetime.now(timezone.utc) + timedelta(hours=min(hours, 24))
            label = f'marked Breaking for {hours}h'
    else:
        flash('Invalid placement slot.', 'error')
        return redirect(url_for('admin.frontpage_curator'))

    db.session.commit()
    from app.utils.edge_cache import purge_article_caches
    purge_article_caches(article.slug, article.category.slug if article.category else None)
    log_activity(current_user.id, 'curated_frontpage', 'article', article.id, f'{article.title[:60]} — {label}')
    flash(f'"{article.title[:50]}" {label}.', 'success')
    return redirect(request.referrer or url_for('admin.frontpage_curator'))


# ===================================================================
# NEWSROOM ANALYTICS & CSV EXPORT
# ===================================================================

@admin_bp.route('/analytics')
@login_required
@editor_required
def analytics():
    """Editorial intelligence: 7d/30d views, top desks, engagement totals, top stories."""
    from sqlalchemy import func
    now = datetime.now(timezone.utc)
    since_7 = now - timedelta(days=7)
    since_30 = now - timedelta(days=30)

    views_7d = ArticleView.query.filter(ArticleView.viewed_at >= since_7).count()
    views_30d = ArticleView.query.filter(ArticleView.viewed_at >= since_30).count()
    total_likes = ArticleLike.query.count()
    total_bookmarks = Bookmark.query.count()
    total_comments = Comment.query.count()
    total_published = Article.query.filter_by(status='published').count()

    top_7d = get_top_articles(limit=10, days=7)
    top_30d = get_top_articles(limit=10, days=30)
    top_authors = get_top_authors(limit=8)
    trend_days, trend_counts = get_weekly_publishing_trend()

    # Desk performance breakdown (story count + 30d views)
    desk_rows = (
        db.session.query(
            Category.name,
            Category.slug,
            func.count(Article.id).label('stories'),
        )
        .outerjoin(Article, (Article.category_id == Category.id) & (Article.status == 'published'))
        .group_by(Category.id)
        .order_by(func.count(Article.id).desc())
        .all()
    )

    from app.models.studio import Audience, ensure_studio
    ensure_studio()
    device_counts = (db.session.query(Audience.device, func.sum(Audience.visits).label('visits'))
                     .filter(Audience.day >= now.date() - timedelta(days=29))
                     .group_by(Audience.device).order_by(func.sum(Audience.visits).desc()).all())
    return render_template(
        'admin/analytics.html', devices=device_counts,
        views_7d=views_7d,
        views_30d=views_30d,
        total_likes=total_likes,
        total_bookmarks=total_bookmarks,
        total_comments=total_comments,
        total_published=total_published,
        top_7d=top_7d,
        top_30d=top_30d,
        top_authors=top_authors,
        desk_rows=desk_rows,
        trend_days=trend_days,
        trend_counts=trend_counts,
    )


@admin_bp.route('/articles/export.csv')
@login_required
@editor_required
def export_articles_csv():
    """Export published & draft story catalog to CSV for editorial reporting."""
    import csv, io
    from flask import Response

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['ID', 'Title', 'Slug', 'Desk', 'Author', 'Status', 'Featured', 'Spotlight', 'Breaking', 'Published At'])
    rows = Article.query.order_by(Article.created_at.desc()).limit(2000).all()
    for a in rows:
        writer.writerow([
            a.id,
            a.title,
            a.slug,
            a.category.name if a.category else '',
            a.author.name if a.author else '',
            a.status,
            'Yes' if a.is_featured else 'No',
            'Yes' if a.is_editors_pick else 'No',
            'Yes' if a.is_breaking else 'No',
            a.published_at.isoformat() if a.published_at else '',
        ])
    return Response(
        buf.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=imole-media-house-stories.csv'},
    )


# ===================================================================
# AUTONOMOUS AI NEWS DESK AGENT (NVIDIA NIM + 33 NG & GLOBAL SOURCES)
# ===================================================================

@admin_bp.route('/api/translate-yoruba', methods=['POST'])
@login_required
def api_translate_yoruba():
    """Translate an editor's English draft into tone-marked broadcast Standard Yorùbá via AI."""
    if not current_user.is_staff:
        abort(403)
    from app.models.setting import SiteSetting
    from app.utils.ai_newsroom import get_nvidia_api_key, translate_draft_to_yoruba, NVIDIA_RECOMMENDED_MODELS

    data = request.get_json(silent=True) or {}
    title = str(data.get('title') or '').strip()
    subtitle = str(data.get('subtitle') or '').strip()
    blocks = data.get('blocks') if isinstance(data.get('blocks'), list) else []
    if not title and not blocks:
        return jsonify({'ok': False, 'error': 'Provide a headline or body text to translate.'}), 400

    settings = SiteSetting.get_all()
    api_key = get_nvidia_api_key(settings)
    model_id = (settings.get('ai_nvidia_model') or NVIDIA_RECOMMENDED_MODELS[0]).strip()
    res = translate_draft_to_yoruba(
        title=title,
        subtitle=subtitle,
        blocks=blocks,
        api_key=api_key,
        model_id=model_id,
    )
    return jsonify(res), 200 if res.get('ok') else 400


@admin_bp.route('/ai-newsroom', methods=['GET', 'POST'])
@login_required
@admin_required
def ai_newsroom():
    """Manage autonomous Desk AI schedule, bilingual English/Yorùbá mode, smart placement, playbook, and sources."""
    import os
    from app.models.setting import SiteSetting
    from app.models.ai_news import AISource, AIRunLog
    from app.utils.ai_newsroom import get_nvidia_api_key, get_schedule_telemetry

    AISource.ensure_defaults(sync_missing=False)

    if request.method == 'POST':
        interval = max(15, min(10080, request.form.get('ai_interval_minutes', 60, type=int) or 60))
        per_run = max(1, min(15, request.form.get('ai_articles_per_run', 3, type=int) or 3))
        brk_thresh = max(60, min(98, request.form.get('ai_breaking_threshold', 88, type=int) or 88))
        hero_thresh = max(50, min(95, request.form.get('ai_hero_threshold', 76, type=int) or 76))
        region_mix = request.form.get('ai_region_mix', 'nigeria_first').strip().lower()
        if region_mix not in ('nigeria_first', 'yoruba', 'nigeria', 'balanced', 'international'):
            region_mix = 'nigeria_first'
        lang_mode = request.form.get('ai_language_mode', 'bilingual').strip().lower()
        if lang_mode not in ('bilingual', 'english', 'yoruba'):
            lang_mode = 'bilingual'

        sched_pub = request.form.get('ai_scheduled_publish_mode', 'auto').strip().lower()
        updates = {
            'ai_enabled': '1' if request.form.get('ai_enabled') == 'on' else '0',
            'ai_auto_publish': '0' if sched_pub == 'manual' else '1',
            'ai_mirror_images_r2': '1' if request.form.get('ai_mirror_images_r2') == 'on' else '0',
            'ai_auto_clean_image_logos': '1' if request.form.get('ai_auto_clean_image_logos') == 'on' else '0',
            'ai_add_photo_credit': '1' if request.form.get('ai_add_photo_credit') == 'on' else '0',
            'ai_add_video_credit': '1' if request.form.get('ai_add_video_credit') == 'on' else '0',
            'ai_include_video': '1' if request.form.get('ai_include_video') == 'on' else '0',
            'ai_smart_placement': '1' if request.form.get('ai_smart_placement') == 'on' else '0',
            'ai_interval_minutes': str(interval),
            'ai_articles_per_run': str(per_run),
            'ai_breaking_threshold': str(brk_thresh),
            'ai_hero_threshold': str(hero_thresh),
            'ai_region_mix': region_mix,
            'ai_language_mode': lang_mode,
            'ai_tone': request.form.get('ai_tone', '').strip(),
            'ai_training_playbook': request.form.get('ai_training_playbook', '').strip(),
        }
        if request.form.get('clear_ai_key') == 'on':
            updates['ai_nvidia_api_key'] = ''
        elif request.form.get('ai_nvidia_api_key', '').strip():
            updates['ai_nvidia_api_key'] = request.form.get('ai_nvidia_api_key', '').strip()
        SiteSetting.set_many(updates)
        log_activity(current_user.id, 'updated_ai_newsroom', 'ai_newsroom', 0, f'Interval={interval}m, Mix={region_mix}, Lang={lang_mode}')
        flash('Desk AI schedule, language mode & Editorial Playbook saved!', 'success')
        return redirect(url_for('admin.ai_newsroom'))

    settings = SiteSetting.get_all()
    sources = AISource.query.order_by(AISource.region.desc(), AISource.is_active.desc(), AISource.name.asc()).all()
    yoruba_count = sum(1 for s in sources if (s.region or '') == 'yoruba' or (getattr(s, 'language', '') or '') == 'yo')
    ng_count = sum(1 for s in sources if (s.region or '') == 'nigeria')
    intl_count = sum(1 for s in sources if (s.region or '') == 'international')
    recent_logs = AIRunLog.query.order_by(AIRunLog.created_at.desc()).limit(40).all()
    total_generated = AIRunLog.query.filter(AIRunLog.status.in_(['published', 'draft'])).count()
    categories = Category.query.filter_by(is_active=True).order_by(Category.sort_order, Category.name).all()
    telemetry = get_schedule_telemetry()

    return render_template(
        'admin/ai_newsroom.html',
        settings=settings,
        sources=sources,
        yoruba_count=yoruba_count,
        ng_count=ng_count,
        intl_count=intl_count,
        recent_logs=recent_logs,
        review_queue=(db.session.query(Article, AIRunLog)
                      .join(AIRunLog, AIRunLog.article_id == Article.id)
                      .filter(Article.status.in_(['draft', 'review']))
                      .order_by(AIRunLog.created_at.desc()).limit(40).all()),
        total_generated=total_generated,
        categories=categories,
        telemetry=telemetry,
        has_nvidia_key=bool(get_nvidia_api_key(settings)),
        env_has_key=bool((os.getenv('NVIDIA_API_KEY') or '').strip()),
    )


@admin_bp.route('/ai-newsroom/batch/start', methods=['POST'])
@login_required
@admin_required
def ai_newsroom_batch_start():
    """Start a persistent background Desk AI batch with chosen publish_mode ('auto'/'manual') and output_language."""
    from app.utils.ai_newsroom import create_batch_job

    data = request.get_json(silent=True) or {}
    count = max(1, min(25, int(data.get('count') or 5)))
    publish_mode = str(data.get('publish_mode') or 'auto').strip().lower()
    if publish_mode not in ('auto', 'manual'):
        publish_mode = 'auto'
    region_mode = str(data.get('region_mode') or 'nigeria_first').strip().lower()
    output_language = str(data.get('output_language') or 'bilingual').strip().lower()
    placement_override = str(data.get('placement_override') or 'auto').strip().lower()
    source_id = data.get('source_id') or None
    if source_id:
        try:
            source_id = int(source_id)
        except Exception:
            source_id = None

    preselected_items = data.get('items') if isinstance(data.get('items'), list) else None
    trigger_type = 'scout' if preselected_items is not None else 'manual'

    res = create_batch_job(
        target_count=count,
        publish_mode=publish_mode,
        region_mode=region_mode,
        output_language=output_language,
        placement_override=placement_override,
        source_id=source_id,
        trigger_type=trigger_type,
        started_by_id=current_user.id,
        preselected_items=preselected_items,
        site_origin=request.url_root.rstrip('/'),
    )
    return jsonify(res), 200 if res.get('ok') else 400


@admin_bp.route('/ai-newsroom/status', methods=['GET'])
@login_required
@admin_required
def ai_newsroom_status():
    """Live telemetry JSON: schedule countdown, active background batch progress, and live log events."""
    from app.utils.ai_newsroom import get_schedule_telemetry
    return jsonify({'ok': True, **get_schedule_telemetry()})


@admin_bp.route('/ai-newsroom/batch/<int:job_id>/step', methods=['POST'])
@login_required
@admin_required
def ai_newsroom_batch_step(job_id):
    """Fallback step-pump if the cloud worker hasn't advanced a running job recently."""
    from app.utils.ai_newsroom import process_batch_job_step
    res = process_batch_job_step(job_id, concurrency=3)
    return jsonify(res), 200 if res.get('ok') else 500


@admin_bp.route('/ai-newsroom/batch/<int:job_id>/stop', methods=['POST'])
@login_required
@admin_required
def ai_newsroom_batch_stop(job_id):
    """Gracefully stop an active background batch job."""
    from app.models.ai_news import AIBatchJob

    job = db.session.get(AIBatchJob, job_id)
    if not job:
        return jsonify({'ok': False, 'error': 'Job not found'}), 404
    if job.status == 'running':
        job.status = 'stopped'
        job.finished_at = datetime.now(timezone.utc)
        job.append_event(f'Stopped by {current_user.name} after {job.completed_count} story(s).', 'warning')
        db.session.commit()
    return jsonify({'ok': True, 'job': job.to_dict()})


@admin_bp.route('/ai-newsroom/schedule/tick', methods=['POST'])
@login_required
@admin_required
def ai_newsroom_schedule_tick():
    """Triggered automatically when the live countdown clock hits 00:00:00 (or Run Scheduled Now)."""
    from app.utils.ai_newsroom import run_scheduler_tick

    data = request.get_json(silent=True) or {}
    force_now = bool(data.get('force'))
    res = run_scheduler_tick(force_scheduled=force_now, site_origin=request.url_root.rstrip('/'))
    return jsonify(res), 200 if res.get('ok') else 500


@admin_bp.route('/ai-newsroom/run', methods=['POST'])
@login_required
@admin_required
def ai_newsroom_run():
    """Form fallback to fetch & write stories from active sources."""
    from app.utils.ai_newsroom import run_ai_news_cycle

    source_id = request.form.get('source_id', type=int)
    max_articles = max(1, min(10, request.form.get('max_articles', 3, type=int) or 3))
    region_mode = request.form.get('region_mode', 'nigeria_first').strip().lower()
    placement_override = request.form.get('placement_override', 'auto').strip().lower()
    res = run_ai_news_cycle(
        source_id=source_id,
        max_articles=max_articles,
        draft_only=True,
        region_mode=region_mode,
        placement_override=placement_override,
        author_user=current_user,
        force=True,
    )
    if res.get('created_count', 0) > 0:
        titles = ', '.join(a['title'][:42] for a in res['articles'][:3])
        flash(f'Created {res["created_count"]} drafts: {titles}', 'success')
    elif res.get('error'):
        flash(res['error'], 'error')
    elif res.get('errors'):
        flash(f'AI fetch encountered issues: {res["errors"][0]}', 'warning')
    else:
        flash('All latest headlines from selected sources are already covered (zero duplicates).', 'info')
    return redirect(url_for('admin.ai_newsroom'))


@admin_bp.route('/ai-newsroom/run-step', methods=['POST'])
@login_required
@admin_required
def ai_newsroom_run_step():
    """Single-story AJAX worker (preserves compatibility with legacy callers & tests)."""
    from app.utils.ai_newsroom import run_ai_news_cycle

    data = request.get_json(silent=True) or {}
    source_id = data.get('source_id') or None
    if source_id:
        try:
            source_id = int(source_id)
        except Exception:
            source_id = None
    region_mode = str(data.get('region_mode') or 'nigeria_first').strip().lower()
    placement_override = str(data.get('placement_override') or 'auto').strip().lower()

    res = run_ai_news_cycle(
        source_id=source_id,
        max_articles=1,
        region_mode=region_mode,
        placement_override=placement_override,
        draft_only=str(data.get('draft_only', '1')).lower() not in ('0', 'false'),
        author_user=current_user,
        force=True,
    )
    return jsonify(res), 200 if res.get('ok') else 500


@admin_bp.route('/ai-newsroom/scout', methods=['POST'])
@login_required
@admin_required
def ai_newsroom_scout():
    """Live Breaking Wire Scout: scans Yorùbá, Oyo/Osun, Nigerian & International feeds in parallel (~2s)."""
    from app.utils.ai_newsroom import scout_live_headlines

    data = request.get_json(silent=True) or {}
    region = str(data.get('region') or 'nigeria_first').strip().lower()
    try:
        limit = max(6, min(30, int(data.get('limit') or 24)))
    except (TypeError, ValueError):
        return jsonify({'error': 'Invalid headline limit.'}), 400
    res = scout_live_headlines(region=region, limit=limit)
    return jsonify(res)


@admin_bp.route('/ai-newsroom/write-url', methods=['POST'])
@login_required
@admin_required
def ai_newsroom_write_url():
    """Write & smartly place a full English or Yorùbá story from ANY single news article URL."""
    from app.utils.ai_newsroom import generate_from_single_url

    is_json = request.is_json
    data = request.get_json(silent=True) if is_json else request.form
    url = str((data or {}).get('url') or '').strip()
    source_name = str((data or {}).get('source_name') or '').strip()
    category_slug = str((data or {}).get('category_slug') or '').strip()
    placement_override = str((data or {}).get('placement_override') or 'auto').strip().lower()
    target_language = str((data or {}).get('target_language') or 'en').strip().lower()
    if target_language not in ('en', 'yo', 'yoruba'):
        target_language = 'en'

    if not url or len(url) > 600 or not url.startswith(('http://', 'https://')):
        if is_json:
            return jsonify({'ok': False, 'error': 'Please provide a valid http(s) news article URL.'}), 400
        flash('Please provide a valid http(s) news article URL.', 'error')
        return redirect(url_for('admin.ai_newsroom'))

    fine_tune = str((data or {}).get('fine_tune', '0')).lower() in ('1', 'true', 'yes', 'on')

    try:
        res = generate_from_single_url(
            article_url=url,
            source_name=source_name,
            category_slug=category_slug,
            placement_override=placement_override,
            draft_only=str((data or {}).get('draft_only', '1')).lower() not in ('0', 'false'),
            author_user=current_user,
            fine_tune=fine_tune,
            target_language=target_language,
        )
    except Exception as e:
        res = {'ok': False, 'error': str(e)[:200]}

    if is_json:
        return jsonify(res), 200 if res.get('ok') else 400

    if res.get('ok') and res.get('article'):
        art = res['article']
        flash(f'Story saved as {art["status"]} — {art["title"][:60]}', 'success')
        if art.get('review_note'):
            flash(art['review_note'], 'warning')
    else:
        flash(res.get('error') or 'Could not generate story from URL.', 'error')
    return redirect(url_for('admin.ai_newsroom'))


@admin_bp.route('/ai-newsroom/recurate', methods=['POST'])
@login_required
@admin_required
def ai_newsroom_recurate():
    """Let Desk AI intelligently refresh Breaking, Hero Lead & Spotlight picks."""
    from app.utils.ai_newsroom import ai_recurate_frontpage

    try:
        res = ai_recurate_frontpage()
    except Exception as e:
        res = {'ok': False, 'error': str(e)[:180]}

    if res.get('ok'):
        flash(f'Front page curated ({res["hero_count"]} Hero, {res["spotlight_count"]} Spotlight): {res["summary"]}', 'success')
    else:
        flash(res.get('error') or 'Front-page curation failed.', 'error')
    return redirect(url_for('admin.ai_newsroom'))


@admin_bp.route('/ai-newsroom/sources/sync-defaults', methods=['POST'])
@login_required
@admin_required
def ai_sources_sync_defaults():
    """Sync all verified Yorùbá, Oyo/Osun, Nigerian & International news feeds."""
    from app.models.ai_news import AISource

    added = AISource.ensure_defaults(sync_missing=True)
    flash(f'Synced news wire directory! Added {added} new verified Yorùbá, Nigerian & International source(s).', 'success')
    return redirect(url_for('admin.ai_newsroom'))


@admin_bp.route('/ai-newsroom/sources/add', methods=['POST'])
@login_required
@admin_required
def ai_source_add():
    """Add any news website or RSS/Atom feed (English or Yorùbá)."""
    from app.models.ai_news import AISource

    name = request.form.get('name', '').strip()
    url = request.form.get('url', '').strip()
    region = request.form.get('region', 'nigeria').strip().lower()
    if region not in ('yoruba', 'nigeria', 'international'):
        region = 'nigeria'
    language = request.form.get('language', 'yo' if region == 'yoruba' else 'en').strip().lower()
    if language not in ('en', 'yo'):
        language = 'yo' if region == 'yoruba' else 'en'
    category_slug = request.form.get('category_slug', '').strip() or ('yoruba' if language == 'yo' else None)

    if not name or not url:
        flash('Source name and URL are required.', 'error')
        return redirect(url_for('admin.ai_newsroom'))
    if not url.startswith(('http://', 'https://')):
        url = 'https://' + url
    if AISource.query.filter_by(url=url).first():
        flash('This source URL is already in your directory.', 'warning')
        return redirect(url_for('admin.ai_newsroom'))

    db.session.add(AISource(name=name, url=url, region=region, language=language, category_slug=category_slug, is_active=True, is_default=False))
    db.session.commit()
    flash(f'Added "{name}" ({region.title()} · {"Yorùbá" if language == "yo" else "English"}) to AI News Desk!', 'success')
    return redirect(url_for('admin.ai_newsroom'))


@admin_bp.route('/ai-newsroom/sources/<int:source_id>/toggle', methods=['POST'])
@login_required
@admin_required
def ai_source_toggle(source_id):
    from app.models.ai_news import AISource

    src = AISource.query.get_or_404(source_id)
    src.is_active = not src.is_active
    db.session.commit()
    flash(f'Source "{src.name}" {"enabled" if src.is_active else "paused"}.', 'info')
    return redirect(url_for('admin.ai_newsroom'))


@admin_bp.route('/ai-newsroom/sources/<int:source_id>/delete', methods=['POST'])
@login_required
@admin_required
def ai_source_delete(source_id):
    from app.models.ai_news import AISource

    src = AISource.query.get_or_404(source_id)
    name = src.name
    db.session.delete(src)
    db.session.commit()
    flash(f'Removed source "{name}".', 'info')
    return redirect(url_for('admin.ai_newsroom'))


# ===================================================================
# NEWSLETTER SUBSCRIBERS & BBC DAILY BRIEFING BLAST (BREVO)
# ===================================================================

@admin_bp.route('/subscribers')
@login_required
@admin_required
def subscribers():
    """Manage email briefing subscribers, export CSV, and send BBC-grade newsletter blasts."""
    from app.models.auth_otp import NewsletterSubscriber
    from app.models.setting import SiteSetting
    from app.utils.brevo_mailer import TOPIC_LABELS, resolve_brevo_config

    status_filter = request.args.get('status', 'all').strip()
    search_q = request.args.get('q', '').strip().lower()
    page = max(1, request.args.get('page', 1, type=int))

    q = NewsletterSubscriber.query
    if status_filter == 'active':
        q = q.filter_by(is_active=True)
    elif status_filter == 'unsubscribed':
        q = q.filter_by(is_active=False)
    if search_q:
        like = f'%{search_q}%'
        q = q.filter(
            db.or_(
                NewsletterSubscriber.email.ilike(like),
                NewsletterSubscriber.first_name.ilike(like),
            )
        )

    pagination = _paginate_clamped(
        q.order_by(NewsletterSubscriber.subscribed_at.desc()),
        page=page,
        per_page=30,
    )

    now = datetime.now(timezone.utc)
    week_ago = now - timedelta(days=7)
    total_count = NewsletterSubscriber.query.count()
    active_count = NewsletterSubscriber.query.filter_by(is_active=True).count()
    unsub_count = total_count - active_count
    new_week_count = NewsletterSubscriber.query.filter(
        NewsletterSubscriber.subscribed_at >= week_ago
    ).count()

    recent_articles = (
        Article.query.filter_by(status='published')
        .order_by(Article.is_featured.desc(), Article.published_at.desc())
        .limit(7)
        .all()
    )
    settings = SiteSetting.get_all()
    brevo_cfg = resolve_brevo_config(settings)

    from app.models.studio import Delivery, ensure_studio
    ensure_studio()
    history = Delivery.query.filter(Delivery.created >= now - timedelta(days=30))
    deliveries = _paginate_clamped(
        history.order_by(Delivery.created.desc()),
        page=max(1, request.args.get('mail_page', 1, type=int)),
        per_page=12,
    )
    return render_template(
        'admin/subscribers.html', evening=settings, deliveries=deliveries,
        sent_count=history.filter_by(status='sent').count(),
        opened_count=history.filter(Delivery.opened.isnot(None)).count(),
        pagination=pagination,
        subscribers=pagination.items,
        status_filter=status_filter,
        search_q=search_q,
        total_count=total_count,
        active_count=active_count,
        unsub_count=unsub_count,
        new_week_count=new_week_count,
        recent_articles=recent_articles,
        topic_labels=TOPIC_LABELS,
        brevo_ready=bool(brevo_cfg['api_key']),
        brevo_sender_email=brevo_cfg['sender_email'],
    )


@admin_bp.route('/subscribers/blast', methods=['POST'])
@login_required
@admin_required
def send_briefing_blast():
    """Send a BBC-style Daily News Briefing email via Brevo (Test Preview OR All Active Subscribers)."""
    from app.models.auth_otp import NewsletterSubscriber
    from app.models.setting import SiteSetting
    from app.utils.brevo_mailer import (
        render_newsletter_briefing_email,
        resolve_brevo_config,
        send_brevo_email,
    )

    settings = SiteSetting.get_all()
    cfg = resolve_brevo_config(settings)
    if not cfg['api_key']:
        flash('Brevo API key is not configured yet. Add it in Site Settings first.', 'error')
        return redirect(_safe_admin_back('admin.subscribers'))

    subject_line = (request.form.get('subject') or '').strip() or f"{cfg['site_name']} Daily News Briefing"
    intro_note = (request.form.get('intro_note') or '').strip()
    story_count = max(3, min(7, request.form.get('story_count', 5, type=int)))
    mode = (request.form.get('mode') or 'test').strip()

    articles = (
        Article.query.filter_by(status='published')
        .order_by(Article.is_featured.desc(), Article.published_at.desc())
        .limit(story_count)
        .all()
    )
    if not articles:
        flash('No published articles found to include in the briefing.', 'error')
        return redirect(_safe_admin_back('admin.subscribers'))

    base_url = request.url_root.rstrip('/')

    if mode == 'test':
        test_email = (request.form.get('test_email') or current_user.email or '').strip().lower()
        if not test_email or '@' not in test_email:
            flash('Enter a valid test email address to preview the briefing.', 'error')
            return redirect(_safe_admin_back('admin.subscribers'))
        unsub_url = url_for('main.subscribe', _external=True)
        subj, html_body, text_body = render_newsletter_briefing_email(
            f"[PREVIEW] {subject_line}",
            intro_note,
            articles,
            current_user.name.split()[0] if current_user.name else None,
            unsub_url,
            cfg,
            base_url=base_url,
        )
        res = send_brevo_email(
            to_email=test_email,
            to_name=current_user.name,
            subject=subj,
            html_content=html_body,
            text_content=text_body,
            settings=settings,
            tags=['briefing-preview'],
        )
        if res.get('ok'):
            flash(f'Briefing preview sent to {test_email}!', 'success')
        else:
            flash(f'Briefing preview failed: {res.get("error")}', 'error')
        return redirect(_safe_admin_back('admin.subscribers'))

    # Live blast to all active subscribers
    active_subs = NewsletterSubscriber.query.filter_by(is_active=True).all()
    if not active_subs:
        flash('There are no active subscribers to email yet.', 'warning')
        return redirect(_safe_admin_back('admin.subscribers'))

    sent = 0
    failed = 0
    now = datetime.now(timezone.utc)
    for sub in active_subs:
        unsub_url = url_for('main.unsubscribe', token=sub.unsubscribe_token, _external=True)
        subj, html_body, text_body = render_newsletter_briefing_email(
            subject_line,
            intro_note,
            articles,
            sub.first_name,
            unsub_url,
            cfg,
            base_url=base_url,
        )
        res = send_brevo_email(
            to_email=sub.email,
            to_name=sub.first_name,
            subject=subj,
            html_content=html_body,
            text_content=text_body,
            settings=settings,
            tags=['daily-briefing'],
        )
        if res.get('ok'):
            sub.last_emailed_at = now
            sent += 1
        else:
            failed += 1
    db.session.commit()
    log_activity(current_user.id, 'sent_briefing', 'subscribers', sent, f'Sent "{subject_line[:50]}" to {sent} subscriber(s)')
    if failed:
        flash(f'Briefing sent to {sent} subscriber(s); {failed} delivery error(s).', 'warning')
    else:
        flash(f'BBC Daily Briefing "{subject_line}" delivered to {sent} active subscriber(s)!', 'success')
    return redirect(_safe_admin_back('admin.subscribers'))


@admin_bp.route('/subscribers/<int:sub_id>/toggle', methods=['POST'])
@login_required
@admin_required
def toggle_subscriber(sub_id):
    from app.models.auth_otp import NewsletterSubscriber
    sub = NewsletterSubscriber.query.get_or_404(sub_id)
    sub.is_active = not sub.is_active
    sub.unsubscribed_at = None if sub.is_active else datetime.now(timezone.utc)
    db.session.commit()
    flash(f'{sub.email} marked {"active" if sub.is_active else "unsubscribed"}.', 'info')
    return redirect(_safe_admin_back('admin.subscribers'))


@admin_bp.route('/subscribers/<int:sub_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_subscriber(sub_id):
    from app.models.auth_otp import NewsletterSubscriber
    sub = NewsletterSubscriber.query.get_or_404(sub_id)
    email = sub.email
    from app.models.studio import Delivery, ensure_studio
    ensure_studio()
    Delivery.query.filter_by(recipient=sub.email.lower()).delete()
    db.session.delete(sub)
    db.session.commit()
    flash(f'Deleted subscriber {email}.', 'info')
    return redirect(_safe_admin_back('admin.subscribers'))


@admin_bp.route('/subscribers/export.csv')
@login_required
@admin_required
def export_subscribers_csv():
    """Export all newsletter subscribers as a clean UTF-8 CSV file."""
    import csv
    import io
    from flask import make_response
    from app.models.auth_otp import NewsletterSubscriber

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['Email', 'First Name', 'Topics', 'Source', 'Status', 'Subscribed At', 'Last Emailed'])
    for s in NewsletterSubscriber.query.order_by(NewsletterSubscriber.subscribed_at.desc()).all():
        writer.writerow([
            s.email,
            s.first_name or '',
            s.topics or '',
            s.source or '',
            'active' if s.is_active else 'unsubscribed',
            s.subscribed_at.isoformat() if s.subscribed_at else '',
            s.last_emailed_at.isoformat() if s.last_emailed_at else '',
        ])
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'text/csv; charset=utf-8'
    resp.headers['Content-Disposition'] = 'attachment; filename="psg-subscribers.csv"'
    return resp



@admin_bp.post('/subscribers/evening')
@login_required
@admin_required
def schedule_evening():
    from app.models.setting import SiteSetting
    hour = request.form.get('hour', type=int)
    if hour not in range(17, 22):
        abort(400)
    SiteSetting.set_many({'evening_enabled': '1' if request.form.get('enabled') == 'on' else '0',
                          'evening_hour': str(hour)})
    flash('Evening schedule saved.', 'success')
    return redirect(url_for('admin.subscribers'))


@admin_bp.post('/articles/assist')
@login_required
def assist_article():
    from app.models.setting import SiteSetting
    from app.utils.inspector import draft_suggestions
    from app.utils.ai_newsroom import get_nvidia_api_key
    import requests

    data = request.get_json(silent=True) or {}
    text = data.get('text') if isinstance(data, dict) else None
    if not isinstance(text, str) or len(text.split()) < 25:
        return jsonify(error='Write at least 25 words before requesting suggestions.'), 400
    settings = SiteSetting.get_all()
    if not get_nvidia_api_key(settings):
        return jsonify(error='Connect the AI Desk provider in settings to get suggestions.'), 503
    categories = {c.slug: c.id for c in Category.query.filter_by(is_active=True)}
    try:
        fields = draft_suggestions(text, categories, settings)
        if not any(fields.values()):
            raise ValueError('Empty response')
    except (requests.RequestException, ValueError, IndexError, KeyError, TypeError, AttributeError):
        return jsonify(error='Suggestions are unavailable. Try again or extract highlights locally.'), 503
    return jsonify(fields=fields)


@admin_bp.post('/tours/<page>')
@login_required
def tour_progress(page):
    from app.models.studio import TourVisit, ensure_studio
    from sqlalchemy.exc import IntegrityError
    ensure_studio()
    if page == 'reset':
        TourVisit.query.filter_by(user_id=current_user.id).delete()
        db.session.commit()
        return jsonify(ok=True)
    if 'admin.' + page not in current_app.view_functions or len(_TOUR_PREFIX + page) > 64:
        abort(404)
    db.session.add(TourVisit(user_id=current_user.id, page=_TOUR_PREFIX + page))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
    return jsonify(ok=True)


from app.blueprints.admin.podcast_routes import register_podcast_routes as _register_podcast_routes
_register_podcast_routes(admin_bp)
