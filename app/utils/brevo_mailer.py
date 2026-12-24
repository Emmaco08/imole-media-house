"""
Imole Media House (THE LIGHT · Ìròyìn Akékàká) — Brevo Transactional Email Engine & Broadcast HTML Email Templates.

Uses Brevo REST API v3 (https://api.brevo.com/v3/smtp/email) directly with zero heavy SDKs
for ultra-fast serverless cold-start performance on Vercel.
"""

import html
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

BREVO_SMTP_URL = 'https://api.brevo.com/v3/smtp/email'
BREVO_CONTACTS_URL = 'https://api.brevo.com/v3/contacts'

TOPIC_LABELS = {
    'breaking': 'Breaking Alerts',
    'yoruba': 'Ìròyìn Yorùbá',
    'nigeria': 'Nigeria & Oyo/Osun',
    'politics': 'Politics',
    'business': 'Business & Markets',
    'sports': 'Sports',
    'world': 'World & Africa',
    'entertainment': 'Entertainment & Culture',
}


def resolve_brevo_config(settings: dict | None = None) -> dict:
    """Resolve active Brevo API key, sender email, sender name, reply-to, list ID, and site identity."""
    s = settings or {}
    api_key = (s.get('brevo_api_key') or '').strip() or (os.getenv('BREVO_API_KEY') or '').strip()
    sender_email = (
        (s.get('brevo_sender_email') or '').strip()
        or (os.getenv('BREVO_SENDER_EMAIL') or '').strip()
        or 'newsroom@imolemediahouse.com.ng'
    )
    sender_name = (
        (s.get('brevo_sender_name') or '').strip()
        or (os.getenv('BREVO_SENDER_NAME') or '').strip()
        or (s.get('site_name') or 'Imole Media House').strip()
    )
    reply_to = (
        (s.get('brevo_reply_to') or '').strip()
        or (s.get('email') or 'ojasopeproduction@gmail.com').strip()
    )
    raw_list_id = (s.get('brevo_list_id') or '').strip() or (os.getenv('BREVO_LIST_ID') or '').strip()
    try:
        list_id = int(raw_list_id) if raw_list_id else None
    except ValueError:
        list_id = None

    site_name = (s.get('site_name') or 'Imole Media House').strip()
    site_domain = (s.get('custom_domain') or 'imolemediahouse.com.ng').strip()
    live_base_url = (s.get('site_url') or os.getenv('SITE_URL') or 'https://www.imolemediahouse.com.ng').rstrip('/')

    return {
        'api_key': api_key,
        'sender_email': sender_email,
        'sender_name': sender_name,
        'reply_to': reply_to,
        'list_id': list_id,
        'site_name': site_name,
        'site_domain': site_domain,
        'site_url': live_base_url,
        'phone_primary': (s.get('phone_primary') or '08036956116').strip(),
        'email': (s.get('email') or 'ojasopeproduction@gmail.com').strip(),
    }


def _e(text) -> str:
    return html.escape(str(text or ''), quote=True)


def _bbc_email_shell(
    *,
    preheader: str,
    body_html: str,
    cfg: dict,
    unsubscribe_url: str | None = None,
    edition_label: str = 'NEWSROOM',
) -> str:
    security = edition_label == 'ACCOUNT SECURITY'
    paper, ink, line = ('#0d0d0d', '#f5f3ef', '#2f2d29') if security else ('#faf9f6', '#141311', '#e2ddd4')
    site = _e(cfg['site_name'])
    logo_file = 'email-logo-dark.png' if security else 'email-logo-light.png'
    logo_url = f"{_e(cfg['site_url'])}/static/images/{logo_file}"
    footer = (
        'You received this email because someone requested a verification code. '
        'If this wasn’t you, ignore the email.'
    ) if security else f"{site} (THE LIGHT) &middot; {_e(cfg['site_domain'])}"
    if unsubscribe_url:
        footer += f' &middot; <a style="color:inherit" href="{_e(unsubscribe_url)}">Unsubscribe</a>'
    return f"""<!doctype html>
<html lang="en"><head><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{site}</title>
<style>
body,table,td,a {{-webkit-text-size-adjust:100%;overflow-wrap:anywhere}}
table {{border-collapse:collapse}}
@media only screen and (max-width:480px) {{
  .email-wrap {{padding:22px 16px!important}}
  .email-thumb {{display:none!important}}
  .email-content h1 {{font-size:25px!important;line-height:1.2!important}}
  .email-content p {{font-size:16px!important;line-height:1.5!important}}
}}
</style></head>
<body style="margin:0;background:{paper};color:{ink};font:16px/1.5 Arial,sans-serif">
<div style="display:none;max-height:0;overflow:hidden">{_e(preheader)}</div>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" bgcolor="{paper}">
<tr><td height="5" bgcolor="#C8102E" style="font-size:0;line-height:0">&nbsp;</td></tr>
<tr><td height="2" bgcolor="#F4CE14" style="font-size:0;line-height:0">&nbsp;</td></tr>
<tr><td class="email-wrap" align="center" style="padding:36px 16px;color:{ink}">
<div class="email-content" style="max-width:560px;margin:auto;text-align:left">
<div style="text-align:center;margin:0 0 28px">
<a href="{_e(cfg['site_url'])}" aria-label="{site}" style="text-decoration:none;display:inline-block">
  <img src="{logo_url}" alt="{site} — The Light" width="240" style="display:block;max-width:240px;height:auto;border:0;margin:0 auto">
</a>
<div style="border-block:1px solid {line};padding:10px 0;font-size:11px;font-weight:bold;letter-spacing:2px;margin-top:20px;color:{'#F4CE14' if security else '#C8102E'}">{_e(edition_label)}</div></div>
{body_html}
<p style="border-top:1px solid {line};margin-top:28px;padding-top:18px;font-size:14px;color:{'#bbbbbb' if security else '#535353'}">{footer}</p>
</div></td></tr></table></body></html>"""


def render_otp_email(code: str, first_name: str | None, cfg: dict, purpose: str = 'login') -> tuple[str, str, str]:
    """Build (subject, html_content, text_content) for a BBC-grade 6-digit passwordless OTP email."""
    action_text = "confirm your new account on" if purpose == 'register' else "sign in to"
    subject = f"Verify your identity with {cfg['site_name']}"
    name = f",<br><strong>{_e(first_name)}</strong>" if first_name else ''
    body = f"""
    <h1 style="font-size:26px;line-height:1.25;font-weight:400;text-align:center">Please verify your identity{name}</h1>
    <div style="border:1px solid #525252;border-radius:6px;padding:22px">
      Use this code to {action_text} {_e(cfg['site_name'])}.
      <p style="text-align:center;font:32px monospace;letter-spacing:5px;margin:24px 0">{_e(code)}</p>
      <p>This code is valid for <strong>10 minutes</strong> and can only be used once.</p>
      <strong>Don’t share this code with anyone.</strong> We’ll never ask for it by phone or email.
      <p style="margin-bottom:0">Thanks,<br>The {_e(cfg['site_name'])} team</p>
    </div>"""
    html_out = _bbc_email_shell(
        preheader="Your one-time verification code expires in 10 minutes.",
        body_html=body,
        cfg=cfg,
        edition_label='ACCOUNT SECURITY',
    )
    text_out = (
        f"Your {cfg['site_name']} verification code is: {code}\n\n"
        f"Enter this 6-digit code to {action_text} {cfg['site_name']}. It expires in 10 minutes.\n"
        f"If you did not request this code, please ignore this email."
    )
    return subject, html_out, text_out


def render_welcome_subscriber_email(
    first_name: str | None,
    topics: list[str],
    unsubscribe_url: str,
    top_articles: list,
    cfg: dict,
    base_url: str | None = None,
) -> tuple[str, str, str]:
    """Build (subject, html_content, text_content) for the BBC-grade Welcome Briefing email."""
    live_root = (base_url or cfg['site_url']).rstrip('/')
    greeting = f"Welcome, {_e(first_name)}" if first_name else f"Welcome to {_e(cfg['site_name'])}"
    subject = f"Welcome to {cfg['site_name']} — Your briefing is ready"

    topic_badges = ''.join(
        f'<span style="display:inline-block;margin:0 6px 6px 0;padding:4px 10px;background-color:#000000;color:#FFFFFF;'
        f'font-size:11px;font-weight:700;letter-spacing:0.6px;text-transform:uppercase;">{_e(TOPIC_LABELS.get(t, t.title()))}</span>'
        for t in (topics or ['breaking', 'nigeria', 'business'])
    )

    stories_html = ''
    if top_articles:
        lead = top_articles[0]
        lead_url = f"{live_root}/article/{lead.slug}"
        lead_cat = _e(lead.category.name if getattr(lead, 'category', None) else 'Top Story')
        lead_img_src = urllib.parse.urljoin(live_root + '/', lead.featured_image or '/static/images/logo.jpg')
        lead_block = f"""
          <div style="margin:26px 0 18px 0;border-top:3px solid #000000;padding-top:16px;">
            <p style="margin:0 0 12px 0;font-size:11px;font-weight:800;letter-spacing:1.2px;text-transform:uppercase;color:#000000;">Leading Today's Front Page</p>
            <a href="{_e(lead_url)}" style="display:block;text-decoration:none;margin-bottom:12px;">
              <img src="{_e(lead_img_src)}" width="544" alt="{_e(lead.title)}" style="display:block;width:100%;max-width:544px;height:auto;border:0;background:#f2f2f2;color:#161616;font:16px/1.5 Arial,sans-serif;">
            </a>
            <div style="font-size:11px;font-weight:800;letter-spacing:0.9px;text-transform:uppercase;color:#222222;margin-bottom:4px;">{lead_cat}</div>
            <a href="{_e(lead_url)}" style="font-family:Georgia,'Times New Roman',serif;font-size:21px;font-weight:700;line-height:1.25;color:#000000;text-decoration:none;display:block;margin-bottom:6px;">{_e(lead.title)}</a>
            <p style="margin:0;font-size:14px;line-height:1.55;color:#4A4D50;">{_e(lead.get_excerpt(150))}</p>
          </div>
        """

        rows = []
        for art in top_articles[1:4]:
            art_url = f"{live_root}/article/{art.slug}"
            cat_name = _e(art.category.name if getattr(art, 'category', None) else 'News')
            img_cell = ''
            if getattr(art, 'featured_image', None):
                img_cell = (
                    f'<td class="email-thumb" width="126" valign="top" style="padding-left:14px;">'
                    f'<a href="{_e(art_url)}" style="text-decoration:none;">'
                    f'<img src="{_e(urllib.parse.urljoin(live_root + "/", art.featured_image))}" width="126" height="72" alt="" '
                    f'style="display:block;width:126px;height:72px;object-fit:cover;background:#141414;border:0;">'
                    f'</a></td>'
                )
            rows.append(f"""
              <tr>
                <td style="padding:14px 0;border-top:1px solid #E6E8EA;">
                  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">
                    <tr>
                      <td valign="top">
                        <div style="font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:0.9px;color:#222222;margin-bottom:4px;">{cat_name}</div>
                        <a href="{_e(art_url)}" style="font-family:Georgia,'Times New Roman',serif;font-size:16px;font-weight:700;line-height:1.3;color:#000000;text-decoration:none;display:block;margin-bottom:4px;">{_e(art.title)}</a>
                        <div style="font-size:13px;line-height:1.45;color:#545658;">{_e(art.get_excerpt(105))}</div>
                      </td>
                      {img_cell}
                    </tr>
                  </table>
                </td>
              </tr>
            """)
        stories_html = lead_block + f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">{"".join(rows)}</table>'

    body = f"""
      <p style="margin:0 0 8px 0;font-size:11px;font-weight:800;letter-spacing:1.4px;text-transform:uppercase;color:#222222;">Subscription Confirmed</p>
      <h1 style="margin:0 0 12px 0;font-family:Georgia,'Times New Roman',serif;font-size:30px;font-weight:700;line-height:1.18;color:#000000;">{greeting}</h1>
      <p style="margin:0 0 20px 0;font-size:15px;line-height:1.65;color:#202224;">
        Thank you for joining <strong>{_e(cfg['site_name'])}</strong>. You will receive authoritative, verified breaking news and curated briefings covering Nigeria, Africa, business, sports, and world affairs &mdash; free forever.
      </p>

      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#F6F7F9;border:1px solid #E2E5EA;margin:0 0 22px 0;">
        <tr>
          <td style="padding:16px 18px 10px 18px;">
            <div style="font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:1px;color:#545658;margin-bottom:10px;">Your Active News Desks</div>
            <div>{topic_badges}</div>
          </td>
        </tr>
      </table>

      <table role="presentation" cellspacing="0" cellpadding="0" border="0">
        <tr>
          <td style="background-color:#000000;">
            <a href="{_e(live_root)}" style="display:inline-block;padding:14px 26px;font-size:14px;font-weight:700;color:#FFFFFF;text-decoration:none;letter-spacing:0.3px;">Open Today's Front Page &rarr;</a>
          </td>
        </tr>
      </table>

      {stories_html}
    """
    html_out = _bbc_email_shell(
        preheader=f"You're subscribed to {cfg['site_name']} breaking news & daily briefings.",
        body_html=body,
        cfg=cfg,
        unsubscribe_url=unsubscribe_url,
        edition_label='WELCOME BRIEFING',
    )
    text_out = (
        f"{greeting}!\n\n"
        f"You are now subscribed to {cfg['site_name']}.\n"
        f"Read today's top stories: {live_root}\n"
        f"Unsubscribe anytime: {unsubscribe_url}"
    )
    return subject, html_out, text_out


def render_newsletter_briefing_email(
    subject_line: str,
    intro_note: str,
    articles: list,
    first_name: str | None,
    unsubscribe_url: str,
    cfg: dict,
    base_url: str | None = None,
) -> tuple[str, str, str]:
    """Build a BBC-grade Daily / Breaking News Briefing edition HTML email."""
    live_root = (base_url or cfg['site_url']).rstrip('/')
    today_label = datetime.now(timezone.utc).strftime('%A, %d %B %Y')
    greeting = f"Hello {_e(first_name)}," if first_name else "Hello,"

    lead_html = ''
    rest_rows = []
    if articles:
        lead = articles[0]
        lead_url = f"{live_root}/article/{lead.slug}"
        lead_cat = _e(lead.category.name if getattr(lead, 'category', None) else 'Top Story')
        lead_img_url = urllib.parse.urljoin(live_root + '/', lead.featured_image or '/static/images/logo.jpg')
        lead_html = f"""
          <div style="margin:22px 0 26px 0;padding-bottom:24px;border-bottom:3px solid #000000;">
            <a href="{_e(lead_url)}" style="display:block;margin-bottom:14px;text-decoration:none;">
              <img src="{_e(lead_img_url)}" width="544" alt="{_e(lead.title)}"
                   style="display:block;width:100%;max-width:544px;height:auto;background:#f2f2f2;color:#161616;font:16px/1.5 Arial,sans-serif;border:0;">
            </a>
            <div style="font-size:11px;font-weight:800;letter-spacing:1.1px;text-transform:uppercase;color:#222222;margin-bottom:6px;">{lead_cat}</div>
            <a href="{_e(lead_url)}" style="font-family:Georgia,'Times New Roman',serif;font-size:25px;font-weight:700;line-height:1.22;color:#000000;text-decoration:none;display:block;margin-bottom:8px;">{_e(lead.title)}</a>
            <p style="margin:0 0 16px 0;font-size:15px;line-height:1.6;color:#3A3C3E;">{_e(lead.get_excerpt(190))}</p>
            <a href="{_e(lead_url)}" style="display:inline-block;padding:11px 20px;background-color:#000000;color:#FFFFFF;font-size:13px;font-weight:700;text-decoration:none;">Read Full Story &rarr;</a>
          </div>
        """

        for art in articles[1:7]:
            art_url = f"{live_root}/article/{art.slug}"
            cat_name = _e(art.category.name if getattr(art, 'category', None) else 'News')
            img_cell = ''
            if getattr(art, 'featured_image', None):
                img_cell = (
                    f'<td class="email-thumb" width="130" valign="top" style="padding-left:14px;">'
                    f'<a href="{_e(art_url)}" style="text-decoration:none;">'
                    f'<img src="{_e(urllib.parse.urljoin(live_root + "/", art.featured_image))}" width="130" height="74" alt="" '
                    f'style="display:block;width:130px;height:74px;object-fit:cover;background:#141414;border:0;">'
                    f'</a></td>'
                )
            rest_rows.append(f"""
              <tr>
                <td style="padding:15px 0;border-bottom:1px solid #E6E8EA;">
                  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">
                    <tr>
                      <td valign="top">
                        <div style="font-size:10px;font-weight:800;letter-spacing:0.9px;text-transform:uppercase;color:#222222;margin-bottom:4px;">{cat_name}</div>
                        <a href="{_e(art_url)}" style="font-family:Georgia,'Times New Roman',serif;font-size:16px;font-weight:700;line-height:1.3;color:#000000;text-decoration:none;display:block;margin-bottom:4px;">{_e(art.title)}</a>
                        <div style="font-size:13px;line-height:1.45;color:#545658;">{_e(art.get_excerpt(115))}</div>
                      </td>
                      {img_cell}
                    </tr>
                  </table>
                </td>
              </tr>
            """)

    more_header = (
        '<p style="margin:0 0 6px 0;font-size:11px;font-weight:800;letter-spacing:1.2px;text-transform:uppercase;color:#000000;">More from the newsroom</p>'
        if rest_rows else ''
    )

    body = f"""
      <p style="margin:0 0 6px 0;font-size:11px;font-weight:800;letter-spacing:1.3px;text-transform:uppercase;color:#222222;">{today_label} &middot; Editorial Edition</p>
      <h1 style="margin:0 0 14px 0;font-family:Georgia,'Times New Roman',serif;font-size:28px;font-weight:700;line-height:1.18;color:#000000;">{_e(subject_line)}</h1>
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="border-left:4px solid #222222;background-color:#F8F9FA;margin:0 0 6px 0;">
        <tr>
          <td style="padding:12px 16px;font-size:14px;line-height:1.6;color:#202224;">
            {greeting} {_e(intro_note or 'Here are the essential stories shaping Nigeria, Africa, and the world right now.')}
          </td>
        </tr>
      </table>
      {lead_html}
      {more_header}
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">
        {''.join(rest_rows)}
      </table>
    """
    html_out = _bbc_email_shell(
        preheader=intro_note or f"{cfg['site_name']} Daily News Briefing — {today_label}",
        body_html=body,
        cfg=cfg,
        unsubscribe_url=unsubscribe_url,
        edition_label='DAILY BRIEFING',
    )
    plain_lines = [subject_line, "", intro_note or "Top stories from Imole Media House (The Light):", ""]
    for art in articles[:7]:
        plain_lines.append(f"- {art.title}: {live_root}/article/{art.slug}")
    plain_lines.append(f"\nUnsubscribe: {unsubscribe_url}")
    return subject_line, html_out, "\n".join(plain_lines)


def render_test_email(recipient_email: str, cfg: dict) -> tuple[str, str, str]:
    """Build a crisp Brevo configuration verification receipt email."""
    now_str = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    subject = f"{cfg['site_name']} — Brevo Email Delivery Verified"
    body = f"""
      <p style="margin:0 0 8px 0;font-size:12px;font-weight:700;letter-spacing:1px;text-transform:uppercase;color:#181818;">Delivery Verified</p>
      <h1 style="margin:0 0 12px 0;font-family:Georgia,'Times New Roman',serif;font-size:26px;font-weight:700;line-height:1.2;color:#000000;">Brevo Transactional Email is Active</h1>
      <p style="margin:0 0 20px 0;font-size:15px;line-height:1.6;color:#202224;">
        Your <strong>{_e(cfg['site_name'])}</strong> OTP sign-in and newsletter engine successfully connected to Brevo and delivered this verification message to <strong>{_e(recipient_email)}</strong>.
      </p>
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background:#F6F7F9;border:1px solid #DCDFE4;font-size:13px;">
        <tr><td style="padding:11px 16px;border-bottom:1px solid #E2E5EA;"><strong>Authenticated Sender:</strong> {_e(cfg['sender_name'])} &lt;{_e(cfg['sender_email'])}&gt;</td></tr>
        <tr><td style="padding:11px 16px;border-bottom:1px solid #E2E5EA;"><strong>Reply-To:</strong> {_e(cfg['reply_to'])}</td></tr>
        <tr><td style="padding:11px 16px;border-bottom:1px solid #E2E5EA;"><strong>Active Domain:</strong> {_e(cfg['site_domain'])}</td></tr>
        <tr><td style="padding:11px 16px;border-bottom:1px solid #E2E5EA;"><strong>Brevo List Sync:</strong> {_e(cfg.get('list_id') or 'Not configured')}</td></tr>
        <tr><td style="padding:11px 16px;"><strong>Timestamp:</strong> {now_str}</td></tr>
      </table>
    """
    html_out = _bbc_email_shell(
        preheader=f"Brevo email delivery verified for {cfg['site_name']}.",
        body_html=body,
        cfg=cfg,
        edition_label='VERIFIED',
    )
    return subject, html_out, f"Brevo email delivery verified for {cfg['site_name']} ({now_str})."


def send_brevo_email(*, to_email, subject, html_content, to_name=None, text_content=None,
                     settings=None, tags=None, delivery_token=None):
    """Log newsletter acceptance and an optional image request, never security codes."""
    from flask import has_app_context
    tag = (tags or [''])[0]
    track = tag in ('welcome', 'daily-briefing', 'briefing-preview', 'evening')
    if track and has_app_context() and resolve_brevo_config(settings)['api_key']:
        from app.utils.briefings import reserve
        token = delivery_token or reserve(to_email, tag.replace('-', ' ').title())
        origin = resolve_brevo_config(settings)['site_url']
        pixel = f'<img src="{_e(origin)}/api/mail/open/{token}.gif" width="1" height="1" alt="">'
        html_content = html_content.replace('</body>', pixel + '</body>')
    else:
        token = None

    result = _send_transactional(to_email=to_email, subject=subject, html_content=html_content,
                                  to_name=to_name, text_content=text_content, settings=settings, tags=tags)
    if token and not delivery_token:
        from app.models.studio import Delivery
        from app.extensions import db
        db.session.get(Delivery, token).status = 'sent' if result.get('ok') else 'failed'
        db.session.commit()
    return result


def _send_transactional(
    *,
    to_email: str,
    to_name: str | None = None,
    subject: str,
    html_content: str,
    text_content: str | None = None,
    settings: dict | None = None,
    tags: list[str] | None = None,
) -> dict:
    """Send a single transactional email via Brevo REST API v3."""
    cfg = resolve_brevo_config(settings)
    if not cfg['api_key']:
        return {
            'ok': False,
            'error': 'Brevo API key is not configured yet. Add BREVO_API_KEY in Vercel or Admin > Site Settings.',
        }

    recipient = {'email': to_email.strip()}
    if to_name and to_name.strip():
        recipient['name'] = to_name.strip()[:120]

    payload = {
        'sender': {
            'name': cfg['sender_name'],
            'email': cfg['sender_email'],
        },
        'to': [recipient],
        'replyTo': {
            'email': cfg['reply_to'],
            'name': cfg['sender_name'],
        },
        'subject': subject,
        'htmlContent': html_content,
    }
    if text_content:
        payload['textContent'] = text_content
    if tags:
        payload['tags'] = tags

    req = urllib.request.Request(
        BREVO_SMTP_URL,
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'accept': 'application/json',
            'content-type': 'application/json',
            'api-key': cfg['api_key'],
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            raw = resp.read().decode('utf-8', errors='ignore')
            data = json.loads(raw) if raw else {}
            return {'ok': True, 'message_id': data.get('messageId', '')}
    except urllib.error.HTTPError as e:
        err_body = ''
        try:
            err_body = e.read().decode('utf-8', errors='ignore')[:260]
        except Exception:
            pass
        return {'ok': False, 'error': f'Brevo HTTP {e.code}: {err_body or e.reason}'}
    except Exception as e:
        return {'ok': False, 'error': f'Email network error: {str(e)[:180]}'}


def sync_brevo_contact(
    email: str,
    first_name: str | None = None,
    settings: dict | None = None,
    topics: list[str] | str | None = None,
    source: str | None = None,
) -> None:
    """Best-effort upsert of a subscriber into Brevo Contacts CRM & dedicated Subscribers list."""
    cfg = resolve_brevo_config(settings)
    if not cfg['api_key']:
        return
    payload = {
        'email': email.strip().lower(),
        'updateEnabled': True,
    }
    attrs = {}
    if first_name and first_name.strip():
        attrs['FIRSTNAME'] = first_name.strip()[:120]
    if topics:
        if isinstance(topics, list):
            attrs['TOPICS'] = ', '.join(str(t).strip() for t in topics if str(t).strip())[:250]
        else:
            attrs['TOPICS'] = str(topics).strip()[:250]
    if source and str(source).strip():
        attrs['SOURCE'] = str(source).strip()[:60]
    if attrs:
        payload['attributes'] = attrs
    if cfg.get('list_id'):
        payload['listIds'] = [int(cfg['list_id'])]

    req = urllib.request.Request(
        BREVO_CONTACTS_URL,
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'accept': 'application/json',
            'content-type': 'application/json',
            'api-key': cfg['api_key'],
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            resp.read()
    except Exception:
        pass


def unsubscribe_brevo_contact(email: str, settings: dict | None = None) -> None:
    """Best-effort unlink of an unsubscribed reader from the Brevo Subscribers list."""
    cfg = resolve_brevo_config(settings)
    if not cfg['api_key'] or not cfg.get('list_id'):
        return
    ident = urllib.parse.quote(email.strip().lower(), safe='')
    payload = {'unlinkListIds': [int(cfg['list_id'])]}
    req = urllib.request.Request(
        f'{BREVO_CONTACTS_URL}/{ident}',
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'accept': 'application/json',
            'content-type': 'application/json',
            'api-key': cfg['api_key'],
        },
        method='PUT',
    )
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            resp.read()
    except Exception:
        pass


def send_staff_invitation(email, role, link, settings):
    cfg = resolve_brevo_config(settings)
    subject = f"Join {cfg['site_name']} as {role}"
    body = f"""
        <h1 style="font-size:28px;line-height:1.16">Join the newsroom</h1>
        <p>You’ve been invited to work as <strong>{_e(role)}</strong> at {_e(cfg['site_name'])}.</p>
        <p>Sign in with {_e(email)} to review and accept your invitation.</p>
        <p style="margin:32px 0"><a href="{_e(link)}" style="background:#111;color:white;
        padding:14px 20px;font-weight:bold;text-decoration:none">Review invitation</a></p>
        <p>This private link expires in 72 hours and works once. If you weren’t expecting it, ignore this email.</p>"""
    return send_brevo_email(
        to_email=email, subject=subject, settings=settings, tags=['staff-invitation'],
        html_content=_bbc_email_shell(preheader=subject, body_html=body, cfg=cfg, edition_label='INVITATION'),
        text_content=f'{subject}. Sign in with {email} within 72 hours to accept. {link}',
    )


def render_ai_scheduled_admin_email(
    *,
    articles: list[dict],
    publish_mode: str,
    trigger_type: str,
    admin_name: str | None,
    cfg: dict,
) -> tuple[str, str, str]:
    """Build (subject, html_content, text_content) BBC-style Newsroom Dispatch Alert for Admins."""
    site_name = cfg['site_name']
    site_url = cfg['site_url']
    count = len(articles)
    is_live = (publish_mode or 'auto') == 'auto'
    status_label = 'Published Live' if is_live else 'Saved for Editorial Review'
    trigger_label = 'Scheduled Auto-Desk' if trigger_type == 'scheduled' else 'Desk AI Batch'
    greeting = f"Hello {_e(admin_name.split()[0])}," if admin_name else "Hello Newsroom Admin,"

    subject = f"[{site_name}] {count} new {'story' if count == 1 else 'stories'} added by {trigger_label}"

    rows_html = []
    text_lines = [
        f"{site_name} — {trigger_label} Dispatch",
        f"{count} new {'story' if count == 1 else 'stories'} ({status_label})",
        "",
    ]
    for art in articles[:15]:
        title = str(art.get('title') or 'Untitled story')
        cat = str(art.get('category') or 'News')
        src = str(art.get('source') or 'Partner Wire')
        placement = str(art.get('placement') or 'standard').lower()
        words = int(art.get('word_count') or 0)
        reason = str(art.get('placement_reason') or '')
        view_url = f"{site_url}{art.get('url') or ''}"
        edit_url = f"{site_url}{art.get('edit_url') or '/admin/articles'}"

        badge_bg = '#141518'
        badge_lbl = 'DESK'
        if placement == 'breaking':
            badge_bg = '#222222'
            badge_lbl = 'BREAKING'
        elif placement == 'hero_lead':
            badge_bg = '#000000'
            badge_lbl = 'HERO LEAD'
        elif placement == 'spotlight':
            badge_bg = '#374151'
            badge_lbl = 'SPOTLIGHT'

        words_html = f" &middot; {words:,} words" if words else ""
        reason_html = f'<p style="margin:6px 0 0 0;font-size:12px;line-height:1.5;color:#545658;">{_e(reason)}</p>' if reason else ""

        rows_html.append(f"""
        <tr>
          <td style="padding:16px 0;border-bottom:1px solid #E5E7EB;">
            <div style="margin-bottom:6px;">
              <span style="display:inline-block;padding:2px 7px;background-color:{badge_bg};color:#FFFFFF;font-size:10px;font-weight:800;letter-spacing:0.8px;text-transform:uppercase;margin-right:6px;">{badge_lbl}</span>
              <span style="font-size:11px;font-weight:700;color:#545658;text-transform:uppercase;letter-spacing:0.5px;">{_e(cat)} &middot; {_e(src)}{words_html}</span>
            </div>
            <a href="{_e(view_url if is_live else edit_url)}" style="font-family:Georgia,'Times New Roman',serif;font-size:18px;font-weight:700;line-height:1.3;color:#000000;text-decoration:none;display:block;">{_e(title)}</a>
            {reason_html}
            <div style="margin-top:8px;font-size:12px;font-weight:700;">
              {'<a href="' + _e(view_url) + '" style="color:#000000;text-decoration:underline;margin-right:14px;">Read Live Story &rarr;</a>' if is_live else ''}
              <a href="{_e(edit_url)}" style="color:#222222;text-decoration:underline;">Open in Editor &rarr;</a>
            </div>
          </td>
        </tr>
        """)
        text_lines.append(f"- [{badge_lbl} | {cat}] {title} ({words} words) -> {view_url if is_live else edit_url}")

    body_html = f"""
      <p style="margin:0 0 6px 0;font-size:11px;font-weight:800;letter-spacing:1.2px;text-transform:uppercase;color:#222222;">
        {_e(trigger_label.upper())} &middot; {_e(status_label.upper())}
      </p>
      <h1 style="margin:0 0 12px 0;font-family:Georgia,'Times New Roman',serif;font-size:26px;font-weight:700;line-height:1.22;color:#000000;">
        {count} fresh {'story' if count == 1 else 'stories'} added to {_e(site_name)}
      </h1>
      <p style="margin:0 0 20px 0;font-size:15px;line-height:1.6;color:#2E3033;">
        {greeting} Desk AI has completed an automated editorial run and placed {count} full-length {'report' if count == 1 else 'reports'} into the appropriate homepage and desk sections.
      </p>

      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="border-top:2px solid #000000;">
        {''.join(rows_html)}
      </table>

      <table role="presentation" cellspacing="0" cellpadding="0" border="0" style="margin-top:24px;">
        <tr>
          <td style="background-color:#000000;">
            <a href="{_e(site_url)}/admin/ai-newsroom" style="display:inline-block;padding:12px 22px;color:#FFFFFF;font-size:13px;font-weight:800;letter-spacing:0.4px;text-decoration:none;">
              Open Desk AI Newsroom &rarr;
            </a>
          </td>
          <td width="12">&nbsp;</td>
          <td style="border:1px solid #000000;">
            <a href="{_e(site_url)}/admin/articles" style="display:inline-block;padding:11px 18px;color:#000000;font-size:13px;font-weight:700;text-decoration:none;">
              Manage All Stories
            </a>
          </td>
        </tr>
      </table>
    """

    html_doc = _bbc_email_shell(
        preheader=f"{count} new stories added by {trigger_label} ({status_label}).",
        body_html=body_html,
        cfg=cfg,
        edition_label='DESK AI ALERT',
    )
    return subject, html_doc, "\n".join(text_lines)


def notify_admins_of_ai_dispatch(
    articles: list[dict],
    publish_mode: str = 'auto',
    trigger_type: str = 'scheduled',
    settings: dict | None = None,
) -> dict:
    """Send BBC-grade Brevo dispatch alert email to all active Admins & Superadmins."""
    from app.models.user import User
    from app.models.setting import SiteSetting

    if not articles:
        return {'ok': False, 'sent': 0, 'reason': 'No articles to report'}

    s = settings or SiteSetting.get_all()
    cfg = resolve_brevo_config(s)
    if not cfg['api_key']:
        return {'ok': False, 'sent': 0, 'reason': 'Brevo API key not configured'}

    admins = (
        User.query
        .filter(User.role.in_(['superadmin', 'admin']), User.is_active == True)
        .order_by(User.id.asc())
        .all()
    )
    if not admins:
        return {'ok': False, 'sent': 0, 'reason': 'No active admins found'}

    sent = 0
    seen_emails = set()
    for admin in admins:
        em = (admin.email or '').strip().lower()
        if not em or em in seen_emails:
            continue
        seen_emails.add(em)
        subj, html_body, text_body = render_ai_scheduled_admin_email(
            articles=articles,
            publish_mode=publish_mode,
            trigger_type=trigger_type,
            admin_name=admin.name,
            cfg=cfg,
        )
        res = send_brevo_email(
            to_email=em,
            to_name=admin.name,
            subject=subj,
            html_content=html_body,
            text_content=text_body,
            settings=s,
            tags=['desk-ai-alert', trigger_type],
        )
        if res.get('ok'):
            sent += 1

    return {'ok': sent > 0, 'sent': sent, 'total_admins': len(seen_emails)}
