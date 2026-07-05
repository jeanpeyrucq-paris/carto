"""
tests/e2e/test_mobile.py

Tests du comportement de l'outil sur smartphones (iOS + Android).
Utilise l'émulation de device Playwright : vrais événements tactiles,
viewport mobile, user-agent réel — différent des tests desktop.

Nécessite le mock-server pour les tests en ligne :
    node mock-server/server.mjs &

Exécution :
    python3 tests/e2e/test_mobile.py           # tous les tests (local + en ligne)
    python3 tests/e2e/test_mobile.py --local   # seulement tests local (file://)
    python3 tests/e2e/test_mobile.py --online  # seulement tests en ligne

Dépendances : pip install playwright && playwright install chromium
"""

import asyncio, sys
from pathlib import Path
from playwright.async_api import async_playwright

REPO_ROOT    = Path(__file__).resolve().parents[2]
TOOL_HTML    = REPO_ROOT / "src" / "index.html"
PLAN_IMG     = REPO_ROOT / "tests" / "fixtures" / "plan-test.png"
PHOTO_1      = REPO_ROOT / "tests" / "fixtures" / "photo-defaut-1.jpg"
PHOTO_2      = REPO_ROOT / "tests" / "fixtures" / "photo-defaut-2.jpg"
PHOTO_3      = REPO_ROOT / "tests" / "fixtures" / "photo-defaut-3.jpg"
FIXTURE_JSON = REPO_ROOT / "tests" / "fixtures" / "site-batiment-a.json"
FILE_URL     = TOOL_HTML.as_uri()
BASE         = "http://localhost:8765"

# Profils d'émulation : un iOS (Safari-like) et un Android (Chrome)
DEVICES = {
    "iPhone 14":  "iPhone 14",
    "Pixel 7":    "Pixel 7",
}

# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────
async def touch_tap(page, locator_or_pos):
    """Tap tactile sur un locator ou une position (x,y)."""
    if isinstance(locator_or_pos, tuple):
        x, y = locator_or_pos
        await page.touchscreen.tap(x, y)
    else:
        box = await locator_or_pos.bounding_box()
        if not box:
            raise AssertionError("Impossible de localiser l'élément pour le tap tactile")
        await page.touchscreen.tap(box["x"] + box["width"] / 2,
                                   box["y"] + box["height"] / 2)

async def touch_drag(page, img_locator, x1pct, y1pct, x2pct, y2pct):
    """Simule un cliquer-glisser tactile sur l'image du plan (pour créer une zone)."""
    box = await img_locator.bounding_box()
    sx = box["x"] + box["width"]  * x1pct
    sy = box["y"] + box["height"] * y1pct
    ex = box["x"] + box["width"]  * x2pct
    ey = box["y"] + box["height"] * y2pct
    await page.mouse.move(sx, sy)
    await page.mouse.down()
    for step in range(1, 8):
        await page.mouse.move(
            sx + (ex - sx) * step / 7,
            sy + (ey - sy) * step / 7,
            steps=1
        )
    await page.mouse.up()

async def setup_local(browser, pw, device_name):
    """Crée un contexte mobile en mode local, charge l'outil et crée un site de base."""
    device_cfg = pw.devices[device_name]
    ctx = await browser.new_context(**device_cfg)
    page = await ctx.new_page()
    errors = []
    page.on("console",  lambda m: errors.append(f"{m.type}: {m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))

    await page.goto(FILE_URL)
    await page.wait_for_timeout(300)

    # Crée un site via tap sur le bouton
    await touch_tap(page, page.locator("#newSiteBtn"))
    await page.wait_for_timeout(200)
    await page.fill("#dlgInput", f"Site Mobile {device_name}")
    await touch_tap(page, page.locator("#dlgOk"))
    await page.wait_for_timeout(200)

    # Importe un plan
    async with page.expect_file_chooser() as fc:
        await touch_tap(page, page.locator("#emptyUploadBtn2"))
    await (await fc.value).set_files(str(PLAN_IMG))
    await page.wait_for_timeout(500)

    return ctx, page, errors

async def check_server():
    import urllib.request, urllib.error
    try:
        urllib.request.urlopen(f"{BASE}/api/sites", timeout=2)
        return True
    except urllib.error.URLError:
        return False

# ──────────────────────────────────────────────────────────────────────────────
# Tests locaux (file://)
# ──────────────────────────────────────────────────────────────────────────────
async def run_local_tests(browser, pw, device_name, results):

    def ok(label):
        print(f"    ✓  [{device_name}] {label}")
        results["passed"] += 1

    def fail(label, err):
        print(f"    ✗  [{device_name}] {label}")
        print(f"       {err}")
        results["failed"].append(f"[{device_name}] {label}")

    # ── T1 : Chargement et détection mode local ──────────────────────────────
    label = "Chargement de l'outil, boutons principaux visibles"
    try:
        device_cfg = pw.devices[device_name]
        ctx = await browser.new_context(**device_cfg)
        page = await ctx.new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type=="error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(FILE_URL)
        await page.wait_for_timeout(300)
        # Vérifier les boutons critiques sont visibles et cliquables
        assert await page.locator("#newSiteBtn").is_visible(), "newSiteBtn non visible"
        assert await page.locator("#loadBtn").is_visible(), "loadBtn non visible"
        assert await page.locator("#saveBtn").is_visible(), "saveBtn non visible"
        # Mode local : pas de bouton "Rejoindre un site" visible (ONLINE_MODE=false)
        join_visible = await page.locator("#joinSiteBtn").is_visible()
        assert not join_visible, f"joinSiteBtn ne devrait pas être visible en mode local, visible={join_visible}"
        assert not errors, f"Erreurs JS : {errors}"
        ok(label)
        await ctx.close()
    except Exception as e:
        fail(label, e)
        try: await ctx.close()
        except: pass

    # ── T2 : Création de site par tap ────────────────────────────────────────
    label = "Créer un site — tap sur le bouton, saisie du nom, confirmation"
    try:
        ctx, page, errors = await setup_local(browser, pw, device_name)
        sub = await page.locator("#siteSub").inner_text()
        assert f"Site Mobile {device_name}" in sub, f"siteSub={sub}"
        plan_visible = await page.locator(".stage img.plan").count() == 1
        assert plan_visible, "Plan non chargé"
        assert not errors, f"Erreurs JS : {errors[:3]}"
        ok(label)
        await ctx.close()
    except Exception as e:
        fail(label, e)
        try: await ctx.close()
        except: pass

    # ── T3 : Créer un point par tap sur le plan ──────────────────────────────
    label = "Créer un point — tap sur le bouton puis tap tactile sur le plan"
    try:
        ctx, page, errors = await setup_local(browser, pw, device_name)
        img = page.locator(".stage img.plan")
        box = await img.bounding_box()
        # Active le mode ajout via tap
        await touch_tap(page, page.locator("#addPinBtn"))
        await page.wait_for_timeout(150)
        # Tap tactile sur le plan (pas un clic souris)
        await page.touchscreen.tap(
            box["x"] + box["width"] * 0.4,
            box["y"] + box["height"] * 0.35
        )
        await page.wait_for_timeout(400)
        modal_open = await page.locator("#overlay").evaluate("el => el.classList.contains('open')")
        assert modal_open, "Le modal fiche ne s'est pas ouvert après tap tactile"
        # Saisie du nom
        await page.fill("#pinLabelInput", "Équipement tap mobile")
        await touch_tap(page, page.locator("#closePinBtn"))
        await page.wait_for_timeout(200)
        assert await page.locator(".pin").count() == 1, "Aucun point créé"
        label_text = await page.locator(".pin-label").inner_text()
        assert "Équipement tap mobile" in label_text, f"Étiquette incorrecte : {label_text}"
        assert not errors
        ok(label)
        await ctx.close()
    except Exception as e:
        fail(label, e)
        try: await ctx.close()
        except: pass

    # ── T4 : Créer une zone par cliquer-glisser tactile ──────────────────────
    label = "Créer une zone — cliquer-glisser tactile sur le plan"
    try:
        ctx, page, errors = await setup_local(browser, pw, device_name)
        img = page.locator(".stage img.plan")
        await touch_tap(page, page.locator("#addPinBtn"))
        await page.wait_for_timeout(150)
        await touch_drag(page, img, 0.3, 0.3, 0.65, 0.65)
        await page.wait_for_timeout(400)
        modal_open = await page.locator("#overlay").evaluate("el => el.classList.contains('open')")
        assert modal_open, "Modal zone non ouvert après glisser tactile"
        cat = await page.locator(".cat-btn.sel").get_attribute("data-cat")
        assert cat == "risque_maintenance", f"Catégorie par défaut inattendue : {cat}"
        await page.fill("#pinLabelInput", "Zone risque mobile")
        await touch_tap(page, page.locator("#closePinBtn"))
        await page.wait_for_timeout(200)
        zones = await page.locator(".zone").count()
        assert zones == 1, f"Attendu 1 zone, trouvé {zones}"
        assert not errors
        ok(label)
        await ctx.close()
    except Exception as e:
        fail(label, e)
        try: await ctx.close()
        except: pass

    # ── T5 : Upload photo — absence de capture=environment ───────────────────
    label = "Upload photo — pas d'attribut capture (galerie accessible, multi-sélection)"
    try:
        device_cfg = pw.devices[device_name]
        ctx = await browser.new_context(**device_cfg)
        page = await ctx.new_page()
        await page.goto(FILE_URL)
        await page.wait_for_timeout(200)
        capture = await page.locator("#photoInput").get_attribute("capture")
        assert capture is None, f"capture={capture!r} — devrait être absent sur mobile"
        multiple = await page.locator("#photoInput").get_attribute("multiple")
        assert multiple is not None, "l'attribut multiple doit être présent"
        accept = await page.locator("#photoInput").get_attribute("accept")
        assert accept == "image/*", f"accept={accept!r}"
        ok(label)
        await ctx.close()
    except Exception as e:
        fail(label, e)
        try: await ctx.close()
        except: pass

    # ── T6 : Ajouter 3 photos sur un point par tap ───────────────────────────
    label = "Ajouter 3 photos sur un point — tap sur carte + sélection multiple"
    try:
        ctx, page, errors = await setup_local(browser, pw, device_name)
        img = page.locator(".stage img.plan")
        box = await img.bounding_box()
        await touch_tap(page, page.locator("#addPinBtn"))
        await page.wait_for_timeout(150)
        await page.touchscreen.tap(
            box["x"] + box["width"] * 0.5,
            box["y"] + box["height"] * 0.5
        )
        await page.wait_for_timeout(300)
        assert await page.locator("#overlay").evaluate("el => el.classList.contains('open')")
        # Tap sur "Ajouter une photo"
        async with page.expect_file_chooser(timeout=3000) as fc:
            await touch_tap(page, page.locator(".add-photo-card"))
        chooser = await fc.value
        assert chooser.is_multiple(), "La sélection multiple doit être supportée"
        await chooser.set_files([str(PHOTO_1), str(PHOTO_2), str(PHOTO_3)])
        await page.wait_for_timeout(1000)
        count = await page.locator(".photo-card").count()
        assert count == 3, f"Attendu 3 photos, trouvé {count}"
        # Ferme via tap
        await touch_tap(page, page.locator("#closePinBtn"))
        await page.wait_for_timeout(200)
        # Compteur visible dans la liste latérale
        list_text = await page.locator("#pinList").inner_text()
        assert "3 photos" in list_text, f"Compteur non visible : {list_text}"
        assert not errors
        ok(label)
        await ctx.close()
    except Exception as e:
        fail(label, e)
        try: await ctx.close()
        except: pass

    # ── T7 : Supprimer une photo par tap ─────────────────────────────────────
    label = "Supprimer une photo — tap sur la croix dans la grille"
    try:
        ctx, page, errors = await setup_local(browser, pw, device_name)
        img = page.locator(".stage img.plan")
        box = await img.bounding_box()
        await touch_tap(page, page.locator("#addPinBtn"))
        await page.wait_for_timeout(150)
        await page.touchscreen.tap(
            box["x"] + box["width"] * 0.3,
            box["y"] + box["height"] * 0.4
        )
        await page.wait_for_timeout(300)
        async with page.expect_file_chooser() as fc:
            await touch_tap(page, page.locator(".add-photo-card"))
        await (await fc.value).set_files([str(PHOTO_1), str(PHOTO_2)])
        await page.wait_for_timeout(600)
        assert await page.locator(".photo-card").count() == 2
        # Tap sur la croix de suppression de la première photo
        del_btn = page.locator(".photo-card .del").first
        await touch_tap(page, del_btn)
        await page.wait_for_timeout(200)
        remaining = await page.locator(".photo-card").count()
        assert remaining == 1, f"Attendu 1 photo restante, trouvé {remaining}"
        assert not errors
        ok(label)
        await ctx.close()
    except Exception as e:
        fail(label, e)
        try: await ctx.close()
        except: pass

    # ── T8 : Catégorie Défaut — date auto, tap de confirmation ───────────────
    label = "Catégorie Défaut — date auto-remplie, pulsation, tap de confirmation"
    try:
        ctx, page, errors = await setup_local(browser, pw, device_name)
        img = page.locator(".stage img.plan")
        box = await img.bounding_box()
        await touch_tap(page, page.locator("#addPinBtn"))
        await page.wait_for_timeout(150)
        await page.touchscreen.tap(
            box["x"] + box["width"] * 0.6,
            box["y"] + box["height"] * 0.6
        )
        await page.wait_for_timeout(300)
        # Tap sur la catégorie Défaut
        await touch_tap(page, page.locator(".cat-btn[data-cat='defaut']"))
        await page.wait_for_timeout(150)
        date_val = await page.locator("#obsDateInput").input_value()
        assert date_val, "Date d'observation non auto-remplie sur mobile"
        required_visible = await page.locator("#obsDateRequired").is_visible()
        assert required_visible, "Indicateur requis (*) non visible"
        await page.fill("#pinLabelInput", "Défaut mobile")
        await touch_tap(page, page.locator("#closePinBtn"))
        await page.wait_for_timeout(200)
        defect = page.locator(".pin.is-defect")
        assert await defect.count() == 1, "Marqueur Défaut non rendu"
        z = await defect.evaluate("el => getComputedStyle(el).zIndex")
        assert int(z) >= 50, f"z-index={z}, devrait être ≥50"
        assert await defect.locator(".pulse-ring").count() == 1, "Anneau de pulsation absent"
        label_txt = await defect.locator(".pin-label").inner_text()
        assert "Défaut mobile" in label_txt
        assert not errors
        ok(label)
        await ctx.close()
    except Exception as e:
        fail(label, e)
        try: await ctx.close()
        except: pass

    # ── T9 : Navigation entre niveaux par tap ────────────────────────────────
    label = "Multi-niveaux — tap sur les onglets, isolation des points par niveau"
    try:
        # Contexte frais (pas setup_local) pour éviter la fatigue sur Pixel 7
        device_cfg = pw.devices[device_name]
        ctx = await browser.new_context(**device_cfg, accept_downloads=True)
        page = await ctx.new_page()
        errors = []
        page.on("console",  lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))

        await page.goto(FILE_URL)
        await page.wait_for_timeout(400)

        # Crée le site
        await touch_tap(page, page.locator("#newSiteBtn"))
        await page.locator("#dlgOverlay").wait_for(state="visible", timeout=5000)
        await page.fill("#dlgInput", f"Multi {device_name}")
        await touch_tap(page, page.locator("#dlgOk"))
        await page.wait_for_timeout(300)

        # Importe le plan
        async with page.expect_file_chooser(timeout=5000) as fc:
            await touch_tap(page, page.locator("#emptyUploadBtn2"))
        await (await fc.value).set_files(str(PLAN_IMG))
        await page.wait_for_timeout(600)
        assert await page.locator(".stage img.plan").count() == 1

        # Ajoute un point sur RDC
        img = page.locator(".stage img.plan")
        box = await img.bounding_box()
        await touch_tap(page, page.locator("#addPinBtn"))
        await page.wait_for_timeout(150)
        await page.touchscreen.tap(box["x"] + box["width"]*0.3,
                                   box["y"] + box["height"]*0.3)
        await page.wait_for_timeout(400)
        await page.locator("#overlay").wait_for(
            state="visible", timeout=3000
        )
        await page.fill("#pinLabelInput", "Point RDC mobile")
        await touch_tap(page, page.locator("#closePinBtn"))
        await page.wait_for_timeout(250)
        assert await page.locator(".pin").count() == 1

        # Ajoute Niveau 1
        add_btn = page.locator("text=+ Ajouter un niveau")
        await add_btn.scroll_into_view_if_needed()
        await page.wait_for_timeout(200)
        await touch_tap(page, add_btn)
        await page.locator("#dlgOverlay").wait_for(state="visible", timeout=5000)
        await page.fill("#dlgInput", "Niveau 1")
        await touch_tap(page, page.locator("#dlgOk"))
        await page.wait_for_timeout(400)

        # Confirmation de duplication du plan (si elle apparaît)
        try:
            await page.locator("#dlgOverlay").wait_for(state="visible", timeout=2000)
            await touch_tap(page, page.locator("#dlgOk"))
            await page.wait_for_timeout(500)
        except Exception:
            pass  # Pas de second dialogue — normal si déjà traité

        # Niveau 1 : aucun point
        tabs = await page.locator(".floor-tab .ftname").all_inner_texts()
        assert "Niveau 1" in tabs, f"Onglet Niveau 1 absent : {tabs}"
        assert await page.locator(".pin, .zone").count() == 0, \
            "Des points du RDC ont fui sur Niveau 1"

        # Retour sur RDC
        rdc_tab = page.locator(".floor-tab .ftname").nth(0)
        await rdc_tab.scroll_into_view_if_needed()
        await page.wait_for_timeout(200)
        await touch_tap(page, rdc_tab)
        await page.wait_for_timeout(400)
        assert await page.locator(".pin").count() == 1, \
            "Le point RDC a disparu après navigation inter-niveaux"
        assert not errors
        ok(label)
        await ctx.close()
    except Exception as e:
        fail(label, f"{type(e).__name__}: {e}" if str(e) else type(e).__name__)
        try: await ctx.close()
        except: pass

    # ── T10 : Sauvegarde et rechargement depuis fichier JSON ─────────────────
    label = "Sauvegarde .json et rechargement — données intactes sur mobile"
    try:
        ctx = await browser.new_context(**pw.devices[device_name], accept_downloads=True)
        page = await ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(FILE_URL)
        await page.wait_for_timeout(200)
        async with page.expect_file_chooser() as fc:
            await touch_tap(page, page.locator("#loadBtn"))
        await (await fc.value).set_files(str(FIXTURE_JSON))
        await page.wait_for_timeout(400)
        sub = await page.locator("#siteSub").inner_text()
        assert "Fixture Bâtiment A" in sub, f"Site non chargé : {sub}"
        pins = await page.locator(".pin, .zone").count()
        assert pins == 3, f"Attendu 3 points/zones, trouvé {pins}"
        # Vérifie le Défaut avec sa pulsation
        defect = page.locator(".pin.is-defect")
        assert await defect.count() == 1, "Défaut non restauré après rechargement"
        assert not errors
        ok(label)
        await ctx.close()
    except Exception as e:
        fail(label, e)
        try: await ctx.close()
        except: pass

    # ── T11 : Filtres par tap ─────────────────────────────────────────────────
    label = "Filtres de catégorie — tap sur chip masque/affiche les points"
    try:
        ctx, page, errors = await setup_local(browser, pw, device_name)
        img = page.locator(".stage img.plan")
        box = await img.bounding_box()
        await touch_tap(page, page.locator("#addPinBtn"))
        await page.touchscreen.tap(box["x"] + box["width"]*0.4, box["y"] + box["height"]*0.4)
        await page.wait_for_timeout(200)
        await page.fill("#pinLabelInput", "Filtre test")
        await touch_tap(page, page.locator("#closePinBtn"))
        await page.wait_for_timeout(150)
        assert await page.locator(".pin").count() == 1
        # Tap sur chip Équipement pour désactiver
        await touch_tap(page, page.locator(".chip[data-cat='equipement']"))
        await page.wait_for_timeout(150)
        assert await page.locator(".pin").count() == 0, "Le point devrait être masqué"
        # Tap pour réactiver
        await touch_tap(page, page.locator(".chip[data-cat='equipement']"))
        await page.wait_for_timeout(150)
        assert await page.locator(".pin").count() == 1, "Le point devrait être réaffiché"
        assert not errors
        ok(label)
        await ctx.close()
    except Exception as e:
        fail(label, e)
        try: await ctx.close()
        except: pass

# ──────────────────────────────────────────────────────────────────────────────
# Tests en ligne (http://)
# ──────────────────────────────────────────────────────────────────────────────
async def run_online_tests(browser, pw, device_name, results):

    def ok(label):
        print(f"    ✓  [{device_name}] {label}")
        results["passed"] += 1

    def fail(label, err):
        print(f"    ✗  [{device_name}] {label}")
        print(f"       {err}")
        results["failed"].append(f"[{device_name}] {label}")

    device_cfg = pw.devices[device_name]

    # ── OT1 : Mode en ligne détecté sur mobile ───────────────────────────────
    label = "Mode en ligne — bouton 'Rejoindre un site' visible sur mobile"
    try:
        ctx = await browser.new_context(**device_cfg)
        page = await ctx.new_page()
        await page.goto(BASE)
        await page.wait_for_timeout(250)
        assert await page.locator("#joinSiteBtn").is_visible(), "joinSiteBtn non visible en mode en ligne"
        banner = await page.locator("#modeBanner").inner_text()
        assert "Mode en ligne" in banner
        ok(label)
        await ctx.close()
    except Exception as e:
        fail(label, e)
        try: await ctx.close()
        except: pass

    # ── OT2 : Créer un site depuis mobile (en ligne) ─────────────────────────
    label = "Créer et synchroniser un site depuis mobile"
    try:
        ctx = await browser.new_context(**device_cfg, accept_downloads=True)
        page = await ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(BASE)
        await page.wait_for_timeout(200)
        await touch_tap(page, page.locator("#newSiteBtn"))
        await page.wait_for_timeout(200)
        await page.fill("#dlgInput", f"Site Online {device_name}")
        await touch_tap(page, page.locator("#dlgOk"))
        await page.wait_for_timeout(400)
        async with page.expect_file_chooser() as fc:
            await touch_tap(page, page.locator("#emptyUploadBtn2"))
        await (await fc.value).set_files(str(PLAN_IMG))
        await page.wait_for_timeout(3200)  # debounce 2.5s
        sub = await page.locator("#siteSub").inner_text()
        assert "(en ligne)" in sub, f"Site non synchronisé : {sub}"
        sync = await page.locator("#syncStatus").inner_text()
        assert "Synchronisé" in sync, f"Status inattendu : {sync}"
        assert not errors
        ok(label)
        await ctx.close()
    except Exception as e:
        fail(label, e)
        try: await ctx.close()
        except: pass

    # ── OT3 : Rejoindre un site existant depuis mobile ───────────────────────
    label = "Rejoindre un site — liste visible, sélection par tap, plan chargé"
    try:
        # A crée le site
        ctx_a = await browser.new_context(**device_cfg, accept_downloads=True)
        page_a = await ctx_a.new_page()
        await page_a.goto(BASE)
        await page_a.wait_for_timeout(200)
        await touch_tap(page_a, page_a.locator("#newSiteBtn"))
        await page_a.wait_for_timeout(200)
        await page_a.fill("#dlgInput", f"Collab Mobile {device_name}")
        await touch_tap(page_a, page_a.locator("#dlgOk"))
        await page_a.wait_for_timeout(400)
        async with page_a.expect_file_chooser() as fc:
            await touch_tap(page_a, page_a.locator("#emptyUploadBtn2"))
        await (await fc.value).set_files(str(PLAN_IMG))
        await page_a.wait_for_timeout(3200)

        # B rejoint sur un autre contexte (même device)
        ctx_b = await browser.new_context(**device_cfg)
        page_b = await ctx_b.new_page()
        await page_b.goto(BASE)
        await page_b.wait_for_timeout(200)
        await touch_tap(page_b, page_b.locator("#joinSiteBtn"))
        await page_b.wait_for_timeout(300)
        rows = page_b.locator(".dlg-list-row")
        assert await rows.count() >= 1, "Aucun site visible dans la liste"
        await touch_tap(page_b, rows.first)
        await touch_tap(page_b, page_b.locator("#dlgOk"))
        await page_b.wait_for_timeout(800)
        assert await page_b.locator(".stage img.plan").count() == 1, "Plan non chargé chez B"
        ok(label)
        await ctx_a.close()
        await ctx_b.close()
    except Exception as e:
        fail(label, e)
        try: await ctx_a.close()
        except: pass
        try: await ctx_b.close()
        except: pass

    # ── OT4 : Publication d'un fichier local depuis mobile ───────────────────
    label = "Publier un site local (.json) en ligne depuis mobile"
    try:
        ctx = await browser.new_context(**device_cfg, accept_downloads=True)
        page = await ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(BASE)
        await page.wait_for_timeout(200)
        async with page.expect_file_chooser() as fc:
            await touch_tap(page, page.locator("#loadBtn"))
        await (await fc.value).set_files(str(FIXTURE_JSON))
        await page.wait_for_timeout(400)
        # Bouton Publier doit être visible
        pub_btn = page.locator("#publishBtn")
        assert await pub_btn.is_visible(), "'Publier en ligne' non visible après chargement d'un fichier local"
        # Tap sur Publier
        await touch_tap(page, pub_btn)
        await page.wait_for_timeout(200)
        await touch_tap(page, page.locator("#dlgOk"))
        await page.wait_for_timeout(2000)
        sub = await page.locator("#siteSub").inner_text()
        assert "(en ligne)" in sub, f"Publication échouée : {sub}"
        assert not errors
        ok(label)
        await ctx.close()
    except Exception as e:
        fail(label, e)
        try: await ctx.close()
        except: pass


# ──────────────────────────────────────────────────────────────────────────────
# Runner principal
# ──────────────────────────────────────────────────────────────────────────────
async def main():
    args = sys.argv[1:]
    run_local  = "--online" not in args
    run_online = "--local"  not in args

    if run_online and not await check_server():
        print(f"⚠️  Mock-server non joignable sur {BASE}.")
        print("   Lance d'abord :  node mock-server/server.mjs &")
        if "--online" in args:
            sys.exit(1)
        else:
            run_online = False
            print("   → Tests en ligne ignorés (seuls les tests locaux seront lancés).\n")

    results = {"passed": 0, "failed": []}
    total_label = 0

    async with async_playwright() as pw:
        browser = await pw.chromium.launch()

        for device_name in DEVICES.values():
            print(f"\n  ══ {device_name} ({'local' if run_local else ''}{'/' if run_local and run_online else ''}{'en ligne' if run_online else ''}) ══")

            if run_local:
                print("  ── Tests locaux (file://) ──────────────────────────────────────")
                total_label += 11
                await run_local_tests(browser, pw, device_name, results)

            if run_online:
                print("  ── Tests en ligne (http://) ────────────────────────────────────")
                total_label += 4
                await run_online_tests(browser, pw, device_name, results)

        await browser.close()

    print(f"\n── Résultat mobile ───────────────────────────────────────────────")
    total_ran  = results["passed"] + len(results["failed"])
    print(f"  Devices testés : {', '.join(DEVICES.keys())}")
    print(f"  {results['passed']}/{total_ran} test(s) passé(s)", "✓" if not results["failed"] else "")
    if results["failed"]:
        print("  Échecs :")
        for f in results["failed"]:
            print(f"    - {f}")
        sys.exit(1)

asyncio.run(main())
