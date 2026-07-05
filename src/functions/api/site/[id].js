// /api/site/:id  ->  GET: métadonnées du site | PUT: pousser une mise à jour (fusionnée)
import { mergeSiteMeta } from '../../_lib/merge.js';

const INDEX_KEY = 'sites-index';

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

async function updateIndexEntry(env, id, name, updatedAt) {
  const raw = await env.CARTO_SITES.get(INDEX_KEY);
  const index = raw ? JSON.parse(raw) : [];
  const i = index.findIndex(s => s.id === id);
  if (i >= 0) {
    index[i].name = name;
    index[i].updatedAt = updatedAt;
  } else {
    index.push({ id, name, updatedAt });
  }
  await env.CARTO_SITES.put(INDEX_KEY, JSON.stringify(index));
}

export async function onRequestGet(context) {
  const { env, params } = context;
  const raw = await env.CARTO_SITES.get(`site:${params.id}`);
  if (!raw) return jsonResponse({ error: 'Site introuvable' }, 404);
  return jsonResponse(JSON.parse(raw));
}

export async function onRequestPut(context) {
  const { env, params, request } = context;
  const clientMeta = await request.json().catch(() => null);
  if (!clientMeta) return jsonResponse({ error: 'Corps invalide' }, 400);

  const raw = await env.CARTO_SITES.get(`site:${params.id}`);
  const serverMeta = raw ? JSON.parse(raw) : null;

  const merged = mergeSiteMeta(serverMeta, { ...clientMeta, id: params.id });
  await env.CARTO_SITES.put(`site:${params.id}`, JSON.stringify(merged));
  await updateIndexEntry(env, params.id, merged.name, merged.updatedAt);

  return jsonResponse(merged);
}
