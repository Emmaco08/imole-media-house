"""Imole Media House — Site-wide Language Mode & Bilingual UI Chrome (Normal / All English / All Yorùbá)."""
from __future__ import annotations

from sqlalchemy import or_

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
    'search_placeholder': 'Search news, topics and more',
    'latest': 'Latest',
    'most_read': 'Most Read',
    'latest_news': 'Latest News',
    'explore_topics': 'Explore Topics',
    'only_from': 'Only from Imole Media House',
    'spotlight': 'Must Read & Spotlight',
    'video_section': 'Watch & Broadcast',
    'breaking': 'Breaking',
    'at_a_glance': 'At a glance',
    'listen_story': 'Listen to this story',
    'daily_roundup': 'Daily news roundup',
    'related_stories': 'Related Stories',
    'follow_us': 'Follow Imole TV Yoruba',
    'contact_us': 'Contact Us',
    'bureaus': 'Our Bureaus',
    'read_more': 'Read more',
    'all_rights': 'All rights reserved.',
    'lang_badge_normal': 'Bilingual',
    'lang_badge_english': 'English',
    'lang_badge_yoruba': 'Yorùbá',
    'desk_names': {},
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
    'search_placeholder': 'Ṣàwárí ìròyìn, kókó àti bẹ́ẹ̀ bẹ́ẹ̀ lọ',
    'latest': 'Ìròyìn Tuntun',
    'most_read': 'Èyí Tí A Kà Jùlọ',
    'latest_news': 'Àwọn Ìròyìn Tuntun',
    'explore_topics': 'Ṣàwárí Àwọn Kókó',
    'only_from': 'Láti Ọwọ́ Imole Media House Nìkan',
    'spotlight': 'Àfiyèsí Pàtàkì',
    'video_section': 'Wò Fídíò & Ìgbóhùnsáfẹ́fẹ́',
    'breaking': 'Ìròyìn Àkọ́kọ́',
    'at_a_glance': 'Kókó Ìròyìn',
    'listen_story': 'Gbọ́ Ìròyìn Yìí',
    'daily_roundup': 'Àkójọpọ̀ Ìròyìn Ojoojúmọ́',
    'related_stories': 'Àwọn Ìròyìn Tí Ó Jọ Mọ́ Ọn',
    'follow_us': 'Tẹ̀lé Imole TV Yorùbá',
    'contact_us': 'Kàn Sí Wa',
    'bureaus': 'Àwọn Ọ́fíìsì Wa',
    'read_more': 'Kà Síwájú',
    'all_rights': 'Gbogbo ẹ̀tọ́ wà ní ìpamọ́.',
    'lang_badge_normal': 'Èdè Méjì',
    'lang_badge_english': 'Gẹ̀ẹ́sì',
    'lang_badge_yoruba': 'Yorùbá',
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
        'health': 'Ìlera',
        'opinion': 'Èrò & Àgbéyẹ̀wò',
        'videos': 'Fídíò',
        'lifestyle': 'Ìgbésí Ayé',
        'metro': 'Ìlú & Àgbègbè',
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
            return normalize_site_language_mode(c_lang)
    return admin_default


def get_ui_strings(lang_mode: str) -> dict:
    return _UI_YO if normalize_site_language_mode(lang_mode) == 'yoruba' else _UI_EN


def localize_desk_name(slug: str | None, fallback_name: str, lang_mode: str) -> str:
    if normalize_site_language_mode(lang_mode) != 'yoruba':
        return fallback_name
    return _UI_YO['desk_names'].get((slug or '').strip().lower(), fallback_name)


def apply_language_filter(query, article_model, lang_mode: str):
    """Apply site-wide language filtering to an Article SQLAlchemy query."""
    mode = normalize_site_language_mode(lang_mode)
    if mode == 'english':
        return query.filter(or_(article_model.language.is_(None), article_model.language != 'yo'))
    if mode == 'yoruba':
        return query.filter(article_model.language == 'yo')
    return query
