"""Unified cloud object storage helper supporting Cloudflare R2, Supabase Storage, and local dev fallback."""
from __future__ import annotations

import io
import json
import mimetypes
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse, urlsplit

import boto3
from botocore.config import Config as BotoConfig
from flask import current_app
from PIL import Image
from werkzeug.utils import secure_filename


def is_s3_r2_configured(app=None) -> bool:
    """Return True when Cloudflare R2 S3 credentials and bucket are configured."""
    cfg = (app or current_app).config
    return bool(
        cfg.get('R2_ACCESS_KEY_ID')
        and cfg.get('R2_SECRET_ACCESS_KEY')
        and cfg.get('R2_BUCKET_NAME')
        and (cfg.get('R2_ENDPOINT_URL') or cfg.get('R2_ACCOUNT_ID'))
    )


def is_supabase_storage_configured(app=None) -> bool:
    """Return True when Supabase Storage URL, service-role key, and bucket are configured."""
    cfg = (app or current_app).config
    url = (cfg.get('SUPABASE_URL') or os.getenv('SUPABASE_URL') or '').strip()
    key = (cfg.get('SUPABASE_SERVICE_ROLE_KEY') or os.getenv('SUPABASE_SERVICE_ROLE_KEY') or '').strip()
    bucket = (cfg.get('SUPABASE_STORAGE_BUCKET') or os.getenv('SUPABASE_STORAGE_BUCKET') or '').strip()
    return bool(url and key and bucket)


def is_r2_configured(app=None) -> bool:
    """Return True when persistent cloud storage (Cloudflare R2 OR Supabase Storage) is configured."""
    return is_s3_r2_configured(app) or is_supabase_storage_configured(app)


def _supabase_cfg(app=None) -> tuple[str, str, str]:
    cfg = (app or current_app).config
    url = (cfg.get('SUPABASE_URL') or os.getenv('SUPABASE_URL') or '').strip().rstrip('/')
    key = (cfg.get('SUPABASE_SERVICE_ROLE_KEY') or os.getenv('SUPABASE_SERVICE_ROLE_KEY') or '').strip()
    bucket = (cfg.get('SUPABASE_STORAGE_BUCKET') or os.getenv('SUPABASE_STORAGE_BUCKET') or 'imole-media').strip()
    return url, key, bucket


def get_media_cdn_url(app=None) -> str:
    """Return configured Cloudflare Edge Media CDN origin (e.g. https://media.imolemediahouse.com.ng)."""
    try:
        cfg = (app or current_app).config
        val = cfg.get('MEDIA_CDN_URL')
    except RuntimeError:
        val = None
    return (val or os.getenv('MEDIA_CDN_URL') or '').strip().rstrip('/')


def _supabase_public_url(object_key: str, app=None, direct: bool = False) -> str:
    sb_url, _, bucket = _supabase_cfg(app)
    clean_key = str(object_key or '').lstrip('/')
    encoded = urllib.parse.quote(clean_key, safe='/')
    if not direct:
        cdn_base = get_media_cdn_url(app)
        if cdn_base:
            return f'{cdn_base}/{encoded}'
    return f'{sb_url}/storage/v1/object/public/{bucket}/{encoded}'


def rewrite_media_cdn_url(url: str | None, app=None) -> str:
    """Rewrite a raw Supabase Storage public URL to the configured Cloudflare Edge Media CDN origin."""
    raw = (url or '').strip()
    if not raw:
        return raw
    cdn_base = get_media_cdn_url(app)
    if not cdn_base:
        return raw
    sb_url, _, bucket = _supabase_cfg(app)
    if not sb_url or not bucket:
        return raw
    prefix = f'{sb_url}/storage/v1/object/public/{bucket}/'
    if raw.startswith(prefix):
        return f'{cdn_base}/{raw[len(prefix):]}'
    return raw


def get_r2_endpoint_url(app=None) -> str:
    """Build the Cloudflare R2 S3-compatible endpoint URL."""
    cfg = (app or current_app).config
    explicit = (cfg.get('R2_ENDPOINT_URL') or '').strip()
    if explicit:
        return explicit.rstrip('/')
    account_id = (cfg.get('R2_ACCOUNT_ID') or '').strip()
    return f'https://{account_id}.r2.cloudflarestorage.com'


def get_r2_client(app=None):
    """Create a boto3 S3 client configured for Cloudflare R2."""
    cfg = (app or current_app).config
    return boto3.client(
        service_name='s3',
        endpoint_url=get_r2_endpoint_url(app),
        aws_access_key_id=cfg.get('R2_ACCESS_KEY_ID'),
        aws_secret_access_key=cfg.get('R2_SECRET_ACCESS_KEY'),
        region_name='auto',
        config=BotoConfig(signature_version='s3v4'),
    )


def _use_s3_r2(app=None) -> bool:
    """Use S3 R2 branch when R2 creds exist or when unit tests monkeypatch is_r2_configured without Supabase."""
    return is_s3_r2_configured(app) or (is_r2_configured(app) and not is_supabase_storage_configured(app))


def get_cloud_public_url(object_key: str, app=None) -> str:
    """Build the public CDN URL for an object stored in Cloudflare R2 or Supabase Storage."""
    clean_key = str(object_key or '').lstrip('/')
    if _use_s3_r2(app):
        cfg = (app or current_app).config
        public_base = (cfg.get('R2_PUBLIC_URL') or '').strip().rstrip('/')
        if not public_base:
            public_base = f"{get_r2_endpoint_url(app)}/{cfg['R2_BUCKET_NAME']}"
        return f'{public_base}/{clean_key}'
    if is_supabase_storage_configured(app):
        return _supabase_public_url(clean_key, app)
    return f'/uploads/{clean_key}'


def _supabase_put_bytes(
    object_key: str,
    data: bytes,
    content_type: str,
    cache_control_seconds: int = 31536000,
    app=None,
) -> str:
    """Upload bytes to Supabase Storage REST API with upsert + immutable cache headers."""
    sb_url, sb_key, bucket = _supabase_cfg(app)
    clean_key = str(object_key or '').lstrip('/')
    encoded = urllib.parse.quote(clean_key, safe='/')
    endpoint = f'{sb_url}/storage/v1/object/{bucket}/{encoded}'
    req = urllib.request.Request(
        endpoint,
        data=data,
        method='POST',
        headers={
            'Authorization': f'Bearer {sb_key}',
            'apikey': sb_key,
            'Content-Type': content_type or 'application/octet-stream',
            'x-upsert': 'true',
            'cache-control': str(int(cache_control_seconds)),
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        resp.read(256)
    return _supabase_public_url(clean_key, app)


def put_object_to_cloud(
    object_key: str,
    data: bytes,
    content_type: str = 'application/octet-stream',
    cache_control: str = 'public, max-age=31536000, immutable',
    metadata: dict | None = None,
    app=None,
) -> tuple[str, str]:
    """
    Upload arbitrary bytes to Cloudflare R2 or Supabase Storage.
    Returns `(public_url, provider)` where provider is `'r2'` or `'supabase'`.
    """
    clean_key = str(object_key or '').lstrip('/')
    if _use_s3_r2(app):
        cfg = (app or current_app).config
        client = get_r2_client() if app is None else get_r2_client(app)
        kwargs = {
            'Bucket': cfg['R2_BUCKET_NAME'],
            'Key': clean_key,
            'Body': data,
            'ContentType': content_type,
            'CacheControl': cache_control,
        }
        if metadata:
            kwargs['Metadata'] = {str(k): str(v) for k, v in metadata.items()}
        client.put_object(**kwargs)
        return get_cloud_public_url(clean_key, app), 'r2'

    if is_supabase_storage_configured(app):
        pub_url = _supabase_put_bytes(clean_key, data, content_type, cache_control_seconds=31536000, app=app)
        if metadata:
            try:
                meta_bytes = json.dumps({str(k): str(v) for k, v in metadata.items()}, separators=(',', ':')).encode('utf-8')
                _supabase_put_bytes(f'{clean_key}.meta.json', meta_bytes, 'application/json', cache_control_seconds=31536000, app=app)
            except Exception:
                pass
        return pub_url, 'supabase'

    raise RuntimeError('No cloud object storage backend configured')


def head_object_in_cloud(object_key: str, app=None) -> dict | None:
    """
    Check if `object_key` exists in Cloudflare R2 or Supabase Storage without downloading the full asset.
    Returns `{'url', 'content_length', 'metadata', 'storage'}` if found, else `None`.
    """
    clean_key = str(object_key or '').lstrip('/')
    if _use_s3_r2(app):
        cfg = (app or current_app).config
        try:
            client = get_r2_client() if app is None else get_r2_client(app)
            head = client.head_object(Bucket=cfg['R2_BUCKET_NAME'], Key=clean_key)
            return {
                'url': get_cloud_public_url(clean_key, app),
                'content_length': int(head.get('ContentLength') or 0),
                'metadata': head.get('Metadata') or {},
                'storage': 'r2',
            }
        except Exception:
            return None

    if is_supabase_storage_configured(app):
        pub_url = _supabase_public_url(clean_key, app, direct=False)
        direct_url = _supabase_public_url(clean_key, app, direct=True)
        try:
            req = urllib.request.Request(direct_url, method='HEAD', headers={'User-Agent': 'ImoleMediaHouse/1.0'})
            with urllib.request.urlopen(req, timeout=6) as resp:
                if resp.status < 200 or resp.status >= 300:
                    return None
                clen = int(resp.headers.get('Content-Length') or 0)
        except Exception:
            return None

        meta: dict = {}
        try:
            meta_url = _supabase_public_url(f'{clean_key}.meta.json', app, direct=True)
            mreq = urllib.request.Request(meta_url, method='GET', headers={'User-Agent': 'ImoleMediaHouse/1.0'})
            with urllib.request.urlopen(mreq, timeout=4) as mresp:
                if 200 <= mresp.status < 300:
                    loaded = json.loads(mresp.read(16384).decode('utf-8', 'ignore'))
                    if isinstance(loaded, dict):
                        meta = loaded
        except Exception:
            pass

        return {
            'url': pub_url,
            'content_length': clen,
            'metadata': meta,
            'storage': 'supabase',
        }

    return None


def _optimize_image(file_bytes, original_ext, max_width=1600):
    """Resize large images and optimize to WebP (or keep animated GIF)."""
    ext_lower = (original_ext or '').lower().lstrip('.')
    if ext_lower == 'gif':
        with Image.open(io.BytesIO(file_bytes)) as img:
            return file_bytes, 'image/gif', 'gif', img.width, img.height

    with Image.open(io.BytesIO(file_bytes)) as img:
        try:
            from PIL import ImageOps
            img = ImageOps.exif_transpose(img)
        except Exception:
            pass

        if img.width > max_width:
            ratio = max_width / float(img.width)
            new_height = max(1, int(img.height * ratio))
            img = img.resize((max_width, new_height), Image.Resampling.LANCZOS)

        width, height = img.size
        buf = io.BytesIO()
        save_img = img
        if save_img.mode not in ('RGB', 'RGBA'):
            save_img = save_img.convert('RGBA' if 'A' in save_img.mode else 'RGB')
        save_img.save(buf, format='WEBP', quality=84, method=4)
        return buf.getvalue(), 'image/webp', 'webp', width, height


_NEWS_COVER_FOLDERS = frozenset({'news', 'articles', 'ai-news', 'media'})
_LEGACY_COVER_KEY = re.compile(
    r'(?:news|articles|ai-news|media)/\d{4}/\d{2}/[a-f0-9]{32}\.(?:webp|jpg|jpeg)',
    flags=re.IGNORECASE,
)


def cover_image_badge(image_url):
    """Classify old owned images without inspecting or rewriting stored pixels."""
    if not image_url:
        return 'overlay'

    try:
        url = urlsplit(image_url)
    except ValueError:
        return 'overlay'

    prefix = '/uploads/'
    if url.netloc or url.scheme:
        config = current_app.config
        bases = []
        r2_base = (config.get('R2_PUBLIC_URL') or '').strip().rstrip('/')
        if r2_base:
            bases.append(r2_base)
        elif config.get('R2_BUCKET_NAME') and (config.get('R2_ENDPOINT_URL') or config.get('R2_ACCOUNT_ID')):
            bases.append(f"{get_r2_endpoint_url()}/{config['R2_BUCKET_NAME']}")
        media_cdn = get_media_cdn_url()
        if media_cdn:
            bases.append(media_cdn)
        sb_url, _, sb_bucket = _supabase_cfg()
        if sb_url and sb_bucket:
            bases.append(f'{sb_url}/storage/v1/object/public/{sb_bucket}')
        matched_prefix = None
        for base in bases:
            try:
                storage = urlsplit(base)
            except ValueError:
                continue
            if (url.scheme, url.netloc) == (storage.scheme, storage.netloc):
                matched_prefix = storage.path.rstrip('/') + '/'
                break
        if matched_prefix is None:
            return 'overlay'
        prefix = matched_prefix

    if url.path.startswith(prefix) and _LEGACY_COVER_KEY.fullmatch(url.path[len(prefix):]):
        return 'embedded'

    return 'overlay'


def upload_to_r2(file_storage, folder='news', max_width=1600, watermark=False):
    """Upload a Werkzeug FileStorage object to Cloudflare R2 or Supabase Storage.

    Keep article photos clean by default; the site renders their badge once.
    Falls back to local /uploads/ storage when cloud storage is not configured.
    """
    raw_name = secure_filename(file_storage.filename or 'upload')
    _, raw_ext = os.path.splitext(raw_name)
    ext = raw_ext.lower().lstrip('.') or 'bin'

    file_storage.stream.seek(0)
    data = file_storage.read()

    width = None
    height = None
    content_type = file_storage.mimetype or mimetypes.guess_type(raw_name)[0] or 'application/octet-stream'

    if folder == 'avatars':
        if ext not in ('png', 'jpg', 'jpeg', 'webp') or len(data) > 5 * 1024 * 1024:
            raise ValueError('Invalid avatar file')
        with Image.open(io.BytesIO(data)) as img:
            if img.format not in ('JPEG', 'PNG', 'WEBP') or img.width * img.height > 24000000:
                raise ValueError('Invalid avatar image')
            img.verify()
    is_image = ext in {'png', 'jpg', 'jpeg', 'gif', 'webp'}
    folder_root = folder.strip('/').split('/')[0].lower()
    embedded_badge = False
    if is_image:
        if watermark and ext != 'gif':
            try:
                from app.utils.og_image import apply_imole_cover_watermark
                data = apply_imole_cover_watermark(data, label='NEWS')
                embedded_badge = True
                ext = 'jpg'
                content_type = 'image/jpeg'
            except Exception:
                pass
        try:
            data, content_type, ext, width, height = _optimize_image(data, ext, max_width=max_width)
        except Exception:
            pass

    now = datetime.now(timezone.utc)
    clean_prefix = 'clean-' if not embedded_badge and is_image and folder_root in _NEWS_COVER_FOLDERS else ''
    unique_name = f'{clean_prefix}{uuid.uuid4().hex}.{ext}'
    object_key = f"{folder.strip('/')}/{now.strftime('%Y/%m')}/{unique_name}"

    if is_r2_configured():
        url, provider = put_object_to_cloud(
            object_key,
            data,
            content_type=content_type,
            cache_control='public, max-age=31536000, immutable',
        )
        return {
            'url': url,
            'key': object_key,
            'width': width,
            'height': height,
            'format': ext,
            'mime_type': content_type,
            'size': len(data),
            'storage': provider,
        }

    # Local fallback for offline development / CI tests
    upload_root = current_app.config['UPLOAD_FOLDER']
    local_dir = os.path.join(upload_root, folder.strip('/'))
    os.makedirs(local_dir, exist_ok=True)
    local_path = os.path.join(local_dir, unique_name)
    with open(local_path, 'wb') as f:
        f.write(data)

    rel_path = f"{folder.strip('/')}/{unique_name}"
    return {
        'url': f'/uploads/{rel_path}',
        'key': rel_path,
        'width': width,
        'height': height,
        'format': ext,
        'mime_type': content_type,
        'size': len(data),
        'storage': 'local',
    }


def _extract_supabase_key(object_key_or_url: str, app=None) -> str:
    sb_url, _, bucket = _supabase_cfg(app)
    key = str(object_key_or_url or '').strip()
    pub_prefix = f'{sb_url}/storage/v1/object/public/{bucket}/'
    if sb_url and key.startswith(pub_prefix):
        return urllib.parse.unquote(key[len(pub_prefix):])
    if key.startswith(('http://', 'https://')):
        parsed = urlparse(key)
        marker = f'/storage/v1/object/public/{bucket}/'
        if marker in parsed.path:
            return urllib.parse.unquote(parsed.path.split(marker, 1)[1])
        return ''
    return key.lstrip('/')


def delete_from_r2(object_key_or_url) -> bool:
    """Delete an object from Cloudflare R2 or Supabase Storage by object key or public URL."""
    if not object_key_or_url or not is_r2_configured():
        return False

    if _use_s3_r2():
        cfg = current_app.config
        key = str(object_key_or_url)
        public_base = (cfg.get('R2_PUBLIC_URL') or '').strip().rstrip('/')
        if public_base and key.startswith(public_base + '/'):
            key = key[len(public_base) + 1:]
        elif key.startswith(('http://', 'https://')):
            path = urlparse(key).path.lstrip('/')
            bucket = cfg.get('R2_BUCKET_NAME', '')
            if bucket and path.startswith(bucket + '/'):
                path = path[len(bucket) + 1:]
            key = path
        try:
            get_r2_client().delete_object(Bucket=cfg['R2_BUCKET_NAME'], Key=key)
            return True
        except Exception:
            return False

    if is_supabase_storage_configured():
        sb_url, sb_key, bucket = _supabase_cfg()
        key = _extract_supabase_key(object_key_or_url)
        if not key:
            return False
        try:
            encoded = urllib.parse.quote(key, safe='/')
            req = urllib.request.Request(
                f'{sb_url}/storage/v1/object/{bucket}/{encoded}',
                method='DELETE',
                headers={'Authorization': f'Bearer {sb_key}', 'apikey': sb_key},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                resp.read(128)
            return True
        except Exception:
            return False

    return False


def read_bytes_from_r2(object_key_or_url, max_bytes: int = 12 * 1024 * 1024) -> bytes:
    """Read raw object bytes directly from Cloudflare R2 or Supabase Storage."""
    if not object_key_or_url or not is_r2_configured():
        return b''

    if _use_s3_r2():
        cfg = current_app.config
        key = str(object_key_or_url).strip()
        public_base = (cfg.get('R2_PUBLIC_URL') or '').strip().rstrip('/')
        if public_base and key.startswith(public_base + '/'):
            key = key[len(public_base) + 1:]
        elif key.startswith(('http://', 'https://')):
            parsed = urlparse(key)
            pub_host = urlparse(public_base).netloc if public_base else ''
            if parsed.netloc != pub_host and not parsed.netloc.endswith('.r2.dev'):
                return b''
            path = parsed.path.lstrip('/')
            bucket = cfg.get('R2_BUCKET_NAME', '')
            if bucket and path.startswith(bucket + '/'):
                path = path[len(bucket) + 1:]
            key = path
        if not key or key.startswith('/'):
            return b''
        try:
            obj = get_r2_client().get_object(Bucket=cfg['R2_BUCKET_NAME'], Key=key)
            body = obj.get('Body')
            return body.read(max_bytes) if body else b''
        except Exception:
            return b''

    if is_supabase_storage_configured():
        sb_url, sb_key, bucket = _supabase_cfg()
        key = _extract_supabase_key(object_key_or_url)
        if not key:
            return b''
        try:
            encoded = urllib.parse.quote(key, safe='/')
            req = urllib.request.Request(
                f'{sb_url}/storage/v1/object/{bucket}/{encoded}',
                method='GET',
                headers={'Authorization': f'Bearer {sb_key}', 'apikey': sb_key},
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.read(max_bytes)
        except Exception:
            return b''

    return b''


def upload_bytes_to_r2(
    data: bytes,
    folder: str = 'podcasts',
    ext: str = 'mp3',
    content_type: str = 'audio/mpeg',
    prefix: str = '',
) -> dict:
    """Upload raw bytes (e.g. AI-generated MP3 jingles or small media) to cloud storage with local fallback."""
    clean_ext = re.sub(r'[^a-z0-9]+', '', (ext or 'bin').lower()) or 'bin'
    safe_prefix = re.sub(r'[^a-z0-9_-]+', '-', (prefix or '').lower()).strip('-')[:48]
    stem = f'{safe_prefix}-{uuid.uuid4().hex[:10]}' if safe_prefix else uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    unique_name = f'{stem}.{clean_ext}'
    object_key = f"{folder.strip('/')}/{now.strftime('%Y/%m')}/{unique_name}"

    if is_r2_configured():
        url, provider = put_object_to_cloud(
            object_key,
            data,
            content_type=content_type,
            cache_control='public, max-age=31536000, immutable',
        )
        return {
            'url': url,
            'key': object_key,
            'size': len(data),
            'storage': provider,
        }

    upload_root = current_app.config['UPLOAD_FOLDER']
    local_dir = os.path.join(upload_root, folder.strip('/'))
    os.makedirs(local_dir, exist_ok=True)
    local_path = os.path.join(local_dir, unique_name)
    with open(local_path, 'wb') as f:
        f.write(data)
    rel_path = f"{folder.strip('/')}/{unique_name}"
    return {
        'url': f'/uploads/{rel_path}',
        'key': rel_path,
        'size': len(data),
        'storage': 'local',
    }


def create_r2_presigned_put(
    filename: str,
    content_type: str,
    folder: str = 'podcasts',
    expires_in: int = 1800,
) -> dict | None:
    """Create a presigned direct-upload PUT URL (Cloudflare R2 or Supabase Storage) for large audio/video podcasts."""
    if not is_r2_configured():
        return None
    raw_name = secure_filename(filename or 'media.mp4')
    _, raw_ext = os.path.splitext(raw_name)
    ext = raw_ext.lower().lstrip('.') or 'bin'
    now = datetime.now(timezone.utc)
    object_key = f"{folder.strip('/')}/{now.strftime('%Y/%m')}/{uuid.uuid4().hex}.{ext}"
    ctype = (content_type or mimetypes.guess_type(raw_name)[0] or 'application/octet-stream').strip()

    if _use_s3_r2():
        cfg = current_app.config
        put_url = get_r2_client().generate_presigned_url(
            ClientMethod='put_object',
            Params={
                'Bucket': cfg['R2_BUCKET_NAME'],
                'Key': object_key,
                'ContentType': ctype,
            },
            ExpiresIn=expires_in,
        )
        return {
            'provider': 'r2',
            'upload_url': put_url,
            'public_url': get_cloud_public_url(object_key),
            'key': object_key,
            'content_type': ctype,
        }

    if is_supabase_storage_configured():
        sb_url, sb_key, bucket = _supabase_cfg()
        encoded = urllib.parse.quote(object_key, safe='/')
        try:
            req = urllib.request.Request(
                f'{sb_url}/storage/v1/object/upload/sign/{bucket}/{encoded}',
                data=json.dumps({'upsert': True}).encode('utf-8'),
                method='POST',
                headers={
                    'Authorization': f'Bearer {sb_key}',
                    'apikey': sb_key,
                    'Content-Type': 'application/json',
                },
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                payload = json.loads(resp.read().decode('utf-8'))
            signed_rel = (payload.get('url') or '').strip()
            if not signed_rel:
                return None
            if signed_rel.startswith('http://') or signed_rel.startswith('https://'):
                upload_url = signed_rel
            else:
                upload_url = f'{sb_url}/storage/v1{signed_rel if signed_rel.startswith("/") else "/" + signed_rel}'
            return {
                'provider': 'supabase',
                'upload_url': upload_url,
                'public_url': _supabase_public_url(object_key),
                'key': object_key,
                'content_type': ctype,
            }
        except Exception:
            return None

    return None
