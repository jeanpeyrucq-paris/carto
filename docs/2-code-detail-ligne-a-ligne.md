# Carto Visite Site — détail du code, ligne par ligne

Ce document complète `1-architecture-explication.md`. Il part du principe que tu as déjà lu ce premier document et connais les grandes lignes (les trois briques, le modèle de données, le principe de fusion). Ici, on rentre dans le code source réel, fichier par fichier.

Quatre fichiers concentrent toute la logique de synchronisation :
1. `functions/_lib/merge.js` — le cœur : comment on fusionne deux versions des données
2. `functions/api/sites.js` — lister / créer des sites
3. `functions/api/site/[id].js` — lire / modifier les infos d'un site (nom, niveaux)
4. `functions/api/site/[id]/floor/[floorId].js` — lire / modifier le contenu d'un niveau
5. le bloc "MODE EN LIGNE" dans `index.html` — la partie qui orchestre tout ça depuis le navigateur

---

## 1. `functions/_lib/merge.js` — la logique de fusion

C'est le seul fichier dont la logique est dupliquée (volontairement) à deux endroits : une fois ici pour le serveur, une fois dans `index.html` pour le navigateur. Les deux copies sont strictement identiques. La raison : ce projet n'a pas d'étape de "build" (de compilation) qui permettrait de partager un seul fichier entre le serveur et le client — chaque environnement a sa propre copie du même code.

```js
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
```
- `export` : rend cette fonction utilisable depuis un autre fichier (ici, les routes de l'API vont l'importer).
- Cette fonction ne fait rien d'autre que fabriquer un "niveau vide" — utile quand quelqu'un demande un niveau qui n'existe pas encore en base : plutôt que de renvoyer une erreur, le serveur renvoie une structure vide cohérente.
- `updatedAt: 0` : volontairement à zéro (la date la plus ancienne possible), pour que n'importe quelle vraie donnée envoyée par un navigateur soit toujours considérée "plus récente" qu'un niveau vide.

```js
export function mergeFloor(serverDoc, clientDoc) {
  const server = serverDoc || emptyFloor(clientDoc?.id, clientDoc?.name);
  const client = clientDoc || emptyFloor(server.id, server.name);
```
- C'est la fonction appelée à chaque fois qu'un navigateur envoie une mise à jour d'un niveau.
- `serverDoc` : ce qui est actuellement stocké en base (peut être `null` si le niveau n'existe pas encore).
- `clientDoc` : ce que le navigateur vient d'envoyer.
- `serverDoc || emptyFloor(...)` : si `serverDoc` est `null`/`undefined` (cas "rien en base pour l'instant"), on utilise un niveau vide à la place — ça évite d'avoir à gérer le cas "null" partout dans le reste de la fonction.
- `clientDoc?.id` : le `?.` (optional chaining) dit "si `clientDoc` existe, prends son `id`, sinon ne plante pas, renvoie juste `undefined`".

```js
  // 1) Nom + image du plan : "dernière écriture gagne" au niveau du floor entier
  const floorLevelWinner = (client.updatedAt || 0) > (server.updatedAt || 0) ? client : server;
```
- Pour le nom du niveau et l'image du plan (deux informations qui ne se "fusionnent" pas finement, contrairement aux points), on prend tout simplement la version la plus récente dans son ensemble.
- `client.updatedAt || 0` : si `updatedAt` n'existe pas (`undefined`), on le traite comme `0`. C'est une protection contre les données anciennes ou mal formées.
- `? client : server` : opérateur ternaire — "si la condition est vraie, prends `client`, sinon prends `server`".

```js
  // 2) Suppressions : union, on garde le tombstone le plus récent par id
  const delMap = new Map();
  for (const d of (server.deletedPinIds || [])) delMap.set(d.id, d);
  for (const d of (client.deletedPinIds || [])) {
    const existing = delMap.get(d.id);
    if (!existing || d.deletedAt > existing.deletedAt) delMap.set(d.id, d);
  }
```
- Une `Map` est une structure clé→valeur (comme un dictionnaire). Ici la clé est l'identifiant du point supprimé, la valeur est l'information de suppression `{id, deletedAt}`.
- Première boucle : on charge toutes les suppressions déjà connues du serveur dans la Map.
- Deuxième boucle : pour chaque suppression envoyée par le client, si elle n'existe pas encore dans la Map, ou si elle est plus récente que celle déjà connue, elle remplace l'ancienne. Ça garantit qu'on garde toujours la suppression la plus à jour pour chaque point.

```js
  // 3) Points : fusion par id, "dernière écriture gagne" pin par pin
  const pinMap = new Map();
  for (const p of (server.pins || [])) pinMap.set(p.id, p);
  for (const p of (client.pins || [])) {
    const existing = pinMap.get(p.id);
    if (!existing || (p.updatedAt || 0) >= (existing.updatedAt || 0)) pinMap.set(p.id, p);
  }
```
- Même principe que pour les suppressions, mais pour les points eux-mêmes.
- C'est ici que se joue la règle "le point le plus récemment modifié gagne" : si le client envoie une version d'un point déjà connu, on ne la garde que si elle est au moins aussi récente (`>=`) que celle déjà en mémoire.
- Le `>=` (et non `>`) est important : en cas d'égalité parfaite de date (rare mais possible), on privilégie quand même la version du client — c'est un choix arbitraire mais sans conséquence pratique.

```js
  // 4) Une suppression l'emporte si elle est plus récente que la dernière modification connue du point
  const mergedPins = [];
  for (const [id, pin] of pinMap) {
    const tomb = delMap.get(id);
    if (tomb && tomb.deletedAt >= (pin.updatedAt || 0)) continue; // supprimé
    mergedPins.push(pin);
  }
```
- On parcourt tous les points qu'on vient de fusionner (`pinMap`).
- `for (const [id, pin] of pinMap)` : une Map se parcourt sous forme de paires `[clé, valeur]` — ici `id` est la clé, `pin` est l'objet point complet.
- Pour chaque point, on regarde s'il existe une "pierre tombale" (`tomb`) à son nom.
- `if (tomb && tomb.deletedAt >= (pin.updatedAt || 0)) continue;` : s'il y a une suppression, ET que cette suppression est plus récente (ou égale) que la dernière modification connue du point, on saute ce point avec `continue` (on ne l'ajoute pas à la liste finale) — c'est-à-dire qu'il reste supprimé.
- Sinon (pas de suppression, ou suppression plus ancienne qu'une modification ultérieure), le point est conservé.

```js
  // Si un point a été modifié APRES sa suppression (cas rare mais possible), on retire son tombstone
  for (const pin of mergedPins) {
    const tomb = delMap.get(pin.id);
    if (tomb && (pin.updatedAt || 0) > tomb.deletedAt) delMap.delete(pin.id);
  }
```
- Cas de figure rare : quelqu'un supprime un point, puis quelqu'un d'autre (ou la même personne) le "ressuscite" en le modifiant après coup.
- Si on détecte que le point a survécu à la fusion précédente (donc sa modification était plus récente que sa suppression), on nettoie la pierre tombale correspondante, pour ne pas la garder indéfiniment dans la base sans raison.

```js
  return {
    id: server.id || client.id,
    name: floorLevelWinner.name,
    planImage: floorLevelWinner.planImage,
    pins: mergedPins,
    deletedPinIds: Array.from(delMap.values()),
    updatedAt: Math.max(server.updatedAt || 0, client.updatedAt || 0),
  };
}
```
- On renvoie le niveau fusionné final.
- `Array.from(delMap.values())` : on reconvertit la Map des suppressions en simple liste (tableau), le format utilisé partout ailleurs dans l'application.
- `Math.max(server.updatedAt || 0, client.updatedAt || 0)` : la date de dernière modification du niveau fusionné est la plus récente des deux versions — important pour que la prochaine fusion sache à partir de quand ce niveau a été mis à jour pour la dernière fois.

```js
export function mergeSiteMeta(serverMeta, clientMeta) {
  const server = serverMeta || { id: clientMeta.id, name: clientMeta.name, floors: [], updatedAt: 0 };
  const client = clientMeta || { id: server.id, name: server.name, floors: [], updatedAt: 0 };

  const floorMap = new Map();
  for (const f of (server.floors || [])) floorMap.set(f.id, f);
  for (const f of (client.floors || [])) {
    const existing = floorMap.get(f.id);
    if (!existing || (f.updatedAt || 0) >= (existing.updatedAt || 0)) floorMap.set(f.id, f);
  }
  const floors = Array.from(floorMap.values()).filter(f => !f.deleted);
```
- Cette deuxième fonction fait la même chose que `mergeFloor`, mais pour la liste des niveaux d'un site (pas leur contenu détaillé — juste "quels niveaux existent, avec quel nom").
- `.filter(f => !f.deleted)` : à la fin, on retire de la liste finale tous les niveaux marqués comme supprimés (`deleted: true`) — c'est le mécanisme de "tombstone" appliqué cette fois aux niveaux eux-mêmes plutôt qu'aux points.

```js
  return {
    id: server.id || client.id,
    name: (client.updatedAt || 0) > (server.updatedAt || 0) ? client.name : server.name,
    floors,
    updatedAt: Math.max(server.updatedAt || 0, client.updatedAt || 0),
  };
}
```
- Même logique de "dernière écriture gagne" pour le nom du site.

```js
export { nowMs };
```
- Exporte une petite fonction utilitaire (`Date.now()`), utilisée seulement dans les tests automatisés, pas dans le fonctionnement réel.

---

## 2. `functions/api/sites.js` — lister et créer des sites

Ce fichier répond aux demandes faites sur l'adresse `/api/sites`. Cloudflare déduit automatiquement cette adresse du nom du fichier (`sites.js` → route `/api/sites`) — c'est le système de "routing par fichiers" propre aux Pages Functions, aucune configuration supplémentaire n'est nécessaire.

```js
const INDEX_KEY = 'sites-index';
```
- Dans la base KV (qui ne contient que des paires clé→texte), on a besoin d'une clé spéciale qui contient la liste de tous les sites existants. C'est celle-ci : `sites-index`. Une seule "ligne" dans la base contient un tableau JSON de tous les sites (juste leur nom, id, et date de dernière modification — pas leur contenu détaillé).

```js
function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}
```
- Petite fonction utilitaire réutilisée dans tous les fichiers API : transforme n'importe quelle donnée JavaScript en réponse HTTP correcte (avec le bon en-tête indiquant "ceci est du JSON").
- `status = 200` : valeur par défaut si on n'en précise pas une autre (ex: `404` pour "non trouvé").

```js
export async function onRequestGet(context) {
  const { env } = context;
  const raw = await env.CARTO_SITES.get(INDEX_KEY);
  const index = raw ? JSON.parse(raw) : [];
  return jsonResponse(index);
}
```
- `onRequestGet` : nom spécial reconnu par Cloudflare — cette fonction s'exécute automatiquement quand quelqu'un fait une demande `GET` sur `/api/sites`.
- `context` : un objet que Cloudflare fournit automatiquement, contenant entre autres `env` (l'accès à la base KV, via le "binding" `CARTO_SITES` configuré dans le tableau de bord).
- `env.CARTO_SITES.get(INDEX_KEY)` : va chercher dans la base la valeur stockée à la clé `sites-index`. Comme la base KV ne stocke que du texte, cette valeur est une chaîne de caractères contenant du JSON (pas encore "exploitable" telle quelle).
- `raw ? JSON.parse(raw) : []` : si quelque chose existe (`raw` n'est pas vide), on le transforme en vrai tableau JavaScript avec `JSON.parse`. Sinon (première utilisation, rien n'a encore été créé), on renvoie un tableau vide.

```js
export async function onRequestPost(context) {
  const { env, request } = context;
  const body = await request.json().catch(() => ({}));
  const name = (body.name || '').trim();
  if (!name) return jsonResponse({ error: 'Nom de site manquant' }, 400);
```
- `onRequestPost` : s'exécute pour les demandes `POST` (création) sur `/api/sites`.
- `request.json()` : lit le contenu envoyé par le navigateur (le nom du site choisi par l'utilisateur) et le transforme en objet JavaScript.
- `.catch(() => ({}))` : si jamais le contenu envoyé n'est pas du JSON valide (cas anormal), on évite que toute la fonction plante — on utilise un objet vide à la place.
- `(body.name || '').trim()` : récupère le nom envoyé, ou une chaîne vide s'il manque, puis retire les espaces inutiles en début/fin.
- Si après ça le nom est toujours vide, on refuse la création avec une erreur `400` ("mauvaise demande").

```js
  const id = body.id || (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(36).slice(2));
  const now = Date.now();
```
- Génère un identifiant unique pour ce nouveau site.
- `crypto.randomUUID()` : fonction native qui génère un identifiant garanti unique (ex: `a3f9c1e2-...`) — disponible sur Cloudflare.
- La partie après le `:` est une solution de secours improbable (au cas où `randomUUID` ne serait pas disponible), qui ne devrait jamais servir en pratique sur Cloudflare.

```js
  const raw = await env.CARTO_SITES.get(INDEX_KEY);
  const index = raw ? JSON.parse(raw) : [];
  index.push({ id, name, updatedAt: now });
  await env.CARTO_SITES.put(INDEX_KEY, JSON.stringify(index));
```
- On récupère la liste actuelle des sites (même logique que dans `onRequestGet`).
- `index.push(...)` : on y ajoute une entrée résumée pour le nouveau site.
- `env.CARTO_SITES.put(...)` : on réécrit cette liste mise à jour dans la base, à la même clé `sites-index`. `JSON.stringify` fait l'inverse de `JSON.parse` : transforme l'objet JavaScript en texte pour pouvoir le stocker.

```js
  const siteMeta = { id, name, floors: [], updatedAt: now };
  await env.CARTO_SITES.put(`site:${id}`, JSON.stringify(siteMeta));

  return jsonResponse(siteMeta, 201);
}
```
- En plus de l'entrée dans la liste générale, on crée une deuxième "ligne" dans la base, propre à ce site, à la clé `site:<son-id>` — c'est elle qui contiendra plus tard la liste détaillée de ses niveaux.
- `floors: []` : aucun niveau pour l'instant (ils seront ajoutés via d'autres appels juste après, côté navigateur).
- `201` : code HTTP signifiant "création réussie" (par convention, différent du `200` classique).

---

## 3. `functions/api/site/[id].js` — les informations d'un site précis

Le nom de fichier `[id].js`, avec des crochets, indique à Cloudflare qu'il s'agit d'une route "à paramètre" : `/api/site/abc123` ou `/api/site/xyz789` exécutent tous les deux ce même fichier, mais avec une valeur différente accessible via `params.id`.

```js
import { mergeSiteMeta } from '../../_lib/merge.js';
```
- Importe la fonction de fusion vue plus haut. Le chemin `../../_lib/merge.js` correspond à la position réelle du fichier sur le disque (on remonte de deux dossiers depuis `api/site/` jusqu'à `functions/`, puis on descend dans `_lib/`).

```js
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
```
- Fonction utilitaire interne (pas exportée, donc utilisable seulement dans ce fichier).
- Sert à garder la liste générale des sites (`sites-index`) synchronisée chaque fois qu'on modifie un site individuellement — par exemple si son nom change.
- `index.findIndex(s => s.id === id)` : cherche la position de ce site dans la liste. Renvoie `-1` si non trouvé.
- Si trouvé (`i >= 0`) : on met à jour son nom et sa date directement dans la liste.
- Sinon : on l'ajoute (cas où, pour une raison quelconque, il manquait dans l'index général).

```js
export async function onRequestGet(context) {
  const { env, params } = context;
  const raw = await env.CARTO_SITES.get(`site:${params.id}`);
  if (!raw) return jsonResponse({ error: 'Site introuvable' }, 404);
  return jsonResponse(JSON.parse(raw));
}
```
- `params.id` : la partie variable de l'URL — par exemple, pour `/api/site/abc123`, `params.id` vaut `"abc123"`.
- On va chercher dans la base la "ligne" propre à ce site, créée précédemment par `sites.js`.
- Si elle n'existe pas, on renvoie une erreur `404` ("non trouvé").

```js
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
```
- C'est ici que la fusion entre en jeu concrètement pour un site.
- On récupère ce que le navigateur envoie (`clientMeta`) et ce qui est déjà en base (`serverMeta`).
- `{ ...clientMeta, id: params.id }` : on prend une copie de tout ce que le client a envoyé (l'opérateur "spread" qui étale toutes les propriétés), en forçant explicitement l'`id` à celui de l'URL (sécurité : on ne fait jamais confiance à un `id` qui viendrait du corps de la requête plutôt que de l'URL elle-même).
- `mergeSiteMeta(serverMeta, ...)` : applique la logique de fusion vue plus haut.
- On enregistre le résultat fusionné, on met à jour l'index général via la fonction vue juste avant, puis on renvoie ce résultat fusionné au navigateur — c'est cette réponse que le navigateur utilisera pour mettre à jour ce qu'il affiche.

---

## 4. `functions/api/site/[id]/floor/[floorId].js` — le contenu détaillé d'un niveau

Même principe que le fichier précédent, mais avec deux paramètres dans l'URL cette fois (`params.id` pour le site, `params.floorId` pour le niveau) — d'où l'arborescence de dossiers `site/[id]/floor/[floorId].js`.

```js
import { mergeFloor, emptyFloor } from '../../../../_lib/merge.js';
```
- Note le `../../../../` : il y a un niveau de dossier de plus que dans le fichier précédent (`site/[id]/floor/`), donc il faut remonter une fois de plus pour atteindre `_lib/`.

```js
function key(siteId, floorId) {
  return `site:${siteId}:floor:${floorId}`;
}
```
- Fabrique la clé utilisée dans la base KV pour stocker ce niveau précis. Le format choisi (`site:abc:floor:xyz`) permet de garder une organisation lisible dans la base, même si techniquement KV ne propose pas de "dossiers" — tout est à plat, seule la convention de nommage crée cette hiérarchie apparente.

```js
export async function onRequestGet(context) {
  const { env, params } = context;
  const raw = await env.CARTO_SITES.get(key(params.id, params.floorId));
  if (!raw) return jsonResponse(emptyFloor(params.floorId, ''));
  return jsonResponse(JSON.parse(raw));
}
```
- Si le niveau demandé n'existe pas encore en base (cas d'un niveau tout juste créé côté navigateur, pas encore poussé), on ne renvoie pas une erreur, mais un niveau vide cohérent (`emptyFloor`) — ça simplifie beaucoup le code côté navigateur, qui n'a pas besoin de gérer un cas d'erreur spécifique ici.

```js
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
```
- Structure identique à `onRequestPut` du fichier précédent, mais en utilisant `mergeFloor` (et non `mergeSiteMeta`), donc avec la logique fine point par point, suppressions tracées, etc.
- C'est cette fonction qui est appelée à chaque fois qu'un collaborateur ajoute un point, une photo, ou modifie quoi que ce soit dans un niveau.

---

## 5. Le bloc "MODE EN LIGNE" dans `index.html` — orchestration côté navigateur

Ce bloc se trouve directement dans la balise `<script>` de la page. Contrairement aux fichiers précédents (qui tournent sur les serveurs de Cloudflare), tout ce qui suit s'exécute dans le navigateur de la personne qui utilise l'outil.

```js
const ONLINE_MODE = (location.protocol !== 'file:');
let pushTimer = null;
let pullTimer = null;
let lastPulledAt = 0;
```
- `location.protocol` : information que le navigateur donne sur la façon dont la page a été ouverte. Vaut `"file:"` si on a ouvert le fichier directement depuis le disque (double-clic), ou `"https:"` (ou `"http:"`) si on l'a ouvert via une vraie adresse web.
- `ONLINE_MODE` devient donc `true` uniquement quand l'outil tourne via Cloudflare, `false` en local — c'est cette seule variable qui détermine ensuite, partout dans le code, si on tente ou non de contacter un serveur.
- `pushTimer` / `pullTimer` : vont contenir les références aux "minuteurs" qui déclenchent respectivement l'envoi différé des modifications et la vérification périodique des nouveautés (détaillé plus bas).

```js
function emptyFloorDoc(id, name){
  return { id, name, planImage:null, pins:[], deletedPinIds:[], updatedAt:0 };
}
function mergeFloorDocs(serverDoc, clientDoc){
  /* ... identique à mergeFloor() vu plus haut ... */
}
```
- Copie exacte de la logique vue dans `merge.js`. Pourquoi en a-t-on besoin aussi côté navigateur, et pas seulement côté serveur ? Parce que lors d'une simple actualisation périodique (`pullNow`, voir plus bas), le navigateur doit pouvoir fusionner *localement* ce qu'il reçoit du serveur avec ce qu'il a peut-être modifié entre-temps sans encore l'avoir envoyé — sans ça, une actualisation pourrait écraser une saisie en cours.

```js
function floorToServerDoc(fl){
  return {
    id: fl.id, name: fl.name, planImage: fl.planImage,
    pins: fl.pins, deletedPinIds: fl.deletedPinIds || [],
    updatedAt: fl.updatedAt || Date.now(),
  };
}
function applyServerDocToFloor(fl, doc){
  fl.name = doc.name;
  fl.planImage = doc.planImage;
  fl.pins = doc.pins || [];
  fl.deletedPinIds = doc.deletedPinIds || [];
  fl.updatedAt = doc.updatedAt || 0;
}
```
- Deux fonctions miroir l'une de l'autre.
- `floorToServerDoc` : convertit un niveau tel qu'il existe dans l'état interne de l'application (`state.floors`) vers le format exact attendu par l'API.
- `applyServerDocToFloor` : fait l'inverse — prend ce que l'API a renvoyé (après fusion) et l'applique sur l'objet niveau affiché à l'écran, pour que l'interface se mette à jour avec le résultat fusionné (et pas seulement ce que la personne avait elle-même saisi).

```js
function setSyncStatus(mode, text){
  const el = $('syncStatus');
  if(!ONLINE_MODE) { el.style.display = 'none'; return; }
  el.style.display = 'flex';
  el.className = 'sync-status' + (mode === 'err' ? ' err' : mode === 'syncing' ? ' syncing' : '');
  el.innerHTML = `<span class="dot"></span>${escapeHtml(text)}`;
}
```
- Gère le petit badge visible en haut de l'écran ("Synchronisé à 14:32", "Synchronisation…", etc.).
- `$('syncStatus')` : raccourci défini ailleurs dans le fichier pour `document.getElementById('syncStatus')`.
- En mode local, ce badge reste toujours caché (`display:'none'`) — inutile d'afficher un statut de synchronisation qui n'existe pas.
- Le `className` change selon le `mode` reçu (`'err'`, `'syncing'`, ou rien) pour appliquer une couleur différente via le CSS (rouge en cas d'erreur, animation clignotante pendant la synchro).

```js
async function apiGet(path){
  const res = await fetch(path);
  if(!res.ok) throw new Error('GET ' + path + ' -> ' + res.status);
  return res.json();
}
async function apiPut(path, body){
  const res = await fetch(path, {
    method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body),
  });
  if(!res.ok) throw new Error('PUT ' + path + ' -> ' + res.status);
  return res.json();
}
async function apiPost(path, body){ /* même principe, méthode POST */ }
```
- Trois fonctions utilitaires qui enveloppent `fetch` (la fonction native du navigateur pour faire des requêtes web), pour éviter de répéter le même code partout ailleurs.
- `fetch(path)` : envoie la requête à l'adresse donnée (ex: `/api/sites`) — comme la page est servie depuis le même domaine que l'API, pas besoin de préciser l'adresse complète, juste le chemin.
- `res.ok` : `true` si la réponse a un code de succès (200-299), `false` sinon (404, 500...). Si ce n'est pas le cas, on déclenche une erreur volontairement (`throw`), que le code appelant pourra intercepter avec un `try/catch`.
- `apiPut`/`apiPost` envoient en plus un corps de requête (`body`), transformé en texte JSON, avec l'en-tête précisant que c'est bien du JSON.

```js
function scheduleSyncPush(){
  if(!ONLINE_MODE || !state.siteId) return;
  clearTimeout(pushTimer);
  pushTimer = setTimeout(pushNow, 2500);
}
```
- C'est le mécanisme de "debounce" mentionné dans le document d'architecture.
- Appelée à chaque modification (ajout de point, changement de nom, ajout de photo...).
- `clearTimeout(pushTimer)` : si un envoi était déjà programmé (suite à une modification précédente très récente), on l'annule.
- `setTimeout(pushNow, 2500)` : on reprogramme un envoi dans 2500 millisecondes (2,5 secondes). Résultat concret : si la personne fait dix modifications en quelques secondes, un seul envoi sera réellement déclenché, 2,5 secondes après la dernière d'entre elles — pas dix envois séparés.

```js
async function pushNow(){
  if(!ONLINE_MODE || !state.siteId) return;
  const fl = currentFloor();
  if(!fl) return;
  setSyncStatus('syncing', 'Synchronisation…');
  try{
    const merged = await apiPut(`/api/site/${state.siteId}/floor/${fl.id}`, floorToServerDoc(fl));
    applyServerDocToFloor(fl, merged);
    renderStage(); renderPinList();
    state.dirty = false;
    renderSiteHeader();
    setSyncStatus('ok', 'Synchronisé à ' + new Date().toLocaleTimeString('fr-FR', {hour:'2-digit', minute:'2-digit'}));
  }catch(err){
    setSyncStatus('err', 'Synchronisation impossible — modifications gardées localement');
  }
}
```
- Fonction réellement responsable d'envoyer les données au serveur.
- `currentFloor()` : récupère le niveau actuellement affiché à l'écran (fonction définie ailleurs dans le fichier, déjà présente avant l'ajout du mode en ligne).
- `apiPut(...)` : envoie ce niveau, et **attend la réponse fusionnée renvoyée par le serveur** (pas juste une confirmation "ok" — le contenu fusionné complet).
- `applyServerDocToFloor(fl, merged)` : applique ce résultat fusionné sur les données affichées — important, car la version fusionnée peut contenir des points ajoutés par d'autres personnes entre-temps.
- `renderStage(); renderPinList();` : fonctions déjà existantes dans l'outil (avant l'ajout du mode en ligne) qui redessinent le plan et la liste des points à l'écran.
- Le `try/catch` : si la requête échoue (pas de réseau, serveur indisponible), on ne bloque rien — la personne continue de travailler normalement, simplement le badge de statut passe en rouge pour l'avertir que ses dernières modifications n'ont pas encore été partagées.

```js
async function pushSiteMetaNow(){
  if(!ONLINE_MODE || !state.siteId) return;
  try{
    const payload = {
      id: state.siteId, name: state.siteName,
      floors: state.floors.map(f=>({id:f.id, name:f.name, updatedAt:f.updatedAt||Date.now(), deleted: !!f.deleted})),
      updatedAt: Date.now(),
    };
    await apiPut(`/api/site/${state.siteId}`, payload);
  }catch(err){ /* on retentera au prochain pull */ }
}
```
- Version "site" de `pushNow` — envoie uniquement le nom du site et la liste de ses niveaux (pas leur contenu détaillé).
- `state.floors.map(f => ({...}))` : transforme la liste complète des niveaux (avec tout leur contenu) en une liste allégée, ne gardant que ce qui concerne la liste elle-même (id, nom, date, suppression éventuelle).
- `deleted: !!f.deleted` : `!!` est une astuce courante pour forcer une valeur en vrai/faux strict (`true`/`false`), même si `f.deleted` valait à l'origine `undefined`.
- En cas d'échec, on ne fait rien de spécial (le commentaire l'indique) : la prochaine actualisation périodique se chargera de remettre les choses en ordre.

```js
async function pullNow(silent){
  if(!ONLINE_MODE || !state.siteId) return;
  const fl = currentFloor();
  if(!fl) return;
  if(!silent) setSyncStatus('syncing', 'Actualisation…');
  try{
    const serverDoc = await apiGet(`/api/site/${state.siteId}/floor/${fl.id}`);
    const merged = mergeFloorDocs(serverDoc, floorToServerDoc(fl));
    applyServerDocToFloor(fl, merged);
    if(state.activePinId === null){ renderStage(); renderPinList(); }
    setSyncStatus('ok', 'Synchronisé à ' + new Date().toLocaleTimeString('fr-FR', {hour:'2-digit', minute:'2-digit'}));
  }catch(err){
    setSyncStatus('err', 'Hors ligne — dernières données locales affichées');
  }
}
```
- Fonction inverse de `pushNow` : va chercher les nouveautés côté serveur plutôt que d'y envoyer les siennes.
- `silent` : paramètre qui contrôle si on affiche "Actualisation…" pendant l'opération. Quand cette fonction est appelée automatiquement en arrière-plan toutes les 18 secondes, on ne veut pas faire clignoter le badge en permanence — donc `silent = true` dans ce cas.
- `mergeFloorDocs(serverDoc, floorToServerDoc(fl))` : **fusionne localement** ce que le serveur renvoie avec ce que la personne a potentiellement déjà modifié sans avoir encore pu l'envoyer (ex : elle est en train de taper un nom de point au moment précis où l'actualisation se déclenche).
- `if(state.activePinId === null){ ... }` : on ne redessine l'écran que si aucune fiche de point n'est ouverte — pour ne jamais interrompre une saisie en cours par un rafraîchissement intempestif de l'affichage.

```js
function startSyncLoops(){
  if(!ONLINE_MODE) return;
  clearInterval(pullTimer);
  pullTimer = setInterval(()=>{
    if(state.activePinId === null) pullNow(true);
  }, 18000);
}
```
- Démarre la boucle d'actualisation automatique.
- `setInterval(fonction, 18000)` : exécute la fonction donnée toutes les 18 000 millisecondes (18 secondes), indéfiniment, jusqu'à ce qu'on l'arrête explicitement.
- `clearInterval(pullTimer)` avant de relancer : évite d'avoir plusieurs boucles actives en même temps si cette fonction était appelée plusieurs fois (par exemple en changeant de site).
- Encore une fois, on vérifie qu'aucune fiche n'est ouverte avant de tirer une actualisation, pour la même raison que dans `pullNow`.

```js
async function publishLocalSiteOnline(){
  if(!ONLINE_MODE || !state.siteName || state.siteId) return;
  const ok = await dialogConfirm(/* ... */);
  if(!ok) return;

  toast('Publication en cours…');
  setSyncStatus('syncing', 'Publication…');
  try{
    const created = await apiPost('/api/sites', {name: state.siteName});
    state.siteId = created.id;
    const now = Date.now();

    for(const fl of state.floors){
      fl.updatedAt = fl.updatedAt || now;
      fl.deletedPinIds = fl.deletedPinIds || [];
      for(const pin of fl.pins){ pin.updatedAt = pin.updatedAt || now; }
      await apiPut(`/api/site/${state.siteId}/floor/${fl.id}`, floorToServerDoc(fl));
    }
    await apiPut(`/api/site/${state.siteId}`, { /* ... */ });

    startSyncLoops();
    /* ... */
  }catch(err){
    state.siteId = null;
    /* ... */
  }
}
```
- C'est la fonction derrière le bouton "Publier en ligne", pour transformer un site préparé en local en site partagé.
- `state.siteId` étant `null` au départ (condition de garde en première ligne : `|| state.siteId` empêche de publier un site déjà publié), la fonction crée d'abord un nouveau site côté serveur (`apiPost`), récupère son identifiant attribué par le serveur.
- `for(const fl of state.floors){ ... }` : on envoie ensuite chaque niveau un par un (boucle classique, séquentielle — chaque envoi attend que le précédent soit terminé grâce à `await`, pour ne pas surcharger le serveur de plusieurs requêtes simultanées).
- `pin.updatedAt = pin.updatedAt || now` : pour les points créés autrefois en mode local (avant l'existence du mode en ligne), il est possible qu'ils n'aient pas encore de date de dernière modification — on leur en attribue une à ce moment-là, pour que la logique de fusion ultérieure fonctionne normalement.
- En cas d'erreur à n'importe quelle étape, `state.siteId = null` annule la publication côté navigateur (le site reste donc affiché comme "local", pas à moitié publié).

```js
async function joinSite(){
  let sites;
  try{ sites = await apiGet('/api/sites'); }
  catch(err){ toast("Impossible de contacter le serveur..."); return; }

  const items = sites
    .sort((a,b)=> (b.updatedAt||0) - (a.updatedAt||0))
    .map(s => ({ id:s.id, label:s.name, sublabel: s.updatedAt ? new Date(s.updatedAt).toLocaleDateString('fr-FR') : '' }));
  const chosenId = await dialogList('Rejoindre un site', items, "Aucun site n'a encore été créé sur ce serveur.");
  if(!chosenId) return;
```
- Fonction derrière le bouton "Rejoindre un site".
- `apiGet('/api/sites')` : récupère la liste de tous les sites existants sur le serveur.
- `.sort((a,b)=> (b.updatedAt||0) - (a.updatedAt||0))` : trie cette liste, les sites les plus récemment modifiés en premier — pratique pour retrouver rapidement le site sur lequel l'équipe travaille actuellement.
- `.map(...)` : transforme chaque site en un format adapté à l'affichage dans la boîte de dialogue (nom affiché + petite date en gris).
- `dialogList(...)` : ouvre la boîte de dialogue avec la liste, et **attend** (`await`) que la personne fasse son choix (ou annule) avant de continuer — ce qui explique pourquoi cette fonction est marquée `async`.

```js
  toast('Chargement du site…');
  const meta = await apiGet(`/api/site/${chosenId}`);
  state = {
    siteName: meta.name, siteId: meta.id,
    floors: [], currentFloorId: null,
    addMode:false, activePinId:null, redrawPinId:null,
    visibleCats:new Set(Object.keys(CATS)), dirty:false,
  };
```
- Une fois le site choisi, on récupère ses informations générales (nom, liste de ses niveaux).
- On réinitialise complètement `state` (la variable centrale qui contient tout ce que l'écran affiche) avec ces nouvelles informations — exactement comme le fait `createSite()` pour un nouveau site, mais ici avec les données existantes.

```js
  if(meta.floors && meta.floors.length){
    for(const f of meta.floors){
      const doc = await apiGet(`/api/site/${meta.id}/floor/${f.id}`);
      state.floors.push({ ...doc, name: f.name || doc.name });
    }
    state.currentFloorId = state.floors[0].id;
  } else {
    const floorId = uid();
    state.floors = [{id:floorId, name:'RDC', planImage:null, pins:[], deletedPinIds:[], updatedAt:Date.now()}];
    state.currentFloorId = floorId;
    await pushSiteMetaNow();
  }
```
- Si le site a déjà des niveaux enregistrés (`meta.floors.length` > 0), on va chercher le contenu détaillé de chacun, un par un, et on les ajoute à `state.floors`.
- `state.currentFloorId = state.floors[0].id` : on affiche par défaut le premier niveau de la liste.
- Sinon (site tout juste créé par quelqu'un, sans encore aucun niveau), on en crée un par défaut ("RDC"), comme le ferait `createSite()` — et on pousse immédiatement cette information au serveur (`pushSiteMetaNow()`) pour que ce niveau par défaut soit visible des autres collaborateurs aussi.

```js
  renderSiteHeader(); renderFloorTabs(); renderStage(); renderPinList();
  startSyncLoops();
  toast('Site "' + meta.name + '" rejoint — synchronisation active.');
}
```
- On redessine tout l'écran avec les nouvelles données chargées, puis on démarre la boucle de synchronisation automatique (`startSyncLoops`) pour que les futures modifications des autres collaborateurs continuent d'arriver pendant que cette personne travaille.

---

## 6. Où ces fonctions sont-elles déclenchées ? (rappel)

Ce bloc ne s'active jamais tout seul — il est appelé depuis le reste du code, à chaque action de l'utilisateur. Les points d'entrée principaux :
- `createSite()` appelle `apiPost('/api/sites', ...)` puis `pushSiteMetaNow()` et `pushNow()` au moment de la création.
- Chaque modification d'un point (déplacement, renommage, ajout de photo, suppression, changement de catégorie) appelle `scheduleSyncPush()`, qui programme un envoi 2,5 secondes plus tard via `pushNow()`.
- Le clic sur "Actualiser" appelle directement `pullNow(false)` (donc avec l'indicateur visible).
- `startSyncLoops()` est lancé après une création, une publication, ou le fait de rejoindre un site — c'est lui qui maintient la boucle des 18 secondes active tant que la personne reste sur l'outil.
