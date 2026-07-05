// /api/site/:id/floor/:floorId  ->  GET: récupère le niveau | PUT: pousse une mise à jour (fusionnée)
import { mergeFloor, emptyFloor } from '../../../../_lib/merge.js';

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function key(siteId, floorId) {
  return `site:${siteId}:floor:${floorId}`;
}

export async function onRequestGet(context) {
  const { env, params } = context;
  const raw = await env.CARTO_SITES.get(key(params.id, params.floorId));
  if (!raw) return jsonResponse(emptyFloor(params.floorId, ''));
  return jsonResponse(JSON.parse(raw));
}

export async function onRequestPut(context) {
  const { env, params, request } = context;
  const clientFloor = await request.json().catch(() => null);
  if (!clientFloor) return jsonResponse({ error: 'Corps invalide' }, 400);

  const raw = await env.CARTO_SITES.get(key(params.id, params.floorId));
  const serverFloor = raw ? JSON.parse(raw) : null;

  const merged = mergeFloor(serverFloor, { ...clientFloor, id: params.floorId });
  await env.CARTO_SITES.put(key(params.id, params.floorId), JSON.stringify(merged));

  return jsonResponse(merged);
}
