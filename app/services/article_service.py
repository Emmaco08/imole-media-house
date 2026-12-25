import time
from datetime import datetime, timezone
from app.extensions import db

_LAST_RELEASE_CHECK_MONO = 0.0
_RELEASE_CHECK_INTERVAL_SEC = 120.0


def _make_aware(dt):
    """Convert naive datetime to UTC-aware datetime."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def publish_article(article, user):
    """Publish an article — set status, timestamps, and immediately purge Edge caches."""
    from app.utils.edge_cache import purge_article_caches
    now = datetime.now(timezone.utc)

    article.status = 'published'
    article.publish_at = None
    article.published_at = now

    # Create revision
    revision = article.create_revision(user.id, 'Published')
    db.session.add(revision)
    db.session.commit()

    try:
        from flask import current_app
        from app.models.setting import SiteSetting
        if (
            not (current_app and current_app.config.get('TESTING'))
            and (article.language or 'en').lower() != 'yo'
            and SiteSetting.get_all().get('site_language_mode') == 'yoruba'
        ):
            from app.utils.translator import translate_article_to_yoruba
            translate_article_to_yoruba(article, commit=True)
    except Exception:
        pass

    cat_slug = article.category.slug if getattr(article, 'category', None) else None
    purge_article_caches(slug=article.slug, category_slug=cat_slug)
    from app.utils.seo_helper import ping_indexnow_for_article
    ping_indexnow_for_article(article.slug)

    return article


def unpublish_article(article):
    """Unpublish an article and immediately purge Edge caches."""
    from app.utils.edge_cache import purge_article_caches
    cat_slug = article.category.slug if getattr(article, 'category', None) else None
    article.status = 'draft'
    article.published_at = None
    db.session.commit()
    purge_article_caches(slug=article.slug, category_slug=cat_slug)
    return article


def schedule_article(article, publish_at):
    """Schedule article for future publishing."""
    from app.utils.edge_cache import purge_article_caches
    cat_slug = article.category.slug if getattr(article, 'category', None) else None
    # Keep old 'ready' rows on hold until the editor explicitly reschedules.
    article.status = 'scheduled'
    article.published_at = None
    article.publish_at = _make_aware(publish_at)
    db.session.commit()
    purge_article_caches(slug=article.slug, category_slug=cat_slug)
    return article


def release_due_articles(force: bool = False):
    """Promote scheduled stories once due; throttled to once/120s on warm production workers to conserve DB queries."""
    global _LAST_RELEASE_CHECK_MONO
    from flask import current_app
    from app.models.article import Article
    from app.utils.edge_cache import purge_article_caches

    testing = bool(current_app.config.get('TESTING')) if current_app else False
    now_mono = time.monotonic()
    if not force and not testing and (now_mono - _LAST_RELEASE_CHECK_MONO) < _RELEASE_CHECK_INTERVAL_SEC:
        return

    _LAST_RELEASE_CHECK_MONO = now_mono
    now = datetime.now(timezone.utc)
    due = Article.query.filter(Article.status == 'scheduled', Article.publish_at <= now)
    if due.with_entities(Article.id).first():
        due.update({Article.status: 'published', Article.published_at: Article.publish_at,
                    Article.publish_at: None, Article.updated_at: now}, synchronize_session=False)
        db.session.commit()
        purge_article_caches()
