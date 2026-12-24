"""
Regression tests covering rival-publisher promos, WhatsApp/Telegram CTAs,
copyright/casino SEO footers, Video.js fallbacks, raw wire headline prefixes,
low-quality tags, render-time protection, and the 1-click admin sanitizer.
"""
from __future__ import annotations

import os

from app import create_app
from app.extensions import db
from app.models.article import Article
from app.models.category import Category
from app.models.user import User


def test_scrub_drops_leadership_premium_times_videojs_and_casino_junk():
    from app.utils.story_quality import is_boilerplate_paragraph, scrub_editorial_paragraph

    bad_samples = [
        "We’ve got the edge. Get real-time reports, breaking scoops, and exclusive angles delivered straight to your phone. Don’t settle for stale news. Join LEADERSHIP NEWS on WhatsApp for 24/7 updates →",
        "© 2026 LEADERSHIP Media Group - All Rights Reserved | Hausa | Online Casino | Polskie Kasyno.",
        "All content is Copyrighted © 2025 The Premium Times, Nigeria",
        "To view this video please enable JavaScript, and consider upgrading to a web browser that supports HTML5 video",
        "Join Channels TV on Telegram for breaking news alerts →",
        "Support independent journalism by donating today to keep our reporting free.",
        "The post Senate passes 2027 Appropriation Bill appeared first on Daily Post Nigeria.",
        "Follow Vanguard Newspaper on WhatsApp channel for latest updates",
        "Please enable JavaScript to view the comments powered by Disqus.",
        "This article was originally written in German.",
        "Before joining Naija News as a sports writer in 2021, Ernest worked with several digital and mainstream media organisations.",
        "Ernest Victor is a news writer at Naija News with over 12 years of journalism experience.",
    ]
    for sample in bad_samples:
        assert is_boilerplate_paragraph(sample), f"Failed to flag boilerplate: {sample}"
        assert scrub_editorial_paragraph(sample) == "", f"Failed to drop boilerplate: {sample}"


def test_scrub_strips_inline_glued_promos_and_preserves_legitimate_journalism():
    from app.utils.story_quality import is_boilerplate_paragraph, scrub_editorial_paragraph

    # Real reporting that mentions WhatsApp, donated, Bet9ja, or copyright MUST stay untouched!
    clean_samples = [
        "Under the initiative, Terumo will introduce its automated blood system to help blood centres separate donated whole blood into plasma and platelets.",
        "Soname studied Estate Management at Obafemi Awolowo University and founded Bet9ja in 2013 and Remo Stars Football Club in 2004.",
        "Keep all communications on the marketplace platform and be wary if a buyer insists on moving negotiations to email or WhatsApp.",
        "The record label filed a copyright infringement lawsuit in the Federal High Court in Lagos on Monday morning.",
    ]
    for sample in clean_samples:
        assert not is_boilerplate_paragraph(sample), f"False positive on clean journalism: {sample}"
        assert scrub_editorial_paragraph(sample) == sample

    # Inline glued copyright/promo tail stripped while real sentence survives
    glued = (
        "The steering committee agreed to reconvene in Abuja next week to finalize the rally schedule. "
        "All content is Copyrighted © 2026 The Premium Times, Nigeria"
    )
    cleaned = scrub_editorial_paragraph(glued)
    assert cleaned == "The steering committee agreed to reconvene in Abuja next week to finalize the rally schedule."


def test_html_extractor_skips_footer_copyright_and_videojs_containers():
    from app.utils.story_quality import extract_readable_story

    html = """
    <html><body>
      <main>
        <p>Seven opposition parties under the Coalition for Democracy announced they have postponed their joint unity rally in Kano until early January following security consultations.</p>
        <p>Party leaders said the decision was reached after an emergency steering committee session in Abuja attended by representatives of ADC, NDC, and APM.</p>
        <video class="video-js">
          <p class="vjs-no-js">To view this video please enable JavaScript, and consider upgrading to a web browser that supports HTML5 video</p>
        </video>
        <div class="whatsapp-box">
          <p>We’ve got the edge. Get real-time reports, breaking scoops, and exclusive angles delivered straight to your phone. Join LEADERSHIP NEWS on WhatsApp for 24/7 updates →</p>
        </div>
        <div class="jeg_footer_secondary clearfix">
          <div class="footer_center">
            <p class="copyright">© 2026 LEADERSHIP Media Group - All Rights Reserved | Hausa | Online Casino | Polskie Kasyno.</p>
          </div>
        </div>
      </main>
    </body></html>
    """
    paras, _ = extract_readable_story(html)
    joined = " ".join(p for p, _ in paras)
    assert "Coalition for Democracy" in joined
    assert "steering committee session" in joined
    assert "WhatsApp" not in joined
    assert "Polskie Kasyno" not in joined
    assert "enable JavaScript" not in joined
    assert "All Rights Reserved" not in joined


def test_wire_headline_prefix_stripping_and_tag_sanitization():
    from app.utils.ai_newsroom import _editorial_headline
    from app.utils.story_quality import sanitize_article_tags, strip_wire_headline_prefix

    assert strip_wire_headline_prefix("JUST IN: ADC, NDC, APM, Others Postpone Joint Kano Rally") == (
        "ADC, NDC, APM, Others Postpone Joint Kano Rally"
    )
    assert strip_wire_headline_prefix("BREAKING: FG Renames YABATECH, Kaduna Polytechnic") == (
        "FG Renames YABATECH, Kaduna Polytechnic"
    )
    assert strip_wire_headline_prefix("[EXCLUSIVE] - CBN announces new FX rules for commercial banks") == (
        "CBN announces new FX rules for commercial banks"
    )
    # Year prefix must never be stripped!
    assert _editorial_headline("2027: schools get new funding") == "2027: Schools get new funding"
    assert _editorial_headline("JUST IN: ADC, NDC, APM, Others Postpone Joint Kano Rally") == (
        "ADC, NDC, APM, Others Postpone Joint Kano Rally"
    )

    clean_tags = sanitize_article_tags(
        ["JUST", "Others", "Postpone", "Joint", "Kano"],
        category_name="Politics",
        title="JUST IN: ADC, NDC, APM, Others Postpone Joint Kano Rally",
    )
    assert "Kano" in clean_tags
    for bad in ("JUST", "Others", "Postpone", "Joint"):
        assert bad not in clean_tags
    assert any(t in clean_tags for t in ("ADC", "NDC", "APM", "Politics"))


def test_render_time_protection_and_admin_bulk_boilerplate_sanitizer(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/boilerplate_clean.db")
    monkeypatch.delenv("R2_ACCESS_KEY_ID", raising=False)
    monkeypatch.delenv("R2_SECRET_ACCESS_KEY", raising=False)
    monkeypatch.delenv("R2_BUCKET_NAME", raising=False)

    app = create_app("development")
    app.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{tmp_path}/boilerplate_clean.db",
        UPLOAD_FOLDER=str(tmp_path / "uploads"),
    )
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    client = app.test_client()

    with app.app_context():
        db.create_all()
        admin_u = User(name="Chief", email="chief@example.com", role="admin", is_active=True)
        admin_u.set_password("StrongPass123!")
        sub_u = User(name="Reader", email="reader@example.com", role="user", is_active=True)
        sub_u.set_password("StrongPass123!")
        cat = Category.query.filter_by(slug="politics").first() or Category(name="Politics", slug="politics")
        db.session.add_all([admin_u, sub_u, cat])
        db.session.flush()

        art = Article(
            title="JUST IN: ADC, NDC, APM, Others Postpone Joint Kano Rally",
            slug="just-in-adc-ndc-apm-others-postpone-joint-kano-rally",
            subtitle="Coalition leaders cite logistics after Abuja steering committee meeting.",
            content_blocks=[
                {"type": "paragraph", "content": "The decision was reached at a meeting of the Coalition’s Steering Committee held in Abuja on Tuesday."},
                {"type": "paragraph", "content": "We’ve got the edge. Get real-time reports, breaking scoops, and exclusive angles delivered straight to your phone. Don’t settle for stale news. Join LEADERSHIP NEWS on WhatsApp for 24/7 updates →"},
                {"type": "paragraph", "content": "© 2026 LEADERSHIP Media Group - All Rights Reserved | Hausa | Online Casino | Polskie Kasyno."},
                {"type": "paragraph", "content": "All content is Copyrighted © 2025 The Premium Times, Nigeria"},
                {"type": "paragraph", "content": "To view this video please enable JavaScript, and consider upgrading to a web browser that supports HTML5 video"},
            ],
            ai_tags=["JUST", "Others", "Postpone", "Joint", "Kano"],
            author_id=admin_u.id,
            category_id=cat.id,
            status="published",
        )
        db.session.add(art)
        db.session.commit()
        art_id = art.id
        admin_id = admin_u.id
        sub_id = sub_u.id

    # 1. Even BEFORE running bulk DB sanitizer, public article page renders 100% clean!
    pub = client.get("/article/just-in-adc-ndc-apm-others-postpone-joint-kano-rally")
    assert pub.status_code == 200
    body = pub.data.decode("utf-8", errors="ignore")
    assert "Coalition’s Steering Committee" in body
    assert "LEADERSHIP NEWS on WhatsApp" not in body
    assert "Polskie Kasyno" not in body
    assert "The Premium Times" not in body
    assert "supports HTML5 video" not in body
    assert "JUST IN:" not in body
    assert ">JUST<" not in body
    assert ">Others<" not in body
    assert ">Postpone<" not in body
    assert ">Kano<" in body

    # 2. Subscriber cannot trigger bulk sanitizer
    with client.session_transaction() as sess:
        sess["_user_id"] = str(sub_id)
        sess["_fresh"] = True
    assert client.post("/admin/articles/sanitize-existing", json={}).status_code == 403

    # 3. Admin triggers 1-click bulk sanitizer -> permanently scrubs Postgres row
    with client.session_transaction() as sess:
        sess["_user_id"] = str(admin_id)
        sess["_fresh"] = True
    articles_page = client.get("/admin/articles")
    assert articles_page.status_code == 200
    assert b"Clean Boilerplate" in articles_page.data

    res = client.post("/admin/articles/sanitize-existing", json={})
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["cleaned_articles"] == 1
    assert data["blocks_removed"] == 4
    assert data["titles_cleaned"] == 1
    assert data["tags_cleaned"] == 1

    with app.app_context():
        cleaned_art = db.session.get(Article, art_id)
        assert cleaned_art.title == "ADC, NDC, APM, Others Postpone Joint Kano Rally"
        assert cleaned_art.slug == "just-in-adc-ndc-apm-others-postpone-joint-kano-rally"
        assert len(cleaned_art.content_blocks) == 1
        assert "JUST" not in (cleaned_art.ai_tags or [])
        assert "Kano" in (cleaned_art.ai_tags or [])
