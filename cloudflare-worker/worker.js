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

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);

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
