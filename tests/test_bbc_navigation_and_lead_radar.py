from datetime import datetime, timedelta, timezone
import os
import re
import time

import pytest


@pytest.fixture
def bbc_app(tmp_path, monkeypatch):
    db_file = tmp_path / "bbc_nav_test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("FLASK_ENV", "testing")
    monkeypatch.setenv("SECRET_KEY", "test-secret-bbc-nav")
    monkeypatch.delenv("R2_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("R2_BUCKET_NAME", raising=False)

    from app import create_app
    from app.extensions import db
    from app.models.article import Article
    from app.models.category import Category
    from app.models.user import User

    app = create_app("testing")
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["UPLOAD_FOLDER"] = str(tmp_path / "uploads")

    with app.app_context():
        db.create_all()
        author = User(email="editor@psgglobalmedia.com.ng", name="PSG Editor", role="admin", is_active=True, email_verified=True)
        author.set_password("StrongPass123!")
        db.session.add(author)

        cats = [
            Category(name="News", slug="news", sort_order=1, is_active=True),
            Category(name="Business", slug="business", sort_order=2, is_active=True),
            Category(name="Technology", slug="technology", sort_order=3, is_active=True),
            Category(name="Sports", slug="sports", sort_order=4, is_active=True),
            Category(name="Africa", slug="africa", sort_order=5, is_active=True),
            Category(name="Videos", slug="videos", sort_order=6, is_active=True),
        ]
        db.session.add_all(cats)
        db.session.flush()
        cat_by_slug = {c.slug: c for c in cats}

        now = datetime.now(timezone.utc)
        sample_articles = [
            Article(
                title="Central Bank unveils bold naira liquidity policy as markets rally",
                slug="cbn-naira-liquidity-rally",
                subtitle="The CBN announced sweeping market measures across Lagos and Abuja.",
                content_blocks=[{"type": "paragraph", "content": "The Central Bank of Nigeria announced sweeping liquidity reforms for commercial banks and foreign exchange markets today."}],
                featured_image="https://cdn.example.com/cbn.jpg",
                status="published",
                is_breaking=True,
                is_featured=True,
                breaking_until=now + timedelta(hours=5),
                published_at=now - timedelta(minutes=25),
                author_id=author.id,
                category_id=cat_by_slug["business"].id,
            ),
            Article(
                title="New AI model accelerates medical diagnostics across African hospitals",
                slug="ai-model-medical-diagnostics-africa",
                subtitle="Artificial intelligence researchers roll out rapid clinical screening.",
                content_blocks=[{"type": "paragraph", "content": "Artificial intelligence labs partnered with Nigerian and Kenyan clinics to launch faster diagnostic tools."}],
                featured_image="https://cdn.example.com/ai-med.jpg",
                status="published",
                is_featured=True,
                published_at=now - timedelta(hours=1),
                author_id=author.id,
                category_id=cat_by_slug["technology"].id,
            ),
            Article(
                title="Watch: Inside Lagos port expansion driving West African trade",
                slug="watch-lagos-port-expansion-trade",
                subtitle="Broadcast report from Nigeria's busiest maritime corridor.",
                content_blocks=[
                    {"type": "paragraph", "content": "Container throughput at Lagos deep-sea terminals surged following automated customs upgrades."},
                    {"type": "video", "url": "https://cdn.example.com/video/port-report.mp4", "caption": "Broadcast report"},
                ],
                featured_image="https://cdn.example.com/port.jpg",
                status="published",
                published_at=now - timedelta(hours=18),
                author_id=author.id,
                category_id=cat_by_slug["videos"].id,
            ),
            Article(
                title="Watch: African fintech founders debate next wave of cross-border payments",
                slug="watch-african-fintech-founders-payments",
                subtitle="Studio panel examines instant naira and regional settlement rails.",
                content_blocks=[
                    {"type": "paragraph", "content": "Founders in Lagos and Nairobi spoke on mobile money interoperability."},
                    {"type": "video", "url": "https://cdn.example.com/video/fintech.mp4", "caption": "Broadcast video"},
                ],
                featured_image="https://cdn.example.com/fintech.jpg",
                status="published",
                published_at=now - timedelta(hours=19),
                author_id=author.id,
                category_id=cat_by_slug["videos"].id,
            ),
            Article(
                title="Super Eagles prepare for crucial Lagos qualifier under floodlights",
                slug="super-eagles-lagos-qualifier",
                subtitle="Nigeria's football squad completes final training ahead of matchday.",
                content_blocks=[{"type": "paragraph", "content": "The Super Eagles completed tactical drills ahead of their AFCON qualifying fixture."}],
                featured_image="https://cdn.example.com/eagles.jpg",
                status="published",
                published_at=now - timedelta(hours=2),
                author_id=author.id,
                category_id=cat_by_slug["sports"].id,
            ),
        ]
        # Add extra stories so hero + right rail + latest + spotlight + watch band are all populated without overlap
        for idx in range(1, 27):
            sample_articles.append(
                Article(
                    title=f"Nigerian economic update {idx}: businesses react to fresh CBN policy",
                    slug=f"nigerian-economic-update-{idx}",
                    subtitle="Markets and manufacturers assess quarterly inflation figures.",
                    content_blocks=[{"type": "paragraph", "content": f"Analysts in Lagos reviewed CBN interest rates, naira stability, and Africa growth data in report {idx}."}],
                    featured_image=f"https://cdn.example.com/econ-{idx}.jpg",
                    status="published",
                    published_at=now - timedelta(hours=2 + idx * 0.4),
                    author_id=author.id,
                    category_id=cat_by_slug["business" if idx % 2 == 0 else "news"].id,
                )
            )

        for art in sample_articles:
            art.update_searchable_text()
            db.session.add(art)
        db.session.commit()

    yield app


def test_category_page_has_only_section_subtopics_no_double_navbar(bbc_app):
    client = bbc_app.test_client()
    resp = client.get("/category/business")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    m = re.search(r'<nav class="bbc-sec-subnav"[^>]*>(.*?)</nav>', html, re.S)
    assert m, "Expected .bbc-sec-subnav on /category/business"
    subnav_html = m.group(1)

    assert "All Business" in subnav_html
    assert "Nigerian Economy &amp; CBN" in subnav_html or "Nigerian Economy & CBN" in subnav_html
    assert "/topic/nigerian-economy-cbn" in subnav_html
    assert "/topic/global-markets" in subnav_html
    # Must NOT duplicate unrelated top-level categories from the primary navbar!
    assert "/category/sports" not in subnav_html
    assert "/category/videos" not in subnav_html


def test_topic_page_renders_bbc_category_front_with_zero_search_box(bbc_app):
    client = bbc_app.test_client()
    for topic_slug, expected_title in [
        ("ai-and-future-tech", "AI &amp; Future Tech"),
        ("nigerian-economy-cbn", "Nigerian Economy &amp; CBN"),
    ]:
        resp = client.get(f"/topic/{topic_slug}")
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)

        assert re.search(rf"<h1[^>]*>\s*{re.escape(expected_title)}\s*</h1>", html, re.S)
        assert "bbc-topic-eyebrow" in html
        # Topic page main body must NEVER render a search form or search input box!
        main_section = html.split("<main", 1)[1].split("</main>", 1)[0]
        assert 'action="/search"' not in main_section
        assert 'name="q"' not in main_section


def test_menu_drawer_uses_topic_fronts_not_search_urls(bbc_app):
    client = bbc_app.test_client()
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    drawer_m = re.search(r'<nav class="bbc-drawer-nav"[^>]*>(.*?)</nav>', html, re.S)
    assert drawer_m
    drawer_nav = drawer_m.group(1)
    assert "/topic/nigerian-economy-cbn" in drawer_nav
    assert "/topic/ai-and-future-tech" in drawer_nav
    assert "/search?q=" not in drawer_nav


def test_homepage_shows_breaking_badge_explore_topics_watch_band_and_desktop_thumbs(bbc_app):
    client = bbc_app.test_client()
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Red BREAKING rectangle badge active on fresh breaking hero lead; ZERO "Live" badges
    assert 'class="bbc-breaking-badge">Breaking</span>' in html
    assert "ed-live-tag" not in html
    # Explore Topics quick-jump strip + Watch video showcase band
    assert "ed-topics-bar" in html
    assert "/topic/nigerian-economy-cbn" in html
    assert "ed-watch-band" in html
    assert "All Videos" in html
    # Right rail thumbnails exist in Latest tab
    assert "ed-wire-thumb" in html

    # Verify edition.css does NOT hide .ed-wire-thumb on desktop
    css_path = os.path.join(bbc_app.root_path, "static", "css", "edition.css")
    with open(css_path, "r", encoding="utf-8") as fh:
        css_text = fh.read()
    assert ".ed-bbc-grid .ed-wire-thumb {display:none}" not in css_text
    assert ".bbc-breaking-badge" in css_text


def test_desk_ai_flagship_lead_consensus_and_auto_rotation(bbc_app):
    from app.extensions import db
    from app.models.article import Article
    from app.utils.ai_newsroom import (
        _annotate_flagship_lead_signals,
        _resolve_placement,
        _rotate_center_lead,
        _score_candidate_priority,
    )

    now_ts = time.time()
    candidates = [
        {
            "title": "President Tinubu approves emergency national electricity grid overhaul",
            "source_name": "BBC News — Africa",
            "feed_rank": 0,
            "published_ts": now_ts - 1800,
            "image": "https://cdn.example.com/1.jpg",
        },
        {
            "title": "Tinubu approves emergency national electricity grid overhaul in Abuja",
            "source_name": "Channels TV Nigeria",
            "feed_rank": 0,
            "published_ts": now_ts - 1200,
            "image": "https://cdn.example.com/2.jpg",
        },
        {
            "title": "Weekend fashion roundup and lifestyle gossip tips",
            "source_name": "NotJustOk",
            "feed_rank": 5,
            "published_ts": now_ts - 3600,
            "image": "",
        },
    ]

    _annotate_flagship_lead_signals(candidates, now_ts=now_ts)
    assert candidates[0]["consensus_count"] == 2
    assert candidates[0]["is_flagship_lead"] is True
    assert candidates[2]["is_flagship_lead"] is False

    top_score = _score_candidate_priority(candidates[0], now_ts=now_ts)
    fluff_score = _score_candidate_priority(candidates[2], now_ts=now_ts)
    assert top_score > fluff_score + 60

    # Cross-outlet consensus promotes cleanly to breaking!
    tier, score, is_feat, _ed, is_brk, brk_until = _resolve_placement(
        {"title": candidates[0]["title"], "importance_score": 78, "placement": "hero_lead"},
        {"ai_smart_placement": "1"},
        published_ts=now_ts - 1800,
        has_image=True,
        is_flagship_lead=True,
        consensus_count=2,
    )
    assert tier == "breaking"
    assert is_brk is True
    assert is_feat is True
    assert score >= 90
    assert brk_until is not None

    # Automatic Center Lead rotation steps down >3h-old breaking story to is_featured=True
    with bbc_app.app_context():
        old_lead = Article.query.filter_by(slug="cbn-naira-liquidity-rally").first()
        old_lead.published_at = datetime.now(timezone.utc) - timedelta(hours=4)
        db.session.commit()

        new_lead = Article.query.filter_by(slug="ai-model-medical-diagnostics-africa").first()
        rotated = _rotate_center_lead(new_lead.id, "hero_lead")
        db.session.commit()
        assert rotated == 1

        refreshed = db.session.get(Article, old_lead.id)
        assert refreshed.is_breaking is False
        assert refreshed.is_featured is True


def test_desk_ai_uploads_featured_image_not_blocked_as_ad_and_jsonld_fallback():
    from app.utils.ai_newsroom import (
        _AD_IMAGE_URL_RE,
        _HERO_BLOCKED_IMAGE_URL_RE,
        _extract_featured_img_tag,
        _extract_jsonld_hero_image,
        _is_valid_hero_image_url,
    )

    # Real WordPress /uploads/ featured images MUST pass (regression for 'ads/' matching 'uploads/')
    good_urls = [
        "https://global.ariseplay.com/amg/www.arise.tv/uploads/2025/06/nigeria-Police-Arrest.png",
        "https://leadership.ng/wp-content/uploads/2025/10/D.K-Olukoya.jpg",
        "https://www.aljazeera.com/wp-content/uploads/2026/12/getty_6b2779ba85-1797749178.jpg?resize=1920%2C1440",
        "https://punchng.com/wp-content/uploads/2026/12/whatsapp-crypto-regulation-lagos.jpg",
    ]
    for u in good_urls:
        assert _is_valid_hero_image_url(u), f"Valid hero image falsely blocked: {u}"
        assert not _HERO_BLOCKED_IMAGE_URL_RE.search(u), f"Hero regex falsely matched: {u}"
        assert not _AD_IMAGE_URL_RE.search(u), f"Inline ad regex falsely matched /uploads/ photo: {u}"

    # Real ad banners, pixels, and ad-network URLs MUST still be blocked
    bad_urls = [
        "https://example.com/ads/300x250-promo.jpg",
        "https://pagead2.googlesyndication.com/pagead/img.jpg",
        "https://secure.gravatar.com/avatar/abc123?s=96",
        "https://cdn.example.com/assets/leaderboard-728x90.png",
    ]
    for u in bad_urls:
        assert not _is_valid_hero_image_url(u), f"Ad/avatar URL should be blocked: {u}"

    # JSON-LD NewsArticle image fallback
    jld_html = '''
    <script type="application/ld+json">
    {"@context":"https://schema.org","@type":"NewsArticle","image":{"@type":"ImageObject","url":"https://cdn.example.com/wp-content/uploads/2026/12/hero.jpg"}}
    </script>
    '''
    assert _extract_jsonld_hero_image(jld_html, "https://cdn.example.com/story") == "https://cdn.example.com/wp-content/uploads/2026/12/hero.jpg"

    # WordPress wp-post-image lazy-src fallback
    wp_html = '<img class="attachment-large wp-post-image" data-lazy-src="https://news.ng/wp-content/uploads/2026/12/lead.webp" src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==" />'
    assert _extract_featured_img_tag(wp_html, "https://news.ng/story") == "https://news.ng/wp-content/uploads/2026/12/lead.webp"


def test_desk_ai_strict_freshness_canonical_url_and_cross_outlet_dedupe():
    from app.utils.ai_newsroom import (
        _canonical_story_url,
        _is_duplicate_title,
        _rank_and_interleave_candidates,
        _title_tokens,
    )

    assert _canonical_story_url("https://www.aljazeera.com/news/story-1/?traffic_source=rss&utm_campaign=x") == _canonical_story_url("http://aljazeera.com/news/story-1")

    # Cross-outlet reworded duplicate stories caught cleanly
    assert _is_duplicate_title(
        "Israel protests turn violent as Netanyahu seeks Eisenkot ouster",
        [_title_tokens("Dozens injured as Israel anti-government protests turn violent")],
    )
    assert _is_duplicate_title(
        "Pochettino eyes whole package in January to save Manchester United",
        [_title_tokens("Pochettino seeks whole package in January to save Man Utd from crisis")],
    )

    now_ts = time.time()
    seen = {"https://www.aljazeera.com/news/already-covered?traffic_source=rss"}
    existing_toks = [_title_tokens("Dozens injured as Israel anti-government protests turn violent")]

    raw_items = [
        # Duplicate URL with stripped query string -> must be skipped
        {"title": "Brand new headline on same covered URL", "url": "https://aljazeera.com/news/already-covered/", "source_name": "Al Jazeera", "region": "international", "published_ts": now_ts - 600},
        # Cross-outlet duplicate title -> must be skipped
        {"title": "Israel protests turn violent as Netanyahu seeks Eisenkot ouster", "url": "https://bbc.com/news/israel-protests", "source_name": "BBC News", "region": "international", "published_ts": now_ts - 900},
        # Stale 5-day-old archive story -> must be hard-dropped on multi-source scan
        {"title": "Old archive economic summit held last week", "url": "https://punchng.com/old-archive", "source_name": "Punch", "region": "nigeria", "published_ts": now_ts - 120 * 3600},
        # Fresh 1-hour-old story -> must be selected FIRST
        {"title": "CBN unveils new digital clearing framework for Lagos banks", "url": "https://channels.tv/cbn-clearing", "source_name": "Channels TV", "region": "nigeria", "published_ts": now_ts - 3600, "feed_rank": 0, "image": "https://cdn.example.com/cbn.jpg"},
    ]

    picked = _rank_and_interleave_candidates(
        raw_items,
        region_mode="balanced",
        seen_urls=seen,
        recent_token_sets=existing_toks,
        limit=5,
        single_source=False,
    )
    assert len(picked) == 1
    assert picked[0]["url"] == "https://channels.tv/cbn-clearing"


def test_desk_ai_blocks_publisher_logos_and_transparent_wordmarks_while_keeping_9x16_photos():
    import io
    from PIL import Image
    from app.utils.ai_newsroom import (
        _extract_jsonld_hero_images,
        _is_publisher_logo_or_bad_hero_bytes,
        _is_valid_hero_image_url,
    )

    logo_urls = [
        "https://cdn.vanguardngr.com/wp-content/uploads/2025/12/Vanguarg-xmas-logo.png",
        "https://global.ariseplay.com/amg/www.thisdaylive.com/uploads/2022/02/f15e7f8e-this-day-live-logo.png",
        "https://cdn.punchng.com/wp-content/uploads/2024/01/punch-logo.png",
        "https://cdn.example.com/assets/site-logo.webp",
        "https://cdn.example.com/images/default-og.jpg",
        "https://cdn.example.com/images/logo-white.png",
    ]
    for u in logo_urls:
        assert not _is_valid_hero_image_url(u), f"Publisher logo URL must be rejected: {u}"

    real_urls = [
        "https://cdn.vanguardngr.com/wp-content/uploads/2026/12/Seyi-Makinde.png",
        "https://punchng.com/wp-content/uploads/2026/12/minister-apology-statement.jpg",
        "https://cdn.punchng.com/wp-content/uploads/2026/12/SERAP-press-briefing.webp",
    ]
    for u in real_urls:
        assert _is_valid_hero_image_url(u), f"Real photo URL falsely blocked: {u}"

    # JSON-LD with Yoast @graph containing Organization #logo MUST skip the logo and pick the NewsArticle photo
    yoast_html = '''
    <script type="application/ld+json">
    {"@context":"https://schema.org","@graph":[
      {"@type":"Organization","@id":"https://example.ng/#organization","logo":{"@type":"ImageObject","@id":"https://example.ng/#logo","url":"https://cdn.example.ng/wp-content/uploads/brand-wordmark.png"},"image":{"@id":"https://example.ng/#logo"}},
      {"@type":"ImageObject","@id":"https://example.ng/#logo","url":"https://cdn.example.ng/wp-content/uploads/brand-wordmark.png"},
      {"@type":"ImageObject","@id":"https://example.ng/#primaryimage","url":"https://cdn.example.ng/wp-content/uploads/2026/12/Seyi-Makinde.png"},
      {"@type":"NewsArticle","image":{"@id":"https://example.ng/#primaryimage"}}
    ]}
    </script>
    '''
    cands = _extract_jsonld_hero_images(yoast_html, "https://example.ng/story")
    assert cands == ["https://cdn.example.ng/wp-content/uploads/2026/12/Seyi-Makinde.png"]

    def _to_bytes(im, fmt="PNG"):
        buf = io.BytesIO()
        im.save(buf, format=fmt)
        return buf.getvalue()

    # 1) Transparent 1125x633 publisher wordmark (like Vanguard logo) -> REJECT
    vanguard_logo = Image.new("RGBA", (1125, 633), (0, 0, 0, 0))
    for x in range(250, 850):
        for y in range(250, 380):
            vanguard_logo.putpixel((x, y), (200, 15, 25, 255))
    assert _is_publisher_logo_or_bad_hero_bytes(_to_bytes(vanguard_logo, "PNG")) is True

    # 2) Wide masthead banner 470x114 (like ThisDay logo) -> REJECT
    thisday_bar = Image.new("RGB", (470, 114), (15, 15, 15))
    assert _is_publisher_logo_or_bad_hero_bytes(_to_bytes(thisday_bar, "PNG")) is True

    # 3) Tiny 64x64 favicon/crest -> REJECT
    tiny_icon = Image.new("RGBA", (64, 64), (20, 140, 40, 255))
    assert _is_publisher_logo_or_bad_hero_bytes(_to_bytes(tiny_icon, "PNG")) is True

    # 4) Real 16:9 landscape photo -> ACCEPT
    landscape = Image.new("RGB", (960, 540), (65, 95, 130))
    for x in range(0, 960, 3):
        for y in range(0, 540, 3):
            landscape.putpixel((x, y), ((x * 7) % 255, (y * 11) % 255, ((x + y) * 5) % 255))
    assert _is_publisher_logo_or_bad_hero_bytes(_to_bytes(landscape, "JPEG")) is False

    # 5) Real 9:16 vertical smartphone/portrait photo -> MUST BE ACCEPTED!
    portrait_9x16 = Image.new("RGB", (720, 1280), (80, 70, 60))
    for x in range(0, 720, 3):
        for y in range(0, 1280, 3):
            portrait_9x16.putpixel((x, y), ((x * 5) % 255, (y * 3) % 255, ((x * 2 + y) * 7) % 255))
    assert _is_publisher_logo_or_bad_hero_bytes(_to_bytes(portrait_9x16, "JPEG")) is False


def test_portrait_9x16_broadcast_ambient_blur_in_og_card_and_frontend_assets():
    from pathlib import Path
    from PIL import Image, ImageDraw
    from app.utils.og_image import _fit_photo_editorial

    # Build a synthetic 9:16 vertical portrait with distinct bright cyan top band (head)
    # and bright gold bottom band (feet) so we can verify ZERO top/bottom cropping inside 1200x630!
    portrait = Image.new("RGB", (540, 960), (45, 70, 120))
    draw = ImageDraw.Draw(portrait)
    draw.rectangle((0, 0, 540, 90), fill=(0, 220, 255))     # Head / top edge
    draw.rectangle((0, 870, 540, 960), fill=(255, 200, 0))  # Feet / bottom edge

    framed = _fit_photo_editorial(portrait, (1200, 630))
    assert framed.size == (1200, 630)

    # Top-center pixel inside the centered portrait must preserve the cyan top band (NOT cropped!)
    top_center = framed.getpixel((600, 20))
    assert top_center[2] > 180 and top_center[1] > 160, f"Top of 9:16 photo was cropped: {top_center}"

    # Bottom-center pixel inside the centered portrait must preserve the gold bottom band (NOT cropped!)
    bottom_center = framed.getpixel((600, 610))
    assert bottom_center[0] > 180 and bottom_center[1] > 140, f"Bottom of 9:16 photo was cropped: {bottom_center}"

    # Left ambient-blur pillarbox side must be dimmed & blurred (darker than pure bright cyan/gold)
    left_pillar = framed.getpixel((80, 315))
    assert max(left_pillar) < 120, f"Left pillarbox should be cinema-dimmed ambient blur: {left_pillar}"

    # Verify frontend CSS and JS ship the broadcast ambient-blur portrait framing hooks
    repo = Path(__file__).resolve().parents[1]
    css = (repo / "app/static/css/edition.css").read_text(encoding="utf-8")
    js = (repo / "app/static/js/edition.js").read_text(encoding="utf-8")
    assert ".is-portrait-frame::before" in css
    assert "object-fit: contain !important" in css
    assert "blur(" in css
    assert "initPortraitFrames" in js
    assert "--psg-blur-bg" in js


def test_bbc_search_exact_ui_multiword_ranking_and_suggest_urls(bbc_app):
    from datetime import datetime, timedelta, timezone
    from app.utils.search import format_bbc_search_date

    now = datetime.now(timezone.utc)
    assert format_bbc_search_date(now - timedelta(minutes=12)) == "12 mins ago"
    assert format_bbc_search_date(now - timedelta(hours=3)) == "3 hrs ago"
    assert format_bbc_search_date(now - timedelta(days=2)) == "2 days ago"
    assert format_bbc_search_date(datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)) == "10 Dec 2026"

    client = bbc_app.test_client()

    # 1. Empty /search renders BBC live feed + hidden Clear button (no dead empty prompt)
    r_empty = client.get("/search")
    assert r_empty.status_code == 200
    html_empty = r_empty.get_data(as_text=True)
    assert 'class="bbc-sr-form"' in html_empty
    assert 'placeholder="Search news, topics and more"' in html_empty
    assert 'id="bbc-sr-clear"' in html_empty and "hidden" in html_empty
    assert 'class="bbc-sr-item"' in html_empty
    assert 'class="bbc-sr-thumb"' in html_empty

    # 2. Multi-word non-adjacent query matches cleanly and displays visible Clear button
    r_q = client.get("/search?q=Central+markets")
    assert r_q.status_code == 200
    html_q = r_q.get_data(as_text=True)
    assert "Central Bank unveils bold naira liquidity policy as markets rally" in html_q
    assert 'id="bbc-sr-clear"' in html_q
    # Clear button must NOT be hidden when a query is active
    clear_tag = html_q.split('id="bbc-sr-clear"', 1)[1].split(">", 1)[0]
    assert "hidden" not in clear_tag

    # 3. Zero-results search renders BBC sorry message + latest fallback stories
    r_zero = client.get("/search?q=zzzxxyyynonexistent999")
    assert r_zero.status_code == 200
    html_zero = r_zero.get_data(as_text=True)
    assert "Sorry, there are no results" in html_zero
    assert "Latest stories" in html_zero
    assert 'class="bbc-sr-item"' in html_zero

    # 4. /api/search/suggest returns valid clickable url + published date + total (regression for /undefined)
    r_sug = client.get("/api/search/suggest?q=Lagos")
    assert r_sug.status_code == 200
    payload = r_sug.get_json()
    assert payload["total"] >= 1
    assert len(payload["results"]) >= 1
    first = payload["results"][0]
    assert first["url"].startswith("/article/")
    assert first["published"] != ""


def test_admin_overview_and_articles_sort_by_latest_news_not_updated_at(bbc_app):
    from datetime import datetime, timedelta, timezone
    from app.extensions import db
    from app.models.article import Article
    from app.models.category import Category
    from app.models.user import User

    with bbc_app.app_context():
        admin = User.query.filter_by(email="editor@psgglobalmedia.com.ng").first()
        cat = Category.query.filter_by(slug="news").first()
        now = datetime.now(timezone.utc)

        # Slightly older story edited AFTER newest_news (updated_at > newest_news.published_at)
        old_touched = Article(
            title="Old Story Edited Recently Should Not Top Latest",
            slug="old-story-edited-recently",
            status="published",
            published_at=now - timedelta(minutes=10),
            created_at=now - timedelta(minutes=10),
            updated_at=now + timedelta(minutes=5),
            author_id=admin.id,
            category_id=cat.id,
        )
        # Brand-new story with updated_at=None (mirrors live Desk AI / Neon inserts!)
        newest_news = Article(
            title="Brand New Breaking News Just Published",
            slug="brand-new-breaking-news-just-published",
            status="published",
            published_at=now + timedelta(minutes=2),
            created_at=now + timedelta(minutes=2),
            updated_at=None,
            author_id=admin.id,
            category_id=cat.id,
        )
        db.session.add_all([old_touched, newest_news])
        db.session.commit()
        admin_id = admin.id

    client = bbc_app.test_client()
    with client.session_transaction() as sess:
        sess["_user_id"] = str(admin_id)
        sess["_fresh"] = True

    r_dash = client.get("/admin/dashboard")
    assert r_dash.status_code == 200
    dash_html = r_dash.get_data(as_text=True)
    assert "Latest stories" in dash_html
    pos_new = dash_html.index("Brand New Breaking News Just Published")
    pos_old = dash_html.index("Old Story Edited Recently Should Not Top Latest")
    assert pos_new < pos_old, "Admin Overview must list latest news ahead of older edited stories!"

    r_list = client.get("/admin/articles")
    assert r_list.status_code == 200
    list_html = r_list.get_data(as_text=True)
    assert list_html.index("Brand New Breaking News Just Published") < list_html.index("Old Story Edited Recently Should Not Top Latest")


def test_homepage_africa_section_never_renders_blank_when_sparse(bbc_app):
    """Regression test: when Africa is desk #5 (feature_sections[0]) with only 1 direct published story, '/' must top it up with African stories and never render a blank section."""
    from datetime import datetime, timedelta, timezone
    from app.extensions import db
    from app.models.article import Article
    from app.models.category import Category
    from app.models.user import User

    with bbc_app.app_context():
        author = User.query.first()
        now = datetime.now(timezone.utc)
        # Ensure desks 1..4 (News, Business, Technology, Sports) each have multiple non-hero stories
        # so Africa (sort_order=5) lands in feature_sections[0], reproducing production exactly.
        news_cat = Category.query.filter_by(slug="news").first()
        biz_cat = Category.query.filter_by(slug="business").first()
        tech_cat = Category.query.filter_by(slug="technology").first()
        sports_cat = Category.query.filter_by(slug="sports").first()
        africa_cat = Category.query.filter_by(slug="africa").first()
        extras = [
            Article(
                title=f"Older Nigerian news dispatch {i}",
                slug=f"older-nigerian-news-dispatch-{i}",
                content_blocks=[{"type": "paragraph", "content": "Nigeria and Africa regional update."}],
                featured_image=f"https://cdn.example.com/n-{i}.jpg",
                status="published",
                published_at=now - timedelta(hours=32 + i),
                author_id=author.id,
                category_id=news_cat.id,
            )
            for i in range(1, 7)
        ] + [
            Article(
                title=f"Older Nigerian business dispatch {i}",
                slug=f"older-nigerian-biz-dispatch-{i}",
                content_blocks=[{"type": "paragraph", "content": "West Africa and Nigeria economic report."}],
                featured_image=f"https://cdn.example.com/b-{i}.jpg",
                status="published",
                published_at=now - timedelta(hours=34 + i),
                author_id=author.id,
                category_id=biz_cat.id,
            )
            for i in range(1, 7)
        ] + [
            Article(
                title=f"Technology desk dispatch {i}",
                slug=f"tech-desk-dispatch-{i}",
                content_blocks=[{"type": "paragraph", "content": "Tech report."}],
                featured_image=f"https://cdn.example.com/t-{i}.jpg",
                status="published",
                published_at=now - timedelta(hours=36 + i),
                author_id=author.id,
                category_id=tech_cat.id,
            )
            for i in range(1, 5)
        ] + [
            Article(
                title=f"Sports desk dispatch {i}",
                slug=f"sports-desk-dispatch-{i}",
                content_blocks=[{"type": "paragraph", "content": "Sports report."}],
                featured_image=f"https://cdn.example.com/s-{i}.jpg",
                status="published",
                published_at=now - timedelta(hours=40 + i),
                author_id=author.id,
                category_id=sports_cat.id,
            )
            for i in range(1, 5)
        ] + [
            Article(
                title="Kenyan parliamentary delegation visits Abuja for ECOWAS trade talks",
                slug="kenya-delegation-ecowas-trade-talks",
                subtitle="Pan-African lawmakers discuss regional customs integration.",
                content_blocks=[{"type": "paragraph", "content": "Officials from Kenya and Nigeria met in Abuja to accelerate AfCFTA trade."}],
                featured_image="https://cdn.example.com/africa-direct.jpg",
                status="published",
                published_at=now - timedelta(hours=30),
                author_id=author.id,
                category_id=africa_cat.id,
            ),
        ]
        for art in extras:
            art.update_searchable_text()
            db.session.add(art)
        db.session.commit()

    client = bbc_app.test_client()
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    africa_sec = re.search(r'<section[^>]*aria-label="Africa"[^>]*>(.*?)</section>', html, re.S)
    assert africa_sec, "Expected Africa desk section to render in feature_sections on homepage"
    africa_html = africa_sec.group(1)
    assert "Kenyan parliamentary delegation visits Abuja for ECOWAS trade talks" in africa_html
    # Must contain multiple populated article cards (topped up cleanly — never an empty white gap!)
    assert africa_html.count("<article") >= 2, "Africa homepage section must render >= 2 stories when topped up"


def test_seamless_invisible_infinite_scroll_across_all_public_listings(bbc_app):
    """Verify arrow pagination is gone and ?partial=1 JSON infinite scroll works on category, topic, search, and author pages."""
    from datetime import datetime, timedelta, timezone
    from app.extensions import db
    from app.models.article import Article
    from app.models.category import Category
    from app.models.user import User

    with bbc_app.app_context():
        author = User.query.first()
        author_id = author.id
        news_cat = Category.query.filter_by(slug="news").first()
        now = datetime.now(timezone.utc)
        # Ensure direct 'news' desk has > 14 stories so page 2 exists cleanly
        for i in range(1, 6):
            art = Article(
                title=f"Extra Nigerian breaking news dispatch {i}",
                slug=f"extra-nigerian-news-dispatch-{i}",
                subtitle="Latest news coverage across Nigeria.",
                content_blocks=[{"type": "paragraph", "content": f"Full Lagos and Abuja reporting for dispatch {i}."}],
                featured_image=f"https://cdn.example.com/news-extra-{i}.jpg",
                status="published",
                published_at=now - timedelta(hours=50 + i),
                author_id=author_id,
                category_id=news_cat.id,
            )
            art.update_searchable_text()
            db.session.add(art)
        db.session.commit()

    client = bbc_app.test_client()

    # 1. Category page (/category/news) has >14 articles -> sentinel present, NO arrow pagination
    r_cat = client.get("/category/news")
    assert r_cat.status_code == 200
    cat_html = r_cat.get_data(as_text=True)
    assert 'class="bbc-pagination"' not in cat_html
    assert "data-infinite-sentinel" in cat_html
    m_cat = re.search(r'data-next-url="([^"]+)"', cat_html)
    assert m_cat and "partial=1" in m_cat.group(1)

    r_cat_p2 = client.get(m_cat.group(1).replace("&amp;", "&"))
    assert r_cat_p2.status_code == 200
    cat_json = r_cat_p2.get_json()
    assert cat_json["count"] >= 1
    assert "bbc-feed-row" in cat_json["html"]
    assert "s-maxage=180" in r_cat_p2.headers.get("Vercel-CDN-Cache-Control", "")

    # 2. Topic page (/topic/nigerian-economy-cbn)
    r_top = client.get("/topic/nigerian-economy-cbn")
    assert r_top.status_code == 200
    top_html = r_top.get_data(as_text=True)
    assert 'class="bbc-pagination"' not in top_html
    assert "data-infinite-sentinel" in top_html
    m_top = re.search(r'data-next-url="([^"]+)"', top_html)
    assert m_top and "partial=1" in m_top.group(1)
    r_top_p2 = client.get(m_top.group(1).replace("&amp;", "&"))
    assert r_top_p2.status_code == 200
    assert r_top_p2.get_json()["count"] >= 1

    # 3. Search page (/search and /search?q=Nigeria)
    for search_url in ("/search", "/search?q=Nigeria"):
        r_sr = client.get(search_url)
        assert r_sr.status_code == 200
        sr_html = r_sr.get_data(as_text=True)
        assert 'class="bbc-sr-pagination"' not in sr_html
        assert "data-infinite-sentinel" in sr_html
        m_sr = re.search(r'data-next-url="([^"]+)"', sr_html)
        assert m_sr and "partial=1" in m_sr.group(1)
        r_sr_p2 = client.get(m_sr.group(1).replace("&amp;", "&"))
        assert r_sr_p2.status_code == 200
        sr_json = r_sr_p2.get_json()
        assert sr_json["count"] >= 1
        assert "bbc-sr-item" in sr_json["html"]

    # 4. Author page (/author/<id>)
    r_auth = client.get(f"/author/{author_id}")
    assert r_auth.status_code == 200
    auth_html = r_auth.get_data(as_text=True)
    assert 'class="bbc-pagination"' not in auth_html
    assert "data-infinite-sentinel" in auth_html
    m_auth = re.search(r'data-next-url="([^"]+)"', auth_html)
    assert m_auth and "partial=1" in m_auth.group(1)
    r_auth_p2 = client.get(m_auth.group(1).replace("&amp;", "&"))
    assert r_auth_p2.status_code == 200
    assert r_auth_p2.get_json()["count"] >= 1


def test_cdn_caching_headers_zero_anonymous_cookies_beacon_and_private_auth(bbc_app):
    """Verify anonymous public pages emit ZERO Set-Cookie/Vary:Cookie + CDN headers, while logged-in requests stay strictly private."""
    from app.models.article import Article
    from app.models.user import User

    with bbc_app.app_context():
        art = Article.query.filter_by(slug="cbn-naira-liquidity-rally").first()
        art_id = art.id
        admin_id = User.query.first().id

    # 1. Anonymous GETs across key public routes must be 100% CDN-cacheable (zero Set-Cookie, zero Vary: Cookie)
    anon = bbc_app.test_client()
    for path in ("/", "/category/news", "/search?q=Nigeria", "/article/cbn-naira-liquidity-rally"):
        resp = anon.get(path)
        assert resp.status_code == 200, f"{path} failed"
        assert "Set-Cookie" not in resp.headers, f"Anonymous {path} must not emit Set-Cookie"
        assert "cookie" not in resp.headers.get("Vary", "").lower(), f"Anonymous {path} must not emit Vary: Cookie"
        assert "s-maxage=" in resp.headers.get("Vercel-CDN-Cache-Control", ""), f"{path} missing Vercel-CDN-Cache-Control"
        assert "s-maxage=" in resp.headers.get("CDN-Cache-Control", ""), f"{path} missing CDN-Cache-Control"

    # 2. Async view beacon records cleanly and stays no-store
    r_beacon = anon.post(f"/api/articles/{art_id}/view", headers={"User-Agent": "Mozilla/5.0 RealReader"})
    assert r_beacon.status_code == 204
    assert "no-store" in r_beacon.headers.get("Cache-Control", "")

    # 3. Anonymous /api/auth/nav-state returns authenticated=False with no-store
    r_nav_anon = anon.get("/api/auth/nav-state")
    assert r_nav_anon.status_code == 200
    assert r_nav_anon.get_json() == {"authenticated": False}
    assert "no-store" in r_nav_anon.headers.get("Cache-Control", "")

    # 4. Authenticated user requests MUST NEVER be CDN-cached
    authed = bbc_app.test_client()
    with authed.session_transaction() as sess:
        sess["_user_id"] = str(admin_id)
        sess["_fresh"] = True

    r_priv = authed.get("/")
    assert r_priv.status_code == 200
    assert "no-store" in r_priv.headers.get("Cache-Control", "")
    assert r_priv.headers.get("Vercel-CDN-Cache-Control") == "no-store"

    r_nav_auth = authed.get(f"/api/auth/nav-state?article_id={art_id}")
    assert r_nav_auth.status_code == 200
    nav_payload = r_nav_auth.get_json()
    assert nav_payload["authenticated"] is True
    assert nav_payload["is_staff"] is True
    assert nav_payload["article"]["id"] == art_id
    assert "no-store" in r_nav_auth.headers.get("Cache-Control", "")


def test_six_polish_fixes_breaking_audio_darkmode_toggles_fonts_and_podcast(bbc_app, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from pathlib import Path
    from app.extensions import db
    from app.models.article import Article
    from app.models.setting import SiteSetting
    from app.models.user import User
    from app.utils import audio_narrator
    from app.utils.ttl_cache import ttl_invalidate

    with bbc_app.app_context():
        art = Article.query.filter_by(slug="cbn-naira-liquidity-rally").first()
        art.is_breaking = True
        art.breaking_until = datetime.now(timezone.utc) + timedelta(hours=6)
        db.session.commit()
        ttl_invalidate("breaking_strip")
        admin_id = User.query.filter_by(email="editor@psgglobalmedia.com.ng").first().id

    client = bbc_app.test_client()

    # 1. Sticky breaking news bar MUST sit inside <header class="bbc-header" id="psg-header"> (and NOT duplicated outside)
    r_home = client.get("/")
    assert r_home.status_code == 200
    home_html = r_home.get_data(as_text=True)
    header_start = home_html.index('<header class="bbc-header" id="psg-header"')
    header_end = home_html.index("</header>", header_start)
    header_slice = home_html[header_start:header_end]
    assert 'class="newsflash"' in header_slice, "Breaking news bar must live inside sticky <header class='bbc-header'>"
    assert home_html.count('class="newsflash"') == 1, "Breaking news bar must render exactly once"

    # 2. Audio card must NOT display 'AI presenters', 'Links open in a new tab', 'Two-host discussion', or .voice-credit
    r_art = client.get("/article/cbn-naira-liquidity-rally")
    assert r_art.status_code == 200
    art_html = r_art.get_data(as_text=True)
    for html in (home_html, art_html):
        assert "AI presenters" not in html
        assert "Links open in a new tab" not in html
        assert "Two-host discussion" not in html
        assert "voice-credit" not in html

    # 3. CSS checks: pulsing red breaking badge, glitch-free single-line breaking bar, dark-mode fixes, and A-/A/A+ font scales
    repo = Path(__file__).resolve().parents[1]
    reader_css = (repo / "app/static/css/reader.css").read_text(encoding="utf-8")
    assert "@keyframes breaking-blink" in reader_css
    assert ".flash-inner {display:flex;align-items:center;gap:10px;height:44px;min-height:44px;padding-block:0;overflow:hidden}" in reader_css
    assert "overflow:hidden;text-overflow:ellipsis;white-space:nowrap" in reader_css
    assert "html[data-theme=dark] .story-comment-form {background:transparent!important;border:0!important}" in reader_css
    assert "html[data-theme=dark] .story-comments :is(.story-comment-submit,.story-comment-register-btn) {background:#ffffff!important;color:#000000!important" in reader_css
    assert ".story-nav-link {padding:14px 16px;" in reader_css
    assert ".bbc-article[data-font-size=sm]" in reader_css and "font-size:15px!important" in reader_css
    assert ".bbc-article[data-font-size=md]" in reader_css and "font-size:18px!important" in reader_css
    assert ".bbc-article[data-font-size=lg]" in reader_css and "font-size:22px!important" in reader_css

    # 4. Article font-size script sets data-font-size on .bbc-article
    assert "articleEl.setAttribute('data-font-size', size)" in art_html

    # 5. Admin toggles for 'Advertise With PSG Global Media' & 'Follow PSG Global Media' cards
    assert 'class="atn-ads-banner"' in art_html
    assert 'class="atn-follow"' in art_html

    authed = bbc_app.test_client()
    with authed.session_transaction() as sess:
        sess["_user_id"] = str(admin_id)
        sess["_fresh"] = True

    r_settings = authed.get("/admin/settings")
    assert r_settings.status_code == 200
    settings_html = r_settings.get_data(as_text=True)
    assert 'name="show_article_advertise_card"' in settings_html
    assert 'name="show_article_follow_card"' in settings_html

    # Turn OFF Advertise card only -> Follow stays visible, Advertise disappears
    r_post = authed.post("/admin/settings", data={
        "site_name": "PSG Global Media",
        "enable_audio_briefing": "on",
        "enable_dark_mode": "on",
        "enable_comments": "on",
        "ads_enabled": "on",
        "show_article_follow_card": "on",
        "subscribe_popup_enabled": "on",
    }, follow_redirects=False)
    assert r_post.status_code in (302, 303)
    art_no_adv = client.get("/article/cbn-naira-liquidity-rally").get_data(as_text=True)
    assert 'class="atn-ads-banner"' not in art_no_adv
    assert 'class="atn-follow"' in art_no_adv

    # Turn OFF both cards -> entire .atn-engage wrapper disappears cleanly
    authed.post("/admin/settings", data={
        "site_name": "PSG Global Media",
        "enable_audio_briefing": "on",
        "enable_dark_mode": "on",
        "enable_comments": "on",
        "ads_enabled": "on",
        "subscribe_popup_enabled": "on",
    }, follow_redirects=False)
    art_neither = client.get("/article/cbn-naira-liquidity-rally").get_data(as_text=True)
    assert 'class="atn-ads-banner"' not in art_neither
    assert 'class="atn-follow"' not in art_neither
    assert 'class="atn-engage"' not in art_neither

    # Restore both ON
    with bbc_app.app_context():
        SiteSetting.set_many({"show_article_advertise_card": "1", "show_article_follow_card": "1"})

    # 6. Restored & broadcast-professional two-host podcast AI
    captured_prompts = []

    def fake_llm(sys_prompt, usr_prompt, duo, max_tokens=1500, max_turns=16):
        captured_prompts.append(sys_prompt)
        return []  # exercise fallback path as well!

    monkeypatch.setattr(audio_narrator, "_call_fast_podcast_llm", fake_llm)
    with bbc_app.app_context():
        art = Article.query.filter_by(slug="cbn-naira-liquidity-rally").first()
        duo = audio_narrator.PODCAST_DUOS["studio_hd"]
        single_turns = audio_narrator.generate_podcast_dialogue(art, duo, mode="full")
        roundup_turns = audio_narrator.generate_daily_roundup_dialogue([art], duo)

    assert len(captured_prompts) == 2
    assert "NATURAL PROFESSIONAL INTRODUCTION" in captured_prompts[0]
    assert "BBC Newscast" in captured_prompts[0]
    assert "WARM, POLISHED STUDIO OPENING" in captured_prompts[1]
    assert "No studio banter" not in captured_prompts[0]

    # Fallback must still sound like two realistic professional hosts introducing/addressing each other naturally!
    assert len(single_turns) >= 5
    first_two_single = f"{single_turns[0]['text']} {single_turns[1]['text']}"
    assert duo["A"]["name"] in first_two_single
    assert duo["B"]["name"] in first_two_single
    assert "Imole Media House" in " ".join(t["text"] for t in single_turns)
    assert single_turns[0]["speaker"] != single_turns[1]["speaker"]

    assert len(roundup_turns) >= 5
    first_two_roundup = f"{roundup_turns[0]['text']} {roundup_turns[1]['text']}"
    assert duo["A"]["name"] in first_two_roundup
    assert duo["B"]["name"] in first_two_roundup
    assert roundup_turns[0]["speaker"] != roundup_turns[1]["speaker"]

    # Cache keys use v15+ studio mastering namespace
    narrator_src = (repo / "app/utils/audio_narrator.py").read_text(encoding="utf-8")
    assert "podcast-v15|" in narrator_src
    assert "roundup-v15|" in narrator_src


def test_five_upgrades_breaking_pulse_fast_audio_and_desk_ai_corroboration(bbc_app, monkeypatch):
    from pathlib import Path
    from app.utils import ai_newsroom as ai
    from app.utils import audio_narrator

    repo = Path(__file__).resolve().parents[1]

    # 1. Breaking news smooth GPU vertical cross-slide transition + pulsing red badge
    reader_js = (repo / "app/static/js/reader.js").read_text(encoding="utf-8")
    assert "translate3d(0,-100%,0)" in reader_js
    assert "translate3d(0,100%,0)" in reader_js

    # 2. Instant 2-turn ?stage=intro progressive endpoint returns inline base64 MP3 with no-store & exact intro_duration_seconds
    synth_calls = []

    def fake_synth(turns, duo):
        synth_calls.append(len(turns))
        return b"ID3" + (b"\x00" * 6000), 24.5 if len(turns) <= 2 else 168.0

    monkeypatch.setattr(audio_narrator, "synthesize_podcast_mp3", fake_synth)
    monkeypatch.setattr(audio_narrator, "_call_fast_podcast_llm", lambda *a, **kw: [
        {"speaker": "A", "text": "And markets reacted quickly across Lagos and London trading desks."},
        {"speaker": "B", "text": "Analysts expect interbank rates to ease if inflows hold steady."},
        {"speaker": "A", "text": "We will track the official auction numbers later this week."},
        {"speaker": "B", "text": "Thanks for listening — visit the Audio section on PSG Global Media for more."},
        {"speaker": "A", "text": "Goodbye from the studio."},
        {"speaker": "B", "text": "Take care everyone."},
    ])

    client = bbc_app.test_client()
    r_intro = client.get("/api/audio/article/cbn-naira-liquidity-rally?stage=intro")
    assert r_intro.status_code == 200
    d_intro = r_intro.get_json()
    assert d_intro["ok"] is True
    assert d_intro["stage"] == "intro"
    assert d_intro["audio_url"].startswith("data:audio/mpeg;base64,")
    assert d_intro["intro_duration_seconds"] > 0
    assert "no-store" in r_intro.headers.get("Cache-Control", "")
    assert r_intro.headers.get("Vercel-CDN-Cache-Control") == "no-store"
    assert synth_calls == [2]

    # Now full episode synthesizes seamlessly continuing from Turn 1 -> Turn 2 and caches!
    r_full = client.get("/api/audio/article/cbn-naira-liquidity-rally")
    assert r_full.status_code == 200
    d_full = r_full.get_json()
    assert d_full["ok"] is True
    assert d_full["stage"] == "full"
    assert d_full["intro_duration_seconds"] > 0

    # Once cached, ?stage=intro returns stage='full' directly without re-synthesizing an intro clip!
    r_intro_cached = client.get("/api/audio/article/cbn-naira-liquidity-rally?stage=intro")
    assert r_intro_cached.status_code == 200
    assert r_intro_cached.get_json()["stage"] == "full"
    assert r_intro_cached.get_json()["cached"] is True

    # Roundup ?stage=intro also returns sub-3s inline base64 MP3!
    r_ru_intro = client.get("/api/audio/roundup?stage=intro")
    assert r_ru_intro.status_code == 200
    d_ru_intro = r_ru_intro.get_json()
    assert d_ru_intro["stage"] == "intro"
    assert d_ru_intro["audio_url"].startswith("data:audio/mpeg;base64,")

    # 3. Desk AI multi-source corroboration enriches thin video/wire reports AND recovers peer photos
    monkeypatch.setattr(ai, "_discover_corroborating_reports", lambda title, url, max_items=3: [
        {"title": "Surat furniture factory fire kills nine workers in India", "url": "https://peer-outlet.in/surat-fire", "source_name": "National Herald"}
    ])
    orig_extract = ai.extract_story_details

    def fake_peer_extract(article_url, **kw):
        if "peer-outlet.in" in article_url:
            return {
                "title": "Surat furniture factory fire kills nine workers in India",
                "url": article_url,
                "text": " ".join(["Nine workers died from smoke inhalation after a fire tore through a four-storey furniture warehouse in Surat's Ichchhapor area while eleven others were injured and rushed to hospital."] * 8),
                "source_kind": "article",
                "quote_evidence": ["Fire officials said the blaze broke out around 2am."],
                "image_url": "https://peer-outlet.in/photos/surat-factory-fire.jpg",
                "hero_candidates": ["https://peer-outlet.in/photos/surat-factory-fire.jpg"],
                "extra_images": [],
                "video_url": "",
                "hero_credit_map": {},
                "corroborated_by": [],
            }
        return orig_extract(article_url, **kw)

    monkeypatch.setattr(ai, "extract_story_details", fake_peer_extract)
    thin_details = {
        "title": "Fire kills furniture factory workers in India",
        "url": "https://www.aljazeera.com/video/newsfeed/2026/12/20/fire-kills-furniture-factory-workers-in-india",
        "text": "A fire at a furniture factory in India has killed at least nine workers.",
        "source_kind": "article",
        "quote_evidence": [],
        "image_url": "",
        "hero_candidates": [],
        "extra_images": [],
        "video_url": "https://www.youtube.com/embed/abc123",
        "hero_credit_map": {},
        "corroborated_by": [],
    }
    enriched = ai.enrich_story_with_corroboration(thin_details, min_words=240, require_image=True)
    assert len(enriched["text"].split()) >= 200
    assert "National Herald" in enriched["corroborated_by"]
    assert "https://peer-outlet.in/photos/surat-factory-fire.jpg" in enriched["hero_candidates"]
    assert enriched["hero_credit_map"]["https://peer-outlet.in/photos/surat-factory-fire.jpg"] == "National Herald"

    # 4. 3-tier hero photo recovery falls back to Wikimedia editorial photography when primary photos fail logo check
    monkeypatch.setattr(ai, "_discover_corroborating_reports", lambda *a, **kw: [])
    monkeypatch.setattr(ai, "_find_wikimedia_editorial_photo_candidates", lambda **kw: [
        "https://upload.wikimedia.org/wikipedia/commons/test/nigerian-army-editorial.jpg"
    ])
    monkeypatch.setattr(ai, "_mirror_image_to_r2", lambda url, *a, **kw: (
        "https://cdn.r2.dev/ai-news/recovered-army.webp" if "wikimedia.org" in url else ""
    ))
    logo_only_details = {
        "title": "Nigerian military deploys maximum security for Christmas",
        "url": "https://www.thisdaylive.com/2026/12/20/military-security/",
        "text": "Defence Headquarters announced nationwide festive security deployments.",
        "image_url": "https://global.ariseplay.com/amg/www.thisdaylive.com/uploads/bad-thumb-150x150.jpg",
        "hero_candidates": ["https://global.ariseplay.com/amg/www.thisdaylive.com/uploads/bad-thumb-150x150.jpg"],
        "extra_images": [],
        "hero_credit_map": {},
    }
    hero_url, chosen_src = ai._resolve_and_mirror_hero_image(
        logo_only_details, logo_only_details["title"], mirror_r2=True, category_slug="security"
    )
    assert hero_url == "https://cdn.r2.dev/ai-news/recovered-army.webp"
    assert logo_only_details["hero_credit_map"][chosen_src] == "Wikimedia Commons"


def test_four_upgrades_admin_cleanup_scroll_top_dark_divider_and_studio_podcast_v11(bbc_app):
    from pathlib import Path
    from types import SimpleNamespace
    from app.models.user import User
    from app.utils import audio_narrator

    repo = Path(__file__).resolve().parents[1]
    client = bbc_app.test_client()

    # 1. Homepage restores Back-to-Top button and dark mode breaking news divider exists in reader.css
    home_html = client.get("/").get_data(as_text=True)
    assert 'id="psg-scroll-top"' in home_html
    assert 'class="bbc-scroll-top"' in home_html

    reader_css = (repo / "app/static/css/reader.css").read_text(encoding="utf-8")
    assert "html[data-theme=dark] .newsflash" in reader_css
    assert "border-bottom:" in reader_css

    # 2. Admin sidebar removes 'Find a tool' search box AND live website link completely
    with bbc_app.app_context():
        admin_user = User.query.filter_by(email="editor@psgglobalmedia.com.ng").first()
        admin_id = admin_user.id
    with client.session_transaction() as sess:
        sess["_user_id"] = str(admin_id)
        sess["_fresh"] = True

    dash_html = client.get("/admin/dashboard").get_data(as_text=True)
    assert 'id="studio-filter"' not in dash_html
    assert 'placeholder="Find a tool"' not in dash_html
    assert 'class="nr-live-link"' not in dash_html

    studio_js = (repo / "app/static/js/studio.js").read_text(encoding="utf-8")
    assert "studio-filter" not in studio_js

    # 3. Expressive Maya HD & Liam (Andrew HD) micro-prosody + clause splitting + CBR breath-gap frames
    laugh_rate, laugh_pitch = audio_narrator._expressive_prosody("Haha, honestly, you can't make this up!", is_maya=True)
    sigh_rate, sigh_pitch = audio_narrator._expressive_prosody("Whew... that's heavy to hear.", is_maya=True)
    assert laugh_rate == "+2%" and laugh_pitch == "+2Hz"
    assert sigh_rate == "-3%" and sigh_pitch == "-2Hz"
    liam_laugh_r, liam_laugh_p = audio_narrator._expressive_prosody("Haha, fair point!", is_maya=False)
    assert liam_laugh_r == "+0%" and liam_laugh_p == "+1Hz"

    clauses = audio_narrator._split_expressive_clauses(
        "Haha, honestly, you can't script this! The central bank published its quarterly breakdown on Monday morning.",
        "+0%", "+0Hz", is_maya=True,
    )
    assert len(clauses) == 2
    assert clauses[0][1] == "+2%" and clauses[1][1] == "+0%"

    assert len(audio_narrator._SILENT_MPEG2_FRAME) == 144
    assert len(audio_narrator._breath_gap_frames("Whew... tragic.", "Right.")) == 144 * 11
    assert len(audio_narrator._breath_gap_frames("Here is the report.", "Wait, seriously?")) == 144 * 3
    assert len(audio_narrator._breath_gap_frames("Here is the report.", "The ministry confirmed full nationwide figures will arrive next week after the cabinet session.")) == 144 * 6

    # 4. Temporary /audio/voices audition page & endpoints completely removed (404)
    assert client.get("/audio/voices").status_code == 404
    assert client.get("/api/audio/audition/maya").status_code == 404
    assert client.post("/admin/podcast-voice", json={"voice_id": "en-GB-RyanNeural"}).status_code == 404
    assert not (repo / "app/templates/audio_voices.html").exists()

    settings_html = client.get("/admin/settings").get_data(as_text=True)
    assert "/audio/voices" not in settings_html
    assert "podcast_male_voice" not in settings_html

    # 5. Permanently locked to Maya HD + Andrew HD (Liam)
    with bbc_app.app_context():
        duo = audio_narrator.select_podcast_duo()
        assert duo["A"]["voice"] == "en-US-AvaMultilingualNeural"
        assert duo["B"]["voice"] == "en-US-AndrewMultilingualNeural"
        assert duo["hosts_label"] == "Maya & Liam"
        assert duo["id"] == "maya-liam-hd"

    # 6. Varied non-repetitive cold-open intros across stories & desks (alternating Maya & Liam)
    samples = [
        SimpleNamespace(id=101, title="Factory fire kills nine workers in Gujarat", subtitle="", ai_summary="", is_breaking=False, category=SimpleNamespace(name="World")),
        SimpleNamespace(id=102, title="Central bank lifts naira liquidity window", subtitle="", ai_summary="", is_breaking=False, category=SimpleNamespace(name="Business")),
        SimpleNamespace(id=103, title="Super Eagles clinch dramatic late winner", subtitle="", ai_summary="", is_breaking=False, category=SimpleNamespace(name="Sport")),
        SimpleNamespace(id=104, title="New quantum chip cuts energy usage in half", subtitle="", ai_summary="", is_breaking=False, category=SimpleNamespace(name="Technology")),
        SimpleNamespace(id=105, title="Cabinet approves emergency rail corridor", subtitle="", ai_summary="", is_breaking=True, category=SimpleNamespace(name="Politics")),
        SimpleNamespace(id=106, title="Afrobeats festival draws record Lagos crowd", subtitle="", ai_summary="", is_breaking=False, category=SimpleNamespace(name="Culture")),
        SimpleNamespace(id=107, title="West African ministers review trade tariffs", subtitle="", ai_summary="", is_breaking=False, category=SimpleNamespace(name="Africa")),
        SimpleNamespace(id=108, title="Senate debates national grid overhaul bill", subtitle="", ai_summary="", is_breaking=False, category=SimpleNamespace(name="Politics")),
    ]
    openings = [audio_narrator.build_article_opening_turn(s, duo) for s in samples]
    open_prefixes = {o["text"].split(".")[0] for o in openings}
    open_speakers = {o["speaker"] for o in openings}
    assert len(open_prefixes) >= 6
    assert open_speakers == {"A", "B"}

    # 7. Player.js implements instant RAM Blob seeking, pre-warmed introCache, separated playOpGen & seamless handoff
    player_js = (repo / "app/static/js/player.js").read_text(encoding="utf-8")
    assert "hydrateBlobUrl" in player_js
    assert "introCache" in player_js
    assert "prewarmUncached" in player_js
    assert "transitionIntroToFull" in player_js
    assert "seekToSeconds" in player_js
    assert "playOpGen" in player_js
    assert "if (!audio.getAttribute('src')) return;" in player_js

    # 8. 2-turn opening exchange alternates both hosts cleanly for a long zero-break runway
    ex = audio_narrator.build_article_opening_exchange(samples[1], duo)
    assert len(ex) == 2 and ex[0]["speaker"] != ex[1]["speaker"]


def test_image_logo_redactor_engine_and_admin_studio(bbc_app):
    """Verify pure-Pillow logo removal/blur/cover/PSG badge engine, conservative corner detector, SSRF guard, and Admin Redaction Studio routes."""
    import io
    import os
    import random
    from PIL import Image, ImageDraw
    from app.extensions import db
    from app.models.article import Article
    from app.models.media import Media
    from app.models.user import User
    from app.utils.image_redactor import auto_clean_corner_logos, redact_image_regions

    # Build a synthetic editorial gradient photo (800x450)
    base = Image.new("RGB", (800, 450))
    px = base.load()
    for y in range(450):
        for x in range(800):
            px[x, y] = (int(60 + 80 * x / 800), int(100 + 70 * y / 450), int(150 + 50 * (1 - y / 450)))

    def _to_jpg(im):
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=92)
        return buf.getvalue()

    # 1. Clean photo + noisy texture + skin-tone corner MUST NOT false-positive
    clean_bytes = _to_jpg(base)
    out_clean, det_clean = auto_clean_corner_logos(clean_bytes)
    assert det_clean == [] and out_clean == clean_bytes

    rng = random.Random(7)
    busy = Image.new("RGB", (800, 450))
    bpx = busy.load()
    for y in range(450):
        for x in range(800):
            bpx[x, y] = (rng.randint(35, 145), rng.randint(55, 165), rng.randint(35, 125))
    _, det_busy = auto_clean_corner_logos(_to_jpg(busy))
    assert det_busy == []

    face_corner = base.copy()
    ImageDraw.Draw(face_corner).ellipse([690, 6, 786, 90], fill=(215, 160, 125))
    _, det_face = auto_clean_corner_logos(_to_jpg(face_corner))
    assert det_face == []

    # 2. Rival red corner bug top-right -> auto-detected & cleanly blended away
    dirty_red = base.copy()
    dr = ImageDraw.Draw(dirty_red)
    dr.rectangle([710, 14, 786, 50], fill=(210, 20, 20))
    dr.text((722, 24), "CNN LIVE", fill=(255, 255, 255))
    dirty_bytes = _to_jpg(dirty_red)

    cleaned_bytes, det_red = auto_clean_corner_logos(dirty_bytes)
    assert len(det_red) == 1 and det_red[0]["corner"] == "top_right"
    cleaned_im = Image.open(io.BytesIO(cleaned_bytes)).convert("RGB")
    r_after, _, b_after = cleaned_im.getpixel((745, 32))
    assert r_after < 175 and b_after > 140, f"Expected red logo blended into sky, got {cleaned_im.getpixel((745, 32))}"
    # Center pixel outside logo box stays intact
    assert abs(base.getpixel((400, 225))[0] - cleaned_im.getpixel((400, 225))[0]) < 6

    # 3. All 4 explicit redaction modes modify target box while keeping center intact
    box = {"x": 0.87, "y": 0.02, "w": 0.12, "h": 0.11}
    for mode, extra in (
        ("inpaint", {}),
        ("blur", {}),
        ("cover", {"color": "#0D0E10"}),
        ("psg_badge", {"label": "NEWS"}),
    ):
        res_bytes = redact_image_regions(dirty_bytes, [{**box, "mode": mode, **extra}])
        res_im = Image.open(io.BytesIO(res_bytes)).convert("RGB")
        assert res_im.size == (800, 450)
        # Center untouched
        assert abs(base.getpixel((400, 225))[0] - res_im.getpixel((400, 225))[0]) < 6
        if mode == "cover":
            assert res_im.getpixel((745, 32))[0] < 30
        elif mode == "inpaint":
            assert res_im.getpixel((745, 32))[2] > 140

    # 4. Seed local upload file + Media + Article referencing it
    with bbc_app.app_context():
        os.makedirs(bbc_app.config["UPLOAD_FOLDER"], exist_ok=True)
        local_rel = "news/2026/12/rival-logo-test.jpg"
        local_abs = os.path.join(bbc_app.config["UPLOAD_FOLDER"], local_rel)
        os.makedirs(os.path.dirname(local_abs), exist_ok=True)
        with open(local_abs, "wb") as fh:
            fh.write(dirty_bytes)
        local_url = f"/uploads/{local_rel}"

        admin = User.query.filter_by(email="editor@psgglobalmedia.com.ng").first()
        admin_id = admin.id
        media = Media(
            filename=local_url,
            original_filename="rival-logo-test.jpg",
            mime_type="image/jpeg",
            file_size=len(dirty_bytes),
            width=800,
            height=450,
            uploaded_by_id=admin_id,
        )
        db.session.add(media)
        art = Article.query.filter_by(slug="cbn-naira-liquidity-rally").first()
        art.featured_image = local_url
        art.content_blocks = [
            {"type": "paragraph", "content": "Opening paragraph for redaction test."},
            {"type": "image", "url": local_url, "alt": "Inline test", "credit": "Reuters"},
        ]
        db.session.commit()
        media_id = media.id
        art_id = art.id

    # 5. Unauthenticated calls are blocked/redirected
    anon = bbc_app.test_client()
    assert anon.post("/admin/media/redact", json={"image_url": local_url, "regions": [{**box, "mode": "inpaint"}]}).status_code in (302, 401, 403)
    assert anon.get(f"/admin/media/proxy-image?url={local_url}").status_code in (302, 401, 403)

    # Authenticated admin client
    client = bbc_app.test_client()
    with client.session_transaction() as sess:
        sess["_user_id"] = str(admin_id)
        sess["_fresh"] = True

    # 6. SSRF & path-traversal defenses strictly reject private/metadata/traversal targets
    for bad_url in (
        "http://127.0.0.1/secret.png",
        "http://169.254.169.254/latest/meta-data/",
        "http://localhost:8000/img.jpg",
        "file:///etc/passwd",
        "/uploads/../../etc/passwd",
    ):
        assert client.get(f"/admin/media/proxy-image?url={bad_url}").status_code == 400
        assert client.post("/admin/media/detect-logos", json={"image_url": bad_url}).status_code == 400
        assert client.post(
            "/admin/media/redact",
            json={"image_url": bad_url, "regions": [{**box, "mode": "inpaint"}]},
        ).status_code == 400

    # 7. Valid proxy, auto-detect, and redact + article swap end-to-end
    r_proxy = client.get(f"/admin/media/proxy-image?url={local_url}")
    assert r_proxy.status_code == 200
    assert r_proxy.mimetype == "image/jpeg"

    r_det = client.post("/admin/media/detect-logos", json={"image_url": local_url})
    assert r_det.status_code == 200
    det_json = r_det.get_json()
    assert det_json["success"] is True and len(det_json["regions"]) == 1

    r_red = client.post(
        "/admin/media/redact",
        json={
            "image_url": local_url,
            "regions": [{**box, "mode": "psg_badge"}],
            "replace_media_id": media_id,
            "replace_across_articles": True,
        },
    )
    assert r_red.status_code == 200
    red_json = r_red.get_json()
    assert red_json["success"] is True
    new_url = red_json["url"]
    assert new_url != local_url and new_url.endswith(".webp")
    assert red_json["articles_updated"] >= 1

    with bbc_app.app_context():
        updated_art = db.session.get(Article, art_id)
        updated_media = db.session.get(Media, media_id)
        assert updated_art.featured_image == new_url
        assert any(b.get("type") == "image" and b.get("url") == new_url for b in updated_art.content_blocks)
        assert updated_media.filename == new_url

    # 8. Editor and Media Library pages expose the Redaction Studio UI & triggers
    ed_html = client.get(f"/admin/articles/{art_id}/edit").get_data(as_text=True)
    assert 'id="image-redactor-modal"' in ed_html
    assert "Remove Logo / Redact" in ed_html
    media_html = client.get("/admin/media").get_data(as_text=True)
    assert 'id="image-redactor-modal"' in media_html
    assert "Clean Logo" in media_html


def test_ai_photo_and_video_credit_admin_toggles(bbc_app):
    """Verify Admin Settings & AI Desk toggles control photo credits, video credits, and auto corner-logo cleanup end-to-end."""
    from app.extensions import db
    from app.models.article import Article
    from app.models.category import Category
    from app.models.setting import SiteSetting
    from app.models.user import User
    from app.utils.ai_newsroom import _persist_generated_story

    with bbc_app.app_context():
        admin = User.query.filter_by(email="editor@psgglobalmedia.com.ng").first()
        admin_id = admin.id
        art = Article.query.filter_by(slug="cbn-naira-liquidity-rally").first()
        art.featured_image = "https://cdn.example.com/hero-credit-test.webp"
        art.featured_image_caption = "Central Bank headquarters in Abuja"
        art.featured_image_credit = "BBC News"
        art.content_blocks = [
            {"type": "paragraph", "content": "Markets opened higher across Lagos on Tuesday."},
            {"type": "video", "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "caption": "Video report via BBC News"},
            {"type": "video", "url": "https://www.youtube.com/watch?v=abc12345678", "caption": "Governor addresses press conference in Abuja"},
            {"type": "image", "url": "https://cdn.example.com/inline-1.webp", "alt": "Trading floor", "credit": "Reuters", "caption": "Lagos trading floor"},
        ]
        db.session.commit()

    authed = bbc_app.test_client()
    with authed.session_transaction() as sess:
        sess["_user_id"] = str(admin_id)
        sess["_fresh"] = True

    # 1. Settings & AI Desk both display all 3 switches
    for admin_path in ("/admin/settings", "/admin/ai-newsroom"):
        html = authed.get(admin_path).get_data(as_text=True)
        assert 'name="ai_auto_clean_image_logos"' in html
        assert 'name="ai_add_photo_credit"' in html
        assert 'name="ai_add_video_credit"' in html

    # 2. Default ON -> photo credit, inline credit pill, and video report credit all render
    pub = bbc_app.test_client()
    html_on = pub.get("/article/cbn-naira-liquidity-rally").get_data(as_text=True)
    assert "Photo via" in html_on and "BBC News" in html_on
    assert '<span class="bbc-credit-pill">Reuters</span>' in html_on
    assert "Video report via BBC News" in html_on
    assert "Governor addresses press conference in Abuja" in html_on

    # 3. Turn OFF photo credit ONLY -> photo credits disappear, video credit & editorial captions remain!
    r_p1 = authed.post(
        "/admin/settings",
        data={
            "site_name": "PSG Global Media",
            "enable_audio_briefing": "on",
            "enable_dark_mode": "on",
            "enable_comments": "on",
            "ads_enabled": "on",
            "show_article_advertise_card": "on",
            "show_article_follow_card": "on",
            "subscribe_popup_enabled": "on",
            "ai_auto_clean_image_logos": "on",
            "ai_add_video_credit": "on",
        },
        follow_redirects=False,
    )
    assert r_p1.status_code in (302, 303)
    html_no_photo = pub.get("/article/cbn-naira-liquidity-rally").get_data(as_text=True)
    assert "bbc-photo-credit" not in html_no_photo
    assert "bbc-credit-pill" not in html_no_photo
    assert "Central Bank headquarters in Abuja" in html_no_photo
    assert "Lagos trading floor" in html_no_photo
    assert "Video report via BBC News" in html_no_photo

    # 4. Turn OFF video credit too -> auto video credit disappears, editorial video caption stays!
    r_p2 = authed.post(
        "/admin/settings",
        data={
            "site_name": "PSG Global Media",
            "enable_audio_briefing": "on",
            "enable_dark_mode": "on",
            "enable_comments": "on",
            "ads_enabled": "on",
            "show_article_advertise_card": "on",
            "show_article_follow_card": "on",
            "subscribe_popup_enabled": "on",
            "ai_auto_clean_image_logos": "on",
        },
        follow_redirects=False,
    )
    assert r_p2.status_code in (302, 303)
    html_neither = pub.get("/article/cbn-naira-liquidity-rally").get_data(as_text=True)
    assert "bbc-photo-credit" not in html_neither
    assert "bbc-credit-pill" not in html_neither
    assert "Video report via BBC News" not in html_neither
    assert "Governor addresses press conference in Abuja" in html_neither

    # 5. Desk AI article creation respects OFF vs ON settings at write-time
    with bbc_app.app_context():
        author = db.session.get(User, admin_id)
        cats = Category.query.all()
        cat_map = {c.slug: c for c in cats}
        base_doc = {
            "title": "Abuja energy summit agrees new solar grid targets",
            "subtitle": "Regional ministers announce fresh clean-power financing.",
            "category_slug": "news",
            "content_type": "news",
            "importance_score": 60,
            "placement": "standard",
            "summary": "Ministers agreed new clean-power targets at the Abuja summit.",
            "bullets": ["New solar capacity targets set.", "Regional grid funding pledged."],
            "blocks": [
                {"type": "paragraph", "content": "Energy ministers from across West Africa met in Abuja on Thursday to sign a new regional solar grid expansion pact aimed at stabilizing electricity supply."},
                {"type": "paragraph", "content": "Officials said the agreement unlocks concessional infrastructure funding for utility-scale solar farms and transmission upgrades over the next four years."},
                {"type": "paragraph", "content": "Power ministry spokespeople noted that private developers will co-invest alongside multilateral lenders under standardized tariff frameworks."},
                {"type": "paragraph", "content": "Industry analysts welcomed the coordination, emphasizing that grid reliability remains essential for industrial growth and lower business costs."},
            ],
        }
        details = {
            "title": base_doc["title"],
            "url": "https://example.com/energy-summit",
            "video_url": "https://www.youtube.com/watch?v=99988877766",
            "paragraphs": [b["content"] for b in base_doc["blocks"]],
        }
        extras = [{"url": "https://cdn.example.com/solar-inline.webp", "alt": "Solar array", "caption": "Utility solar array"}]

        settings_off = SiteSetting.get_all()
        settings_off["ai_include_video"] = "1"
        settings_off["ai_add_photo_credit"] = "0"
        settings_off["ai_add_video_credit"] = "0"
        res_off = _persist_generated_story(
            details=dict(details),
            ai_doc=dict(base_doc),
            used_model="test-model",
            source_name="Reuters",
            fallback_cat_slug="news",
            settings=settings_off,
            author_user=author,
            cat_map=cat_map,
            cats=cats,
            publish_mode="auto",
            hero_img_override="https://cdn.example.com/solar-hero.webp",
            extra_images_override=extras,
            trusted_polish=True,
            site_ctx={},
        )
        art_off = db.session.get(Article, res_off["id"])
        assert art_off.featured_image_credit is None
        vid_blk_off = next(b for b in art_off.content_blocks if b.get("type") == "video")
        img_blk_off = next(b for b in art_off.content_blocks if b.get("type") == "image")
        assert vid_blk_off["caption"] == ""
        assert img_blk_off["credit"] == ""

        settings_on = SiteSetting.get_all()
        settings_on["ai_include_video"] = "1"
        settings_on["ai_add_photo_credit"] = "1"
        settings_on["ai_add_video_credit"] = "1"
        doc_on = dict(base_doc, title="Abuja energy summit expands West Africa power corridor")
        res_on = _persist_generated_story(
            details=dict(details, url="https://example.com/energy-summit-2"),
            ai_doc=doc_on,
            used_model="test-model",
            source_name="Reuters",
            fallback_cat_slug="news",
            settings=settings_on,
            author_user=author,
            cat_map=cat_map,
            cats=cats,
            publish_mode="auto",
            hero_img_override="https://cdn.example.com/solar-hero-2.webp",
            extra_images_override=extras,
            trusted_polish=True,
            site_ctx={},
        )
        art_on = db.session.get(Article, res_on["id"])
        assert art_on.featured_image_credit == "Reuters"
        vid_blk_on = next(b for b in art_on.content_blocks if b.get("type") == "video")
        img_blk_on = next(b for b in art_on.content_blocks if b.get("type") == "image")
        assert vid_blk_on["caption"] == "Video report via Reuters"
        assert img_blk_on["credit"] == "Reuters"


def test_video_playability_prepublish_gate_and_podcast_v13_stereo_mastering(bbc_app, monkeypatch):
    """Verify broken Akamai HLS/sidebar video bug is fixed, pre-publish AI verification holds bad stories, and Podcast v13 masters true stereo audio."""
    import array
    import io
    import json
    import math
    import urllib.request
    import lameenc
    import miniaudio
    from app.utils import ai_newsroom, audio_narrator
    from app.utils.story_quality import public_story_blocks

    # 1. Exact Frankie Valli DW.com regression: sidebar Akamai .mp4.csmil/master.m3u8 MUST NEVER be extracted!
    dw_html = """
    <html><head><title>Frankie Valli dies at 92</title></head>
    <body>
      <article><p>Frankie Valli, lead singer of the Four Seasons, died at 92.</p></article>
      <script>
        window.__DATA__ = {"topVideos":[{"src":"https://hlsvod.dw.com/i/vps/webvideos/ENG/2026/DWVG/DWVGENG261220_BangladeshProtestDirty_02SMV_,AVC_270x480,AVC_1080x1920,.mp4.csmil/master.m3u8"}]};
      </script>
    </body></html>
    """
    assert ai_newsroom._extract_editorial_video(
        dw_html,
        "<article><p>Frankie Valli, lead singer of the Four Seasons, died at 92.</p></article>",
        "https://www.dw.com/en/frankie-valli-dies-at-92/a-80268729",
        article_title="Frankie Valli, lead singer of the Four Seasons, dies at 92",
    ) == ""

    # 2. _verify_playable_editorial_video rejects broken HLS/csmil, HTTP 503, fake HTML MP4, and unrelated YouTube promos!
    bad_csmil = "https://hlsvod.dw.com/i/vps/webvideos/ENG/2026/DWVG/DWVGENG261220_BangladeshProtestDirty_02SMV_,AVC_270x480,.mp4"
    ok_csmil, _ = ai_newsroom._verify_playable_editorial_video(bad_csmil, check_network=True)
    assert ok_csmil is False

    class _FakeResp:
        def __init__(self, status=200, headers=None, payload=b""):
            self.status = status
            self.headers = headers or {}
            self._payload = payload

        def read(self, n=-1):
            return self._payload[:n] if n > 0 else self._payload

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(req, timeout=7):
        u = req.full_url if hasattr(req, "full_url") else str(req)
        if "oembed" in u and "PROMO123456" in u:
            return _FakeResp(200, {"Content-Type": "application/json"}, json.dumps({"title": "Back to School, Back to Business A Fresh Start"}).encode())
        if "oembed" in u and "GOOD1234567" in u:
            return _FakeResp(200, {"Content-Type": "application/json"}, json.dumps({"title": "Frankie Valli Four Seasons career retrospective"}).encode())
        if "html-error.mp4" in u:
            return _FakeResp(200, {"Content-Type": "text/html"}, b"<html>503 Service Unavailable</html>")
        if "valid-video.mp4" in u:
            return _FakeResp(206, {"Content-Type": "video/mp4", "Content-Range": "bytes 0-2047/2500000"}, b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x00" * 64)
        raise urllib.error.HTTPError(u, 503, "Service Unavailable", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    assert ai_newsroom._verify_playable_editorial_video(
        "https://www.youtube.com/embed/PROMO123456",
        article_title="Oyo governorship debate highlights",
        check_network=True,
    )[0] is False
    assert ai_newsroom._verify_playable_editorial_video(
        "https://www.youtube.com/embed/GOOD1234567",
        article_title="Frankie Valli lead singer of the Four Seasons dies at 92",
        check_network=True,
    )[0] is True
    assert ai_newsroom._verify_playable_editorial_video("https://cdn.example.com/html-error.mp4", check_network=True)[0] is False
    assert ai_newsroom._verify_playable_editorial_video("https://cdn.example.com/dead-503.mp4", check_network=True)[0] is False
    assert ai_newsroom._verify_playable_editorial_video("https://cdn.example.com/valid-video.mp4", check_network=True)[0] is True

    # 3. Pre-publish verification gate strips unplayable video AND holds ungrounded/mismatched stories as draft!
    good_source = (
        "Frankie Valli, lead singer of the Four Seasons, died at his home at age 92 after decades on stage. "
        "His family announced the passing on Sunday following an earlier hospital stay this month. "
        "Hits including Sherry, Big Girls Don't Cry, and Can't Take My Eyes Off You defined generations of pop music. "
        "Tributes poured in from musicians, broadcasters, and Broadway producers celebrating Jersey Boys worldwide."
    )
    verified_res = ai_newsroom._verify_story_before_publish(
        headline="Frankie Valli, lead singer of the Four Seasons, dies at 92",
        subtitle="The iconic falsetto vocalist died peacefully at home at age 92.",
        blocks=[
            {"type": "paragraph", "content": "Frankie Valli, lead singer of the Four Seasons, has died peacefully at his home at the age of 92, his family confirmed on Sunday following a hospital stay earlier this month."},
            {"type": "video", "url": bad_csmil, "caption": "Video report via DW"},
            {"type": "paragraph", "content": "Across more than six decades of chart-topping music, hits like Sherry, Big Girls Don't Cry, and Can't Take My Eyes Off You cemented his voice in pop history and inspired the Broadway hit Jersey Boys."},
            {"type": "paragraph", "content": "Tributes have poured in from fellow musicians, broadcasters, and fans around the world praising his remarkable vocal range and enduring stage career well into his eighties."},
        ],
        hero_img="https://cdn.example.com/valli.webp",
        details={"text": good_source},
        glance={"summary": "Frankie Valli died at 92.", "bullets": ["Died at home.", "Led the Four Seasons."]},
        check_media_network=True,
    )
    assert verified_res["approved"] is True
    assert verified_res["video_verified"] is False
    assert all(b.get("type") != "video" for b in verified_res["blocks"])

    # Headline-to-body mismatch / hallucination MUST NOT be approved for auto-publish
    mismatched_res = ai_newsroom._verify_story_before_publish(
        headline="Central Bank raises benchmark interest rates sharply in Abuja",
        subtitle="Monetary policy committee reacts to inflation.",
        blocks=[
            {"type": "paragraph", "content": "Spacecraft engineers in Houston calibrated solar panels ahead of an orbital maneuver planned for late November near Jupiter's icy moons with international telescope arrays tracking telemetry."},
            {"type": "paragraph", "content": "Astronomers noted the probe's infrared spectrometer collected clear atmospheric readings across multiple orbits while mission controllers verified thermal shielding and antenna alignment."},
            {"type": "paragraph", "content": "Researchers expect preliminary planetary science publications to appear next spring once deep-space communication links finish transmitting compressed imaging archives back to Earth."},
        ],
        hero_img="https://cdn.example.com/hero.webp",
        details={"text": good_source},
        glance={"summary": "", "bullets": []},
        check_media_network=False,
    )
    assert mismatched_res["approved"] is False
    assert len(mismatched_res["hold_reasons"]) >= 1

    # 4. public_story_blocks filters dead .csmil & empty legacy video blocks
    filtered = list(public_story_blocks([
        {"type": "paragraph", "content": "Clean paragraph."},
        {"type": "video", "url": bad_csmil, "caption": ""},
        {"type": "video", "url": "", "caption": ""},
        {"type": "video", "url": "https://www.youtube.com/embed/GOOD1234567", "caption": ""},
    ]))
    vid_urls = [b["url"] for b in filtered if b.get("type") == "video"]
    assert vid_urls == ["https://www.youtube.com/embed/GOOD1234567"]

    # 5. Podcast v13 spoken headline conversion + true stereo studio mastering (panning + overlap + room tone + back-channel)
    assert "has passed away at 92" in audio_narrator._headline_to_spoken_hook("Frankie Valli, lead singer of the Four Seasons, dies at 92")
    assert "percent" in audio_narrator.prepare_broadcast_text("Inflation eased to 24.5% for a 92-year-old firm.")

    # Generate synthetic 24kHz mono MP3 clips via lameenc (fast offline test, zero external network!)
    def _synth_tone_mp3(freq_hz: float, dur_sec: float, silence_mid: bool = False) -> bytes:
        sr = 24000
        n = int(sr * dur_sec)
        arr = array.array("h")
        for i in range(n):
            if silence_mid and int(n * 0.45) <= i <= int(n * 0.52):
                arr.append(0)
            else:
                arr.append(int(7000 * math.sin(2 * math.pi * freq_hz * i / sr)))
        enc = lameenc.Encoder()
        enc.set_bit_rate(48)
        enc.set_in_sample_rate(sr)
        enc.set_channels(1)
        enc.set_quality(7)
        return bytes(enc.encode(arr.tobytes()) + enc.flush())

    c_maya1 = _synth_tone_mp3(310.0, 2.0)
    c_liam2 = _synth_tone_mp3(175.0, 2.0)
    c_maya3 = _synth_tone_mp3(320.0, 8.5, silence_mid=True)
    c_liam4 = _synth_tone_mp3(180.0, 1.5)
    c_bc = _synth_tone_mp3(190.0, 0.25)

    turns_v13 = [
        {"speaker": "A", "text": "Here is the opening beat."},
        {"speaker": "B", "text": "Right, let's look closely at that."},
        {"speaker": "A", "text": "A long detailed explanation with a natural breath right in the middle of the turn for back-channeling."},
        {"speaker": "B", "text": "Wait — seriously?"},
    ]
    mastered = audio_narrator._master_podcast_stereo_mp3(
        turn_chunks=[c_maya1, c_liam2, c_maya3, c_liam4],
        turns=turns_v13,
        intro_boundary_idx=1,
        backchannels={"B_warm": c_bc, "B_soft": c_bc, "A_soft": c_bc},
    )
    assert mastered is not None
    mp3_bytes, total_dur, intro_end_sec = mastered
    info = miniaudio.mp3_get_info(mp3_bytes)
    assert info.nchannels == 2 and info.sample_rate == 24000
    assert 3.5 <= intro_end_sec <= 4.6
    assert total_dur > 13.0

    # Verify true stereo host seating on decoded stereo PCM (Maya left > right at t=1.0s; Liam right > left at t=3.0s)
    dec = miniaudio.decode(mp3_bytes, nchannels=2, sample_rate=24000).samples
    l_maya = sum(abs(dec[i]) for i in range(24000 * 1 * 2, 24000 * 1 * 2 + 12000, 2))
    r_maya = sum(abs(dec[i + 1]) for i in range(24000 * 1 * 2, 24000 * 1 * 2 + 12000, 2))
    l_liam = sum(abs(dec[i]) for i in range(24000 * 3 * 2, 24000 * 3 * 2 + 12000, 2))
    r_liam = sum(abs(dec[i + 1]) for i in range(24000 * 3 * 2, 24000 * 3 * 2 + 12000, 2))
    assert l_maya > r_maya * 1.12, f"Expected Maya panned left-of-center, got L={l_maya} R={r_maya}"
    assert r_liam > l_liam * 1.12, f"Expected Liam panned right-of-center, got L={l_liam} R={r_liam}"





