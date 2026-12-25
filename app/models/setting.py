from datetime import datetime, timezone
from app.extensions import db


DEFAULT_SETTINGS = {
    'evening_enabled': '0',
    'evening_hour': '18',
    # Brand & Domain (100% Admin-Amendable)
    'site_name': 'Imole Media House',
    'site_tagline': 'Nigeria, Oyo, Osun & World Breaking News',
    'site_tagline_yo': 'Ìròyìn Akékàká · Nàìjíríà, Ọ̀yọ́, Ọ̀ṣun àti Àgbáyé',
    'site_motto': 'Truth · Culture · Nigeria & World',
    'site_description': 'Imole Media House — Authoritative Nigerian, Oyo & Osun, Yorùbá, and international breaking news, radio, and TV journalism.',
    'site_description_yo': 'Imole Media House (Ìròyìn Akékàká) — Ilé-iṣẹ́ ìròyìn alómìnira fún Nàìjíríà, Ìpínlẹ̀ Ọ̀yọ́, Ọ̀ṣun àti àgbáyé ní èdè Yorùbá àti Gẹ̀ẹ́sì.',
    'custom_domain': 'imolemediahouse.com.ng',
    'site_url': 'https://www.imolemediahouse.com.ng',

    # General Website Language Control (normal = Bilingual EN+YO | english = All English | yoruba = All Yorùbá)
    'site_language_mode': 'normal',
    'site_language_version': '1',
    'enable_language_switcher': '0',

    # Newsroom, Bureaus & Commercial Contact Desk
    'phone_primary': '08036956116',
    'phone_secondary': '07033271789',
    'phone_tertiary': '09155649441',
    'email': 'ojasopeproduction@gmail.com',
    'office_address': 'IMOLE MEDIA HOUSE, Tanimola, Sabo Area, Okeanu Road, Ogbomoso, Oyo State',
    'office_address_2': 'Sacred C&S Secretariat, Ashi Road, Orita Basorun, Ibadan, Oyo State',
    'office_address_3': 'Adjacent Idiape Baptist Church, Ejigbo, Osun State',
    'whatsapp_number': '+2348036956116',

    # Social Media Channels — IMOLE TV YORUBA (100% Admin-Amendable — blank hides the icon)
    'social_x': '',
    'social_facebook': 'https://www.facebook.com/share/1ESXkhZNdi/',
    'social_instagram': '',
    'social_youtube': 'https://youtube.com/@iroyinimoleonlinetv1037?si=4f_ObMTNR_rsZlOA',
    'social_tiktok': 'https://www.tiktok.com/@imoletvyoruba?_r=1&_t=ZS-9CUwtJTmKTE',
    'social_linkedin': '',
    'social_whatsapp_channel': '',
    'social_telegram': '',

    # Broadcast, Reader Features & Monetization Controls
    'breaking_alert_text': '',
    'breaking_alert_url': '',
    'enable_audio_briefing': '1',
    'enable_audio_jingles': '1',
    'podcast_male_voice': 'en-US-AndrewMultilingualNeural',
    'enable_dark_mode': '1',
    'enable_comments': '1',
    'ads_enabled': '1',
    'show_article_advertise_card': '1',
    'show_article_follow_card': '1',
    'ads_txt_content': '# Imole Media House (imolemediahouse.com.ng) authorized digital sellers\n# Add your Google AdSense publisher line below once issued.',
    'google_analytics_id': '',
    'google_site_verification': '',
    'bing_site_verification': '',
    'yandex_site_verification': '',
    'indexnow_key': '7e3a91c4d82b506f1c4e9b2d8a7f310c',
    'og_card_style': 'auto',
    'footer_note': 'Imole Media House (Ìròyìn Akékàká) — Independent Nigerian, Yorùbá, and international news, radio & TV.',

    # Brevo Transactional Email & OTP Delivery (imolemediahouse.com.ng)
    'brevo_api_key': '',
    'brevo_sender_email': 'newsroom@imolemediahouse.com.ng',
    'brevo_sender_name': 'Imole Media House',
    'brevo_reply_to': 'ojasopeproduction@gmail.com',
    'brevo_list_id': '',

    # Google Sign-In (OAuth 2.0 — uses Vercel env vars or Admin override)
    'google_client_id': '',
    'google_client_secret': '',

    # Smart Newsletter Subscribe Popup
    'subscribe_popup_enabled': '1',
    'subscribe_popup_delay_sec': '18',
    'subscribe_popup_headline': 'Imole News, in your inbox',
    'subscribe_popup_subtext': 'Follow breaking news across Nigeria, Oyo & Osun, Yorùbá culture, business, sport, and the world from Imole Media House.',

    # Automated AI News Desk (Nigeria-First + Bilingual English & Yorùbá)
    'ai_enabled': '0',
    'ai_interval_minutes': '120',
    'ai_articles_per_run': '3',
    'ai_auto_publish': '1',
    'ai_mirror_images_r2': '1',
    'ai_auto_clean_image_logos': '1',
    'ai_add_photo_credit': '1',
    'ai_add_video_credit': '1',
    'ai_include_video': '1',
    'ai_smart_placement': '1',
    'ai_breaking_threshold': '80',
    'ai_hero_threshold': '76',
    'ai_region_mix': 'nigeria_first',
    'ai_language_mode': 'bilingual',
    'ai_yoruba_ratio': '35',
    'ai_nvidia_model': 'nvidia/nemotron-3.5-lightning-30b-a3b',
    'ai_nvidia_api_key': '',
    'ai_last_auto_run_at': '',
    'ai_logo_backfill_cursor_v2': '',
    'ai_logo_backfill_cursor_v3': '',
    'ai_placement_recalibrated_v2': '',
    'ai_tone': 'Authoritative Imole Media House (Ìròyìn Akékàká) broadcast journalism — deeply rooted in Nigeria and Southwest communities, sharp, neutral, and fluent in both crisp English and authentic tone-marked Yorùbá.',
    'ai_training_playbook': (
        '1. Write like a senior correspondent for Imole Media House (Ìròyìn Akékàká) serving Nigeria (especially Oyo, Osun, and Southwest communities), Yorùbá readers globally, and international audiences.\n'
        '2. Prioritize Nigerian national, regional (Oyo, Osun, Lagos, Abuja), and Yorùbá stories first while welcoming major international stories that matter to Nigerians.\n'
        '3. When drafting for the Yorùbá Desk (language=yo), write completely natural, rich BBC News Yorùbá-grade standard Yorùbá with accurate diacritics/tone marks (ẹ, ọ, ṣ, á, à, é, è, í, ì, ó, ò, ú, ù) — never stiff machine-translated English!\n'
        '4. Use crisp sentence-case headlines (never ALL CAPS, never clickbait). Lead with the concrete news development in paragraph 1 (Who, What, Where, When, Why).\n'
        '5. Structure every report with 6-8 tight paragraphs, 1-2 clear subheadings, accurate attributed quotes, and 3-4 punchy At-a-Glance (or Kókó Ìròyìn) takeaways.\n'
        '6. Smart Site Placement Rubric:\n'
        '   - breaking (score 88-100): Urgent breaking events — major Nigerian federal/state policy shocks, Oyo/Osun/national security alerts, CBN/economic shocks, major global crises, historic Super Eagles/sports victories.\n'
        '   - hero_lead (score 76-87): Top front-page Nigerian, Yorùbá, or international lead stories defining the day.\n'
        '   - spotlight (score 65-75): High-impact analysis, community/culture features, major interviews, business & tech shifts.\n'
        '   - standard (score 1-64): Solid beat coverage routed to its exact desk (Yorùbá, Nigeria, News, Politics, Business, Sports, Entertainment, Technology, World, Africa, Security, Culture, Education, Health).\n'
        '7. Never fabricate quotes, figures, or facts not present in the source report.'
    ),
}

# Internal AI worker cursor/heartbeat keys that do NOT alter public HTML — skip global Edge purge for these.
_INTERNAL_NON_PUBLIC_SETTING_KEYS = frozenset({
    'ai_last_auto_run_at',
    'ai_logo_backfill_cursor_v2',
    'ai_logo_backfill_cursor_v3',
    'ai_placement_recalibrated_v2',
})


class SiteSetting(db.Model):
    __tablename__ = 'site_settings'

    key = db.Column(db.String(100), primary_key=True)
    value = db.Column(db.Text, nullable=False, default='')
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    @classmethod
    def get_all(cls):
        """Return merged dict of DEFAULT_SETTINGS overlaid with saved DB settings (short 3s worker TTL so post-purge Edge revalidation is always fresh)."""
        from app.utils.ttl_cache import ttl_get_or_set

        def _load():
            merged = dict(DEFAULT_SETTINGS)
            try:
                rows = cls.query.all()
                for row in rows:
                    merged[row.key] = row.value if row.value is not None else ''
            except Exception:
                pass
            return merged

        return dict(ttl_get_or_set('site_settings', 3.0, _load))

    @classmethod
    def set_many(cls, updates: dict):
        """Upsert multiple allowed setting keys in a single transaction and purge Vercel Edge cache when public settings change."""
        from app.utils.ttl_cache import ttl_invalidate
        now = datetime.now(timezone.utc)
        payload = dict(updates)
        if 'site_language_mode' in payload and 'site_language_version' not in payload:
            new_mode = '' if payload['site_language_mode'] is None else str(payload['site_language_mode']).strip()
            existing_mode = db.session.get(cls, 'site_language_mode')
            prev_mode = (existing_mode.value or '').strip() if existing_mode else ''
            if new_mode and new_mode != prev_mode:
                existing_ver = db.session.get(cls, 'site_language_version')
                prev_ver_str = (existing_ver.value or '1').strip() if existing_ver else '1'
                cand_ver = str(int(now.timestamp() * 1000))
                if cand_ver == prev_ver_str:
                    cand_ver = str(int(now.timestamp() * 1000) + 1)
                payload['site_language_version'] = cand_ver

        public_changed = False
        for key, raw_val in payload.items():
            if key not in DEFAULT_SETTINGS:
                continue
            val = '' if raw_val is None else str(raw_val).strip()
            existing = db.session.get(cls, key)
            if existing:
                existing.value = val
                existing.updated_at = now
            else:
                db.session.add(cls(key=key, value=val, updated_at=now))
            if key not in _INTERNAL_NON_PUBLIC_SETTING_KEYS:
                public_changed = True
        db.session.commit()
        ttl_invalidate('site_settings', 'active_ads')
        if public_changed:
            try:
                from app.utils.edge_cache import purge_site_settings_caches
                purge_site_settings_caches()
            except Exception:
                pass

    def __repr__(self):
        return f'<SiteSetting {self.key}>'
