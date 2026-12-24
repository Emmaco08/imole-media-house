"""Scheduled delivery uses the existing authenticated five-minute newsroom heartbeat."""
from datetime import datetime, timedelta, timezone
import time

from flask import current_app, url_for
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.article import Article
from app.models.auth_otp import NewsletterSubscriber
from app.models.setting import SiteSetting
from app.models.studio import Delivery, ensure_studio


def device_family(agent):
    ua = (agent or '').lower()
    if any(word in ua for word in ('proxy', 'bot', 'scanner', 'outlook-ios-android', 'imagefetcher')):
        return 'Proxy / unknown'
    if 'ipad' in ua or 'tablet' in ua or ('android' in ua and 'mobile' not in ua):
        return 'Tablet'
    if any(word in ua for word in ('mobile', 'iphone', 'android')):
        return 'Phone'
    if any(word in ua for word in ('macintosh', 'windows', 'x11', 'linux')):
        return 'Desktop'
    return 'Proxy / unknown'


def reserve(recipient, edition, day=None):
    ensure_studio()
    row = Delivery(recipient=recipient.strip().lower(), edition=edition, day=day)
    db.session.add(row)
    db.session.commit()
    return row.token


def run_evening(now=None):
    from app.utils.brevo_mailer import (
        resolve_brevo_config, render_newsletter_briefing_email, send_brevo_email,
    )
    settings = SiteSetting.get_all()
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(timezone(timedelta(hours=1)))
    if settings.get('evening_enabled') != '1' or local.hour < int(settings['evening_hour']):
        return 0
    cfg = resolve_brevo_config(settings)
    if not cfg['api_key']:
        return 0
    ensure_studio()
    day = local.date()
    claimed = select(Delivery.recipient).where(Delivery.day == day)
    candidates = (NewsletterSubscriber.query.filter(
        NewsletterSubscriber.is_active.is_(True),
        func.lower(NewsletterSubscriber.email).notin_(claimed),
    ).order_by(NewsletterSubscriber.id).limit(25).all())
    if not candidates:
        return 0
    stories = (Article.query.filter(
        Article.status == 'published', Article.published_at <= now,
        Article.published_at >= now - timedelta(days=1),
    ).order_by(Article.is_featured.desc(), Article.is_editors_pick.desc(),
               Article.published_at.desc()).limit(5).all())
    if not stories:
        return 0

    root = cfg['site_url'].rstrip('/')
    deadline = time.monotonic() + 12
    sent = 0
    for subscriber in candidates:
        if time.monotonic() > deadline:
            break
        db.session.refresh(subscriber)
        if not subscriber.is_active:
            continue
        address = subscriber.email
        url = root + url_for('main.unsubscribe', token=subscriber.unsubscribe_token)
        subject, html, plain = render_newsletter_briefing_email(
            'Evening briefing · ' + day.strftime('%d %B'), 'Here are today’s top stories from the Imole Media House newsroom.',
            stories, subscriber.first_name, url, cfg, base_url=root,
        )
        try:
            token = reserve(address, 'Evening briefing', day)
        except IntegrityError:
            db.session.rollback()
            continue
        response = send_brevo_email(
            to_email=address, to_name=subscriber.first_name, subject=subject, html_content=html,
            text_content=plain, settings=settings, tags=['evening'], delivery_token=token,
        )
        if response.get('ok'):
            subscriber.last_emailed_at = now
            sent += 1
        db.session.get(Delivery, token).status = 'sent' if response.get('ok') else 'failed'
        db.session.commit()
    return sent


def evening_tick():
    try:
        return run_evening()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Evening briefing interrupted')
        return 0
