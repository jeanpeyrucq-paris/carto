# Carto Visite Site

Outil de cartographie interactive pour les visites de sites de maintenance.  
Conçu pour CBRE GWS / Sanofi Vitry-sur-Seine.

---

## Ce que fait l'outil

- Importer un plan d'implantation (photo, capture d'écran ou export PDF)
- Positionner des **points** (équipements, locaux techniques) et des **zones rectangulaires** (risques, zones d'accès) par clic ou cliquer-glisser
- Attacher des **photos de défectuosité** à chaque point (jusqu'à 100 par point)
- Gérer plusieurs **niveaux** par bâtiment (RDC, Niveau 1, Niveau 2…)
- Travailler **seul en local** (fichier `.html` ouvert depuis le disque) ou **à plusieurs en ligne** (via Cloudflare Pages + KV)

---

## Structure du dépôt

```
/
├── src/
│   ├── index.html                        # L'outil complet (front-end autonome)
│   └── functions/                        # Code serveur (Cloudflare Pages Functions)
│       ├── _lib/
│       │   └── merge.js                  # Logique de fusion (partagée serveur/client)
│       └── api/
│           ├── sites.js                  # GET /api/sites, POST /api/sites
│           ├── site/
│           │   ├── [id].js               # GET/PUT /api/site/:id
│           │   └── [id]/floor/
│           │       └── [floorId].js      # GET/PUT /api/site/:id/floor/:floorId
│
├── mock-server/
│   └── server.mjs                        # Réplique locale de l'API Cloudflare (pour les tests)
│
├── tests/
│   ├── run_all.sh                        # Lance toutes les suites de tests
│   ├── unit/
│   │   └── merge.test.mjs                # Tests unitaires de la logique de fusion
│   ├── e2e/
│   │   ├── test_local_mode.py            # Tests E2E en mode file:// (11 scénarios)
│   │   └── test_online_sync.py           # Tests E2E synchronisation multi-utilisateurs (7 scénarios)
│   └── fixtures/
│       ├── plan-test.png                 # Image de plan pour les tests
│       ├── photo-defaut-{1,2,3}.jpg      # Photos de défectuosité pour les tests
│       └── site-batiment-a.json          # Site pré-rempli pour tester le rechargement et la publication
│
├── docs/
│   ├── 1-architecture-explication.md     # Vue d'ensemble de l'architecture
│   └── 2-code-detail-ligne-a-ligne.md    # Détail ligne par ligne de la logique de synchronisation
│
├── .gitignore
└── README.md
```

---

## Utilisation — mode local (sans serveur)

Double-clique sur `src/index.html` dans ton explorateur de fichiers.  
L'outil s'ouvre dans ton navigateur. Toutes les données restent sur ton disque.

**Sauvegarde :** bouton "Enregistrer (.json)" → enregistre un fichier sur ton ordinateur.  
**Reprendre :** bouton "Ouvrir un fichier (.json)" → recharge ce fichier.

---

## Utilisation — mode en ligne (Cloudflare)

### Premier déploiement

**Pré-requis :** un compte Cloudflare (gratuit).

**1. Créer la base de données KV**
- Tableau de bord Cloudflare → **Storage & Databases → Workers KV → Create instance**
- Nom : `CARTO_SITES`

**2. Déployer avec Wrangler**
```bash
npm install -g wrangler
wrangler login
wrangler pages deploy src/ --project-name=cbre-vitry-carto
```
> Important : utiliser `wrangler pages deploy`, pas le glisser-déposer du tableau de bord — ce dernier ne déploie pas le dossier `functions/`.

**3. Relier la base au projet**
- **Workers & Pages → cbre-vitry-carto → Settings → Bindings → Add → KV namespace**
- Variable : `CARTO_SITES` (exactement, en majuscules)
- Sélectionne le namespace créé à l'étape 1 → **Save**
- Redéploie : `wrangler pages deploy src/ --project-name=cbre-vitry-carto`

**4. Restreindre l'accès (Cloudflare Access)**
- `one.dash.cloudflare.com` → **Access → Applications → Add → Self-hosted**
- Domaine : `cbre-vitry-carto.pages.dev`
- Policy → **Include → Emails ending in** → `@cbre.com` + `@sanofi.com`
- Méthode : **One-Time PIN**

### Mises à jour
```bash
wrangler pages deploy src/ --project-name=cbre-vitry-carto
```
Un seul point de vérité : le dossier `src/`.

---

## Lancer les tests

**Pré-requis**
```bash
pip install playwright
playwright install chromium
```

**Toutes les suites**
```bash
./tests/run_all.sh
```

**Suites séparées**
```bash
./tests/run_all.sh --unit    # tests unitaires (merge.js, Node.js uniquement, rapide)
./tests/run_all.sh --local   # tests E2E en mode local (file://, Playwright)
./tests/run_all.sh --online  # tests E2E en ligne (Playwright + mock-server automatique)
./tests/run_all.sh --mobile  # tests E2E mobile (iPhone 14 + Pixel 7, local + en ligne)
```

**Ce que couvrent les tests**
| Suite | Tests | Ce qui est vérifié |
|---|---|---|
| Unitaires | 18 | Tous les cas de fusion (ajouts concurrents, suppressions, tombstones, cas limites) |
| E2E locaux | 11 | Création de site, points, zones, catégories, Défaut, photos, multi-niveaux, filtres, sauvegarde, mobile |
| E2E en ligne | 7 | Synchronisation entre deux navigateurs, ajouts concurrents, photos, suppressions propagées, publication d'un site local |
| E2E mobile | 30 | iPhone 14 + Pixel 7 : mêmes scénarios que desktop avec vrais événements tactiles (tap, glisser-déposer, multi-sélection photos, navigation inter-niveaux) |
| **Total** | **66** | |

---

## Ajouter une catégorie

Toutes les catégories sont centralisées dans l'objet `CATS` au début du bloc `<script>` de `src/index.html` :

```js
const CATS = {
  risque_maintenance: { label: 'Risque maintenance', color: '#D97A2B' },
  risque_activite:    { label: 'Risque activité',    color: '#C0392B' },
  zone_acces:         { label: "Zone d'accès",       color: '#6B4FA0' },
  local_technique:    { label: 'Local technique',    color: '#2D6FB5' },
  equipement:         { label: 'Équipement',         color: '#0B8A55' },
  defaut:             { label: 'Défaut',             color: '#E6007A' },
};
```

Pour ajouter une catégorie :
1. Ajouter l'entrée dans `CATS`
2. Ajouter le **chip de filtre** dans la barre d'outils HTML (`data-cat="..."`)
3. Ajouter le **bouton de catégorie** dans le modal HTML (`data-cat="..."`)
4. Ajouter les **styles CSS** pour le chip et le bouton (`.chip[data-cat="..."]`, `.cat-btn[data-cat="..."]`)
5. Si la catégorie doit se représenter en **zone** (comme les risques) : ajouter son identifiant dans `isZoneCategory()`

---

## Points d'attention à la maintenance

- **Logique de fusion dupliquée** : `src/functions/_lib/merge.js` et le bloc identique dans `src/index.html` doivent toujours rester synchronisés. En cas de correction dans l'un, reporter dans l'autre immédiatement.
- **Base KV sans sauvegarde automatique** : exporter régulièrement les sites actifs via "Enregistrer (.json)". Cloudflare KV ne propose pas d'historique ni de restauration.
- **Limite gratuite** : 1 000 écritures/jour sur Workers KV. Surveiller dans Workers & Pages → Analytics si l'usage s'intensifie.
- **Limite de taille KV** : 25 Mo par entrée. Au-delà de plusieurs centaines de photos par niveau, envisager Cloudflare R2 pour le stockage des images.

---

## Décisions techniques notables

| Décision | Raison |
|---|---|
| Fichier HTML unique sans étape de build | Déployable par glisser-déposer, utilisable hors-ligne sans aucune infrastructure |
| Fusion "dernière écriture gagne" par point | Simple, sans risque de blocage, adapté à un usage terrain (pas d'édition simultanée du même point au même instant) |
| Tombstones pour les suppressions | Évite qu'une suppression soit annulée par un collaborateur retardataire qui repousse une ancienne copie |
| Debounce 2,5s sur les pushes | Réduit les écritures KV sans perceptiblement retarder la synchronisation |
| Pull toutes les 18s (pas de WebSocket) | Suffisant pour un usage terrain, évite la complexité des Durable Objects Cloudflare |
| Détection `location.protocol !== 'file:'` | Permet un seul fichier qui s'adapte automatiquement au contexte (local ou en ligne) |
