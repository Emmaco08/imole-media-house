"""
Comprehensive test suite for rival news logo blocking, source-level URL unbranding,
3-layer pixel detection/redaction, and reload-free bulk Media Library cleanup.
"""
from __future__ import annotations

import io
import os
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.extensions import db
from app.models.article import Article
from app.models.category import Category
from app.models.media import Media
from app.models.user import User


def _load_font(size: int):
    for p in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ):
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _to_jpeg_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def _make_storm_photo_with_guardian_plate() -> bytes:
    """Create a 1200x630 misty grey-white ocean photo with a Guardian 36%x26.5% navy plate bottom-right."""
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), (185, 192, 198))
    draw = ImageDraw.Draw(img)
    # Soft misty wave texture across frame
    for y in range(H):
        v = int(170 + 35 * (y / H))
        draw.line([(0, y), (W, y)], fill=(v, v + 3, v + 6))
    draw.ellipse([180, 120, 680, 560], fill=(228, 232, 235))
    img = img.filter(ImageFilter.GaussianBlur(radius=18))
    draw = ImageDraw.Draw(img)

    # Stamp exact Guardian-proportion bottom-right solid #052962 navy plate (36% x 26.5%)
    px0, py0 = int(W * 0.64), int(H * 0.735)
    draw.rectangle([px0, py0, W, H], fill=(5, 41, 98))
    draw.text((px0 + 28, py0 + 22), "The", fill=(255, 255, 255), font=_load_font(44))
    draw.text((px0 + 28, py0 + 74), "Guardian", fill=(255, 255, 255), font=_load_font(56))
    return _to_jpeg_bytes(img)


def _make_photo_with_bbc_bottom_bar() -> bytes:
    """Create a 1024x576 natural scene with a full-width BBC crimson bottom bar + white tiles."""
    W, H = 1024, 576
    img = Image.new("RGB", (W, H), (110, 122, 118))
    draw = ImageDraw.Draw(img)
    for y in range(H):
        r = int(95 + 45 * (y / H))
        g = int(108 + 38 * (y / H))
        b = int(102 + 30 * (y / H))
        draw.line([(0, y), (W, y)], fill=(r, g, b))
    draw.ellipse([220, 80, 740, 420], fill=(155, 162, 150))
    img = img.filter(ImageFilter.GaussianBlur(radius=12))
    draw = ImageDraw.Draw(img)

    # Full-width crimson bottom bar (12% height)
    bar_y0 = int(H * 0.88)
    draw.rectangle([0, bar_y0, W, H], fill=(184, 0, 0))
    f = _load_font(28)
    for i, ch in enumerate(("B", "B", "C")):
        tx0 = 28 + i * 38
        draw.rectangle([tx0, bar_y0 + 16, tx0 + 32, bar_y0 + 50], fill=(255, 255, 255))
        draw.text((tx0 + 6, bar_y0 + 18), ch, fill=(184, 0, 0), font=f)
    draw.text((152, bar_y0 + 18), "NEWS", fill=(255, 255, 255), font=f)
    return _to_jpeg_bytes(img)


def _make_photo_with_inset_wide_badge() -> bytes:
    """Create a 1200x672 blue-slate graphic with an inset bottom-right wide horizontal logo badge."""
    W, H = 1200, 672
    img = Image.new("RGB", (W, H), (14, 38, 92))
    draw = ImageDraw.Draw(img)
    for y in range(H):
        draw.line([(0, y), (W, y)], fill=(12, int(34 + 18 * (y / H)), int(86 + 24 * (y / H))))
    # Inset wide logo badge at bottom-right (x=79%..97%, y=91%..98%)
    bx0, by0, bx1, by1 = int(W * 0.80), int(H * 0.915), int(W * 0.975), int(H * 0.975)
    draw.rectangle([bx0, by0, bx1, by1], fill=(22, 62, 138))
    draw.text((bx0 + 10, by0 + 6), "NAIRAMETRICS", fill=(255, 255, 255), font=_load_font(22))
    return _to_jpeg_bytes(img)


def _make_photo_with_bottom_credit_strip() -> bytes:
    """Create a 940x529 photo with blurred warm bokeh foreground and crisp white agency credit bottom-right."""
    W, H = 940, 529
    img = Image.new("RGB", (W, H), (90, 82, 76))
    draw = ImageDraw.Draw(img)
    # Warm blurred foreground bokeh across bottom-right (mimics blurred crowd shoulder/face)
    draw.ellipse([540, 340, 1020, 660], fill=(178, 128, 98))
    img = img.filter(ImageFilter.GaussianBlur(radius=24))
    draw = ImageDraw.Draw(img)
    # Crisp white copyright strip in bottom-right corner
    draw.text((int(W * 0.80), int(H * 0.955)), "© C. Mang/REUTERS", fill=(252, 252, 252), font=_load_font(16))
    return _to_jpeg_bytes(img)


def test_detect_and_clean_guardian_flush_plate():
    from app.utils.image_redactor import auto_clean_corner_logos, detect_corner_logos

    raw = _make_storm_photo_with_guardian_plate()
    im = Image.open(io.BytesIO(raw))
    regions = detect_corner_logos(im)
    assert len(regions) == 1
    assert regions[0]["corner"] == "bottom_right"
    assert regions[0]["kind"] == "plate"
    assert regions[0]["w"] >= 0.34 and regions[0]["h"] >= 0.25

    cleaned_bytes, cleaned_regions = auto_clean_corner_logos(raw)
    assert len(cleaned_regions) == 1
    cleaned = Image.open(io.BytesIO(cleaned_bytes)).convert("RGB")
    assert cleaned.size == (1200, 630)
    # Verify navy blue Guardian plate is completely gone (center of former plate is now misty neutral grey!)
    r, g, b = cleaned.getpixel((1020, 560))
    assert r > 140 and g > 140 and b > 140, f"Guardian navy plate leaked through: {(r, g, b)}"
    assert (b - r) < 25, f"Strong blue cast still present: {(r, g, b)}"


def test_detect_and_crop_bbc_branded_bottom_bar():
    from app.utils.image_redactor import auto_clean_corner_logos, detect_corner_logos

    raw = _make_photo_with_bbc_bottom_bar()
    im = Image.open(io.BytesIO(raw))
    regions = detect_corner_logos(im)
    assert len(regions) == 1
    assert regions[0]["corner"] == "bottom_bar"
    assert regions[0]["kind"] == "edge_bar"

    cleaned_bytes, cleaned_regions = auto_clean_corner_logos(raw)
    assert len(cleaned_regions) == 1
    cleaned = Image.open(io.BytesIO(cleaned_bytes)).convert("RGB")
    # Cropped cleanly above the red bar
    assert cleaned.width == 1024
    assert 470 <= cleaned.height <= 515
    # Verify bottom row has zero BBC crimson red pixels
    r, g, b = cleaned.getpixel((100, cleaned.height - 4))
    assert not (r > 150 and g < 40 and b < 40), f"BBC red bar survived crop: {(r, g, b)}"


def test_detect_and_clean_inset_wide_badge_and_credit_strip():
    from app.utils.image_redactor import auto_clean_corner_logos, detect_corner_logos

    badge_raw = _make_photo_with_inset_wide_badge()
    badge_regs = detect_corner_logos(Image.open(io.BytesIO(badge_raw)))
    assert any(r["corner"] == "bottom_right" for r in badge_regs), f"Expected inset wide badge: {badge_regs}"
    cleaned_badge, cregs = auto_clean_corner_logos(badge_raw)
    assert cregs and len(cleaned_badge) > 1000

    credit_raw = _make_photo_with_bottom_credit_strip()
    credit_regs = detect_corner_logos(Image.open(io.BytesIO(credit_raw)))
    assert any(r["corner"] == "bottom_right" and r["kind"] == "credit_strip" for r in credit_regs), (
        f"Expected bottom-right credit_strip: {credit_regs}"
    )
    cleaned_credit, cr_regs = auto_clean_corner_logos(credit_raw)
    assert cr_regs
    out_im = Image.open(io.BytesIO(cleaned_credit)).convert("RGB")
    # Crisp white text at (820, 512) should now be smoothly blended into warm bokeh (luma < 200)
    r, g, b = out_im.getpixel((820, 512))
    assert (r + g + b) / 3.0 < 200, f"White Reuters credit pixel survived: {(r, g, b)}"


def test_clean_controls_have_zero_false_positives():
    from app.utils.image_redactor import detect_corner_logos

    # 1. Clean studio portrait on solid blue wall (no wordmark inside wall)
    studio = Image.new("RGB", (1000, 600), (22, 78, 165))
    d = ImageDraw.Draw(studio)
    d.ellipse([360, 80, 640, 420], fill=(175, 130, 100))
    d.rectangle([300, 380, 700, 600], fill=(32, 36, 44))
    assert detect_corner_logos(studio) == []

    # 2. Natural green football grass pitch with organic grain
    rng = random.Random(77)
    pitch = Image.new("RGB", (1000, 600), (54, 122, 48))
    px = pitch.load()
    for y in range(0, 600, 2):
        stripe = 8 if (y // 40) % 2 == 0 else -8
        for x in range(0, 1000, 2):
            n = rng.randint(-12, 12)
            c = (max(0, min(255, 54 + stripe + n)), max(0, min(255, 124 + stripe + n)), max(0, min(255, 48 + n)))
            px[x, y] = c
            px[x + 1, y] = c
            px[x, y + 1] = c
            px[x + 1, y + 1] = c
    assert detect_corner_logos(pitch) == []


def test_ignore_only_corners_skips_legacy_psg_stamp_unless_rival_present():
    from app.utils.image_redactor import auto_clean_corner_logos

    # Image with ONLY a bottom-left badge (simulates legacy embedded PSG watermark)
    W, H = 960, 540
    img = Image.new("RGB", (W, H), (140, 168, 204))
    d = ImageDraw.Draw(img)
    d.rectangle([16, H - 56, 150, H - 16], fill=(0, 0, 0))
    d.text((26, H - 46), "PSG NEWS", fill=(255, 255, 255), font=_load_font(20))
    only_bl = _to_jpeg_bytes(img)

    untouched, regs = auto_clean_corner_logos(only_bl, ignore_only_corners=frozenset({"bottom_left"}))
    assert regs == []
    assert untouched == only_bl

    # Now add a rival red CNN badge in top-right -> MUST clean!
    d.rectangle([W - 140, 14, W - 14, 62], fill=(204, 0, 0))
    d.text((W - 126, 26), "CNN LIVE", fill=(255, 255, 255), font=_load_font(20))
    both = _to_jpeg_bytes(img)
    cleaned, both_regs = auto_clean_corner_logos(both, ignore_only_corners=frozenset({"bottom_left"}))
    assert any(r["corner"] == "top_right" for r in both_regs)
    assert cleaned != both


def test_ai_newsroom_source_unbranding_and_guardian_clean_photo_ranking(monkeypatch):
    from app.utils import ai_newsroom

    assert ai_newsroom._is_branded_social_image_url(
        "https://i.guim.co.uk/img/media/abc/master/3000.jpg?width=1200&height=630&overlay-base64=L2ltZw&s=111"
    )
    assert ai_newsroom._is_branded_social_image_url(
        "https://ichef.bbci.co.uk/news/1024/branded_news/1234/live/pic.jpg"
    )
    assert ai_newsroom._is_branded_social_image_url(
        "https://nairametrics.com/wp-content/uploads/2026/12/breaking-news-1.jpg"
    )
    assert not ai_newsroom._is_branded_social_image_url(
        "https://i.guim.co.uk/img/media/abc/master/3000.jpg?width=1200&height=900&quality=85&s=222"
    )

    assert (
        ai_newsroom._unbrand_image_url("https://ichef.bbci.co.uk/news/1024/branded_news/1234/live/pic.jpg")
        == "https://ichef.bbci.co.uk/news/1024/cpsprodpb/1234/live/pic.jpg"
    )
    assert (
        ai_newsroom._unbrand_image_url("https://ichef.bbci.co.uk/news/1024/branded_sport/9999/pic.jpg")
        == "https://ichef.bbci.co.uk/news/1024/cpsprodpb/9999/pic.jpg"
    )

    # Simulate a Guardian HTML page whose og:image has overlay-base64, while JSON-LD has 1:1 + 4:3 clean URLs
    # and <article><img> has a clean editorial photo sharing the exact same image path stem!
    branded_og = (
        "https://i.guim.co.uk/img/media/abc123/0_0_3000_2000/master/3000.jpg"
        "?width=1200&height=630&overlay-align=bottom%2Cleft&overlay-base64=abc&s=SIG1"
    )
    clean_sq = (
        "https://i.guim.co.uk/img/media/abc123/0_0_3000_2000/master/3000.jpg"
        "?width=1200&height=1200&quality=85&fit=crop&s=SIG2"
    )
    clean_wide = (
        "https://i.guim.co.uk/img/media/abc123/0_0_3000_2000/master/3000.jpg"
        "?width=1200&height=900&quality=85&fit=crop&s=SIG3"
    )
    clean_body_second = (
        "https://i.guim.co.uk/img/media/def456/0_0_2400_1600/master/2400.jpg"
        "?width=1000&quality=85&s=SIG4"
    )
    fake_html = f"""
    <html><head>
      <meta property="og:title" content="Storm Diane batters Spain with huge waves">
      <meta property="og:image" content="{branded_og}">
      <script type="application/ld+json">
        {{"@type":"NewsArticle","image":["{clean_sq}","{clean_wide}"]}}
      </script>
    </head><body>
      <article>
        <p>Storm Diane battered northern Spain with 20-metre waves along the Atlantic coast, prompting emergency alerts across Galicia and Asturias on Monday morning.</p>
        <p>Meteorological officials warned residents to stay away from coastal promenades as fierce winds disrupted maritime traffic and regional rail services.</p>
        <img src="{clean_body_second}" width="1000" height="667" alt="Waves hitting breakwater">
      </article>
    </body></html>
    """.encode("utf-8")

    monkeypatch.setattr(ai_newsroom, "_http_get", lambda url, **kw: (fake_html, "text/html"))

    details = ai_newsroom.extract_story_details(
        "https://example.org/world/storm-diane-spain",
        allow_enrich=False,
    )
    assert details["image_url"] == clean_wide, f"Expected clean landscape hero, got: {details['image_url']}"
    assert details["hero_candidates"][-1] == branded_og, "Branded overlay-base64 og:image must be ranked last"
    assert not ai_newsroom._is_branded_social_image_url(details["image_url"])


def test_admin_bulk_auto_clean_existing_endpoint(tmp_path, monkeypatch):
    from app import create_app

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/bulk_clean.db")
    monkeypatch.delenv("R2_ACCESS_KEY_ID", raising=False)
    monkeypatch.delenv("R2_SECRET_ACCESS_KEY", raising=False)
    monkeypatch.delenv("R2_BUCKET_NAME", raising=False)

    app = create_app("development")
    app.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{tmp_path}/bulk_clean.db",
        UPLOAD_FOLDER=str(tmp_path / "uploads"),
    )
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    client = app.test_client()

    with app.app_context():
        db.create_all()
        admin_u = User(name="Bulk Clean Admin", email="bulkcleanadmin@example.com", role="admin", is_active=True)
        admin_u.set_password("StrongPass123!")
        sub_u = User(name="Bulk Clean Sub", email="bulkcleansub@example.com", role="user", is_active=True)
        sub_u.set_password("StrongPass123!")
        cat = Category.query.filter_by(slug="world").first()
        if not cat:
            cat = Category(name="World", slug="world")
            db.session.add(cat)
        db.session.add_all([admin_u, sub_u])
        db.session.flush()

        # Write one Guardian-plated image and one clean control image into local uploads
        upload_dir = os.path.join(app.config["UPLOAD_FOLDER"], "ai-news")
        os.makedirs(upload_dir, exist_ok=True)
        dirty_path = os.path.join(upload_dir, "storm-guardian-test.jpg")
        with open(dirty_path, "wb") as f:
            f.write(_make_storm_photo_with_guardian_plate())
        dirty_url = "/uploads/ai-news/storm-guardian-test.jpg"

        clean_im = Image.new("RGB", (1000, 600), (22, 78, 165))
        d = ImageDraw.Draw(clean_im)
        d.ellipse([360, 80, 640, 420], fill=(175, 130, 100))
        clean_path = os.path.join(upload_dir, "clean-portrait-test.jpg")
        with open(clean_path, "wb") as f:
            f.write(_to_jpeg_bytes(clean_im))
        clean_url = "/uploads/ai-news/clean-portrait-test.jpg"

        art_dirty = Article(
            title="Storm Diane Batters Spain",
            slug="storm-diane-batters-spain-bulk-test",
            subtitle="Storm Diane hit Spain with giant waves.",
            content_blocks=[{"type": "paragraph", "content": "Storm Diane hit Spain with giant waves."}],
            featured_image=dirty_url,
            author_id=admin_u.id,
            category_id=cat.id,
            status="published",
        )
        art_clean = Article(
            title="Clean Studio Portrait Interview",
            slug="clean-studio-portrait-bulk-test",
            subtitle="Studio interview photo with no rival logos.",
            content_blocks=[{"type": "paragraph", "content": "Studio interview photo with no rival logos."}],
            featured_image=clean_url,
            author_id=admin_u.id,
            category_id=cat.id,
            status="published",
        )
        media_dirty = Media(
            filename=dirty_url,
            original_filename="storm-guardian-test.jpg",
            mime_type="image/jpeg",
            uploaded_by_id=admin_u.id,
        )
        db.session.add_all([art_dirty, art_clean, media_dirty])
        db.session.commit()
        dirty_art_id = art_dirty.id
        clean_art_id = art_clean.id
        media_id = media_dirty.id
        admin_id = admin_u.id
        sub_id = sub_u.id

    # Regular subscriber must be forbidden
    with client.session_transaction() as sess:
        sess["_user_id"] = str(sub_id)
        sess["_fresh"] = True
    r_sub = client.post("/admin/media/auto-clean-existing", json={"offset": 0, "limit": 8})
    assert r_sub.status_code == 403

    # Admin runs bulk cleaner
    with client.session_transaction() as sess:
        sess["_user_id"] = str(admin_id)
        sess["_fresh"] = True

    # Media Library page renders the Auto-Clean Rival Logos button
    page = client.get("/admin/media")
    assert page.status_code == 200
    assert b"Auto-Clean Rival Logos" in page.data

    resp = client.post("/admin/media/auto-clean-existing", json={"offset": 0, "limit": 8})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["success"] is True
    assert data["scanned"] == 2
    assert data["cleaned"] == 1
    assert data["details"][0]["article_id"] == dirty_art_id
    assert "plate" in data["details"][0]["kinds"]

    with app.app_context():
        refreshed_dirty = db.session.get(Article, dirty_art_id)
        refreshed_clean = db.session.get(Article, clean_art_id)
        refreshed_media = db.session.get(Media, media_id)
        assert refreshed_dirty.featured_image != dirty_url
        assert refreshed_dirty.featured_image.endswith(".webp")
        assert refreshed_media.filename == refreshed_dirty.featured_image
        assert refreshed_clean.featured_image == clean_url

        # Confirm saved cleaned file actually erased the Guardian navy blue plate
        rel = refreshed_dirty.featured_image[len("/uploads/"):]
        saved_path = os.path.join(app.config["UPLOAD_FOLDER"], rel)
        cleaned_img = Image.open(saved_path).convert("RGB")
        r, g, b = cleaned_img.getpixel((1020, 560))
        assert r > 140 and g > 140 and b > 140 and (b - r) < 25


def test_validate_public_http_url_allows_public_domains_and_blocks_ssrf(monkeypatch):
    import socket
    import pytest
    from app.utils.image_redactor import _validate_public_http_url

    def fake_getaddrinfo(host, port, *args, **kwargs):
        if host == "pub-test.r2.dev":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("104.18.32.1", port))]
        if host == "private-rebind.example":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port))]
        raise OSError("nxdomain")

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

    # Public domain names (such as Cloudflare R2 public URLs) MUST pass
    u, host = _validate_public_http_url("https://pub-test.r2.dev/ai-news/2026/12/hero.webp")
    assert host == "pub-test.r2.dev"
    assert u.endswith("hero.webp")

    # Public IP literal MUST pass
    _, pub_host = _validate_public_http_url("https://8.8.8.8/image.png")
    assert pub_host == "8.8.8.8"

    # Private / loopback / metadata / local / private-DNS-rebinding MUST be blocked
    for blocked in (
        "http://127.0.0.1/img.jpg",
        "http://10.0.0.1/img.jpg",
        "http://192.168.1.5/img.jpg",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/img.jpg",
        "http://localhost/img.jpg",
        "https://private-rebind.example/img.jpg",
        "file:///etc/passwd",
    ):
        with pytest.raises(ValueError):
            _validate_public_http_url(blocked)


def test_backfill_does_not_advance_cursor_on_systemic_fetch_errors(tmp_path, monkeypatch):
    from app import create_app
    from app.models.setting import SiteSetting
    from app.utils import image_redactor, r2_helper

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/backfill_guard.db")
    app = create_app("development")
    app.config.update(
        TESTING=True,
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{tmp_path}/backfill_guard.db",
    )

    with app.app_context():
        db.create_all()
        u = User(name="Editor", email="editor-bf@example.com", role="admin", is_active=True)
        u.set_password("StrongPass123!")
        cat = Category(name="World", slug="world")
        db.session.add_all([u, cat])
        db.session.flush()
        db.session.add(Article(
            title="Storm Diane",
            slug="storm-diane-guard-test",
            subtitle="Waves hit coast.",
            content_blocks=[{"type": "paragraph", "content": "Waves hit coast."}],
            featured_image="https://pub-test.r2.dev/ai-news/storm.webp",
            author_id=u.id,
            category_id=cat.id,
            status="published",
        ))
        db.session.commit()

        monkeypatch.setattr(r2_helper, "is_r2_configured", lambda: True)
        monkeypatch.setattr(
            image_redactor,
            "fetch_safe_image_bytes",
            lambda *a, **kw: (_ for _ in ()).throw(ValueError("simulated outage")),
        )

        res = image_redactor.backfill_clean_existing_article_logos(limit=5, max_seconds=5.0)
        assert res["scanned"] == 1
        assert res["errors"] == 1
        assert res["cursor"] is None
        assert SiteSetting.get_all().get("ai_logo_backfill_cursor_v3", "") == ""


def test_editorial_image_extractor_rejects_related_cards_and_unrelated_captions():
    from app.utils.ai_newsroom import _extract_editorial_images

    article_title = "Pastor Bolaji speaks out on Prophet Iginla remarks in Lagos"
    article_text = (
        "Pastor Bolaji Idowu addressed worshippers in Lagos on Sunday, responding to comments "
        "attributed to Prophet Joshua Iginla regarding church leadership and community outreach."
    )
    html = """
    <article>
      <p>Pastor Bolaji Idowu addressed worshippers in Lagos on Sunday.</p>
      <div class="td_module_10 post-card">
        <img src="https://cdn.example.org/photos/trending-card.jpg" width="800" height="500" alt="Trending story">
      </div>
      <figure>
        <img src="https://cdn.example.org/photos/nasboi-portrait.jpg" width="900" height="600" alt="Nasboi">
        <figcaption>Nasboi</figcaption>
      </figure>
      <figure>
        <img src="https://cdn.example.org/photos/linked-teaser.jpg" width="900" height="600" alt="Pastor Bolaji">
        <figcaption><a href="https://example.org/another-story">Read more about Pastor Bolaji</a></figcaption>
      </figure>
      <figure>
        <img src="https://cdn.example.org/photos/pastor-bolaji-service.jpg" width="1200" height="720" alt="Pastor Bolaji speaking in Lagos">
        <figcaption>Pastor Bolaji addressing the congregation in Lagos.</figcaption>
      </figure>
    </article>
    """
    imgs = _extract_editorial_images(
        html,
        "https://example.org/pastor-bolaji-story",
        article_title=article_title,
        article_text=article_text,
    )
    assert [i["url"] for i in imgs] == ["https://cdn.example.org/photos/pastor-bolaji-service.jpg"]

