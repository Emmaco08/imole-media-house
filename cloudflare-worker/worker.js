/**
 * Imole Media House — 24/7 Desk AI Cloud Runner & 5-Minute Cron Heartbeat Worker.
 * - POST /kick: Verified HMAC trigger from Vercel; uses ctx.waitUntil() to pump /api/cron/ai-worker
 *   continuously until the active AIBatchJob completes, even when the admin closes their browser.
 * - scheduled(): Runs every 5 minutes to call /api/cron/ai-tick (resumes active batches & runs
 *   scheduled hourly AI dispatches + admin emails).
 */

const enc = new TextEncoder();

async function hmacHex(secret, message) {
  const key = await crypto.subtle.importKey(
    'raw',
    enc.encode(secret),
    { name: 'HMAC', hash: 'SHA-256' },
    false,
    ['sign']
  );
  const sig = await crypto.subtle.sign('HMAC', key, enc.encode(message));
  return [...new Uint8Array(sig)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

function timingSafeEqualHex(a, b) {
  if (!a || !b || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function resolveOrigin(candidate, env) {
  const fallback = (env.SITE_ORIGIN || 'https://www.imolemediahouse.com.ng').replace(/\/+$/, '');
  if (!candidate) return fallback;
  try {
    const u = new URL(candidate);
    if (u.protocol === 'https:' && (u.hostname.endsWith('imolemediahouse.com.ng') || u.hostname.endsWith('.vercel.app'))) {
      return `${u.protocol}//${u.host}`;
    }
  } catch (_) {}
  return fallback;
}

async function pumpJobLoop(origin, jobId, env) {
  const secret = (env.CRON_SECRET || '').trim();
  if (!secret || !jobId) return;

  const maxSteps = 16;
  let consecutiveErrors = 0;

  for (let step = 0; step < maxSteps; step++) {
    const bodyStr = JSON.stringify({ job_id: jobId, step, ts: Math.floor(Date.now() / 1000) });
    const sig = await hmacHex(secret, bodyStr);

    try {
      const resp = await fetch(`${origin}/api/cron/ai-worker`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Imole-Signature': sig,
          'User-Agent': 'Imole-Cloud-Worker/2.0',
        },
        body: bodyStr,
      });

      const data = await resp.json().catch(() => ({}));
      console.log(JSON.stringify({
        event: 'worker_step',
        job_id: jobId,
        step,
        status: resp.status,
        done: Boolean(data.done),
        busy: Boolean(data.busy),
        completed: data.job ? data.job.completed_count : null,
        target: data.job ? data.job.target_count : null,
      }));

      if (data.done || (data.job && data.job.status !== 'running')) {
        return;
      }

      if (resp.ok) {
        consecutiveErrors = 0;
        await sleep(data.busy ? 4500 : 350);
      } else {
        consecutiveErrors += 1;
        if (consecutiveErrors >= 3) return;
        await sleep(2500);
      }
    } catch (err) {
      consecutiveErrors += 1;
      console.log(JSON.stringify({
        event: 'worker_step_error',
        job_id: jobId,
        step,
        error: String(err && err.message ? err.message : err).slice(0, 160),
      }));
      if (consecutiveErrors >= 3) return;
      await sleep(2500);
    }
  }
}

async function runCronTick(env) {
  const secret = (env.CRON_SECRET || '').trim();
  const origin = resolveOrigin(env.SITE_ORIGIN, env);
  if (!secret) {
    console.log(JSON.stringify({ event: 'cron_tick_skipped', reason: 'missing_cron_secret' }));
    return { ok: false, error: 'Missing CRON_SECRET' };
  }

  const sig = await hmacHex(secret, 'tick');
  const resp = await fetch(`${origin}/api/cron/ai-tick`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${secret}`,
      'X-Imole-Signature': sig,
      'User-Agent': 'Imole-Cloud-Cron/2.0',
    },
  });
  const data = await resp.json().catch(() => ({}));
  console.log(JSON.stringify({
    event: 'cron_tick',
    status: resp.status,
    action: data.action || null,
    done: data.done ?? null,
    job_id: data.job ? data.job.id : null,
  }));

  // If the tick started or resumed a multi-step batch that still has items left, continue pumping it
  if (resp.ok && data.job && data.job.status === 'running' && !data.done) {
    await pumpJobLoop(origin, data.job.id, env);
  }
  return data;
}

const ALLOWED_MEDIA_PREFIXES = [
  'articles/',
  'news/',
  'ai-news/',
  'media/',
  'audio/',
  'ads/',
  'podcasts/',
  'avatars/',
  'uploads/',
  'videos/',
  'images/',
  'branding/',
  'jingles/',
];

function extractMediaKey(url) {
  const host = (url.hostname || '').toLowerCase();
  let rawPath = url.pathname || '/';
  if (host === 'media.imolemediahouse.com.ng') {
    rawPath = rawPath.replace(/^\/+/, '');
  } else if (rawPath.startsWith('/media/')) {
    rawPath = rawPath.slice('/media/'.length).replace(/^\/+/, '');
  } else {
    return null;
  }
  if (!rawPath || rawPath.includes('..') || rawPath.includes('\\') || rawPath.includes('\0')) {
    return '';
  }
  const lowered = rawPath.toLowerCase();
  const allowed = ALLOWED_MEDIA_PREFIXES.some((p) => lowered.startsWith(p));
  if (!allowed) return '';
  return rawPath;
}

async function handleMediaCdnRequest(request, url, env, ctx) {
  if (request.method === 'OPTIONS') {
    return new Response(null, {
      status: 204,
      headers: {
        'Access-Control-Allow-Origin': '*',
        'Access-Control-Allow-Methods': 'GET, HEAD, OPTIONS',
        'Access-Control-Allow-Headers': 'Range, If-None-Match',
        'Access-Control-Max-Age': '86400',
      },
    });
  }
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    return new Response('Method Not Allowed', { status: 405 });
  }

  const key = extractMediaKey(url);
  if (!key) {
    return new Response('Not Found', { status: 404 });
  }

  const sbBase = (env.SUPABASE_URL || 'https://ztwfiopetpqbfwfsetps.supabase.co').replace(/\/+$/, '');
  const bucket = (env.SUPABASE_BUCKET || 'imole-media').trim();
  const encodedKey = key.split('/').map((seg) => encodeURIComponent(decodeURIComponent(seg))).join('/');
  const upstreamUrl = `${sbBase}/storage/v1/object/public/${bucket}/${encodedKey}`;
  const isRange = Boolean(request.headers.get('Range'));

  const cache = caches.default;
  const cacheUrl = new URL(`https://media.imolemediahouse.com.ng/${encodedKey}`);
  const cacheKey = new Request(cacheUrl.toString(), { method: 'GET' });

  if (!isRange && request.method === 'GET') {
    const cached = await cache.match(cacheKey);
    if (cached) {
      const hitHeaders = new Headers(cached.headers);
      hitHeaders.set('X-Imole-Cache', 'HIT');
      const inm = request.headers.get('If-None-Match');
      const etag = hitHeaders.get('ETag');
      if (inm && etag && inm === etag) {
        return new Response(null, { status: 304, headers: hitHeaders });
      }
      return new Response(cached.body, { status: cached.status, headers: hitHeaders });
    }
  }

  const upstreamHeaders = new Headers();
  if (isRange) {
    upstreamHeaders.set('Range', request.headers.get('Range'));
  }
  const inm = request.headers.get('If-None-Match');
  if (inm && !isRange) {
    upstreamHeaders.set('If-None-Match', inm);
  }

  const upstreamResp = await fetch(upstreamUrl, {
    method: request.method === 'HEAD' ? 'HEAD' : 'GET',
    headers: upstreamHeaders,
    cf: {
      cacheEverything: true,
      cacheTtlByStatus: {
        '200-299': 31536000,
        '404': 60,
        '500-599': 0,
      },
    },
  });

  if (upstreamResp.status === 304) {
    return new Response(null, {
      status: 304,
      headers: {
        'Cache-Control': 'public, max-age=31536000, immutable',
        'Access-Control-Allow-Origin': '*',
        'X-Imole-Cache': 'REVALIDATED',
      },
    });
  }

  if (!upstreamResp.ok && upstreamResp.status !== 206) {
    return new Response('Media Not Found', {
      status: upstreamResp.status === 404 ? 404 : 502,
      headers: { 'Cache-Control': 'public, max-age=60', 'Access-Control-Allow-Origin': '*' },
    });
  }

  const outHeaders = new Headers();
  const copyHeaders = ['Content-Type', 'Content-Length', 'Content-Range', 'ETag', 'Last-Modified'];
  for (const h of copyHeaders) {
    const v = upstreamResp.headers.get(h);
    if (v) outHeaders.set(h, v);
  }
  outHeaders.set('Accept-Ranges', 'bytes');
  outHeaders.set('Access-Control-Allow-Origin', '*');
  outHeaders.set('Cross-Origin-Resource-Policy', 'cross-origin');
  outHeaders.set('Cache-Control', 'public, max-age=31536000, immutable');
  outHeaders.set('CDN-Cache-Control', 'public, max-age=31536000, immutable');
  outHeaders.set('X-Content-Type-Options', 'nosniff');
  outHeaders.set('X-Imole-Cache', 'MISS');

  if (request.method === 'HEAD') {
    return new Response(null, { status: upstreamResp.status, headers: outHeaders });
  }

  const response = new Response(upstreamResp.body, {
    status: upstreamResp.status,
    headers: outHeaders,
  });

  if (!isRange && upstreamResp.status === 200) {
    ctx.waitUntil(cache.put(cacheKey, response.clone()));
  }

  return response;
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const host = (url.hostname || '').toLowerCase();

    if (host === 'media.imolemediahouse.com.ng' || url.pathname.startsWith('/media/')) {
      if (url.pathname === '/' || url.pathname === '/health') {
        return Response.json({ ok: true, service: 'imole-media-cdn', status: 'ready' });
      }
      return handleMediaCdnRequest(request, url, env, ctx);
    }

    if (request.method === 'GET' && (url.pathname === '/' || url.pathname === '/health')) {
      return Response.json({ ok: true, service: 'imole-desk-ai-worker', status: 'ready' });
    }

    if (request.method === 'POST' && url.pathname === '/kick') {
      const secret = (env.CRON_SECRET || '').trim();
      const rawBody = await request.text();
      const providedSig = (request.headers.get('X-Imole-Signature') || '').trim();
      const expectedSig = secret ? await hmacHex(secret, rawBody) : '';

      if (!secret || !timingSafeEqualHex(expectedSig, providedSig)) {
        return Response.json({ ok: false, error: 'Unauthorized signature' }, { status: 401 });
      }

      let payload = {};
      try {
        payload = JSON.parse(rawBody || '{}');
      } catch (_) {
        return Response.json({ ok: false, error: 'Invalid JSON payload' }, { status: 400 });
      }

      const origin = resolveOrigin(payload.origin, env);
      const jobId = payload.job_id;
      if (jobId) {
        ctx.waitUntil(pumpJobLoop(origin, jobId, env));
      } else {
        ctx.waitUntil(runCronTick(env));
      }

      console.log(JSON.stringify({ event: 'worker_kicked', job_id: jobId || null, origin }));
      return Response.json({ ok: true, kicked: true, job_id: jobId || null });
    }

    return Response.json({ ok: false, error: 'Not found' }, { status: 404 });
  },

  async scheduled(event, env, ctx) {
    ctx.waitUntil(runCronTick(env));
  },
};
