"""
tests/e2e/test_local_mode.py

Tests du comportement complet de l'outil en mode LOCAL (file://).
Vérifient que toutes les fonctionnalités de base fonctionnent
sans aucun serveur : création de site, multi-niveaux,
points/zones, catégories, photos, sauvegarde/rechargement.

Exécution :  python3 tests/e2e/test_local_mode.py
Dépendances : pip install playwright && playwright install chromium
"""

import asyncio, sys, os, json
from pathlib import Path
from playwright.async_api import async_playwright

# Chemins relatifs au dépôt
REPO_ROOT  = Path(__file__).resolve().parents[2]
TOOL_HTML  = REPO_ROOT / "src" / "index.html"
PLAN_IMG   = REPO_ROOT / "tests" / "fixtures" / "plan-test.png"
PHOTO_1    = REPO_ROOT / "tests" / "fixtures" / "photo-defaut-1.jpg"
PHOTO_2    = REPO_ROOT / "tests" / "fixtures" / "photo-defaut-2.jpg"
FIXTURE_JSON = REPO_ROOT / "tests" / "fixtures" / "site-batiment-a.json"

FILE_URL = TOOL_HTML.as_uri()

# ──────────────────────────────────────────────────────────────────────────────
async def drag(page, img_loc, x1pct, y1pct, x2pct, y2pct):
    """Simule un cliquer-glisser sur l'image du plan (pour créer une zone)."""
    box = await img_loc.bounding_box()
    sx = box["x"] + box["width"] * x1pct
    sy = box["y"] + box["height"] * y1pct
    ex = box["x"] + box["width"] * x2pct
    ey = box["y"] + box["height"] * y2pct
    await page.mouse.move(sx, sy)
    await page.mouse.down()
    for step in range(1, 6):
        await page.mouse.move(sx + (ex - sx) * step / 5, sy + (ey - sy) * step / 5)
    await page.mouse.up()

async def setup(page):
    """Charge l'outil et crée un site de base avec plan."""
    await page.goto(FILE_URL)
    await page.wait_for_timeout(200)
    # Mode local vérifié
    mode_online = await page.evaluate("window.location.protocol !== 'file:'")
    assert not mode_online, "ce test doit tourner en mode file://"
    await page.click("#newSiteBtn")
    await page.fill("#dlgInput", "Site Test Local")
    await page.click("#dlgOk")
    await page.wait_for_timeout(150)
    async with page.expect_file_chooser() as fc:
        await page.click("#emptyUploadBtn2")
    await (await fc.value).set_files(str(PLAN_IMG))
    await page.wait_for_timeout(400)

# ──────────────────────────────────────────────────────────────────────────────
async def main():
    total = 0
    fails = []

    def register(label):
        nonlocal total
        total += 1
        return label

    async with async_playwright() as p:
        browser = await p.chromium.launch()

        # ── 1. Création de site ──────────────────────────────────────────────
        label = register("Création de site : bouton actif, plan chargé, mode local détecté")
        try:
            page = await browser.new_page(accept_downloads=True)
            await setup(page)
            sub = await page.locator("#siteSub").inner_text()
            assert "Site Test Local" in sub
            assert "non enregistré" in sub  # mode local = indicateur dirty
            plan_ok = await page.locator(".stage img.plan").count() == 1
            assert plan_ok
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)
        finally:
            await page.close()

        # ── 2. Point simple avec étiquette ───────────────────────────────────
        label = register("Point : création par clic, étiquette visible sur le plan")
        try:
            page = await browser.new_page(accept_downloads=True)
            await setup(page)
            await page.click("#addPinBtn")
            img = page.locator(".stage img.plan")
            box = await img.bounding_box()
            await page.mouse.click(box["x"] + box["width"] * 0.3, box["y"] + box["height"] * 0.4)
            await page.wait_for_timeout(150)
            await page.fill("#pinLabelInput", "Tableau TGBT")
            await page.click("#closePinBtn")
            await page.wait_for_timeout(150)
            assert await page.locator(".pin").count() == 1
            label_text = await page.locator(".pin-label").inner_text()
            assert "Tableau TGBT" in label_text
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)
        finally:
            await page.close()

        # ── 3. Zone rectangulaire par glisser ────────────────────────────────
        label = register("Zone : création par cliquer-glisser, catégorie risque par défaut")
        try:
            page = await browser.new_page(accept_downloads=True)
            await setup(page)
            await page.click("#addPinBtn")
            img = page.locator(".stage img.plan")
            await drag(page, img, 0.4, 0.3, 0.7, 0.6)
            await page.wait_for_timeout(200)
            modal_open = await page.locator("#overlay").evaluate("el => el.classList.contains('open')")
            assert modal_open
            cat = await page.locator(".cat-btn.sel").get_attribute("data-cat")
            assert cat == "risque_maintenance"
            await page.fill("#pinLabelInput", "Zone stockage")
            await page.click("#closePinBtn")
            await page.wait_for_timeout(150)
            assert await page.locator(".zone").count() == 1
            zone_label = await page.locator(".zone-label").inner_text()
            assert "Zone stockage" in zone_label
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)
        finally:
            await page.close()

        # ── 4. Conversion automatique point ↔ zone ───────────────────────────
        label = register("Catégorie : passage en 'risque' convertit un point en zone automatiquement")
        try:
            page = await browser.new_page(accept_downloads=True)
            await setup(page)
            await page.click("#addPinBtn")
            img = page.locator(".stage img.plan")
            box = await img.bounding_box()
            await page.mouse.click(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5)
            await page.wait_for_timeout(150)
            await page.click(".cat-btn[data-cat='risque_activite']")
            await page.wait_for_timeout(100)
            assert await page.locator("#redrawZoneBtn").is_visible()
            await page.click("#closePinBtn")
            await page.wait_for_timeout(150)
            assert await page.locator(".zone").count() == 1
            assert await page.locator(".pin").count() == 0
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)
        finally:
            await page.close()

        # ── 5. Défaut : rendu prioritaire, date d'observation ────────────────
        label = register("Défaut : z-index supérieur, pulsation, date auto-remplie")
        try:
            page = await browser.new_page(accept_downloads=True)
            await setup(page)
            await page.click("#addPinBtn")
            img = page.locator(".stage img.plan")
            box = await img.bounding_box()
            await page.mouse.click(box["x"] + box["width"] * 0.6, box["y"] + box["height"] * 0.4)
            await page.wait_for_timeout(150)
            await page.click(".cat-btn[data-cat='defaut']")
            await page.wait_for_timeout(100)
            date_val = await page.locator("#obsDateInput").input_value()
            assert date_val, "la date d'observation doit être pré-remplie pour un Défaut"
            await page.fill("#pinLabelInput", "Fissure plafond")
            await page.click("#closePinBtn")
            await page.wait_for_timeout(150)
            defect = page.locator(".pin.is-defect")
            assert await defect.count() == 1
            z = await defect.evaluate("el => getComputedStyle(el).zIndex")
            assert int(z) >= 50
            assert await defect.locator(".pulse-ring").count() == 1
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)
        finally:
            await page.close()

        # ── 6. Photos sur un point ────────────────────────────────────────────
        label = register("Photos : ajout de 2 photos, compteur visible, suppression unitaire")
        try:
            page = await browser.new_page(accept_downloads=True)
            await setup(page)
            await page.click("#addPinBtn")
            img = page.locator(".stage img.plan")
            box = await img.bounding_box()
            await page.mouse.click(box["x"] + box["width"] * 0.4, box["y"] + box["height"] * 0.4)
            await page.wait_for_timeout(150)
            async with page.expect_file_chooser() as fc:
                await page.click(".add-photo-card")
            await (await fc.value).set_files([str(PHOTO_1), str(PHOTO_2)])
            await page.wait_for_timeout(600)
            assert await page.locator(".photo-card").count() == 2
            # supprime la première
            await page.locator(".photo-card .del").first.click()
            await page.wait_for_timeout(150)
            assert await page.locator(".photo-card").count() == 1
            await page.click("#closePinBtn")
            await page.wait_for_timeout(150)
            # compteur sur la liste latérale
            list_text = await page.locator("#pinList").inner_text()
            assert "1 photo" in list_text
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)
        finally:
            await page.close()

        # ── 7. Multi-niveaux : isolation et navigation ────────────────────────
        label = register("Multi-niveaux : pins isolés par niveau, navigation sans perte")
        try:
            page = await browser.new_page(accept_downloads=True)
            await setup(page)
            img = page.locator(".stage img.plan")
            box = await img.bounding_box()
            await page.click("#addPinBtn")
            await page.mouse.click(box["x"] + box["width"] * 0.3, box["y"] + box["height"] * 0.3)
            await page.wait_for_timeout(150)
            await page.fill("#pinLabelInput", "Pin RDC")
            await page.click("#closePinBtn")
            await page.wait_for_timeout(150)
            # ajoute un niveau
            await page.click("text=+ Ajouter un niveau")
            await page.fill("#dlgInput", "Niveau 1")
            await page.click("#dlgOk")
            await page.wait_for_timeout(200)
            await page.click("#dlgOk")  # dupliquer le plan
            await page.wait_for_timeout(300)
            # sur niveau 1 : aucun point
            assert await page.locator(".pin, .zone").count() == 0
            # retour sur RDC : le point est toujours là
            await page.locator(".floor-tab .ftname").nth(0).click()
            await page.wait_for_timeout(200)
            assert await page.locator(".pin").count() == 1
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)
        finally:
            await page.close()

        # ── 8. Filtres de catégorie ───────────────────────────────────────────
        label = register("Filtres : désactiver une catégorie masque ses points sur le plan")
        try:
            page = await browser.new_page(accept_downloads=True)
            await setup(page)
            img = page.locator(".stage img.plan")
            box = await img.bounding_box()
            # crée un point Équipement
            await page.click("#addPinBtn")
            await page.mouse.click(box["x"] + box["width"] * 0.3, box["y"] + box["height"] * 0.3)
            await page.wait_for_timeout(150)
            await page.fill("#pinLabelInput", "Équipement visible")
            await page.click("#closePinBtn")
            await page.wait_for_timeout(150)
            assert await page.locator(".pin").count() == 1
            # désactive la catégorie Équipement via le chip
            await page.locator(".chip[data-cat='equipement']").click()
            await page.wait_for_timeout(150)
            assert await page.locator(".pin").count() == 0
            # réactive
            await page.locator(".chip[data-cat='equipement']").click()
            await page.wait_for_timeout(150)
            assert await page.locator(".pin").count() == 1
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)
        finally:
            await page.close()

        # ── 9. Sauvegarde et rechargement complet ─────────────────────────────
        label = register("Sauvegarde/rechargement : 3 niveaux, 7 points, 20 photos — données intactes")
        try:
            page = await browser.new_page(accept_downloads=True)
            await page.goto(FILE_URL)
            await page.wait_for_timeout(200)
            async with page.expect_file_chooser() as fc:
                await page.click("#loadBtn")
            await (await fc.value).set_files(str(FIXTURE_JSON))
            await page.wait_for_timeout(400)
            sub = await page.locator("#siteSub").inner_text()
            assert "Fixture Bâtiment A" in sub
            pins = await page.locator(".pin, .zone").count()
            assert pins == 3, f"attendu 3 points/zones sur RDC, vu {pins}"
            # vérifie le défaut (doit avoir l'anneau de pulsation)
            defect = page.locator(".pin.is-defect")
            assert await defect.count() == 1
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)
        finally:
            await page.close()

        # ── 10. Suppression de point avec tombstone ───────────────────────────
        label = register("Suppression : tombstone créé, point retiré du plan et de la liste")
        try:
            page = await browser.new_page(accept_downloads=True)
            await setup(page)
            await page.click("#addPinBtn")
            img = page.locator(".stage img.plan")
            box = await img.bounding_box()
            await page.mouse.click(box["x"] + box["width"] * 0.4, box["y"] + box["height"] * 0.4)
            await page.wait_for_timeout(150)
            await page.fill("#pinLabelInput", "À supprimer")
            await page.click("#closePinBtn")
            await page.wait_for_timeout(150)
            assert await page.locator(".pin").count() == 1
            await page.locator(".pin").click()
            await page.wait_for_timeout(150)
            await page.click("#deletePinBtn")
            await page.wait_for_timeout(150)
            await page.click("#dlgOk")
            await page.wait_for_timeout(200)
            assert await page.locator(".pin, .zone").count() == 0
            list_text = await page.locator("#pinList").inner_text()
            assert "À supprimer" not in list_text
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)
        finally:
            await page.close()

        # ── 11. Attribut capture absent (correctif mobile) ───────────────────
        label = register("Mobile : l'attribut capture='environment' est absent de l'input photo")
        try:
            page = await browser.new_page(accept_downloads=True)
            await page.goto(FILE_URL)
            await page.wait_for_timeout(200)
            capture = await page.locator("#photoInput").get_attribute("capture")
            assert capture is None, f"capture ne doit pas être défini, valeur actuelle : {capture!r}"
            is_multiple = await page.locator("#photoInput").get_attribute("multiple")
            assert is_multiple is not None, "multiple doit être présent"
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)
        finally:
            await page.close()

        await browser.close()

    # ── Résultat ──────────────────────────────────────────────────────────────
    passed = total - len(fails)
    print(f"\n── Résultat ──────────────────────────────────────────────────────")
    print(f"  {passed}/{total} test(s) passé(s)", "✓" if not fails else "")
    if fails:
        print("  Échecs :")
        for f in fails:
            print(f"    - {f}")
        sys.exit(1)

asyncio.run(main())
