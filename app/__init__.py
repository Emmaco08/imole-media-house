from datetime import datetime, timezone
import os
from flask import Flask, request, session
from flask.sessions import SecureCookieSessionInterface
from dotenv import load_dotenv

load_dotenv()
from app.config import get_config
from app.extensions import db, migrate, login_manager, mail, cache, csrf


class _CDNSafeSessionInterface(SecureCookieSessionInterface):
    """Prevent Flask-Login's anonymous session read from adding Vary: Cookie to CDN-cacheable public responses."""

    def save_session(self, app, session, response):
        super().save_session(app, session, response)
        cdn_cc = response.headers.get('Vercel-CDN-Cache-Control', '')
        if 's-maxage=' in cdn_cc and 'Set-Cookie' not in response.headers:
            if 'Cookie' in response.vary:
                response.vary.discard('Cookie')


def create_app(config_name=None):
    app = Flask(__name__)
    app.session_interface = _CDNSafeSessionInterface()

    from flask import send_from_directory

    # Load config
    config = get_config(config_name)
    app.config.from_object(config)

    # Refresh dynamic environment overrides (e.g. tests or runtime env changes)
    from app.config import _normalize_database_url, _build_engine_options
    dynamic_db_url = _normalize_database_url(os.getenv('DATABASE_URL'))
    app.config['SQLALCHEMY_DATABASE_URI'] = dynamic_db_url
    app.config['SQLALCHEMY_ENGINE_OPTIONS'] = _build_engine_options(dynamic_db_url)
    for _env_key in (
        'R2_ACCOUNT_ID', 'R2_ACCESS_KEY_ID', 'R2_SECRET_ACCESS_KEY', 'R2_BUCKET_NAME', 'R2_PUBLIC_URL', 'R2_ENDPOINT_URL',
        'SUPABASE_URL', 'SUPABASE_SERVICE_ROLE_KEY', 'SUPABASE_STORAGE_BUCKET',
    ):
        app.config[_env_key] = os.getenv(_env_key, app.config.get(_env_key, ''))

    # Trust the first proxy hop (Vercel/Render/Cloudflare)
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    @app.route('/uploads/<path:filename>')
    def uploaded_file(filename):
        return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

    # Ensure upload folder exists (safe on read-only serverless filesystems)
    try:
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    except OSError:
        pass

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)
    mail.init_app(app)
    cache.init_app(app)
    csrf.init_app(app)

    from app.extensions import oauth
    oauth.init_app(app)
    oauth.register(
        name='google',
        client_id=app.config['GOOGLE_CLIENT_ID'],
        client_secret=app.config['GOOGLE_CLIENT_SECRET'],
        server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
        client_kwargs={'scope': 'openid email profile'},
    )
    csrf.exempt('app.blueprints.admin.routes.upload_media')
    csrf.exempt('app.blueprints.api.routes.ad_impression')
    csrf.exempt('app.blueprints.api.routes.device_visit')
    csrf.exempt('app.blueprints.api.routes.track_article_view_beacon')
    csrf.exempt('app.blueprints.api.routes.cron_ai_news')
    csrf.exempt('app.blueprints.api.routes.cron_ai_worker')
    csrf.exempt('app.blueprints.api.routes.api_track_podcast_play')

    # Configure login manager
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Please log in to access this page.'
    login_manager.login_message_category = 'info'

    # Import models so they're registered with SQLAlchemy.
    # Skip expensive DDL / pg_catalog schema inspection on Vercel serverless cold starts
    # (production Supabase schema is already initialized; still runs in local dev and tests).
    with app.app_context():
        from app.models import user, article, category, media, revision, ad, comment, like, bookmark, view, activity, setting, ai_news, auth_otp, studio, translation
        from sqlalchemy.orm import configure_mappers
        try:
            configure_mappers()
        except Exception:
            pass
        if not os.getenv('VERCEL'):
            try:
                db.create_all()
                from sqlalchemy import text, inspect
                insp = inspect(db.engine)
                tables = set(insp.get_table_names())
                schema_upgrades = {
                    'articles': {
                        'language': "VARCHAR(10) NOT NULL DEFAULT 'en'",
                    },
                    'advertisements': {
                        'ad_type': "VARCHAR(20) NOT NULL DEFAULT 'image'",
                        'mobile_image_url': "VARCHAR(500)",
                        'html_code': "TEXT",
                        'starts_at': "TIMESTAMP",
                        'ends_at': "TIMESTAMP",
                    },
                    'ai_sources': {
                        'region': "VARCHAR(30) NOT NULL DEFAULT 'nigeria'",
                        'language': "VARCHAR(10) NOT NULL DEFAULT 'en'",
                    },
                    'ai_run_logs': {
                        'placement': "VARCHAR(30)",
                        'importance_score': "INTEGER",
                    },
                    'ai_batch_jobs': {
                        'output_language': "VARCHAR(20) NOT NULL DEFAULT 'bilingual'",
                    },
                }
                for tbl, col_map in schema_upgrades.items():
                    if tbl in tables:
                        existing_cols = {c['name'] for c in insp.get_columns(tbl)}
                        for col_name, col_def in col_map.items():
                            if col_name not in existing_cols:
                                db.session.execute(text(f"ALTER TABLE {tbl} ADD COLUMN {col_name} {col_def}"))
                db.session.commit()
            except Exception:
                db.session.rollback()

    @login_manager.user_loader
    def load_user(user_id):
        from app.models.user import User
        user = db.session.get(User, int(user_id))
        return user if user and user.is_active else None

    _SKIP_QUEUE_ENDPOINTS = frozenset({
        'static', 'main.og_site_image', 'main.og_article_image', 'main.og_category_image',
        'main.og_topic_image', 'main.og_site_jpeg', 'main.og_article_jpeg',
        'main.og_category_jpeg', 'main.og_topic_jpeg', 'main.robots', 'main.ads_txt',
        'main.sitemap', 'main.news_sitemap', 'main.news_feed', 'main.llms_txt',
        'main.llms_full_txt', 'main.indexnow_key_file',
        'api.search_suggest', 'api.nav_state', 'api.track_article_view_beacon', 'api.ad_impression',
        'api.placements', 'api.get_comments', 'api.api_audio_article', 'api.api_audio_roundup',
        'api.api_audio_briefing', 'api.api_audio_voices',
    })

    @app.before_request
    def check_publication_queue():
        # Serverless deployments have no resident worker. Promote due stories
        # (throttled to once/120s per warm Lambda inside release_due_articles).
        if request.method in ('GET', 'HEAD') and request.args.get('partial') != '1' and (
            request.endpoint not in _SKIP_QUEUE_ENDPOINTS
        ) and (
            request.blueprint in ('main', 'api') or request.endpoint in ('admin.articles', 'admin.dashboard')
        ):
            from app.services.article_service import release_due_articles
            release_due_articles(force=request.blueprint == 'admin')

    _CDN_CACHE_RULES = {
        'main.index': ('public, max-age=0, must-revalidate', 'public, s-maxage=600, stale-while-revalidate=1800', 'public, s-maxage=600, stale-while-revalidate=1800'),
        'main.category': ('public, max-age=0, must-revalidate', 'public, s-maxage=600, stale-while-revalidate=1800', 'public, s-maxage=600, stale-while-revalidate=1800'),
        'main.topic': ('public, max-age=0, must-revalidate', 'public, s-maxage=600, stale-while-revalidate=1800', 'public, s-maxage=600, stale-while-revalidate=1800'),
        'main.author': ('public, max-age=0, must-revalidate', 'public, s-maxage=600, stale-while-revalidate=3600', 'public, s-maxage=600, stale-while-revalidate=3600'),
        'main.article': ('public, max-age=0, must-revalidate', 'public, s-maxage=1800, stale-while-revalidate=86400', 'public, s-maxage=1800, stale-while-revalidate=86400'),
        'main.search': ('public, max-age=0, must-revalidate', 'public, s-maxage=120, stale-while-revalidate=600', 'public, s-maxage=120, stale-while-revalidate=600'),
        'main.audio': ('public, max-age=0, must-revalidate', 'public, s-maxage=600, stale-while-revalidate=1800', 'public, s-maxage=600, stale-while-revalidate=1800'),
        'api.search_suggest': ('public, max-age=30, must-revalidate', 'public, s-maxage=180, stale-while-revalidate=900', 'public, s-maxage=180, stale-while-revalidate=900'),
        'api.get_comments': ('public, max-age=15, must-revalidate', 'public, s-maxage=60, stale-while-revalidate=300', 'public, s-maxage=60, stale-while-revalidate=300'),
        'api.api_audio_article': ('public, max-age=300, must-revalidate', 'public, s-maxage=1800, stale-while-revalidate=7200', 'public, s-maxage=1800, stale-while-revalidate=7200'),
        'api.api_audio_roundup': ('public, max-age=180, must-revalidate', 'public, s-maxage=900, stale-while-revalidate=3600', 'public, s-maxage=900, stale-while-revalidate=3600'),
        'api.api_audio_briefing': ('public, max-age=60, must-revalidate', 'public, s-maxage=300, stale-while-revalidate=1800', 'public, s-maxage=300, stale-while-revalidate=1800'),
        'api.api_audio_voices': ('public, max-age=600', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.news_feed': ('public, max-age=180, must-revalidate', 'public, s-maxage=600, stale-while-revalidate=3600', 'public, s-maxage=600, stale-while-revalidate=3600'),
        'main.news_feed_yoruba': ('public, max-age=180, must-revalidate', 'public, s-maxage=600, stale-while-revalidate=3600', 'public, s-maxage=600, stale-while-revalidate=3600'),
        'main.news_feed_category': ('public, max-age=180, must-revalidate', 'public, s-maxage=600, stale-while-revalidate=3600', 'public, s-maxage=600, stale-while-revalidate=3600'),
        'main.llms_txt': ('public, max-age=300, must-revalidate', 'public, s-maxage=1800, stale-while-revalidate=86400', 'public, s-maxage=1800, stale-while-revalidate=86400'),
        'main.llms_full_txt': ('public, max-age=300, must-revalidate', 'public, s-maxage=1800, stale-while-revalidate=86400', 'public, s-maxage=1800, stale-while-revalidate=86400'),
        'main.ai_txt': ('public, max-age=600', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.opensearch_xml': ('public, max-age=3600', 'public, s-maxage=86400, stale-while-revalidate=86400', 'public, s-maxage=86400, stale-while-revalidate=86400'),
        'main.indexnow_key_file': ('public, max-age=3600', 'public, s-maxage=86400, stale-while-revalidate=86400', 'public, s-maxage=86400, stale-while-revalidate=86400'),
        'main.sitemap': ('public, max-age=600, must-revalidate', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.sitemap_index': ('public, max-age=300, must-revalidate', 'public, s-maxage=1800, stale-while-revalidate=86400', 'public, s-maxage=1800, stale-while-revalidate=86400'),
        'main.news_sitemap': ('public, max-age=180, must-revalidate', 'public, s-maxage=600, stale-while-revalidate=3600', 'public, s-maxage=600, stale-while-revalidate=3600'),
        'main.podcast_detail': ('public, max-age=60, must-revalidate', 'public, s-maxage=300, stale-while-revalidate=3600', 'public, s-maxage=300, stale-while-revalidate=3600'),
        'main.robots': ('public, max-age=600', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.ads_txt': ('public, max-age=600', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.og_site_image': ('public, max-age=300', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.og_article_image': ('public, max-age=300', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.og_category_image': ('public, max-age=300', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.og_topic_image': ('public, max-age=300', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.og_site_jpeg': ('public, max-age=300', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.og_article_jpeg': ('public, max-age=300', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.og_category_jpeg': ('public, max-age=300', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.og_topic_jpeg': ('public, max-age=300', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.about_us': ('public, max-age=300', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.contact': ('public, max-age=300', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.privacy_policy': ('public, max-age=300', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.terms_of_service': ('public, max-age=300', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.editorial_policy': ('public, max-age=300', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.corrections': ('public, max-age=300', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
        'main.advertise': ('public, max-age=300', 'public, s-maxage=3600, stale-while-revalidate=86400', 'public, s-maxage=3600, stale-while-revalidate=86400'),
    }

    @app.after_request
    def apply_cache_and_security_headers(response):
        from flask import g
        is_logged_in = '_user_id' in session
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        if request.blueprint in ('admin', 'account', 'auth', 'api'):
            response.headers.setdefault('X-Robots-Tag', 'noindex, nofollow')
        elif request.endpoint in ('main.search', 'main.unsubscribe'):
            response.headers.setdefault('X-Robots-Tag', 'noindex, follow')
        elif request.blueprint == 'main' and response.status_code == 200 and 'text/html' in (response.content_type or ''):
            active_lang = getattr(g, 'imole_lang_mode', 'normal')
            response.headers.setdefault('Content-Language', 'yo-NG' if active_lang == 'yoruba' else 'en-NG')
            if request.endpoint in ('main.index', 'main.article', 'main.category', 'main.topic', 'main.audio', 'main.about_us'):
                canon_origin = (app.config.get('SITE_URL') or 'https://www.imolemediahouse.com.ng').rstrip('/')
                response.headers.add('Link', f'<{canon_origin}/llms.txt>; rel="describedby"; type="text/plain"')
        _explicit_lang = (request.args.get('lang') or '').strip().lower() in ('normal', 'english', 'yoruba', 'en', 'yo')
        _route_no_store = 'no-store' in (response.headers.get('Cache-Control') or '').lower()
        if request.blueprint in ('admin', 'account', 'auth') or _route_no_store or (
            request.blueprint in ('main', 'api') and (is_logged_in or request.args.get('_nc') == '1')
        ):
            response.headers['Cache-Control'] = 'no-store, private'
            response.headers['CDN-Cache-Control'] = 'no-store'
            response.headers['Vercel-CDN-Cache-Control'] = 'no-store'
        elif (
            request.method in ('GET', 'HEAD')
            and response.status_code == 200
            and request.endpoint in _CDN_CACHE_RULES
            and 'Set-Cookie' not in response.headers
            and request.cookies.get('imole_logged_in') != '1'
            and (_explicit_lang or not request.cookies.get('imole_lang'))
            and request.args.get('stage') != 'intro'
            and request.args.get('cached') != '1'
            and request.args.get('chunk') is None
            and request.args.get('_nc') != '1'
        ):
            from app.utils.edge_cache import build_cache_tags_for_request
            cc, cdn_cc, vercel_cc = _CDN_CACHE_RULES[request.endpoint]
            if request.args.get('partial') == '1':
                cc = 'public, max-age=30, must-revalidate'
                cdn_cc = 'public, s-maxage=180, stale-while-revalidate=1800'
                vercel_cc = 'public, s-maxage=180, stale-while-revalidate=1800'
            response.headers['Cache-Control'] = cc
            response.headers['CDN-Cache-Control'] = cdn_cc
            response.headers['Vercel-CDN-Cache-Control'] = vercel_cc
            cache_tags = build_cache_tags_for_request(request.endpoint, request.view_args)
            if cache_tags:
                response.headers['Vercel-Cache-Tag'] = ','.join(cache_tags)
            # Never emit Vary: Cookie on anonymous cacheable responses so Vercel/Cloudflare achieve high HIT rates.
            vary_val = response.headers.get('Vary', '')
            if 'cookie' in vary_val.lower():
                parts = [p.strip() for p in vary_val.split(',') if p.strip() and p.strip().lower() != 'cookie']
                if parts:
                    response.headers['Vary'] = ', '.join(parts)
                else:
                    response.headers.pop('Vary', None)

        # Keep lightweight non-secret display hint cookie synced for logged-in header hydration on CDN-cached pages.
        if is_logged_in and request.cookies.get('imole_logged_in') != '1':
            response.set_cookie(
                'imole_logged_in', '1',
                max_age=7 * 86400,
                httponly=False,
                samesite='Lax',
                secure=bool(app.config.get('SESSION_COOKIE_SECURE')),
            )
        elif not is_logged_in and request.cookies.get('imole_logged_in') == '1' and request.blueprint in ('auth', 'main', 'account', 'admin'):
            response.delete_cookie('imole_logged_in')

        if request.blueprint == 'auth':
            response.headers['Referrer-Policy'] = 'no-referrer'
        else:
            response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        if not app.config.get('TESTING'):
            try:
                from app.utils.memory_guard import maybe_guard_memory
                maybe_guard_memory()
            except Exception:
                pass
        return response

    from app.utils.r2_helper import cover_image_badge
    app.add_template_filter(cover_image_badge)

    # Register blueprints
    from app.blueprints.main.routes import main_bp
    from app.blueprints.auth.routes import auth_bp
    from app.blueprints.admin.routes import admin_bp
    from app.blueprints.api.routes import api_bp
    from app.blueprints.live.routes import live_bp
    from app.blueprints.account.routes import account_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp, url_prefix='/auth')
    app.register_blueprint(admin_bp, url_prefix='/admin')
    app.register_blueprint(api_bp, url_prefix='/api')
    app.register_blueprint(live_bp, url_prefix='/live')
    app.register_blueprint(account_bp, url_prefix='/account')

    _LANG_PROPAGATE_ENDPOINTS = frozenset({
        'main.index', 'main.article', 'main.category', 'main.topic', 'main.author',
        'main.audio', 'main.podcast_detail', 'main.search', 'main.about_us',
        'main.contact', 'main.privacy_policy', 'main.terms_of_service',
        'main.editorial_policy', 'main.corrections', 'main.advertise', 'main.subscribe',
    })

    @app.url_defaults
    def _propagate_active_lang_param(endpoint, values):
        if endpoint not in _LANG_PROPAGATE_ENDPOINTS or 'lang' in values or values.get('_external'):
            return
        if not request or request.endpoint not in _LANG_PROPAGATE_ENDPOINTS:
            return
        raw_q = (request.args.get('lang') or '').strip().lower()
        if raw_q in ('normal', 'english', 'yoruba', 'en', 'yo'):
            from app.utils.i18n import normalize_site_language_mode
            values['lang'] = normalize_site_language_mode(raw_q)
            return
        from flask import g
        eff = getattr(g, 'imole_lang_mode', None)
        adm = getattr(g, 'imole_admin_lang_mode', None)
        if eff and adm and eff != adm and request.cookies.get('imole_lang'):
            values['lang'] = eff

    @app.context_processor
    def inject_ads():
        from app.models.ad import Advertisement
        grouped = None

        def get_active_ads(position):
            nonlocal grouped
            if request.args.get('partial') == '1':
                return []
            if grouped is None:
                grouped = Advertisement.live_by_position()
            return grouped.get(position, [])

        def newsletter_prompt_allowed():
            from flask_login import current_user
            from app.models.auth_otp import NewsletterSubscriber
            if not current_user.is_authenticated:
                return True
            # Honour explicit opt-outs as well as current subscriptions.
            return NewsletterSubscriber.query.filter_by(email=current_user.email.strip().lower()).first() is None

        return {'get_active_ads': get_active_ads, 'newsletter_prompt_allowed': newsletter_prompt_allowed}

    @app.context_processor
    def inject_globals():
        from types import SimpleNamespace
        from app.models.category import Category
        from app.models.article import Article
        from app.models.setting import SiteSetting
        from app.utils.i18n import (
            get_ui_strings,
            localize_desk_name,
            normalize_site_language_mode,
            resolve_effective_language_mode,
        )
        from app.utils.r2_helper import is_r2_configured
        from app.utils.ttl_cache import ttl_get_or_set

        # Lightweight ?partial=1 infinite-scroll fragment renders need zero heavy global shell DB queries!
        if request.args.get('partial') == '1':
            from flask import g
            p_settings = SiteSetting.get_all()
            p_admin = normalize_site_language_mode(p_settings.get('site_language_mode', 'normal'))
            p_lang = resolve_effective_language_mode(p_settings, request)
            g.imole_admin_lang_mode = p_admin
            g.imole_lang_mode = p_lang
            return {
                'site_name': app.config['SITE_NAME'],
                'categories': [],
                'breaking': [],
                'site_language_mode': p_lang,
                'admin_language_mode': p_admin,
                'ui_t': get_ui_strings(p_lang),
            }

        from flask import g
        now = datetime.now(timezone.utc)
        settings = SiteSetting.get_all()
        admin_lang_mode = normalize_site_language_mode(settings.get('site_language_mode', 'normal'))
        lang_mode = resolve_effective_language_mode(settings, request)
        g.imole_admin_lang_mode = admin_lang_mode
        g.imole_lang_mode = lang_mode
        ui_t = get_ui_strings(lang_mode)

        def _load_breaking():
            from datetime import timedelta
            cur_now = datetime.now(timezone.utc)
            fresh_cutoff = cur_now - timedelta(hours=18)
            out = []
            try:
                rows = (
                    Article.query
                    .with_entities(Article.id, Article.slug, Article.title, Article.featured_image, Article.breaking_until, Article.language)
                    .filter(Article.status == 'published')
                    .filter(Article.is_breaking == True)
                    .filter(Article.published_at >= fresh_cutoff)
                    .filter(Article.breaking_until.isnot(None))
                    .filter(Article.breaking_until > cur_now)
                    .order_by(Article.published_at.desc())
                    .limit(10)
                    .all()
                )
                for aid, slug, title, img, bu, alang in rows:
                    if bu:
                        bu_utc = bu if bu.tzinfo else bu.replace(tzinfo=timezone.utc)
                        if bu_utc > cur_now:
                            out.append(SimpleNamespace(id=aid, slug=slug, title=title, featured_image=img, language=alang or 'en'))
            except Exception:
                pass
            return out

        def _load_categories():
            try:
                rows = (
                    Category.query
                    .with_entities(Category.id, Category.name, Category.slug, Category.sort_order, Category.description)
                    .filter_by(is_active=True)
                    .order_by(Category.sort_order, Category.name)
                    .all()
                )
                return [SimpleNamespace(id=r[0], name=r[1], slug=r[2], sort_order=r[3], description=r[4]) for r in rows]
            except Exception:
                return []

        raw_breaking = ttl_get_or_set('breaking_strip', 5.0, _load_breaking)
        if lang_mode == 'english':
            breaking = [b for b in raw_breaking if (getattr(b, 'language', 'en') or 'en') != 'yo'][:5]
        elif lang_mode == 'yoruba':
            localized_breaking = []
            en_ids = [b.id for b in raw_breaking if (getattr(b, 'language', 'en') or 'en') != 'yo']
            tr_map = {}
            if en_ids:
                try:
                    from app.models.translation import ArticleTranslation
                    tr_rows = (
                        ArticleTranslation.query
                        .with_entities(ArticleTranslation.article_id, ArticleTranslation.title)
                        .filter(ArticleTranslation.language == 'yo', ArticleTranslation.article_id.in_(en_ids))
                        .all()
                    )
                    tr_map = {aid: t for aid, t in tr_rows if t}
                except Exception:
                    tr_map = {}
            for b in raw_breaking:
                if (getattr(b, 'language', 'en') or 'en') == 'yo':
                    localized_breaking.append(b)
                elif b.id in tr_map:
                    localized_breaking.append(SimpleNamespace(
                        id=b.id, slug=b.slug, title=tr_map[b.id], featured_image=b.featured_image, language='yo'
                    ))
            breaking = (localized_breaking or raw_breaking)[:5]
        else:
            breaking = raw_breaking[:5]

        raw_cats = ttl_get_or_set('active_categories', 10.0, _load_categories)
        if lang_mode == 'english':
            cats = [c for c in raw_cats if (c.slug or '').lower() != 'yoruba']
        elif lang_mode == 'yoruba':
            from app.utils.i18n import localize_desk_description
            cats = [
                SimpleNamespace(
                    id=c.id,
                    name=localize_desk_name(c.slug, c.name, 'yoruba'),
                    slug=c.slug,
                    sort_order=c.sort_order,
                    description=localize_desk_description(c.slug, c.description or '', 'yoruba'),
                )
                for c in raw_cats
            ]
        else:
            cats = raw_cats

        social_links = [
            {'key': 'x', 'label': 'X (Twitter)', 'url': settings.get('social_x', '').strip()},
            {'key': 'facebook', 'label': 'Facebook', 'url': settings.get('social_facebook', '').strip()},
            {'key': 'instagram', 'label': 'Instagram', 'url': settings.get('social_instagram', '').strip()},
            {'key': 'youtube', 'label': 'YouTube', 'url': settings.get('social_youtube', '').strip()},
            {'key': 'tiktok', 'label': 'TikTok', 'url': settings.get('social_tiktok', '').strip()},
            {'key': 'linkedin', 'label': 'LinkedIn', 'url': settings.get('social_linkedin', '').strip()},
            {'key': 'whatsapp', 'label': 'WhatsApp Channel', 'url': settings.get('social_whatsapp_channel', '').strip()},
            {'key': 'telegram', 'label': 'Telegram', 'url': settings.get('social_telegram', '').strip()},
        ]
        active_socials = [s for s in social_links if s['url']]

        configured_site_url = (settings.get('site_url') or app.config.get('SITE_URL', 'https://www.imolemediahouse.com.ng')).rstrip('/')
        req_host = (request.headers.get('X-Forwarded-Host') or request.host or '').split(',')[0].strip().lower()
        # Keep OpenGraph & canonical links reachable on live Vercel/Render preview URLs before custom DNS points.
        if req_host and req_host.endswith(('.vercel.app', '.onrender.com')):
            site_url = f'https://{req_host}'
        else:
            site_url = configured_site_url

        phone_1 = (settings.get('phone_primary') or app.config.get('SITE_PHONE_PRIMARY', '08036956116')).strip()
        phone_2 = (settings.get('phone_secondary') or app.config.get('SITE_PHONE_SECONDARY', '07033271789')).strip()
        phone_3 = (settings.get('phone_tertiary') or app.config.get('SITE_PHONE_TERTIARY', '09155649441')).strip()
        site_phones = [p for p in (phone_1, phone_2, phone_3) if p]

        office_1 = (settings.get('office_address') or 'IMOLE MEDIA HOUSE, Tanimola, Sabo Area, Okeanu Road, Ogbomoso, Oyo State').strip()
        office_2 = (settings.get('office_address_2') or 'Sacred C&S Secretariat, Ashi Road, Orita Basorun, Ibadan, Oyo State').strip()
        office_3 = (settings.get('office_address_3') or 'Adjacent Idiape Baptist Church, Ejigbo, Osun State').strip()
        if lang_mode == 'yoruba':
            site_bureaus = [
                b for b in (
                    {'label': 'Olú-Ilé Ìròyìn Ògbómọ̀ṣọ́ (Ìpínlẹ̀ Ọ̀yọ́)', 'short': 'Olú-Ilé Ògbómọ̀ṣọ́', 'address': office_1},
                    {'label': 'Ọ́fíìsì Ìbàdàn (Ìpínlẹ̀ Ọ̀yọ́)', 'short': 'Ọ́fíìsì Ìbàdàn', 'address': office_2},
                    {'label': 'Ọ́fíìsì Èjìgbò (Ìpínlẹ̀ Ọ̀ṣun)', 'short': 'Ọ́fíìsì Èjìgbò', 'address': office_3},
                ) if b['address']
            ]
        else:
            site_bureaus = [
                b for b in (
                    {'label': 'Ogbomoso Headquarters (Oyo State)', 'short': 'Ogbomoso HQ', 'address': office_1},
                    {'label': 'Ibadan Bureau (Oyo State)', 'short': 'Ibadan Bureau', 'address': office_2},
                    {'label': 'Ejigbo Bureau (Osun State)', 'short': 'Ejigbo Bureau', 'address': office_3},
                ) if b['address']
            ]

        # Language-aware homepage <title>, tagline & SEO meta description based on active Admin/reader mode
        import re as _re
        raw_en_tagline = (settings.get('site_tagline') or app.config.get('SITE_TAGLINE') or 'Nigeria, Oyo, Osun & World Breaking News').strip()
        clean_en_tagline = _re.sub(
            r'^(?:Ìròyìn\s+Akékàká|Iroyin\s+Akekaka)\s*[·•\-—|:]\s*',
            '',
            raw_en_tagline,
            flags=_re.IGNORECASE,
        ).strip() or 'Nigeria, Oyo, Osun & World Breaking News'
        raw_yo_tagline = (settings.get('site_tagline_yo') or 'Ìròyìn Akékàká · Nàìjíríà, Ọ̀yọ́, Ọ̀ṣun àti Àgbáyé').strip()

        raw_en_desc = (settings.get('site_description') or app.config['SITE_DESCRIPTION']).strip()
        clean_en_desc = _re.sub(
            r'\s*\((?:Ìròyìn\s+Akékàká|Iroyin\s+Akekaka)\)',
            '',
            raw_en_desc,
            flags=_re.IGNORECASE,
        ).strip() or raw_en_desc
        raw_yo_desc = (
            settings.get('site_description_yo')
            or 'Imole Media House (Ìròyìn Akékàká) — Ilé-iṣẹ́ ìròyìn alómìnira fún Nàìjíríà, Ìpínlẹ̀ Ọ̀yọ́, Ọ̀ṣun àti àgbáyé ní èdè Yorùbá àti Gẹ̀ẹ́sì.'
        ).strip()

        if lang_mode == 'english':
            home_title = clean_en_tagline
            effective_tagline = clean_en_tagline
            effective_description = clean_en_desc
        elif lang_mode == 'yoruba':
            home_title = raw_yo_tagline
            effective_tagline = raw_yo_tagline
            effective_description = raw_yo_desc
        else:
            # Bilingual (Normal): show both English & Yorùbá clearly in the homepage <title>
            if 'ìròyìn' in clean_en_tagline.lower() or 'iroyin' in clean_en_tagline.lower():
                home_title = clean_en_tagline
            else:
                home_title = f'{clean_en_tagline} · Ìròyìn Akékàká'
            effective_tagline = home_title
            effective_description = raw_en_desc

        return {
            'site_settings': settings,
            'site_name': settings.get('site_name') or app.config['SITE_NAME'],
            'home_title': home_title,
            'site_tagline': effective_tagline,
            'site_tagline_yo': raw_yo_tagline,
            'site_motto': settings.get('site_motto') or app.config.get('SITE_MOTTO', 'Truth · Culture · Nigeria & World'),
            'site_domain': settings.get('custom_domain') or 'imolemediahouse.com.ng',
            'site_url': site_url,
            'site_language_mode': lang_mode,
            'admin_language_mode': admin_lang_mode,
            'site_language_version': settings.get('site_language_version', '1'),
            'enable_language_switcher': settings.get('enable_language_switcher', '0') == '1',
            'ui_t': ui_t,
            'site_email': settings.get('email') or app.config.get('SITE_EMAIL', 'ojasopeproduction@gmail.com'),
            'site_phone_primary': phone_1,
            'site_phone_secondary': phone_2,
            'site_phone_tertiary': phone_3,
            'site_phones': site_phones,
            'site_office': office_1,
            'site_office_2': office_2,
            'site_office_3': office_3,
            'site_bureaus': site_bureaus,
            'site_description': effective_description,
            'site_description_yo': raw_yo_desc,
            'social_links': active_socials,
            'enable_audio_briefing': settings.get('enable_audio_briefing', '1') == '1',
            'enable_dark_mode': settings.get('enable_dark_mode', '1') == '1',
            'enable_comments': settings.get('enable_comments', '1') == '1',
            'show_article_advertise_card': settings.get('show_article_advertise_card', '1') == '1',
            'show_article_follow_card': settings.get('show_article_follow_card', '1') == '1',
            'show_photo_credit': settings.get('ai_add_photo_credit', '1') == '1',
            'show_video_credit': settings.get('ai_add_video_credit', '1') == '1',
            'breaking_alert_text': settings.get('breaking_alert_text', '').strip(),
            'breaking_alert_url': settings.get('breaking_alert_url', '').strip(),
            'google_analytics_id': settings.get('google_analytics_id', '').strip(),
            'google_site_verification': settings.get('google_site_verification', '').strip(),
            'bing_site_verification': settings.get('bing_site_verification', '').strip(),
            'yandex_site_verification': settings.get('yandex_site_verification', '').strip(),
            'footer_note': settings.get('footer_note', '').strip(),
            'categories': cats,
            'current_year': now.year,
            'current_datetime': now,
            'breaking': breaking,
            'r2_configured': is_r2_configured(app),
            'google_oauth_enabled': bool(
                (settings.get('google_client_id') or app.config.get('GOOGLE_CLIENT_ID') or os.getenv('GOOGLE_CLIENT_ID'))
                and (settings.get('google_client_secret') or app.config.get('GOOGLE_CLIENT_SECRET') or os.getenv('GOOGLE_CLIENT_SECRET'))
            ),
            'brevo_configured': bool((settings.get('brevo_api_key') or '').strip() or (os.getenv('BREVO_API_KEY') or '').strip()),
            'subscribe_popup_enabled': settings.get('subscribe_popup_enabled', '1') == '1',
            'audio_voices': VOICE_CATALOG,
            'audio_default_voice': DEFAULT_VOICE_ID,
            'section_subtopics_fn': lambda slug: _get_subtopics_for_category(slug, lang_mode),
            'homepage_topics': _get_homepage_explore_topics(lang_mode),
        }

    # Template filters
    from flask import g as _flask_g
    from app.utils.helpers import format_datetime, time_ago, make_excerpt, strip_html, reading_time
    from app.utils.i18n import (
        format_reading_time_localized,
        format_timeago_localized,
        localize_desk_description,
        localize_desk_name,
    )
    from app.utils.seo_helper import (
        build_article_entities,
        extract_article_plain_body,
        format_iso_utc,
        infer_article_content_location,
        iso_duration_from_reading_time,
        iso_duration_from_seconds,
    )
    from app.utils.audio_narrator import (
        VOICE_CATALOG,
        DEFAULT_VOICE_ID,
        estimate_audio_duration,
        format_duration,
    )
    from app.utils.topics import (
        get_subtopics_for_category as _get_subtopics_for_category,
        get_homepage_explore_topics as _get_homepage_explore_topics,
    )

    def _active_lang():
        return getattr(_flask_g, 'imole_lang_mode', 'normal')

    def _desk_name_filter(val, slug=None):
        if val is None:
            return ''
        if hasattr(val, 'slug') and hasattr(val, 'name'):
            return localize_desk_name(val.slug, val.name, _active_lang())
        return localize_desk_name(slug or str(val), str(val), _active_lang())

    def _desk_desc_filter(cat):
        if cat is None:
            return ''
        return localize_desk_description(getattr(cat, 'slug', ''), getattr(cat, 'description', '') or '', _active_lang())

    app.template_filter('datetime')(format_datetime)
    app.template_filter('timeago')(lambda dt: format_timeago_localized(dt, _active_lang()))
    app.template_filter('desk_name')(_desk_name_filter)
    app.template_filter('desk_desc')(_desk_desc_filter)
    app.template_filter('reading_time_loc')(lambda val: format_reading_time_localized(val, _active_lang()))
    app.template_filter('excerpt')(make_excerpt)
    app.template_filter('striptags')(strip_html)
    app.template_filter('reading_time')(reading_time)
    app.template_filter('iso_utc')(format_iso_utc)
    app.template_filter('iso_read_duration')(iso_duration_from_reading_time)
    app.template_filter('iso_duration')(iso_duration_from_seconds)
    app.template_filter('article_plain_body')(extract_article_plain_body)
    app.template_filter('article_location')(infer_article_content_location)
    app.template_filter('article_entities')(build_article_entities)
    app.template_filter('audio_seconds')(lambda art: estimate_audio_duration(art, mode='full'))
    app.template_filter('audio_duration')(lambda art: format_duration(estimate_audio_duration(art, mode='full')))
    app.template_filter('fmt_duration')(format_duration)

    # Error handlers
    register_error_handlers(app)

    # CLI commands
    register_commands(app)

    return app


def register_error_handlers(app):
    from flask import render_template, Response, jsonify, request
    from sqlalchemy.exc import OperationalError, InterfaceError

    _DB_MAINTENANCE_HTML = (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Imole Media House — Temporarily Updating</title>'
        '<style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;'
        'background:#0d0d0d;color:#fff;font-family:system-ui,-apple-system,sans-serif;padding:24px;text-align:center;'
        'border-top:5px solid #c8102e}.box{max-width:460px}'
        '.badge{display:inline-block;background:#c8102e;color:#f4ce14;font-weight:800;font-size:12px;'
        'letter-spacing:.12em;padding:6px 14px;border:1px solid #f4ce14;margin-bottom:20px;text-transform:uppercase}'
        'h1{font-size:24px;margin:0 0 10px}p{color:#c4c4c4;line-height:1.55;margin:0 0 22px;font-size:15px}'
        'button{background:#f4ce14;color:#0d0d0d;border:0;padding:12px 24px;font-weight:800;cursor:pointer}</style>'
        '</head><body><div class="box"><div class="badge">IMOLE MEDIA HOUSE · ÌRÒYÌN AKÉKÀKÁ</div>'
        '<h1>We are refreshing the newsroom</h1>'
        '<p>Imole Media House (Ìròyìn Akékàká) is briefly reconnecting to its newsroom database. Please retry in a moment.</p>'
        '<button onclick="location.reload()">Reload page</button></div></body></html>'
    )

    def _db_unavailable(_err):
        try:
            db.session.rollback()
        except Exception:
            pass
        if request.path.startswith('/api/'):
            resp = jsonify({'ok': False, 'error': 'Database temporarily unavailable. Please retry shortly.'})
            resp.status_code = 503
        else:
            resp = Response(_DB_MAINTENANCE_HTML, status=503, mimetype='text/html; charset=utf-8')
        resp.headers['Retry-After'] = '30'
        resp.headers['Cache-Control'] = 'no-store'
        resp.headers['CDN-Cache-Control'] = 'no-store'
        return resp

    app.register_error_handler(OperationalError, _db_unavailable)
    app.register_error_handler(InterfaceError, _db_unavailable)

    @app.errorhandler(404)
    def not_found(e):
        return render_template('errors/404.html'), 404

    @app.errorhandler(500)
    def server_error(e):
        try:
            return render_template('errors/500.html'), 500
        except Exception:
            return _db_unavailable(e)

    @app.errorhandler(403)
    def forbidden(e):
        return render_template('errors/403.html'), 403


def register_commands(app):
    """Custom Flask CLI commands."""
    import click
    from app.extensions import db
    from app.models.user import User
    from app.models.category import Category

    @app.cli.command('create-admin')
    @click.option('--email', prompt=True)
    @click.option('--password', prompt=True, hide_input=True, confirmation_prompt=True)
    @click.option('--name', prompt='Full name')
    def create_admin(email, password, name):
        """Create an admin user."""
        user = User(
            email=email,
            name=name,
            role='admin',
            is_active=True,
            email_verified=True
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(f'✓ Admin user {email} created successfully!')

    @app.cli.command('seed-categories')
    def seed_categories():
        """Add default Nigeria-first & Yorùbá Imole Media House categories."""
        from app.utils.topics import BBC_EXPANDED_CATEGORIES

        for spec in BBC_EXPANDED_CATEGORIES:
            if not Category.query.filter(Category.slug.ilike(spec['slug'])).first():
                cat = Category(
                    name=spec['name'],
                    slug=spec['slug'],
                    description=spec['description'],
                    color=spec['color'],
                    sort_order=spec['sort_order'],
                )
                db.session.add(cat)

        db.session.commit()
        click.echo('✓ Imole Media House Nigeria-first & Yorùbá categories created!')
