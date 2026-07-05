"""
tests/e2e/test_online_sync.py

Tests du mode EN LIGNE : synchronisation entre deux navigateurs,
publication d'un site local, gestion des conflits.

Nécessite le mock-server :
    node mock-server/server.mjs &

Puis :
    python3 tests/e2e/test_online_sync.py

Dépendances : pip install playwright && playwright install chromium
"""

import asyncio, sys, time, json
from pathlib import Path
from playwright.async_api import async_playwright

REPO_ROOT   = Path(__file__).resolve().parents[2]
PLAN_IMG    = REPO_ROOT / "tests" / "fixtures" / "plan-test.png"
PHOTO_1     = REPO_ROOT / "tests" / "fixtures" / "photo-defaut-1.jpg"
FIXTURE_JSON = REPO_ROOT / "tests" / "fixtures" / "site-batiment-a.json"
BASE        = "http://localhost:8765"

# ──────────────────────────────────────────────────────────────────────────────
async def drag(page, img_loc, x1pct, y1pct, x2pct, y2pct):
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

async def check_server():
    """Vérifie que le mock-server répond avant de lancer les tests."""
    import urllib.request, urllib.error
    try:
        urllib.request.urlopen(f"{BASE}/api/sites", timeout=2)
        return True
    except urllib.error.URLError:
        return False

# ──────────────────────────────────────────────────────────────────────────────
async def main():
    if not await check_server():
        print(f"ERREUR : le mock-server n'est pas joignable sur {BASE}")
        print("Lance d'abord :  node mock-server/server.mjs &")
        sys.exit(1)

    total = 0
    fails = []

    def register(label):
        nonlocal total
        total += 1
        return label

    async with async_playwright() as p:
        browser = await p.chromium.launch()

        # ── 1. Mode en ligne détecté ─────────────────────────────────────────
        label = register("Mode en ligne : bouton 'Rejoindre un site' visible")
        try:
            page = await (await browser.new_context()).new_page()
            await page.goto(BASE)
            await page.wait_for_timeout(200)
            assert await page.locator("#joinSiteBtn").is_visible()
            banner = await page.locator("#modeBanner").inner_text()
            assert "Mode en ligne" in banner
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)

        # ── 2. Création de site + synchronisation initiale ───────────────────
        label = register("Création : site créé et synchronisé au serveur")
        ctx_a = await browser.new_context()
        page_a = await ctx_a.new_page()
        try:
            await page_a.goto(BASE)
            await page_a.wait_for_timeout(200)
            await page_a.click("#newSiteBtn")
            await page_a.fill("#dlgInput", "Bâtiment Collab Test")
            await page_a.click("#dlgOk")
            await page_a.wait_for_timeout(400)
            async with page_a.expect_file_chooser() as fc:
                await page_a.click("#emptyUploadBtn2")
            await (await fc.value).set_files(str(PLAN_IMG))
            await page_a.wait_for_timeout(3200)  # attends le push différé (debounce 2.5s)
            sub = await page_a.locator("#siteSub").inner_text()
            assert "en ligne" in sub, f"siteSub={sub}"
            sync_text = await page_a.locator("#syncStatus").inner_text()
            assert "Synchronisé" in sync_text, f"sync={sync_text}"
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)

        # ── 3. B rejoint le site créé par A ─────────────────────────────────
        label = register("Rejoindre : B voit le site de A avec son plan")
        ctx_b = await browser.new_context()
        page_b = await ctx_b.new_page()
        try:
            await page_b.goto(BASE)
            await page_b.wait_for_timeout(200)
            await page_b.click("#joinSiteBtn")
            await page_b.wait_for_timeout(300)
            rows = page_b.locator(".dlg-list-row")
            assert await rows.count() >= 1, "aucun site visible par B"
            await rows.first.click()
            await page_b.click("#dlgOk")
            await page_b.wait_for_timeout(800)
            plan_count = await page_b.locator(".stage img.plan").count()
            assert plan_count == 1, "B ne voit pas le plan importé par A"
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)

        # ── 4. Ajouts concurrents (A et B ajoutent chacun un point) ─────────
        label = register("Synchronisation : ajouts concurrents de A et B, aucun point perdu")
        try:
            img_a = page_a.locator(".stage img.plan")
            box_a = await img_a.bounding_box()
            await page_a.click("#addPinBtn")
            await page_a.mouse.click(box_a["x"] + box_a["width"] * 0.25, box_a["y"] + box_a["height"] * 0.25)
            await page_a.wait_for_timeout(150)
            await page_a.fill("#pinLabelInput", "Point de A")
            await page_a.click("#closePinBtn")
            await page_a.wait_for_timeout(150)

            img_b = page_b.locator(".stage img.plan")
            box_b = await img_b.bounding_box()
            await page_b.click("#addPinBtn")
            await page_b.mouse.click(box_b["x"] + box_b["width"] * 0.75, box_b["y"] + box_b["height"] * 0.75)
            await page_b.wait_for_timeout(150)
            await page_b.fill("#pinLabelInput", "Point de B")
            await page_b.click("#closePinBtn")
            await page_b.wait_for_timeout(150)

            # Attend le push différé (debounce 2.5s) et actualise les deux côtés
            await asyncio.sleep(3.0)
            await page_a.click("#refreshBtn")
            await page_a.wait_for_timeout(600)
            await page_b.click("#refreshBtn")
            await page_b.wait_for_timeout(600)

            pins_a = await page_a.locator(".pin").count()
            pins_b = await page_b.locator(".pin").count()
            labels_a = await page_a.locator(".pin-label").all_inner_texts()
            labels_b = await page_b.locator(".pin-label").all_inner_texts()
            assert pins_a == 2, f"A devrait voir 2 points, vu {pins_a}"
            assert pins_b == 2, f"B devrait voir 2 points, vu {pins_b}"
            assert "Point de A" in labels_a and "Point de B" in labels_a
            assert "Point de A" in labels_b and "Point de B" in labels_b
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)

        # ── 5. Photo ajoutée par B visible par A ─────────────────────────────
        label = register("Photo : ajoutée par B, visible par A après actualisation")
        try:
            # B ouvre le point de B et ajoute une photo
            await page_b.locator(".pin", has_text="Point de B").click()
            await page_b.wait_for_timeout(150)
            async with page_b.expect_file_chooser() as fc:
                await page_b.click(".add-photo-card")
            await (await fc.value).set_files(str(PHOTO_1))
            await page_b.wait_for_timeout(800)
            await page_b.click("#closePinBtn")
            await asyncio.sleep(3.0)

            # A actualise et ouvre le même point
            await page_a.click("#refreshBtn")
            await page_a.wait_for_timeout(600)
            await page_a.locator(".pin", has_text="Point de B").click()
            await page_a.wait_for_timeout(200)
            count = await page_a.locator(".photo-card").count()
            await page_a.click("#closePinBtn")
            assert count == 1, f"A devrait voir 1 photo, vu {count}"
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)

        # ── 6. Suppression par A propagée chez B ─────────────────────────────
        label = register("Suppression : point supprimé par A, disparu chez B après actualisation")
        try:
            await page_a.locator(".pin", has_text="Point de A").click()
            await page_a.wait_for_timeout(150)
            await page_a.click("#deletePinBtn")
            await page_a.wait_for_timeout(150)
            await page_a.click("#dlgOk")
            await asyncio.sleep(3.0)
            await page_b.click("#refreshBtn")
            await page_b.wait_for_timeout(600)
            labels_b_after = await page_b.locator(".pin-label").all_inner_texts()
            assert "Point de A" not in labels_b_after, f"Point de A toujours visible chez B: {labels_b_after}"
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)

        # ── 7. Publication d'un fichier local existant ───────────────────────
        label = register("Publication : site local (.json) publié en ligne, visible par un autre collaborateur")
        try:
            ctx_c = await browser.new_context()
            page_c = await ctx_c.new_page()
            await page_c.goto(BASE)
            await page_c.wait_for_timeout(200)

            async with page_c.expect_file_chooser() as fc:
                await page_c.click("#loadBtn")
            await (await fc.value).set_files(str(FIXTURE_JSON))
            await page_c.wait_for_timeout(400)

            # Doit afficher le bouton Publier (site local non synchronisé)
            assert await page_c.locator("#publishBtn").is_visible(), "'Publier en ligne' doit apparaître"

            await page_c.click("#publishBtn")
            await page_c.wait_for_timeout(200)
            await page_c.click("#dlgOk")
            await page_c.wait_for_timeout(2000)

            sub_c = await page_c.locator("#siteSub").inner_text()
            assert "(en ligne)" in sub_c, f"site pas passé en ligne: {sub_c}"

            # D rejoint ce site publié
            ctx_d = await browser.new_context()
            page_d = await ctx_d.new_page()
            await page_d.goto(BASE)
            await page_d.wait_for_timeout(200)
            await page_d.click("#joinSiteBtn")
            await page_d.wait_for_timeout(300)
            rows = page_d.locator(".dlg-list-row")
            # cherche le site "Fixture Bâtiment A"
            for i in range(await rows.count()):
                text = await rows.nth(i).inner_text()
                if "Fixture" in text:
                    await rows.nth(i).click()
                    break
            await page_d.click("#dlgOk")
            await page_d.wait_for_timeout(800)
            pins_d = await page_d.locator(".pin, .zone").count()
            assert pins_d == 3, f"D devrait voir 3 points/zones de la fixture, vu {pins_d}"
            print(f"  ✓  {label}")
        except Exception as e:
            print(f"  ✗  {label}\n     {e}")
            fails.append(label)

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
