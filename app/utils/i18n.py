"""Imole Media House — Site-wide Language Mode & Complete Bilingual UI Chrome (Normal / All English / All Yorùbá)."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from sqlalchemy import exists, or_

VALID_SITE_LANGUAGE_MODES = ('normal', 'english', 'yoruba')

_UI_EN = {
    'html_lang': 'en',
    'home': 'Home',
    'audio': 'Audio',
    'more': 'More',
    'register': 'Register',
    'sign_in': 'Sign In',
    'sign_out': 'Sign Out',
    'newsroom': 'Newsroom',
    'my_account': 'My Account',
    'search': 'Search',
    'search_placeholder': 'Search news, topics and more',
    'latest': 'Latest',
    'most_read': 'Most Read',
    'latest_news': 'Latest News',
    'top_story': 'Top story',
    'explore_topics': 'Explore Topics',
    'only_from': 'Only from Imole Media House',
    'spotlight': 'Must Read & Spotlight',
    'video_section': 'Watch & Broadcast',
    'all_videos': 'All Videos',
    'all_prefix': 'All',
    'breaking': 'Breaking',
    'at_a_glance': 'At a glance',
    'listen_story': 'Listen to this story',
    'daily_roundup': 'Daily news roundup',
    'audio_hero_kicker': 'AUDIO',
    'audio_hero_title': 'The listening room',
    'audio_hero_sub': 'Listen to the daily roundup or choose a story below.',
    'audio_episodes_heading': 'Latest AI Newsroom Episodes',
    'continuous_play': 'Continuous play',
    'listen_btn': 'Listen',
    'sleep_label': 'Sleep',
    'sleep_timer': 'Sleep timer',
    'sleep_sub': 'Pause playback automatically',
    'sleep_off': 'Off',
    'cancel': 'Cancel',
    'share': 'Share',
    'save': 'Save',
    'saved': 'Saved',
    'photo_via': 'Photo via',
    'more_on_story': 'More on this story',
    'related_stories': 'Related Stories',
    'more_from': 'More from Imole Media House',
    'previous_story': 'Previous Story',
    'next_story': 'Next Story',
    'comments': 'Comments',
    'join_discussion': 'Want to join the discussion?',
    'no_comments': 'No comments yet. Be the first to share your thoughts.',
    'advertise_title': 'Advertise With Imole Media House',
    'partner_with_us': 'Partner With Us',
    'follow_us': 'Follow Imole TV Yoruba',
    'follow_heading': 'Follow Imole Media House',
    'follow_footer': 'Follow IMOLE TV YORUBA & Imole Media House on:',
    'subscribe_free': 'Subscribe Free',
    'advertise_with_us': 'Advertise with us',
    'newsletters_briefings': 'Newsletters & Briefings',
    'audio_podcasts': 'Audio & Podcasts',
    'newsletters': 'Newsletters',
    'about_us': 'About Imole Media House',
    'contact_us': 'Contact Us',
    'editorial_policy': 'Editorial Policy',
    'corrections': 'Corrections',
    'privacy_policy': 'Privacy Policy',
    'terms_of_service': 'Terms of Service',
    'hotline': 'Hotline',
    'desk': 'Desk',
    'email': 'Email',
    'bureaus': 'Our Bureaus',
    'read_more': 'Read more',
    'all_rights': 'All rights reserved.',
    'footer_tagline': 'Independent Nigerian, Yorùbá, and international news, radio & TV.',
    'latest_stories': 'Latest stories',
    'no_search_results': 'Sorry, there are no results for',
    'search_tip': 'Check your spelling or try a broader Nigerian, Yorùbá, or world news keyword.',
    'auth_signin_title': 'Enter your email address to sign in or create an account',
    'auth_register_title': 'Create your Imole Media House account',
    'auth_continue': 'Continue',
    'auth_google': 'Continue with Google',
    'auth_or': 'or',
    'auth_help': 'Get help signing in',
    'auth_new_to': 'New to Imole Media House?',
    'auth_register_free': 'Register for free',
    'auth_have_account': 'Already have an account?',
    'auth_first_name': 'First name',
    'auth_optional': '(optional)',
    'auth_email_placeholder': 'Email',
    'sub_page_kicker': 'Imole Media House newsletters · Ìròyìn Akékàká',
    'sub_page_title': 'Subscribe to our news briefings',
    'sub_page_sub': 'Get the latest Nigerian, Oyo & Osun, Yorùbá, and global reporting delivered free to your inbox.',
    'sub_from_newsroom': 'From the newsroom',
    'lang_badge_normal': 'Bilingual',
    'lang_badge_english': 'English',
    'lang_badge_yoruba': 'Yorùbá',
    'edition_language': 'Edition Language',
    'read_in': 'Read in',
    'desk_names': {},
    'desk_descriptions': {},
}

_UI_YO = {
    'html_lang': 'yo',
    'home': 'Ilé',
    'audio': 'Ohùn',
    'more': 'Àwọn Mìíràn',
    'register': 'Forúkọsílẹ̀',
    'sign_in': 'Wọlé',
    'sign_out': 'Jáde',
    'newsroom': 'Ilé Ìròyìn',
    'my_account': 'Àkọọ́lẹ̀ Mi',
    'search': 'Ṣàwárí',
    'search_placeholder': 'Ṣàwárí ìròyìn, kókó àti bẹ́ẹ̀ bẹ́ẹ̀ lọ',
    'latest': 'Ìròyìn Tuntun',
    'most_read': 'Èyí Tí A Kà Jùlọ',
    'latest_news': 'Àwọn Ìròyìn Tuntun',
    'top_story': 'Ìròyìn pàtàkì',
    'explore_topics': 'Ṣàwárí Àwọn Kókó',
    'only_from': 'Láti Ọwọ́ Imole Media House Nìkan',
    'spotlight': 'Àfiyèsí Pàtàkì',
    'video_section': 'Wò Fídíò & Ìgbóhùnsáfẹ́fẹ́',
    'all_videos': 'Gbogbo Fídíò',
    'all_prefix': 'Gbogbo',
    'breaking': 'Ìròyìn Àkọ́kọ́',
    'at_a_glance': 'Kókó Ìròyìn',
    'listen_story': 'Gbọ́ Ìròyìn Yìí',
    'daily_roundup': 'Àkójọpọ̀ Ìròyìn Ojoojúmọ́',
    'audio_hero_kicker': 'OHÙN',
    'audio_hero_title': 'Yàrá Ìgbọ́ròyìn',
    'audio_hero_sub': 'Gbọ́ àkójọpọ̀ ìròyìn ojoojúmọ́ tàbí yan ìròyìn kan nísàlẹ̀.',
    'audio_episodes_heading': 'Àwọn Ìgbóhùnsáfẹ́fẹ́ Tuntun',
    'continuous_play': 'Ìtẹ̀síwájú Ohùn',
    'listen_btn': 'Gbọ́',
    'sleep_label': 'Àkókò Ìsinmi',
    'sleep_timer': 'Àkókò Ìsinmi',
    'sleep_sub': 'Dá ohùn dúró fúnra rẹ̀',
    'sleep_off': 'Pa á',
    'cancel': 'Fagilé',
    'share': 'Pín',
    'save': 'Fipamọ́',
    'saved': 'Ti Fipamọ́',
    'photo_via': 'Fọ́tò láti ọwọ́',
    'more_on_story': 'Síwájú lórí ìròyìn yìí',
    'related_stories': 'Àwọn Ìròyìn Tí Ó Jọ Mọ́ Ọn',
    'more_from': 'Àwọn Ìròyìn Mìíràn láti Imole Media House',
    'previous_story': 'Ìròyìn Tẹ́lẹ̀',
    'next_story': 'Ìròyìn Tókàn',
    'comments': 'Àwọn Àsọyé',
    'join_discussion': 'Ṣé o fẹ́ kópa nínú ìjíròrò?',
    'no_comments': 'Kò sí àsọyé síbẹ̀. Jẹ́ ẹni àkọ́kọ́ láti sọ èrò rẹ.',
    'advertise_title': 'Polówó Ọjà Pẹ̀lú Imole Media House',
    'partner_with_us': 'Bá Wa Ṣiṣẹ́ Pọ̀',
    'follow_us': 'Tẹ̀lé Imole TV Yorùbá',
    'follow_heading': 'Tẹ̀lé Imole Media House',
    'follow_footer': 'Tẹ̀lé IMOLE TV YORÙBÁ àti Imole Media House lórí:',
    'subscribe_free': 'Forúkọsílẹ̀ Lọ́fẹ̀ẹ́',
    'advertise_with_us': 'Polówó pẹ̀lú wa',
    'newsletters_briefings': 'Ìwé Ìròyìn & Àkójọpọ̀',
    'audio_podcasts': 'Ohùn & Pọ́dkáàsì',
    'newsletters': 'Ìwé Ìròyìn',
    'about_us': 'Nípa Imole Media House',
    'contact_us': 'Kàn Sí Wa',
    'editorial_policy': 'Ìlànà Ìròyìn',
    'corrections': 'Àtúnṣe Ìròyìn',
    'privacy_policy': 'Ìlànà Àṣírí',
    'terms_of_service': 'Àwọn Òfin Ìlò',
    'hotline': 'Ìpè Kíákíá',
    'desk': 'Tábìlì Ìròyìn',
    'email': 'Ímeèlì',
    'bureaus': 'Àwọn Ọ́fíìsì Wa',
    'read_more': 'Kà Síwájú',
    'all_rights': 'Gbogbo ẹ̀tọ́ wà ní ìpamọ́.',
    'footer_tagline': 'Ìròyìn olómìnira láti Nàìjíríà, ilẹ̀ Yorùbá àti àgbáyé — rédíò àti tẹlifíṣọ̀n.',
    'latest_stories': 'Àwọn ìròyìn tuntun',
    'no_search_results': 'Má bínú, kò sí èsì kankan fún',
    'search_tip': 'Ṣàyẹ̀wò sípẹ́lì rẹ tàbí lo ọ̀rọ̀ ìwárí mìíràn nípa Nàìjíríà, Yorùbá, tàbí àgbáyé.',
    'auth_signin_title': 'Tẹ àdírẹ́sì ímeèlì rẹ láti wọlé tàbí ṣẹ̀dá àkọọ́lẹ̀',
    'auth_register_title': 'Ṣẹ̀dá àkọọ́lẹ̀ Imole Media House rẹ',
    'auth_continue': 'Tẹ̀síwájú',
    'auth_google': 'Tẹ̀síwájú pẹ̀lú Google',
    'auth_or': 'tàbí',
    'auth_help': 'Gba ìrànlọ́wọ́ láti wọlé',
    'auth_new_to': 'Tuntun sí Imole Media House?',
    'auth_register_free': 'Forúkọsílẹ̀ lọ́fẹ̀ẹ́',
    'auth_have_account': 'Ṣé o ti ní àkọọ́lẹ̀ tẹ́lẹ̀?',
    'auth_first_name': 'Orúkọ àkọ́kọ́',
    'auth_optional': '(kì í ṣe dandan)',
    'auth_email_placeholder': 'Àdírẹ́sì ímeèlì',
    'sub_page_kicker': 'Ìwé ìròyìn Imole Media House · Ìròyìn Akékàká',
    'sub_page_title': 'Forúkọsílẹ̀ fún àkójọpọ̀ ìròyìn wa',
    'sub_page_sub': 'Gba ìròyìn tuntun láti Nàìjíríà, Ọ̀yọ́, Ọ̀ṣun, ilẹ̀ Yorùbá àti àgbáyé lọ́fẹ̀ẹ́ sínú ímeèlì rẹ.',
    'sub_from_newsroom': 'Láti Ilé Ìròyìn',
    'lang_badge_normal': 'Èdè Méjì',
    'lang_badge_english': 'Gẹ̀ẹ́sì',
    'lang_badge_yoruba': 'Yorùbá',
    'edition_language': 'Èdè Ìròyìn',
    'read_in': 'Kà ní',
    'desk_names': {
        'news': 'Ìròyìn',
        'yoruba': 'Ìròyìn Yorùbá',
        'nigeria': 'Nàìjíríà',
        'politics': 'Òṣèlú',
        'business': 'Ọrọ̀ Ajé',
        'sports': 'Eré Ìdárayá',
        'entertainment': 'Ìnàjú',
        'world': 'Àgbáyé',
        'africa': 'Áfíríkà',
        'technology': 'Ìmọ̀ Ẹ̀rọ',
        'culture': 'Àṣà & Ìṣe',
        'security': 'Ààbò',
        'education': 'Ẹ̀kọ́',
        'educational': 'Ẹ̀kọ́',
        'health': 'Ìlera',
        'earth': 'Ayé & Ojú Ọjọ́',
        'opinion': 'Èrò & Àgbéyẹ̀wò',
        'videos': 'Fídíò',
        'science': 'Ìmọ̀ Sáyẹ́ǹsì',
        'lifestyle': 'Ìgbésí Ayé',
        'metro': 'Ìlú & Àgbègbè',
        'breaking': 'Ìròyìn Kíákíá',
    },
    'desk_descriptions': {
        'news': 'Ìròyìn tuntun láti Nàìjíríà, Ọ̀yọ́, Ọ̀ṣun àti àgbáyé láti ọwọ́ Imole Media House.',
        'yoruba': 'Ìròyìn Akékàká ní èdè Yorùbá — Ògbómọ̀ṣọ́, Ìbàdàn, Èjìgbò, Nàìjíríà àti àgbáyé.',
        'nigeria': 'Ìpínlẹ̀ Ọ̀yọ́, Ọ̀ṣun, Èkó, Àbújá àti gbogbo ìpínlẹ̀ mẹ́rìndínlógójì ní Nàìjíríà.',
        'politics': 'Ìṣàkóso, Aso Rock, Ilé Ìgbìmọ̀ Aṣòfin, ìdìbò 2027 àti ìbáṣepọ̀ àgbáyé.',
        'business': 'Ọrọ̀ ajé Nàìjíríà, CBN, Náírà, ọjà, iṣẹ́ àgbẹ̀, epo àti báǹkì.',
        'sports': 'Super Eagles, Super Falcons, NPFL, Shooting Stars (3SC), Premier League àti ẹ̀ṣẹ́.',
        'entertainment': 'Fíìmù Yorùbá, Nollywood, Afrobeats, Fújì, orin ìyìn àti àṣà ìgbàlódé.',
        'world': 'Àwọn ìròyìn pàtàkì láti Yúróòpù, Amẹ́ríkà, Àárín Gbùngbùn Ìlà-Oòrùn àti Éṣíà.',
        'africa': 'Ìròyìn káàkiri Ìwọ̀-Oòrùn, Ìlà-Oòrùn, Àríwá àti Gúúsù Áfíríkà.',
        'technology': 'Ọgbọ́n àtọwọ́dá (AI), fintech, ìbánisọ̀rọ̀ àti ìmọ̀ ẹ̀rọ ìgbàlódé.',
        'culture': 'Ìṣẹ̀dálẹ̀ Yorùbá, ààfin àwọn Ọba, ìwé, ọdún ìbílẹ̀ àti ìgbàgbọ́.',
        'security': 'Àmọ̀tẹ́kùn, ọlọ́pàá, ológun, ìdájọ́ òdodo àti ààbò agbègbè.',
        'videos': 'Fídíò ìgbóhùnsáfẹ́fẹ́ Imole TV àti àwọn ìròyìn àwòrán.',
        'education': 'LAUTECH, UI, OAU, àwọn yunifásítì Nàìjíríà, WAEC, JAMB àti ètò ẹ̀kọ́.',
        'health': 'Ìlera aráàlú, ilé ìwòsàn, òògùn àti ìtọ́jú ara.',
        'earth': 'Ojú ọjọ́, ìyípadà ojú-ọjọ́, iṣẹ́ àgbẹ̀ àti agbára oòrùn.',
        'opinion': 'Àgbéyẹ̀wò jíjinlẹ̀, èrò àwọn òǹkọ̀wé àti ìtúpalẹ̀ ìròyìn.',
        'science': 'Ìwádìí ìmọ̀ sáyẹ́ǹsì, òfurufú àti ìmọ̀ tuntun.',
    },
}


def normalize_site_language_mode(raw: str | None) -> str:
    val = str(raw or 'normal').strip().lower()
    if val in ('en', 'english', 'all_english', 'english_only'):
        return 'english'
    if val in ('yo', 'yoruba', 'all_yoruba', 'yoruba_only'):
        return 'yoruba'
    return 'normal'


def resolve_effective_language_mode(settings: dict | None, request_obj=None) -> str:
    """Resolve active language mode from Admin default + optional reader switcher preference."""
    st = settings or {}
    admin_default = normalize_site_language_mode(st.get('site_language_mode', 'normal'))
    if st.get('enable_language_switcher', '0') == '1' and request_obj is not None:
        q_lang = (request_obj.args.get('lang') or '').strip().lower()
        if q_lang in ('normal', 'english', 'yoruba', 'en', 'yo'):
            return normalize_site_language_mode(q_lang)
        c_lang = (request_obj.cookies.get('imole_lang') or '').strip().lower()
        if c_lang in ('normal', 'english', 'yoruba', 'en', 'yo'):
            cur_ver = str(st.get('site_language_version') or '1').strip()
            c_ver = (request_obj.cookies.get('imole_lang_v') or '').strip()
            # Only honor a reader's saved cookie if it matches the current admin language epoch
            # (or legacy v1 before any admin epoch bump).
            if (cur_ver == '1' and not c_ver) or (c_ver and c_ver == cur_ver):
                return normalize_site_language_mode(c_lang)
    return admin_default


def get_ui_strings(lang_mode: str) -> dict:
    return _UI_YO if normalize_site_language_mode(lang_mode) == 'yoruba' else _UI_EN


def localize_desk_name(slug: str | None, fallback_name: str, lang_mode: str) -> str:
    if normalize_site_language_mode(lang_mode) != 'yoruba':
        return fallback_name
    key = (slug or '').strip().lower()
    if key in _UI_YO['desk_names']:
        return _UI_YO['desk_names'][key]
    fb_key = (fallback_name or '').strip().lower()
    return _UI_YO['desk_names'].get(fb_key, fallback_name)


def localize_desk_description(slug: str | None, fallback_desc: str, lang_mode: str) -> str:
    if normalize_site_language_mode(lang_mode) != 'yoruba':
        return fallback_desc
    return _UI_YO['desk_descriptions'].get((slug or '').strip().lower(), fallback_desc)


def format_timeago_localized(dt, lang_mode: str = 'normal') -> str:
    """Format relative timestamp in crisp English or authentic Yorùbá."""
    from app.utils.helpers import time_ago

    if normalize_site_language_mode(lang_mode) != 'yoruba':
        return time_ago(dt)
    if not dt:
        return ''
    now = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    sec = max(0, int((now - dt).total_seconds()))
    if sec < 60:
        return 'Nísinsìnyí'
    if sec < 3600:
        mins = sec // 60
        return f'Ìṣẹ́jú {mins} sẹ́yìn'
    if sec < 86400:
        hrs = sec // 3600
        return f'Wákàtí {hrs} sẹ́yìn'
    if sec < 604800:
        days = sec // 86400
        return f'Ọjọ́ {days} sẹ́yìn'
    months_yo = {
        1: 'Ṣẹ́rẹ́', 2: 'Èrèlé', 3: 'Ẹrẹ̀nà', 4: 'Ìgbé', 5: 'Ẹ̀bibi', 6: 'Òkúdu',
        7: 'Agẹmọ', 8: 'Ògún', 9: 'Ọwẹ́wẹ̀', 10: 'Ọ̀wàrà', 11: 'Bélú', 12: 'Ọ̀pẹ',
    }
    return f'{dt.day} {months_yo.get(dt.month, dt.strftime("%b"))} {dt.year}'


def format_reading_time_localized(raw_label: str, lang_mode: str = 'normal') -> str:
    if normalize_site_language_mode(lang_mode) != 'yoruba':
        return raw_label or ''
    m = re.search(r'(\d+)', str(raw_label or ''))
    if not m:
        return raw_label or ''
    return f'Ìṣẹ́jú {m.group(1)} láti kà'


def apply_language_filter(query, article_model, lang_mode: str):
    """Apply site-wide language filtering to an Article SQLAlchemy query.

    - 'english': strictly English stories (language != 'yo').
    - 'yoruba': native Yorùbá stories PLUS any English story that has a cached Yorùbá translation
      in `article_translations`, so every translated story appears seamlessly across the whole site!
    - 'normal': all published stories (bilingual).
    """
    mode = normalize_site_language_mode(lang_mode)
    if mode == 'english':
        return query.filter(or_(article_model.language.is_(None), article_model.language != 'yo'))
    if mode == 'yoruba':
        try:
            from sqlalchemy.orm import aliased
            from app.models.translation import ArticleTranslation
            tr_alias = aliased(ArticleTranslation)
            has_yo_tr = exists().where(
                tr_alias.article_id == article_model.id,
                tr_alias.language == 'yo',
            )
            return query.filter(or_(article_model.language == 'yo', has_yo_tr))
        except Exception:
            return query.filter(article_model.language == 'yo')
    return query
