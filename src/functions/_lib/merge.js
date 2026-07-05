// Fusion "dernière écriture gagne" au niveau de chaque point/zone, avec suppressions
// tracées (tombstones) pour qu'une suppression ne soit jamais "ressuscitée" par un
// collaborateur qui n'avait pas encore vu cette suppression au moment de pousser ses
// propres données.
//
// Ce module est volontairement écrit en JS pur (aucune API Cloudflare) afin de pouvoir
// être testé avec Node, et importé tel quel par les Pages Functions.

export function emptyFloor(id, name) {
  return {
    id,
    name,
    planImage: null,
    pins: [],
    deletedPinIds: [],
    updatedAt: 0,
  };
}

function nowMs() { return Date.now(); }

export function mergeFloor(serverDoc, clientDoc) {
  const server = serverDoc || emptyFloor(clientDoc?.id, clientDoc?.name);
  const client = clientDoc || emptyFloor(server.id, server.name);

  // 1) Nom + image du plan : "dernière écriture gagne" au niveau du floor entier
  const floorLevelWinner = (client.updatedAt || 0) > (server.updatedAt || 0) ? client : server;

  // 2) Suppressions : union, on garde le tombstone le plus récent par id
  const delMap = new Map();
  for (const d of (server.deletedPinIds || [])) delMap.set(d.id, d);
  for (const d of (client.deletedPinIds || [])) {
    const existing = delMap.get(d.id);
    if (!existing || d.deletedAt > existing.deletedAt) delMap.set(d.id, d);
  }

  // 3) Points : fusion par id, "dernière écriture gagne" pin par pin
  const pinMap = new Map();
  for (const p of (server.pins || [])) pinMap.set(p.id, p);
  for (const p of (client.pins || [])) {
    const existing = pinMap.get(p.id);
    if (!existing || (p.updatedAt || 0) >= (existing.updatedAt || 0)) pinMap.set(p.id, p);
  }

  // 4) Une suppression l'emporte si elle est plus récente que la dernière modification connue du point
  const mergedPins = [];
  for (const [id, pin] of pinMap) {
    const tomb = delMap.get(id);
    if (tomb && tomb.deletedAt >= (pin.updatedAt || 0)) continue; // supprimé
    mergedPins.push(pin);
  }
  // Si un point a été modifié APRES sa suppression (cas rare mais possible), on retire son tombstone
  for (const pin of mergedPins) {
    const tomb = delMap.get(pin.id);
    if (tomb && (pin.updatedAt || 0) > tomb.deletedAt) delMap.delete(pin.id);
  }

  return {
    id: server.id || client.id,
    name: floorLevelWinner.name,
    planImage: floorLevelWinner.planImage,
    pins: mergedPins,
    deletedPinIds: Array.from(delMap.values()),
    updatedAt: Math.max(server.updatedAt || 0, client.updatedAt || 0),
  };
}

export function mergeSiteMeta(serverMeta, clientMeta) {
  const server = serverMeta || { id: clientMeta.id, name: clientMeta.name, floors: [], updatedAt: 0 };
  const client = clientMeta || { id: server.id, name: server.name, floors: [], updatedAt: 0 };

  const floorMap = new Map();
  for (const f of (server.floors || [])) floorMap.set(f.id, f);
  for (const f of (client.floors || [])) {
    const existing = floorMap.get(f.id);
    // les floors n'ont ici que {id,name,deleted?}; on prend la version la plus récente
    if (!existing || (f.updatedAt || 0) >= (existing.updatedAt || 0)) floorMap.set(f.id, f);
  }
  const floors = Array.from(floorMap.values()).filter(f => !f.deleted);

  return {
    id: server.id || client.id,
    name: (client.updatedAt || 0) > (server.updatedAt || 0) ? client.name : server.name,
    floors,
    updatedAt: Math.max(server.updatedAt || 0, client.updatedAt || 0),
  };
}

export { nowMs };
