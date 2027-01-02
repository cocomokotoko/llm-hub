"""Tests voor de gebruikersinterface: kleuren, zoomen, export en de vensters.

De pure delen (kleuren, wiskunde, SVG, opslag) draaien overal. De echte
vensters draaien alleen als er tkinter en een beeldscherm is (lokaal of
onder xvfb); anders worden ze overgeslagen, zodat CI nooit blokkeert op
een ontbrekend scherm.
"""

import csv
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    import tkinter as tk
    HAVE_TK = True
except ImportError:  # bijv. Python zonder tkinter
    HAVE_TK = False

import canvasview  # geen tkinter nodig


def luminance(hex_kleur):
    h = hex_kleur.lstrip("#")
    kanalen = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in kanalen]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


class TempDb:
    """Mixin: elke test krijgt een eigen, lege database."""

    def setUp(self):
        import db
        self._tmp = tempfile.TemporaryDirectory()
        self._old = db.DB_PATH
        db.DB_PATH = Path(self._tmp.name) / "memory.db"

    def tearDown(self):
        import db
        db.DB_PATH = self._old
        self._tmp.cleanup()


# ---------------- pure delen ----------------

class ViewTests(unittest.TestCase):
    def test_zoom_keeps_point_under_cursor(self):
        v = canvasview.View()
        wereld = v.to_world(300, 200)
        self.assertTrue(v.zoom_at(1.5, 300, 200))
        sx, sy = v.to_screen(*wereld)
        self.assertAlmostEqual(sx, 300)
        self.assertAlmostEqual(sy, 200)

    def test_zoom_is_clamped(self):
        v = canvasview.View()
        for _ in range(60):
            v.zoom_at(1.5, 0, 0)
        self.assertEqual(v.scale, canvasview.ZOOM_MAX)
        for _ in range(60):
            v.zoom_at(0.5, 0, 0)
        self.assertEqual(v.scale, canvasview.ZOOM_MIN)
        self.assertFalse(v.zoom_at(0.5, 0, 0))

    def test_fit_puts_bbox_inside_view(self):
        v = canvasview.View()
        v.fit((0, 0, 2000, 1000), 800, 600)
        x1, y1 = v.to_screen(0, 0)
        x2, y2 = v.to_screen(2000, 1000)
        self.assertGreaterEqual(x1, 0)
        self.assertGreaterEqual(y1, 0)
        self.assertLessEqual(x2, 800)
        self.assertLessEqual(y2, 600)

    def test_clip_to_rect_lands_on_edge(self):
        x, y = canvasview.clip_to_rect(0, 0, 100, 40, 500, 0)
        self.assertAlmostEqual(x, 50)
        self.assertAlmostEqual(y, 0)
        x, y = canvasview.clip_to_rect(0, 0, 100, 40, 0, -500)
        self.assertAlmostEqual(y, -20)

    def test_svg_is_valid_xml_and_escapes_text(self):
        doc = canvasview.SvgDoc((0, 0, 100, 50))
        doc.rect(0, 0, 100, 50, fill="#fff", stroke="#000")
        doc.text(50, 25, 'a < b & "c"')
        doc.polyline([(0, 0), (10, 10)], dash="4,3")
        wortel = ET.fromstring(doc.tostring())
        self.assertTrue(wortel.tag.endswith("svg"))
        tekst = [e.text for e in wortel.iter() if e.tag.endswith("text")]
        self.assertEqual(tekst, ['a < b & "c"'])


@unittest.skipUnless(HAVE_TK, "tkinter niet beschikbaar")
class ThemeTests(unittest.TestCase):
    def test_palettes_have_same_keys(self):
        import theme
        self.assertEqual(set(theme.LIGHT), set(theme.DARK))

    def test_text_is_readable_in_both_modes(self):
        import theme
        paren = [("text", "bg"), ("text", "surface"), ("text", "surface2"),
                 ("muted", "bg"), ("muted", "surface"), ("muted", "surface2"),
                 ("muted", "hover"), ("accent_fg", "accent"),
                 ("accent_fg", "accent_hover"), ("select_fg", "select_bg"),
                 ("text", "match"), ("text", "node_fill"), ("ok", "bg"),
                 ("danger", "bg"), ("accent", "surface"), ("accent", "bg"),
                 ("bar_fg", "bar"), ("bar_fg", "bar_hover"),
                 ("bar_muted", "bar"), ("bar_muted", "bar_hover"),
                 ("bar_ok", "bar")]
        for naam, pal in (("licht", theme.LIGHT), ("donker", theme.DARK)):
            for a, b in paren:
                with self.subTest(modus=naam, paar=f"{a}/{b}"):
                    self.assertGreaterEqual(contrast(pal[a], pal[b]), 4.5)

    def test_settings_roundtrip_and_bad_file(self):
        import theme
        with tempfile.TemporaryDirectory() as tmp:
            pad = Path(tmp) / "ui.json"
            oud = dict(theme._state)
            try:
                theme._state.update(dark=True, step=3)
                theme.save_settings(pad)
                theme._state.update(dark=False, step=0)
                theme.load_settings(pad)
                self.assertTrue(theme._state["dark"])
                self.assertEqual(theme._state["step"], 3)
                pad.write_text("{kapot", encoding="utf-8")
                theme.load_settings(pad)           # mag niet crashen
                pad.write_text('{"step": 99}', encoding="utf-8")
                theme.load_settings(pad)
                self.assertEqual(theme._state["step"], theme.FONT_STEP_MAX)
            finally:
                theme._state.update(oud)


class MindmapPureTests(TempDb, unittest.TestCase):
    NODES = {
        1: {"name": "Biologie", "parent_id": None, "x": 100, "y": 40},
        2: {"name": "Cel", "parent_id": 1, "x": 50, "y": 150},
        3: {"name": "Planten <b>", "parent_id": 1, "x": 250, "y": 150},
        4: {"name": "Celkern", "parent_id": 2, "x": 50, "y": 260},
    }

    @unittest.skipUnless(HAVE_TK, "tkinter niet beschikbaar")
    def test_outline_roundtrip(self):
        import mindmap
        import study
        tekst = mindmap.nodes_to_outline(self.NODES)
        self.assertEqual(tekst.splitlines()[:3],
                         ["- Biologie", "  - Cel", "    - Celkern"])
        boom = study.parse_outline(tekst)
        self.assertEqual(boom[0][0], "Biologie")
        self.assertEqual([k[0] for k in boom[0][1]], ["Cel", "Planten <b>"])
        self.assertEqual(boom[0][1][0][1][0][0], "Celkern")

    @unittest.skipUnless(HAVE_TK, "tkinter niet beschikbaar")
    def test_svg_export_is_valid(self):
        import mindmap
        svg = mindmap.build_svg(self.NODES)
        wortel = ET.fromstring(svg)
        teksten = {e.text for e in wortel.iter() if e.tag.endswith("text")}
        self.assertIn("Biologie", teksten)
        self.assertIn("Planten <b>", teksten)
        self.assertIsNone(mindmap.build_svg({}))

    @unittest.skipUnless(HAVE_TK, "tkinter niet beschikbaar")
    def test_saved_map_keeps_its_structure(self):
        """Regressie: parent_id is een positie, geen rij-id (AUTOINCREMENT)."""
        import study
        for ronde in range(3):  # id's lopen door na elke keer opslaan
            plat = study.outline_to_nodes(study.parse_outline(
                "Biologie\n  Cel\n    Celkern\n  Planten\n    Chloroplast"))
            study.save_nodes("Bio", plat)
        nodes = study.get_nodes("Bio")
        per_id = {n["id"]: n for n in nodes}
        naam = {n["name"]: n for n in nodes}
        self.assertIsNone(naam["Biologie"]["parent_id"])
        self.assertEqual(per_id[naam["Cel"]["parent_id"]]["name"], "Biologie")
        self.assertEqual(per_id[naam["Celkern"]["parent_id"]]["name"], "Cel")
        self.assertEqual(per_id[naam["Chloroplast"]["parent_id"]]["name"], "Planten")


class DbGraphPureTests(TempDb, unittest.TestCase):
    @unittest.skipUnless(HAVE_TK, "tkinter niet beschikbaar")
    def test_schema_layout_and_svg(self):
        import dbgraph
        schema = dbgraph.collect_schema()
        namen = {t["name"] for t in schema}
        self.assertTrue({"models", "kv", "notes", "vectors"} <= namen)
        pos = dbgraph.layout_tables(schema)
        self.assertEqual(set(pos), namen)
        # geen twee kaders over elkaar
        kaders = [(pos[t["name"]][0] - dbgraph.TBL_W / 2, pos[t["name"]][1],
                   dbgraph.TBL_W, dbgraph.table_height(t)) for t in schema]
        for i, a in enumerate(kaders):
            for b in kaders[i + 1:]:
                overlap = (a[0] < b[0] + b[2] and b[0] < a[0] + a[2]
                           and a[1] < b[1] + b[3] and b[1] < a[1] + a[3])
                self.assertFalse(overlap)
        wortel = ET.fromstring(dbgraph.build_svg(schema, pos))
        self.assertTrue(any(e.tag.endswith("polyline") for e in wortel.iter()),
                        "verwijzing vectors -> notes ontbreekt")

    @unittest.skipUnless(HAVE_TK, "tkinter niet beschikbaar")
    def test_load_rows_is_read_only_and_checks_table(self):
        import db
        import dbgraph
        conn = db.connect()
        db.register_model(conn, "m", "/x/m.gguf", 1)
        conn.close()
        kolommen, rijen, totaal = dbgraph.load_rows("models")
        self.assertEqual(kolommen, ["name", "file_path", "size_bytes"])
        self.assertEqual((len(rijen), totaal), (1, 1))
        with self.assertRaises(ValueError):
            dbgraph.load_rows("models; DROP TABLE models")


class StudyDataTests(TempDb, unittest.TestCase):
    @unittest.skipUnless(HAVE_TK, "tkinter niet beschikbaar")
    def test_fresh_database_has_no_subjects_and_does_not_crash(self):
        """Regressie: studievenster crashte op een verse database."""
        import db
        import study
        conn = db.connect()
        self.assertEqual(study.list_subjects(conn), [])
        conn.close()

    @unittest.skipUnless(HAVE_TK, "tkinter niet beschikbaar")
    def test_update_export_and_random(self):
        import study
        nid = study.add_note("Wiskunde", "eerste")
        study.update_note(nid, "aangepast")
        self.assertEqual(study.list_notes("Wiskunde")[0][2], "aangepast")
        self.assertIn("aangepast", study.notes_as_text("Wiskunde"))

        a = study.add_card("Wiskunde", "2+2", "4")
        b = study.add_card("Wiskunde", "3+3", "6")
        study.update_card(a, "2+3", "5")
        for _ in range(20):  # nooit twee keer dezelfde kaart achter elkaar
            self.assertNotEqual(study.random_card("Wiskunde", exclude_id=a)[0], a)
        with tempfile.TemporaryDirectory() as tmp:
            pad = Path(tmp) / "k.csv"
            study.export_cards_csv("Wiskunde", str(pad))
            with pad.open(encoding="utf-8-sig") as f:
                rijen = list(csv.reader(f, delimiter=";"))
        self.assertEqual(rijen[0], ["Vraag", "Antwoord"])
        self.assertEqual(rijen[1:], [["2+3", "5"], ["3+3", "6"]])
        self.assertIsNotNone(b)


# ---------------- echte vensters (alleen met scherm) ----------------

def _display_available():
    if not HAVE_TK:
        return False
    try:
        r = tk.Tk()
        r.destroy()
        return True
    except tk.TclError:
        return False


@unittest.skipUnless(_display_available(), "geen tkinter-scherm beschikbaar")
class WindowTests(TempDb, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import theme
        cls._settings = theme.SETTINGS_PATH
        cls._tmp = tempfile.TemporaryDirectory()
        theme.SETTINGS_PATH = Path(cls._tmp.name) / "ui.json"
        cls.root = tk.Tk()
        theme.setup(cls.root)

    @classmethod
    def tearDownClass(cls):
        import theme
        theme.set_dark(False)
        cls.root.destroy()
        theme.SETTINGS_PATH = cls._settings
        cls._tmp.cleanup()

    def pump(self):
        for _ in range(3):
            self.root.update()

    def test_dark_mode_toggles_and_persists(self):
        import theme
        theme.set_dark(True)
        self.pump()
        self.assertEqual(self.root.cget("bg"), theme.DARK["bg"])
        self.assertIn('"dark": true', theme.SETTINGS_PATH.read_text())
        theme.set_dark(False)
        self.pump()
        self.assertEqual(self.root.cget("bg"), theme.LIGHT["bg"])

    def test_connections_window_opens_and_switches(self):
        import connections_window
        w = connections_window.ConnectionsWindow(self.root)
        try:
            w.update()
            self.assertEqual(w.naam, "github")
            w.tree.selection_set("proton")
            w.update()
            self.assertEqual(w.naam, "proton")
            self.assertEqual(w.vars["host"].get(), "127.0.0.1")
        finally:
            w.destroy()

    def test_vm_window_lists_vms(self):
        import vm
        import vm_window
        old = vm.VMS_DIR
        vm.VMS_DIR = Path(self._tmp.name) / "vms"
        d = vm.VMS_DIR / "demo"
        d.mkdir(parents=True)
        (d / "vm.json").write_text('{"name":"demo","ram_mb":512,"cpus":1,'
                                   '"disk_gb":2,"iso":"","arch":"x86_64"}')
        w = vm_window.VmWindow(self.root)
        try:
            w.update()
            self.assertEqual(w.tree.get_children(), ("demo",))
            self.assertTrue(w.tree.set("demo", "status").startswith("gestopt"))
        finally:
            w.destroy()
            vm.VMS_DIR = old

    def test_main_window_filters_and_sorts_models(self):
        import db
        import gui
        conn = db.connect()
        for naam, mb in (("beta", 700), ("alfa", 300), ("gamma", 5000)):
            db.register_model(conn, naam, f"/x/{naam}.gguf", mb * 1024 * 1024)
        conn.close()
        app = gui.LLMHubApp()
        try:
            app.after_cancel  # startup-taak laten we staan; verbruikt niets
            app.update()
            namen = lambda: [app.model_tree.set(i, "naam") for i in app.model_tree.get_children()]
            self.assertEqual(namen(), ["alfa", "beta", "gamma"])
            app._sort_by("grootte")
            self.assertEqual(namen(), ["alfa", "beta", "gamma"])
            app._sort_by("grootte")  # omgekeerd
            self.assertEqual(namen(), ["gamma", "beta", "alfa"])
            app.filter_var.set("ta")
            self.assertEqual(namen(), ["beta"])
            self.assertIn("1 van 3", app.pill_modellen.cget("text"))
            app.filter_var.set("zzz")
            self.assertIsNone(app._selected_model())
            self.assertIn("geen modellen gevonden", app.model_tree.set(
                app.model_tree.get_children()[0], "naam"))
        finally:
            app.destroy()

    def test_study_notes_edit_search_and_cards(self):
        import study
        w = study.StudyWindow(self.root, None)
        try:
            w.note_box.insert("1.0", "Fotosynthese zet licht om")
            w.save_note()
            w.note_box.insert("1.0", "Celkern bevat DNA")
            w.save_note()
            self.assertEqual(len(w.note_tree.get_children()), 2)
            w.note_filter.set("licht")
            self.assertEqual(len(w.note_tree.get_children()), 1)
            w.note_filter.set("")
            w.note_tree.selection_set(w.note_tree.get_children()[0])
            self.pump()
            w.note_box.insert(tk.END, " (aangepast)")
            w.save_note()
            teksten = [n[2] for n in study.list_notes("Algemeen")]
            self.assertTrue(any(t.endswith("(aangepast)") for t in teksten))
            self.assertEqual(len(teksten), 2)   # bijgewerkt, niet bijgemaakt

            w.q_entry.insert(0, "Wat is DNA?")
            w.a_entry.insert(0, "Erfelijk materiaal")
            w.save_card()
            w.quiz_next()
            self.assertIn("DNA", w.quiz_vraag.cget("text"))
            w.quiz_reveal()
            self.assertEqual(w.quiz_antwoord.cget("text"), "Erfelijk materiaal")
            w.quiz_score(True)
            self.assertIn("goed 1", w.quiz_score_lbl.cget("text"))
            # zonder model: duidelijke melding in plaats van een crash
            w.ai_entry.insert(0, "hallo")
            w.ai_send()
            self.assertIn("geen model", w.ai_out.get("1.0", tk.END).lower())
        finally:
            w.destroy()

    def test_mindmap_edit_undo_search_export(self):
        import mindmap
        w = mindmap.MindmapWindow(self.root, "Bio", None)
        try:
            top = next(iter(w.nodes))
            w.selected = top
            with mock.patch.object(mindmap.theme, "ask_string", return_value="Cel"):
                w.add_child()
            w.selected = top    # na toevoegen is de nieuwe knoop geselecteerd
            with mock.patch.object(mindmap.theme, "ask_string", return_value="Planten"):
                w.add_child()   # tweede kind van dezelfde ouder
            kids = mindmap.children_of(w.nodes, top)
            self.assertEqual(len(kids), 2)
            self.assertNotEqual(w.nodes[kids[0]]["x"], w.nodes[kids[1]]["x"])
            w.undo()
            self.assertEqual(len(w.nodes), 2)
            w.redo()
            self.assertEqual(len(w.nodes), 3)

            w.search_var.set("plan")
            self.assertEqual(len(w._matches), 1)
            w._next_match()
            self.assertEqual(w.nodes[w.selected]["name"], "Planten")

            w.zoom(1.5, 100, 100)
            self.assertGreater(w.view.scale, 1.0)
            w.fit_view()
            w.zoom_reset()
            self.assertEqual(w.view.percent, 100)

            with tempfile.TemporaryDirectory() as tmp:
                svg, txt = Path(tmp) / "m.svg", Path(tmp) / "m.txt"
                with mock.patch.object(mindmap.filedialog, "asksaveasfilename",
                                       return_value=str(svg)):
                    w.export_svg()
                with mock.patch.object(mindmap.filedialog, "asksaveasfilename",
                                       return_value=str(txt)):
                    w.export_text()
                ET.fromstring(svg.read_text(encoding="utf-8"))
                self.assertIn("- Planten", txt.read_text(encoding="utf-8"))
                # terug inlezen via de tekstlijst
                with mock.patch.object(mindmap.filedialog, "askopenfilename",
                                       return_value=str(txt)), \
                        mock.patch.object(mindmap.messagebox, "askyesno",
                                          return_value=True):
                    w.import_text()
            self.assertEqual(len(w.nodes), 3)
            # opgeslagen structuur klopt na heropenen
            w2 = mindmap.MindmapWindow(self.root, "Bio", None)
            try:
                self.assertEqual(
                    sorted(n["name"] for n in w2.nodes.values()),
                    ["Bio", "Cel", "Planten"])
                top2 = [k for k, n in w2.nodes.items() if n["parent_id"] is None]
                self.assertEqual(len(top2), 1)
                self.assertEqual(len(mindmap.children_of(w2.nodes, top2[0])), 2)
            finally:
                w2.destroy()
        finally:
            w.destroy()

    def test_dbgraph_select_table_and_export(self):
        import db
        import dbgraph
        conn = db.connect()
        conn.execute("INSERT INTO notes (text) VALUES ('hallo')")
        conn.commit()
        conn.close()
        w = dbgraph.DbGraphWindow(self.root)
        try:
            self.pump()
            w.selected = "notes"
            w._show_rows("notes")
            self.assertEqual(len(w.rows_tree.get_children()), 1)
            self.assertIn("1 rij", w.rows_title.cget("text"))
            w.search_var.set("embedding")   # zoekt in kolomnamen
            self.pump()
            gevonden = [t["name"] for t in w.schema if w._matches(t)[0]]
            self.assertEqual(gevonden, ["vectors"])
            with tempfile.TemporaryDirectory() as tmp:
                pad = Path(tmp) / "db.svg"
                with mock.patch.object(dbgraph.filedialog, "asksaveasfilename",
                                       return_value=str(pad)):
                    w.export_svg()
                ET.fromstring(pad.read_text(encoding="utf-8"))
        finally:
            w.destroy()

    def test_chat_window_find_and_save(self):
        import chat_window
        with mock.patch.object(chat_window.ChatWindow, "_load_model", lambda self: None):
            w = chat_window.ChatWindow(self.root, "testmodel")
        try:
            w._append("Jij", "Wat is een mitochondrium?")
            w._append("Assistant", "De energiecentrale van de cel.")
            with mock.patch.object(chat_window.theme, "ask_string", return_value="cel"):
                w.find_in_chat()
            self.assertTrue(w.chat.tag_ranges("treffer"))
            with tempfile.TemporaryDirectory() as tmp:
                pad = Path(tmp) / "g.txt"
                with mock.patch.object(chat_window.filedialog, "asksaveasfilename",
                                       return_value=str(pad)):
                    w.save_chat()
                inhoud = pad.read_text(encoding="utf-8")
            self.assertIn("mitochondrium", inhoud)
            self.assertIn("energiecentrale", inhoud)
        finally:
            w.destroy()


if __name__ == "__main__":
    unittest.main()


class IconTests(unittest.TestCase):
    def test_all_icons_have_ink_and_background(self):
        if not HAVE_TK:
            self.skipTest("tkinter niet beschikbaar")
        import icons
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("geen beeldscherm beschikbaar")
        try:
            for naam in icons.SHAPES:
                with self.subTest(icoon=naam):
                    img = icons.get(naam, "#000000", "#ffffff", 18)
                    kleuren = {img.get(x, y) for x in range(18) for y in range(18)}
                    self.assertIn((255, 255, 255), kleuren)
                    self.assertTrue(any(k != (255, 255, 255) for k in kleuren))
        finally:
            root.destroy()


class BranchTests(unittest.TestCase):
    def test_branch_index(self):
        import mindmap
        n = {1: {"parent_id": None}, 2: {"parent_id": 1}, 3: {"parent_id": 1},
             4: {"parent_id": 3}, 5: {"parent_id": 4}}
        self.assertIsNone(mindmap.branch_index(n, 1))
        self.assertEqual(mindmap.branch_index(n, 2), 0)
        self.assertEqual(mindmap.branch_index(n, 3), 1)
        self.assertEqual(mindmap.branch_index(n, 5), 1)
