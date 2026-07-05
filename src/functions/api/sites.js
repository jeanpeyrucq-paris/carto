// /api/sites  ->  GET: liste des sites | POST: créer un nouveau site
const INDEX_KEY = 'sites-index';

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

export async function onRequestGet(context) {
  const { env } = context;
  const raw = await env.CARTO_SITES.get(INDEX_KEY);
  const index = raw ? JSON.parse(raw) : [];
  return jsonResponse(index);
}

export async function onRequestPost(context) {
  const { env, request } = context;
  const body = await request.json().catch(() => ({}));
  const name = (body.name || '').trim();
  if (!name) return jsonResponse({ error: 'Nom de site manquant' }, 400);

  const id = body.id || (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(36).slice(2));
  const now = Date.now();

  const raw = await env.CARTO_SITES.get(INDEX_KEY);
  const index = raw ? JSON.parse(raw) : [];
  index.push({ id, name, updatedAt: now });
  await env.CARTO_SITES.put(INDEX_KEY, JSON.stringify(index));

  const siteMeta = { id, name, floors: [], updatedAt: now };
  await env.CARTO_SITES.put(`site:${id}`, JSON.stringify(siteMeta));

  return jsonResponse(siteMeta, 201);
}
