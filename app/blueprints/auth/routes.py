"""
Imole Media House — BBC-Style Passwordless Email OTP & Google OAuth 2.0 Authentication.

Supports:
  1. Passwordless 6-digit Email OTP (via Brevo Transactional Email API) — auto-registers new readers
     or signs in returning readers/staff without needing a password.
  2. Dynamic Google Sign-In (OAuth 2.0) — reads credentials from env vars OR Admin Site Settings so
     switching domains requires zero redeploy.
  3. Secondary Staff/Admin password sign-in fallback so administrators are never locked out.
"""

import json
import os
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user

from app.extensions import db
from app.models.article import Article
from app.models.auth_otp import AdminInviteToken, EmailOTP, NewsletterSubscriber
from app.models.setting import SiteSetting
from app.models.user import User
from app.utils.brevo_mailer import (
    render_otp_email,
    render_welcome_subscriber_email,
    resolve_brevo_config,
    send_brevo_email,
    sync_brevo_contact,
)
from app.utils.tracking import log_activity

auth_bp = Blueprint('auth', __name__)

EMAIL_RE = re.compile(r'^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$')


def _safe_next_url(candidate: str | None) -> str | None:
    if (candidate and candidate.startswith('/') and not candidate.startswith('//')
            and '\\' not in candidate and not any(ord(c) < 32 for c in candidate)):
        return candidate
    return None


def _default_post_login_url(user: User, next_page: str | None = None) -> str:
    safe_next = _safe_next_url(next_page)
    if safe_next:
        return safe_next
    if user.is_staff:
        return url_for('admin.dashboard')
    return url_for('main.index')


def _resolve_google_creds() -> tuple[str, str]:
    settings = SiteSetting.get_all()
    cid = (
        (settings.get('google_client_id') or '').strip()
        or (current_app.config.get('GOOGLE_CLIENT_ID') or '').strip()
        or (os.getenv('GOOGLE_CLIENT_ID') or '').strip()
    )
    csec = (
        (settings.get('google_client_secret') or '').strip()
        or (current_app.config.get('GOOGLE_CLIENT_SECRET') or '').strip()
        or (os.getenv('GOOGLE_CLIENT_SECRET') or '').strip()
    )
    return cid, csec


def _derive_name_from_email(email: str) -> str:
    local = (email.split('@')[0] or 'Reader').strip()
    cleaned = re.sub(r'[._+\-0-9]+', ' ', local).strip()
    return (cleaned.title() or 'Reader')[:120]


def _maybe_subscribe_and_welcome(email: str, first_name: str, source: str, settings: dict) -> None:
    """Subscribe user and send a BBC Welcome Briefing email (best-effort)."""
    try:
        sub, is_new = NewsletterSubscriber.upsert_subscriber(
            email=email,
            first_name=first_name,
            topics=['breaking', 'nigeria', 'business'],
            source=source,
        )
        if is_new:
            cfg = resolve_brevo_config(settings)
            if cfg['api_key']:
                base_url = request.url_root.rstrip('/')
                unsub_url = url_for('main.unsubscribe', token=sub.unsubscribe_token, _external=True)
                top_articles = (
                    Article.query.filter_by(status='published')
                    .order_by(Article.published_at.desc())
                    .limit(4)
                    .all()
                )
                subj, html_body, text_body = render_welcome_subscriber_email(
                    first_name=sub.first_name,
                    topics=sub.topics_list(),
                    unsubscribe_url=unsub_url,
                    top_articles=top_articles,
                    cfg=cfg,
                    base_url=base_url,
                )
                send_brevo_email(
                    to_email=sub.email,
                    to_name=sub.first_name,
                    subject=subj,
                    html_content=html_body,
                    text_content=text_body,
                    settings=settings,
                    tags=['welcome', source],
                )
                sync_brevo_contact(
                    sub.email,
                    sub.first_name,
                    settings=settings,
                    topics=sub.topics_list(),
                    source=source,
                )
    except Exception:
        pass


@auth_bp.route('/login', methods=['GET'])
def login():
    """BBC-style Sign In (Passwordless Email OTP + Google Sign-In)."""
    if current_user.is_authenticated:
        return redirect(_default_post_login_url(current_user, request.args.get('next')))

    return render_template('auth/login.html', mode='login', next_url=request.args.get('next', ''))


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    """BBC-style Register (Passwordless Email OTP + Google Sign-In — no password required!)."""
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))


    return render_template('auth/register.html', mode='register', next_url=request.args.get('next', ''))


@auth_bp.route('/otp/send', methods=['POST'])
def send_otp():
    """AJAX Step 1: Send a 6-digit passwordless OTP verification code via Brevo."""
    data = request.get_json(silent=True) or request.form
    email = str(data.get('email') or '').strip().lower()
    first_name = str(data.get('first_name') or data.get('name') or '').strip()[:120]
    purpose = str(data.get('purpose') or 'login').strip().lower()
    if purpose not in ('login', 'register'):
        purpose = 'login'
    subscribe_opt_in = str(data.get('subscribe') or '').lower() in ('1', 'true', 'yes', 'on')

    if not email or not EMAIL_RE.match(email):
        return jsonify({'ok': False, 'error': 'Please enter a valid email address.'}), 400

    existing_user = User.query.filter_by(email=email).first()
    if existing_user and not existing_user.is_active:
        return jsonify({'ok': False, 'error': 'This account has been deactivated. Contact our newsroom desk.'}), 403

    allowed, limit_msg = EmailOTP.check_rate_limit(email)
    if not allowed:
        return jsonify({'ok': False, 'error': limit_msg}), 429

    settings = SiteSetting.get_all()
    cfg = resolve_brevo_config(settings)
    if not cfg['api_key']:
        return jsonify({
            'ok': False,
            'error': 'Email code sign-in is temporarily unavailable. Please use Continue with Google.',
        }), 503

    ip_addr = request.headers.get('X-Forwarded-For', request.remote_addr or '').split(',')[0].strip()
    otp, raw_code = EmailOTP.issue_code(
        email=email,
        purpose='login' if existing_user else 'register',
        first_name=first_name or (existing_user.name.split()[0] if existing_user and existing_user.name else ''),
        subscribe_opt_in=subscribe_opt_in,
        ip_address=ip_addr,
        ttl_minutes=10,
    )

    subject, html_body, text_body = render_otp_email(
        code=raw_code,
        first_name=otp.first_name,
        cfg=cfg,
        purpose=otp.purpose,
    )
    send_res = send_brevo_email(
        to_email=email,
        to_name=otp.first_name,
        subject=subject,
        html_content=html_body,
        text_content=text_body,
        settings=settings,
        tags=['otp', otp.purpose],
    )

    if not send_res.get('ok'):
        # Remove failed OTP row so user isn't stuck on cooldown after an API/sender error
        db.session.delete(otp)
        db.session.commit()
        return jsonify({
            'ok': False,
            'error': send_res.get('error') or 'Could not send verification email. Please try again.',
        }), 502

    return jsonify({
        'ok': True,
        'email': email,
        'is_new_account': existing_user is None,
        'cooldown_sec': 40,
        'message': f'We sent a 6-digit verification code to {email}.',
    })


@auth_bp.route('/otp/verify', methods=['POST'])
def verify_otp():
    """AJAX Step 2: Verify the 6-digit OTP, auto-create reader account if new, and sign in."""
    data = request.get_json(silent=True) or request.form
    email = str(data.get('email') or '').strip().lower()
    code = str(data.get('code') or '').strip()
    next_url = str(data.get('next') or '').strip()

    if not email or not EMAIL_RE.match(email):
        return jsonify({'ok': False, 'error': 'Invalid email address.'}), 400

    ok, msg, otp = EmailOTP.verify_code(email, code)
    if not ok or not otp:
        return jsonify({'ok': False, 'error': msg}), 400

    user = User.query.filter_by(email=email).first()
    is_new_user = False

    if user:
        if not user.is_active:
            return jsonify({'ok': False, 'error': 'This account has been deactivated.'}), 403
        user.email_verified = True
        user.last_login = datetime.now(timezone.utc)
        db.session.commit()
    else:
        is_new_user = True
        display_name = (otp.first_name or '').strip() or _derive_name_from_email(email)
        user = User(
            email=email,
            name=display_name,
            role='reader',
            is_active=True,
            email_verified=True,
            last_login=datetime.now(timezone.utc),
        )
        user.set_password(uuid.uuid4().hex + secrets.token_urlsafe(12))
        db.session.add(user)
        db.session.commit()

    login_user(user, remember=True)

    # If opted into briefings, subscribe & send welcome email
    if otp.subscribe_opt_in:
        settings = SiteSetting.get_all()
        _maybe_subscribe_and_welcome(email, user.name.split()[0], 'register' if is_new_user else 'login', settings)

    site_name = current_app.config.get('SITE_NAME', 'Imole Media House')
    welcome_msg = f'Welcome to {site_name}, {user.name}!' if is_new_user else f'Welcome back, {user.name}!'
    flash(welcome_msg, 'success')

    return jsonify({
        'ok': True,
        'message': welcome_msg,
        'redirect_url': _default_post_login_url(user, next_url),
    })


@auth_bp.route('/logout')
@login_required
def logout():
    """User logout."""
    logout_user()
    flash('You have been signed out.', 'info')
    return redirect(_safe_next_url(request.args.get('next')) or url_for('main.index'))


def _google_redirect_uri() -> str:
    """Build exact Google OAuth callback URL matching authorized HTTPS redirect URIs."""
    uri = url_for('auth.google_callback', _external=True)
    parsed = urllib.parse.urlsplit(uri)
    host = (parsed.netloc or '').lower()
    if host and not host.startswith(('localhost', '127.0.0.1')):
        scheme = 'https'
        if host == 'imolemediahouse.com.ng':
            host = 'www.imolemediahouse.com.ng'
        return urllib.parse.urlunsplit((scheme, host, parsed.path, '', ''))
    return uri


@auth_bp.route('/google')
def google_login():
    """Dynamic Google OAuth 2.0 Sign-In (works with env vars OR /admin/settings without restart)."""
    client_id, client_secret = _resolve_google_creds()
    if not (client_id and client_secret):
        flash('Google Sign-In is not configured yet. Please sign in with your email verification code.', 'info')
        return redirect(url_for('auth.login'))

    state = secrets.token_urlsafe(24)
    session['google_oauth_state'] = state
    next_page = _safe_next_url(request.args.get('next'))
    if next_page:
        session['google_oauth_next'] = next_page

    redirect_uri = _google_redirect_uri()
    params = urllib.parse.urlencode({
        'client_id': client_id,
        'redirect_uri': redirect_uri,
        'response_type': 'code',
        'scope': 'openid email profile',
        'state': state,
        'prompt': 'select_account',
    })
    return redirect(f'https://accounts.google.com/o/oauth2/v2/auth?{params}')


@auth_bp.route('/google/callback')
def google_callback():
    """Handle Google OAuth 2.0 Authorization Code callback dynamically."""
    client_id, client_secret = _resolve_google_creds()
    if not (client_id and client_secret):
        flash('Google Sign-In is not configured yet.', 'info')
        return redirect(url_for('auth.login'))

    expected_state = session.pop('google_oauth_state', None)
    returned_state = request.args.get('state', '')
    code = request.args.get('code', '')
    next_page = session.pop('google_oauth_next', None)

    if not code or not expected_state or not secrets.compare_digest(expected_state, returned_state):
        flash('Google sign-in could not be verified. Please try again.', 'error')
        return redirect(url_for('auth.login'))

    redirect_uri = _google_redirect_uri()
    token_data = urllib.parse.urlencode({
        'code': code,
        'client_id': client_id,
        'client_secret': client_secret,
        'redirect_uri': redirect_uri,
        'grant_type': 'authorization_code',
    }).encode('utf-8')

    try:
        tok_req = urllib.request.Request(
            'https://oauth2.googleapis.com/token',
            data=token_data,
            headers={'Content-Type': 'application/x-www-form-urlencoded'},
            method='POST',
        )
        with urllib.request.urlopen(tok_req, timeout=12) as resp:
            tok_json = json.loads(resp.read().decode('utf-8'))
        access_token = tok_json.get('access_token', '')
        if not access_token:
            raise ValueError('No access token returned by Google')

        info_req = urllib.request.Request(
            'https://openidconnect.googleapis.com/v1/userinfo',
            headers={'Authorization': f'Bearer {access_token}'},
        )
        with urllib.request.urlopen(info_req, timeout=10) as resp:
            user_info = json.loads(resp.read().decode('utf-8'))
    except Exception:
        flash('Google sign-in failed. Please try again or use Email Verification Code.', 'error')
        return redirect(url_for('auth.login'))

    email = (user_info.get('email') or '').strip().lower()
    if not email or not EMAIL_RE.match(email) or user_info.get('email_verified') is not True:
        flash('Google did not share a valid email address.', 'error')
        return redirect(url_for('auth.login'))

    name = (user_info.get('name') or _derive_name_from_email(email)).strip()[:120]
    picture = (user_info.get('picture') or '').strip()

    user = User.query.filter_by(email=email).first()
    if user:
        if not user.is_active:
            flash('Your account has been deactivated.', 'error')
            return redirect(url_for('auth.login'))
        user.email_verified = True
        if picture and not user.avatar:
            user.avatar = picture
        user.last_login = datetime.now(timezone.utc)
        db.session.commit()
        login_user(user, remember=True)
        flash(f'Welcome back, {user.name}!', 'success')
    else:
        user = User(
            email=email,
            name=name,
            role='reader',
            is_active=True,
            email_verified=True,
            avatar=picture or None,
            last_login=datetime.now(timezone.utc),
        )
        user.set_password(uuid.uuid4().hex + secrets.token_urlsafe(12))
        db.session.add(user)
        db.session.commit()
        login_user(user, remember=True)
        site_name = current_app.config.get('SITE_NAME', 'Imole Media House')
        flash(f'Welcome to {site_name}, {user.name}!', 'success')

    return redirect(_default_post_login_url(user, next_page))


@auth_bp.route('/invite/<token>', methods=['GET', 'POST'])
def redeem_invite(token):
    """
    One-time-use cryptographic invite link to promote a signed-in user to Superadmin / Admin / Editor / Author / Reporter,
    or claim initial founder Superadmin access on a newly deployed newsroom via a CLI-issued bootstrap token.
    GET never consumes the token (protects against link-preview crawlers); POST atomically consumes it once.
    """
    invite = AdminInviteToken.find_by_token(token)
    invite_path = url_for('auth.redeem_invite', token=token)

    if not invite or (not invite.recipient and not invite.is_bootstrap):
        state = 'invalid'
    elif invite.is_used:
        state = 'used'
    elif invite.is_expired:
        state = 'expired'
    else:
        state = 'valid'

    if request.method == 'POST':
        if state != 'valid':
            flash('This invitation link is no longer valid.', 'error')
            return render_template(
                'auth/invite.html',
                invite=invite,
                token=token,
                invite_path=invite_path,
                state=state,
            )

        if invite.is_bootstrap:
            raw_email = (request.form.get('email') or invite.bootstrap_default_email or '').strip().lower()
            raw_name = (request.form.get('name') or '').strip()[:120]
            if not raw_email or not EMAIL_RE.match(raw_email):
                flash('Please enter a valid email address.', 'error')
                return render_template('auth/invite.html', invite=invite, token=token, invite_path=invite_path, state=state)
            ok, msg, boot_user = invite.redeem_bootstrap(raw_email, name=raw_name)
            if ok and boot_user:
                login_user(boot_user, remember=True)
                try:
                    log_activity(boot_user.id, 'redeemed_bootstrap_invite', 'user', boot_user.id, f'Claimed Superadmin via one-time bootstrap link ({boot_user.email})')
                except Exception:
                    pass
                flash(msg, 'success')
                return redirect(url_for('admin.site_settings'))
            flash(msg, 'error')
            state = 'used' if invite.is_used else ('expired' if invite.is_expired else 'invalid')
            return render_template('auth/invite.html', invite=invite, token=token, invite_path=invite_path, state=state)

        if not current_user.is_authenticated:
            return redirect(url_for('auth.login', next=invite_path))

        ok, msg = invite.redeem(current_user)
        if ok:
            try:
                log_activity(
                    current_user.id,
                    'redeemed_invite',
                    'user',
                    current_user.id,
                    f'Redeemed one-time {invite.role} invite ({invite.label or "Newsroom"})',
                )
            except Exception:
                pass
            flash(msg, 'success')
            return redirect(url_for('admin.dashboard'))

        flash(msg, 'error')
        state = 'used' if invite.is_used else ('expired' if invite.is_expired else 'invalid')

    return render_template(
        'auth/invite.html',
        invite=invite,
        token=token,
        invite_path=invite_path,
        state=state,
    )