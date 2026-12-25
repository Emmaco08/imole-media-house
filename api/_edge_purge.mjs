import crypto from 'node:crypto';
import { dangerouslyDeleteByTag } from '@vercel/functions';

const TAG_CLEAN_RE = /[^a-zA-Z0-9_-]+/g;

function sanitizeTag(raw) {
  return String(raw || '')
    .trim()
    .toLowerCase()
    .replace(TAG_CLEAN_RE, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 120);
}

function secretMatches(provided, expected) {
  if (!provided || !expected) return false;
  const a = Buffer.from(String(provided));
  const b = Buffer.from(String(expected));
  if (a.length !== b.length) return false;
  return crypto.timingSafeEqual(a, b);
}

async function readJsonBody(req) {
  if (req.body && typeof req.body === 'object') return req.body;
  if (typeof req.body === 'string' && req.body.trim()) {
    try {
      return JSON.parse(req.body);
    } catch {
      return {};
    }
  }
  const chunks = [];
  for await (const chunk of req) {
    chunks.push(typeof chunk === 'string' ? Buffer.from(chunk) : chunk);
  }
  const raw = Buffer.concat(chunks).toString('utf8').trim();
  if (!raw) return {};
  try {
    return JSON.parse(raw);
  } catch {
    return {};
  }
}

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store, private');
  res.setHeader('CDN-Cache-Control', 'no-store');
  res.setHeader('Vercel-CDN-Cache-Control', 'no-store');

  if (req.method !== 'POST') {
    res.status(405).json({ ok: false, error: 'Method not allowed' });
    return;
  }

  const expected = (process.env.CRON_SECRET || '').trim();
  const provided = String(req.headers['x-imole-purge-secret'] || '').trim();
  if (!secretMatches(provided, expected)) {
    res.status(401).json({ ok: false, error: 'Unauthorized' });
    return;
  }

  const body = await readJsonBody(req);
  const rawTags = Array.isArray(body.tags) ? body.tags : [];
  const cleanTags = [];
  for (const t of rawTags) {
    const clean = sanitizeTag(t);
    if (clean && !cleanTags.includes(clean)) {
      cleanTags.push(clean);
      if (cleanTags.length >= 16) break;
    }
  }

  if (cleanTags.length === 0) {
    res.status(400).json({ ok: false, error: 'No valid tags provided' });
    return;
  }

  const ctx = globalThis[Symbol.for('@vercel/request-context')]?.get?.() ?? {};
  const hasNativePurge = Boolean(ctx && ctx.purge && typeof ctx.purge.dangerouslyDeleteByTag === 'function');

  try {
    await dangerouslyDeleteByTag(cleanTags, { revalidationDeadlineSeconds: 0 });
    res.status(200).json({ ok: true, purged: cleanTags, native: hasNativePurge });
  } catch (err) {
    res.status(500).json({
      ok: false,
      error: String(err?.message || err || 'Purge failed').slice(0, 200),
      native: hasNativePurge,
    });
  }
}
