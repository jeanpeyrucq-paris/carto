import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { mergeFloor, mergeSiteMeta, emptyFloor } from '/home/claude/deploy/functions/_lib/merge.js';

const ROOT = '/home/claude/deploy';
const PORT = 8765;

// --- "KV" en mémoire, avec la même forme de clés que le vrai déploiement Cloudflare ---
const KV = new Map();
let sitesIndex = [];

function readJsonBody(req){
  return new Promise((resolve)=>{
    let data = '';
    req.on('data', c => data += c);
    req.on('end', () => { try{ resolve(JSON.parse(data || '{}')); }catch{ resolve({}); } });
  });
}
function send(res, status, obj){
  res.writeHead(status, {'Content-Type':'application/json'});
  res.end(JSON.stringify(obj));
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://localhost');
  const p = url.pathname;

  // Latence artificielle pour ressembler à un vrai aller-retour réseau
  await new Promise(r => setTimeout(r, 60));

  try{
    if(p === '/api/sites' && req.method === 'GET'){
      return send(res, 200, sitesIndex);
    }
    if(p === '/api/sites' && req.method === 'POST'){
      const body = await readJsonBody(req);
      const id = crypto.randomUUID();
      const now = Date.now();
      sitesIndex.push({id, name: body.name, updatedAt: now});
      KV.set(`site:${id}`, {id, name: body.name, floors: [], updatedAt: now});
      return send(res, 201, KV.get(`site:${id}`));
    }
    let m = p.match(/^\/api\/site\/([^\/]+)$/);
    if(m && req.method === 'GET'){
      const doc = KV.get(`site:${m[1]}`);
      return doc ? send(res, 200, doc) : send(res, 404, {error:'introuvable'});
    }
    if(m && req.method === 'PUT'){
      const body = await readJsonBody(req);
      const server_ = KV.get(`site:${m[1]}`) || null;
      const merged = mergeSiteMeta(server_, {...body, id:m[1]});
      KV.set(`site:${m[1]}`, merged);
      const idx = sitesIndex.findIndex(s=>s.id===m[1]);
      if(idx>=0){ sitesIndex[idx].name = merged.name; sitesIndex[idx].updatedAt = merged.updatedAt; }
      return send(res, 200, merged);
    }
    m = p.match(/^\/api\/site\/([^\/]+)\/floor\/([^\/]+)$/);
    if(m && req.method === 'GET'){
      const doc = KV.get(`site:${m[1]}:floor:${m[2]}`);
      return send(res, 200, doc || emptyFloor(m[2], ''));
    }
    if(m && req.method === 'PUT'){
      const body = await readJsonBody(req);
      const server_ = KV.get(`site:${m[1]}:floor:${m[2]}`) || null;
      const merged = mergeFloor(server_, {...body, id:m[2]});
      KV.set(`site:${m[1]}:floor:${m[2]}`, merged);
      return send(res, 200, merged);
    }

    // --- fichiers statiques (juste index.html pour ce test) ---
    if(p === '/' || p === '/index.html'){
      const html = fs.readFileSync(path.join(ROOT, 'index.html'));
      res.writeHead(200, {'Content-Type':'text/html'});
      return res.end(html);
    }
    res.writeHead(404); res.end('not found');
  }catch(err){
    console.error(err);
    send(res, 500, {error:String(err)});
  }
});

server.listen(PORT, () => console.log(`Mock API server (réplique de Cloudflare Pages Functions) sur http://localhost:${PORT}`));
