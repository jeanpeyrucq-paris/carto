# Carto Visite Site — comment ça marche

## 1. Vue d'ensemble en une image

```
┌─────────────────────┐         ┌──────────────────────────┐         ┌─────────────────┐
│   Ton navigateur     │  HTTPS  │   Cloudflare Pages        │         │  Cloudflare KV    │
│   (index.html)        │◄──────►│   + Pages Functions        │◄──────►│  (la "base")      │
│                       │         │   (le code dans functions/)│         │                  │
└─────────────────────┘         └──────────────────────────┘         └─────────────────┘
        ▲                                    ▲
        │                                    │
        └──── Cloudflare Access (vérifie l'email avant de laisser passer) ────┘
```

Trois briques bien séparées :

- **Le navigateur** (ton téléphone, ton PC, celui d'un collaborateur) : c'est `index.html`, un seul fichier qui contient toute l'interface (les boutons, le plan, les photos). C'est lui qui décide *quand* envoyer ou demander des données.
- **Pages Functions** : un petit serveur (le dossier `functions/`) qui sait lire et écrire dans la base. Il ne fait rien d'autre que ça — recevoir une demande, lire/écrire, répondre.
- **Cloudflare KV** : la base de données elle-même. Une grande armoire à tiroirs, où chaque tiroir a une étiquette (une "clé") et contient un texte (du JSON).

Cloudflare Access est une quatrième brique, mais elle est invisible dans le code : c'est un filtre que Cloudflare place devant tout, qui vérifie l'email avant même que ta page ne s'affiche.

## 2. Pourquoi deux modes (local / en ligne) dans le même fichier ?

`index.html` a été conçu pour fonctionner des deux façons, sans rien changer dans le fichier :

- Ouvert directement depuis ton disque (double-clic) → il détecte qu'il n'y a pas de serveur derrière lui, et reste 100% local (rien n'est envoyé nulle part).
- Ouvert via le lien Cloudflare (`https://...pages.dev`) → il détecte qu'un serveur répond, et active la synchronisation automatiquement.

Cette détection se fait avec une seule ligne de JavaScript (`location.protocol !== 'file:'`), expliquée plus loin dans le détail ligne à ligne.

## 3. Le modèle de données : comment l'outil range les informations

```
Site (ex: "Gautier")
 └── Niveau (ex: "RDC", "Niveau 1"...)
      ├── Plan (l'image du plan d'évacuation)
      └── Points / Zones
           ├── position (x, y ou x1,y1,x2,y2)
           ├── catégorie (risque, défaut, équipement...)
           ├── nom, date d'observation
           ├── photos
           └── horodatage de dernière modification ("updatedAt")
```

Le détail important : **chaque point a son propre horodatage**. C'est ce qui permet à deux collaborateurs de modifier le même site en même temps sans s'écraser mutuellement — voir section 5.

## 4. Le trajet d'une action, étape par étape

Exemple concret : tu ajoutes une photo sur un point.

1. Tu cliques "Ajouter une photo" → le navigateur lit le fichier image, le compresse, et l'ajoute à la liste des photos du point *en mémoire* (rien n'est encore envoyé).
2. L'outil attend **2,5 secondes** sans nouvelle action de ta part (pour éviter d'envoyer une requête à chaque frappe ou chaque clic) — c'est ce qu'on appelle un "debounce".
3. Une fois ces 2,5 secondes passées, le navigateur envoie tout le niveau concerné (le plan, tous ses points, dont celui que tu viens de modifier) au serveur, avec la mention "voici ma version, à telle heure".
4. Le serveur compare ce qu'il reçoit avec ce qu'il avait déjà en base, **fusionne** les deux (voir section 5), et renvoie le résultat fusionné.
5. Ton navigateur remplace ses propres données par cette version fusionnée — donc si un collègue avait ajouté un point entre-temps, tu le vois apparaître immédiatement.

En parallèle, **toutes les 18 secondes**, le navigateur va aussi *demander* (sans rien envoyer) "y a-t-il du nouveau ?" — c'est ce qui fait apparaître les modifications des autres même si toi-même tu ne touches à rien.

## 5. La fusion : comment on évite que deux personnes s'écrasent

C'est le cœur technique de la solution, dans le fichier `merge.js`. Le principe, en langage courant :

- **Deux points différents créés en même temps par deux personnes** → aucun souci, ce sont deux objets distincts (deux identifiants différents), ils s'additionnent simplement.
- **Le même point modifié par deux personnes en même temps** → celui qui a l'horodatage le plus récent gagne. Si toi tu renommes un point à 14h02 et un collègue le renomme à 14h03, c'est la version de 14h03 qui survit après fusion.
- **Une suppression** → c'est le cas le plus délicat. Si tu supprimes un point à 14h05, mais qu'un collègue, qui n'avait pas encore vu cette suppression, repousse à 14h06 une version où ce point existe encore (parce qu'il travaillait sur une copie antérieure), il ne faut pas que le point "ressuscite". La solution technique : quand on supprime un point, on ne l'efface pas juste — on note quelque part "ce point a été supprimé à 14h05" (un "tombstone", littéralement une pierre tombale). Lors d'une fusion, si cette note de suppression est plus récente que la dernière modification connue du point, la suppression l'emporte, peu importe ce que l'autre personne envoie.

## 6. Les trois routes du serveur (l'API)

| Demande | Ce qu'elle fait |
|---|---|
| `GET /api/sites` | Renvoie la liste de tous les sites existants (pour remplir "Rejoindre un site") |
| `POST /api/sites` | Crée un nouveau site |
| `GET /api/site/:id` | Renvoie le nom du site et la liste de ses niveaux |
| `PUT /api/site/:id` | Met à jour le nom du site / la liste des niveaux (fusionné) |
| `GET /api/site/:id/floor/:floorId` | Renvoie le plan, les points et les zones d'un niveau précis |
| `PUT /api/site/:id/floor/:floorId` | Pousse une mise à jour d'un niveau (fusionnée avec ce qu'il y avait déjà) |

Pourquoi séparer "site" et "floor" (niveau) ? Parce que les niveaux peuvent contenir beaucoup de données (plan + dizaines de photos), alors que la liste des niveaux elle-même est légère. Ça évite de réécrire toutes les photos d'un niveau juste pour renommer un site.

## 7. Pourquoi Cloudflare KV (et pas une vraie base de données classique) ?

KV est volontairement simple : une clé, une valeur (du texte). C'est suffisant ici parce que :
- le volume de données reste modeste (quelques sites, quelques dizaines de points chacun),
- on n'a jamais besoin de "chercher" dans le contenu (pas de recherche du type "tous les points créés après telle date") — on charge toujours un niveau entier d'un coup.

C'est aussi ce qui permet de rester sur l'offre gratuite de Cloudflare.

## 8. Et la sécurité dans tout ça ?

Cloudflare Access (configuré séparément, hors de ce code) s'assure qu'une personne doit prouver qu'elle a une adresse @cbre.com ou @sanofi.com avant même que son navigateur ne puisse charger `index.html` ou appeler l'API. Le code lui-même (front-end et fonctions serveur) ne gère aucune authentification — il fait entièrement confiance à Cloudflare Access pour avoir déjà filtré qui a le droit d'arriver jusque-là.
