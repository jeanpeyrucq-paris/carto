#!/usr/bin/env bash
# tests/run_all.sh
# Lance la suite complète de tests du projet.
#
# Usage :
#   chmod +x tests/run_all.sh
#   ./tests/run_all.sh              # tous les tests
#   ./tests/run_all.sh --unit       # tests unitaires seulement (pas de navigateur)
#   ./tests/run_all.sh --local      # tests E2E locaux seulement
#   ./tests/run_all.sh --online     # tests E2E en ligne seulement (démarre le mock-server)

set -e
cd "$(dirname "$0")/.."

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BOLD='\033[1m'
RESET='\033[0m'

MOCK_PID=""
MOCK_PORT=8765
FAILED=0

trap cleanup EXIT

cleanup() {
  if [ -n "$MOCK_PID" ] && kill -0 "$MOCK_PID" 2>/dev/null; then
    kill "$MOCK_PID" 2>/dev/null
    echo ""
    echo "  [mock-server arrêté]"
  fi
}

run_section() {
  local title="$1"
  local cmd="$2"
  echo ""
  echo -e "${BOLD}── $title${RESET}"
  if eval "$cmd"; then
    echo -e "${GREEN}  → OK${RESET}"
  else
    echo -e "${RED}  → ÉCHEC${RESET}"
    FAILED=$((FAILED + 1))
  fi
}

start_mock_server() {
  echo ""
  echo -e "${YELLOW}  Démarrage du mock-server (port $MOCK_PORT)…${RESET}"
  node mock-server/server.mjs > /tmp/carto-mock-server.log 2>&1 &
  MOCK_PID=$!
  # attend que le serveur soit prêt (max 5 secondes)
  for i in $(seq 1 10); do
    sleep 0.5
    if curl -s "http://localhost:$MOCK_PORT/api/sites" > /dev/null 2>&1; then
      echo "  [mock-server prêt sur http://localhost:$MOCK_PORT]"
      return 0
    fi
  done
  echo -e "${RED}  Le mock-server n'a pas démarré. Vérifie mock-server/server.mjs et les logs dans /tmp/carto-mock-server.log${RESET}"
  return 1
}

# ── Pré-requis ────────────────────────────────────────────────────────────────
echo -e "${BOLD}Carto Visite Site — suite de tests complète${RESET}"
echo "  Répertoire : $(pwd)"

if ! node --version > /dev/null 2>&1; then
  echo -e "${RED}Erreur : Node.js introuvable. Installe Node 18+.${RESET}"
  exit 1
fi
if ! python3 --version > /dev/null 2>&1; then
  echo -e "${RED}Erreur : Python 3 introuvable.${RESET}"
  exit 1
fi
if ! python3 -c "from playwright.async_api import async_playwright" 2>/dev/null; then
  echo -e "${RED}Erreur : Playwright Python introuvable. Lance :${RESET}"
  echo "  pip install playwright && playwright install chromium"
  exit 1
fi

# ── Sélection des suites ──────────────────────────────────────────────────────
RUN_UNIT=true
RUN_LOCAL=true
RUN_ONLINE=true
RUN_MOBILE=true

if [ "$1" = "--unit" ];   then RUN_LOCAL=false; RUN_ONLINE=false; RUN_MOBILE=false; fi
if [ "$1" = "--local" ];  then RUN_UNIT=false;  RUN_ONLINE=false; RUN_MOBILE=false; fi
if [ "$1" = "--online" ]; then RUN_UNIT=false;  RUN_LOCAL=false;  RUN_MOBILE=false; fi
if [ "$1" = "--mobile" ]; then RUN_UNIT=false;  RUN_LOCAL=false;  RUN_ONLINE=false; fi

# ── Tests unitaires (Node.js, pas de navigateur) ──────────────────────────────
if [ "$RUN_UNIT" = true ]; then
  run_section "Tests unitaires — logique de fusion (merge.js)" \
    "node tests/unit/merge.test.mjs"
fi

# ── Tests E2E locaux (Playwright, fichier ouvert en file://) ──────────────────
if [ "$RUN_LOCAL" = true ]; then
  run_section "Tests E2E — mode local (file://)" \
    "python3 tests/e2e/test_local_mode.py"
fi

# ── Tests E2E en ligne (Playwright + mock-server) ─────────────────────────────
if [ "$RUN_ONLINE" = true ]; then
  start_mock_server
  run_section "Tests E2E — mode en ligne (synchronisation multi-utilisateurs)" \
    "python3 tests/e2e/test_online_sync.py"
fi

# ── Tests E2E mobile (Playwright, émulation iPhone 14 + Pixel 7) ──────────────
if [ "$RUN_MOBILE" = true ]; then
  # Le mock-server est aussi nécessaire pour les tests en ligne mobile
  if [ -z "$MOCK_PID" ]; then
    start_mock_server
  fi
  run_section "Tests E2E — mobile (iPhone 14 + Pixel 7, local + en ligne)" \
    "python3 tests/e2e/test_mobile.py"
fi

# ── Résultat final ────────────────────────────────────────────────────────────
echo ""
echo -e "${BOLD}════════════════════════════════════════════${RESET}"
if [ "$FAILED" -eq 0 ]; then
  echo -e "${GREEN}${BOLD}  ✓  Toutes les suites ont passé.${RESET}"
else
  echo -e "${RED}${BOLD}  ✗  $FAILED suite(s) en échec.${RESET}"
  exit 1
fi
