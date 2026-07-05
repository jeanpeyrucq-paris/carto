/**
 * tests/unit/merge.test.mjs
 * Tests unitaires de la logique de fusion (merge.js).
 *
 * Exécution :  node tests/unit/merge.test.mjs
 * Dépendances : aucune (Node 18+ uniquement)
 */

import assert from 'node:assert/strict';
import { mergeFloor, mergeSiteMeta, emptyFloor } from '../../src/functions/_lib/merge.js';

let passed = 0;
let failed = 0;

function test(label, fn) {
  try {
    fn();
    console.log(`  ✓  ${label}`);
    passed++;
  } catch (e) {
    console.error(`  ✗  ${label}`);
    console.error(`     ${e.message}`);
    failed++;
  }
}

function pin(id, label, updatedAt, extra = {}) {
  return { id, shape: 'point', x: 10, y: 10, label, category: 'equipement', updatedAt, photos: [], ...extra };
}

// ─────────────────────────────────────────────────────────────────────────────
console.log('\n── emptyFloor ──────────────────────────────────────────────────');

test('emptyFloor renvoie une structure valide', () => {
  const f = emptyFloor('id-1', 'RDC');
  assert.equal(f.id, 'id-1');
  assert.equal(f.name, 'RDC');
  assert.equal(f.planImage, null);
  assert.deepEqual(f.pins, []);
  assert.deepEqual(f.deletedPinIds, []);
  assert.equal(f.updatedAt, 0);
});

test('emptyFloor avec serverDoc=null et clientDoc valide ne plante pas', () => {
  const merged = mergeFloor(null, emptyFloor('f1', 'RDC'));
  assert.ok(merged);
});

// ─────────────────────────────────────────────────────────────────────────────
console.log('\n── mergeFloor : ajouts concurrents ─────────────────────────────');

test('un seul collaborateur ajoute un point — le point est conservé', () => {
  const server = { ...emptyFloor('f1', 'RDC'), updatedAt: 100, pins: [] };
  const client = { ...emptyFloor('f1', 'RDC'), updatedAt: 150, pins: [pin('p1', 'Pompe', 150)] };
  const merged = mergeFloor(server, client);
  assert.equal(merged.pins.length, 1);
  assert.equal(merged.pins[0].label, 'Pompe');
});

test('deux collaborateurs ajoutent chacun un point différent — les deux sont conservés', () => {
  const server = { ...emptyFloor('f1', 'RDC'), pins: [pin('p1', 'Pompe', 100)] };
  const clientA = { ...emptyFloor('f1', 'RDC'), pins: [pin('p1', 'Pompe', 100), pin('p2', 'Ajout A', 150)] };
  const afterA = mergeFloor(server, clientA);
  const clientB = { ...emptyFloor('f1', 'RDC'), pins: [pin('p1', 'Pompe', 100), pin('p3', 'Ajout B', 160)] };
  const afterB = mergeFloor(afterA, clientB);
  assert.equal(afterB.pins.length, 3);
  const labels = afterB.pins.map(p => p.label).sort();
  assert.deepEqual(labels, ['Ajout A', 'Ajout B', 'Pompe']);
});

test('deux collaborateurs modifient le même point — la modification la plus récente gagne', () => {
  const server = { ...emptyFloor('f1', 'RDC'), pins: [pin('p1', 'Nom initial', 100)] };
  const clientA = { ...emptyFloor('f1', 'RDC'), pins: [pin('p1', 'Renommé par A', 120)] };
  const clientB = { ...emptyFloor('f1', 'RDC'), pins: [pin('p1', 'Renommé par B (plus tard)', 200)] };
  let merged = mergeFloor(server, clientA);
  merged = mergeFloor(merged, clientB);
  assert.equal(merged.pins[0].label, 'Renommé par B (plus tard)');
});

test('même horodatage — le client (version la plus récemment reçue) gagne', () => {
  const server = { ...emptyFloor('f1', 'RDC'), pins: [pin('p1', 'Serveur', 100)] };
  const client = { ...emptyFloor('f1', 'RDC'), pins: [pin('p1', 'Client', 100)] };
  const merged = mergeFloor(server, client);
  assert.equal(merged.pins[0].label, 'Client');
});

// ─────────────────────────────────────────────────────────────────────────────
console.log('\n── mergeFloor : suppressions (tombstones) ──────────────────────');

test('une suppression est appliquée correctement', () => {
  const server = { ...emptyFloor('f1', 'RDC'), pins: [pin('p1', 'À supprimer', 100), pin('p2', 'À garder', 100)], deletedPinIds: [] };
  const client = { ...emptyFloor('f1', 'RDC'), pins: [pin('p2', 'À garder', 100)], deletedPinIds: [{ id: 'p1', deletedAt: 150 }] };
  const merged = mergeFloor(server, client);
  assert.equal(merged.pins.length, 1);
  assert.equal(merged.pins[0].label, 'À garder');
});

test("une suppression n'est pas ressuscitée par un collaborateur retardataire", () => {
  const server = { ...emptyFloor('f1', 'RDC'), pins: [pin('p1', 'Supprimé', 100)], deletedPinIds: [] };
  // A supprime p1
  const clientA = { ...emptyFloor('f1', 'RDC'), pins: [], deletedPinIds: [{ id: 'p1', deletedAt: 150 }] };
  const afterA = mergeFloor(server, clientA);
  assert.equal(afterA.pins.length, 0, 'p1 doit avoir disparu');
  // B, qui n'avait pas vu la suppression, repousse sa vieille copie (p1 toujours présent mais non modifié depuis 100)
  const clientB = { ...emptyFloor('f1', 'RDC'), pins: [pin('p1', 'Supprimé', 100)], deletedPinIds: [] };
  const afterB = mergeFloor(afterA, clientB);
  assert.equal(afterB.pins.length, 0, 'p1 ne doit pas ressusciter');
});

test('une modification postérieure à une suppression annule la suppression', () => {
  const server = { ...emptyFloor('f1', 'RDC'), pins: [], deletedPinIds: [{ id: 'p1', deletedAt: 100 }] };
  const client = { ...emptyFloor('f1', 'RDC'), pins: [pin('p1', 'Recréé', 200)], deletedPinIds: [] };
  const merged = mergeFloor(server, client);
  assert.equal(merged.pins.length, 1);
  assert.equal(merged.pins[0].label, 'Recréé');
  // le tombstone doit avoir été retiré de la liste
  const stale = merged.deletedPinIds.find(d => d.id === 'p1');
  assert.equal(stale, undefined, 'le tombstone doit être nettoyé');
});

test('deux suppressions concurrentes du même point — la plus récente gagne', () => {
  const server = { ...emptyFloor('f1', 'RDC'), pins: [], deletedPinIds: [{ id: 'p1', deletedAt: 100 }] };
  const client = { ...emptyFloor('f1', 'RDC'), pins: [], deletedPinIds: [{ id: 'p1', deletedAt: 200 }] };
  const merged = mergeFloor(server, client);
  assert.equal(merged.deletedPinIds.find(d => d.id === 'p1').deletedAt, 200);
});

// ─────────────────────────────────────────────────────────────────────────────
console.log('\n── mergeFloor : plan et métadonnées du niveau ──────────────────');

test('le plan est celui du niveau le plus récemment modifié', () => {
  const server = { ...emptyFloor('f1', 'RDC'), planImage: 'PLAN_V1', updatedAt: 100, pins: [], deletedPinIds: [] };
  const client = { ...emptyFloor('f1', 'RDC'), planImage: 'PLAN_V2', updatedAt: 200, pins: [], deletedPinIds: [] };
  const merged = mergeFloor(server, client);
  assert.equal(merged.planImage, 'PLAN_V2');
});

test('si les deux versions ont le même horodatage pour le plan, le serveur gagne (stable, évite les allers-retours)', () => {
  // Note : pour les POINTS (pinMap), le >= fait gagner le client en cas d'égalité.
  // Pour le PLAN (floorLevelWinner), le > strict fait gagner le serveur en cas d'égalité.
  // C'est une asymétrie volontaire : en cas de doute sur le plan, on ne change rien.
  const server = { ...emptyFloor('f1', 'RDC'), planImage: 'PLAN_SERVER', updatedAt: 100, pins: [], deletedPinIds: [] };
  const client = { ...emptyFloor('f1', 'RDC'), planImage: 'PLAN_CLIENT', updatedAt: 100, pins: [], deletedPinIds: [] };
  const merged = mergeFloor(server, client);
  assert.equal(merged.planImage, 'PLAN_SERVER');
});

test('updatedAt final est le max des deux versions', () => {
  const server = { ...emptyFloor('f1', 'RDC'), updatedAt: 100, pins: [], deletedPinIds: [] };
  const client = { ...emptyFloor('f1', 'RDC'), updatedAt: 250, pins: [], deletedPinIds: [] };
  const merged = mergeFloor(server, client);
  assert.equal(merged.updatedAt, 250);
});

test('serverDoc absent (null) — le clientDoc est retourné intact', () => {
  const client = { id: 'f1', name: 'RDC', planImage: 'PLAN', pins: [pin('p1', 'Test', 100)], deletedPinIds: [], updatedAt: 100 };
  const merged = mergeFloor(null, client);
  assert.equal(merged.pins.length, 1);
  assert.equal(merged.planImage, 'PLAN');
});

// ─────────────────────────────────────────────────────────────────────────────
console.log('\n── mergeSiteMeta : niveaux ─────────────────────────────────────');

test('deux niveaux ajoutés concurremment — les deux sont conservés', () => {
  const server = { id: 's1', name: 'Site', floors: [{ id: 'f1', name: 'RDC', updatedAt: 100 }], updatedAt: 100 };
  const clientA = { id: 's1', name: 'Site', floors: [{ id: 'f1', name: 'RDC', updatedAt: 100 }, { id: 'f2', name: 'Niveau 1', updatedAt: 150 }], updatedAt: 150 };
  const clientB = { id: 's1', name: 'Site', floors: [{ id: 'f1', name: 'RDC', updatedAt: 100 }, { id: 'f3', name: 'Niveau 2', updatedAt: 160 }], updatedAt: 160 };
  let merged = mergeSiteMeta(server, clientA);
  merged = mergeSiteMeta(merged, clientB);
  assert.equal(merged.floors.length, 3);
  const names = merged.floors.map(f => f.name).sort();
  assert.deepEqual(names, ['Niveau 1', 'Niveau 2', 'RDC']);
});

test('un niveau supprimé (deleted:true) est retiré du résultat', () => {
  const server = { id: 's1', name: 'Site', floors: [{ id: 'f1', name: 'RDC', updatedAt: 100 }, { id: 'f2', name: 'Niveau 1', updatedAt: 100 }], updatedAt: 100 };
  const client = { id: 's1', name: 'Site', floors: [{ id: 'f1', name: 'RDC', updatedAt: 100 }, { id: 'f2', name: 'Niveau 1', updatedAt: 150, deleted: true }], updatedAt: 150 };
  const merged = mergeSiteMeta(server, client);
  assert.equal(merged.floors.length, 1);
  assert.equal(merged.floors[0].id, 'f1');
});

test('le nom du site est celui de la version la plus récente', () => {
  const server = { id: 's1', name: 'Nom initial', floors: [], updatedAt: 100 };
  const client = { id: 's1', name: 'Nouveau nom', floors: [], updatedAt: 200 };
  const merged = mergeSiteMeta(server, client);
  assert.equal(merged.name, 'Nouveau nom');
});

test('serverMeta absent (null) — le clientMeta est retourné intact', () => {
  const client = { id: 's1', name: 'Site', floors: [{ id: 'f1', name: 'RDC', updatedAt: 100 }], updatedAt: 100 };
  const merged = mergeSiteMeta(null, client);
  assert.equal(merged.name, 'Site');
  assert.equal(merged.floors.length, 1);
});

// ─────────────────────────────────────────────────────────────────────────────
console.log('\n── Résultat ────────────────────────────────────────────────────');
console.log(`  ${passed} test(s) passé(s), ${failed} échec(s)\n`);
if (failed > 0) process.exit(1);
