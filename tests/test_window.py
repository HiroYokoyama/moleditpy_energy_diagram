"""The window with a real Qt: tables, dragging, hiding, files, project hooks."""

import json

import pytest

pytest.importorskip("PySide6.QtWidgets")
pytest.importorskip("matplotlib")

from matplotlib.backend_bases import MouseEvent
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDoubleSpinBox, QMessageBox

import energy_diagram
from energy_diagram import model

ORCA_G = (
    "* O   R   C   A *\nFINAL SINGLE POINT ENERGY  -10.0\n"
    "Final Gibbs free energy         ...   {g} Eh\n****ORCA TERMINATED NORMALLY****\n"
)


class FakeContext:
    def __init__(self):
        self.windows = {}
        self.menu = {}
        self.openers = {}
        self.drop_handlers = []
        self.main_window = None
        self.save_handler = None
        self.load_handler = None
        self.reset_handlers = []
        self.current_molecule = None
        self.current_file = None
        self.modified = 0

    def mark_project_modified(self):
        self.modified += 1

    def add_menu_action(self, path, callback):
        self.menu[path] = callback

    def register_file_opener(self, extension, callback, priority=0):
        self.openers[extension] = callback

    def register_drop_handler(self, callback, priority=0):
        self.drop_handlers.append(callback)

    def register_save_handler(self, callback):
        self.save_handler = callback

    def register_load_handler(self, callback):
        self.load_handler = callback

    def register_document_reset_handler(self, callback):
        self.reset_handlers.append(callback)

    def get_main_window(self):
        return self.main_window

    def get_window(self, key):
        return self.windows.get(key)

    def register_window(self, key, window):
        self.windows[key] = window

    def get_current_file(self):
        return self.current_file


@pytest.fixture
def window(qapp):
    win = energy_diagram.open_window()
    yield win
    win.close()


@pytest.fixture
def plugin(qapp):
    context = FakeContext()
    energy_diagram.initialize(context)
    yield context
    win = context.windows.get(energy_diagram.WINDOW_ID)
    if win is not None:
        win.close()


@pytest.fixture
def answers(monkeypatch):
    """Answer every question box with the queued buttons; record warnings."""
    queue = []
    seen = []

    def question(*args, **kwargs):
        seen.append(args[2])
        return queue.pop(0) if queue else QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "question", question)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: seen.append(a[2]))
    monkeypatch.setattr(QMessageBox, "information", lambda *a: seen.append(a[2]))
    return queue, seen


def set_cell(win, row, col, text):
    win.levels.item(row, col).setText(text)


def add_levels(win, *energies):
    for energy in energies:
        win.add_level()
        row = win.selected_row()
        set_cell(win, row, 1, energy)


def drag(win, draggable, dx, dy):
    win.canvas.draw()
    box = draggable.artist.get_window_extent(win.canvas.get_renderer())
    x, y = (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2
    win._on_press(MouseEvent("button_press_event", win.canvas, x, y, button=1))
    win._on_motion(MouseEvent("motion_notify_event", win.canvas, x + dx, y + dy))
    win._on_release(MouseEvent("button_release_event", win.canvas, x + dx, y + dy, button=1))


def test_typing_in_the_table_fills_the_diagram(window):
    add_levels(window, "0", "21.5", "-4")
    set_cell(window, 0, 0, "Reactants")
    levels = window.diagram.pathways[0].levels
    assert [lv.energy for lv in levels] == ["0", "21.5", "-4"]
    assert levels[0].label == "Reactants"
    assert levels[1].kind == model.KIND_TS  # a level after a minimum starts as a TS
    assert window.levels.item(1, 2).text() == "21.5"
    assert window.session.dirty
    assert window.windowTitle().endswith("Untitled*")


def test_a_bad_energy_shows_why(window):
    add_levels(window, "cat + sub")
    item = window.levels.item(0, 2)
    assert item.text() == "?"
    assert "No compound named 'cat'" in item.toolTip()


def test_compounds_feed_level_expressions(window, tmp_path, answers):
    a = tmp_path / "cat.out"
    a.write_text(ORCA_G.format(g="-100.000000"), encoding="utf-8")
    b = tmp_path / "TS-1.out"
    b.write_text(ORCA_G.format(g="-99.970000"), encoding="utf-8")
    assert window.add_output(str(a)).name == "cat"
    assert window.add_output(str(b)).name == "TS_1"
    window._fill_compounds()
    add_levels(window, "cat", "TS_1")
    assert window.diagram.values()[0][1] == pytest.approx(0.03 * model.PER_HARTREE["kcal/mol"])
    # Reading a re-run calculation updates the compound in place.
    b.write_text(ORCA_G.format(g="-99.980000"), encoding="utf-8")
    window.add_output(str(b))
    assert len(window.diagram.compounds) == 2
    assert window.diagram.values()[0][1] == pytest.approx(0.02 * model.PER_HARTREE["kcal/mol"])
    window.cmb_quantity.setCurrentIndex(window.cmb_quantity.findData("H"))
    assert window.add_output(str(a)) is None
    assert "has no enthalpy" in answers[1][-1]


def write_orca(path, g):
    path.parent.mkdir(exist_ok=True)
    path.write_text(ORCA_G.format(g=g), encoding="utf-8")
    return str(path)


def test_files_of_one_name_become_different_compounds(window, tmp_path, answers):
    a = write_orca(tmp_path / "reactant" / "opt.out", "-1.0")
    b = write_orca(tmp_path / "TS1" / "opt.out", "-2.0")
    plus, minus = (
        write_orca(tmp_path / f"int{c}.out", g) for c, g in (("+", "-3.0"), ("-", "-4.0"))
    )
    for path in (a, b, plus, minus):
        window.add_output(path)
    names = {c.name: c.energy for c in window.diagram.compounds}
    assert len(names) == 4 and names["opt"] == -1.0 and names["opt_TS1"] == -2.0
    assert sorted(names.values()) == [-4.0, -3.0, -2.0, -1.0]
    write_orca(tmp_path / "TS1" / "opt.out", "-2.5")
    assert window.add_output(b).name == "opt_TS1"
    assert window.add_output(a).name == "opt"
    assert [c.energy for c in window.diagram.compounds][:2] == [-1.0, -2.5]
    assert len(window.diagram.compounds) == 4
    assert str(tmp_path) not in json.dumps(window.diagram.to_dict())


def test_a_compound_without_a_recorded_folder_is_asked_about(window, tmp_path, answers):
    queue, seen = answers
    path = write_orca(tmp_path / "opt.out", "-2.0")
    window.diagram.compounds = [model.Compound("opt", -1.0, "ORCA G: opt.out")]
    window.add_output(path)  # answered No
    assert [c.energy for c in window.diagram.compounds] == [-1.0, -2.0]
    assert "in a folder this diagram does not record" in seen[-1]
    window.diagram.compounds = [model.Compound("opt", -1.0, "ORCA G: opt.out")]
    queue.append(QMessageBox.StandardButton.Yes)
    window.add_output(path)
    window.add_output(path)
    assert [c.energy for c in window.diagram.compounds] == [-2.0] and len(seen) == 2


def test_a_typed_compound_is_not_overwritten_but_an_empty_one_is_filled(window, tmp_path, answers):
    path = write_orca(tmp_path / "opt.out", "-2.0")
    window.diagram.compounds = [model.Compound("opt", -1.0)]
    window.add_output(path)
    assert [c.energy for c in window.diagram.compounds] == [-1.0, -2.0]
    window.diagram.compounds = [model.Compound("opt")]
    window.add_output(path)
    assert [c.energy for c in window.diagram.compounds] == [-2.0]


def test_a_calculation_that_did_not_end_well_is_reported(window, tmp_path, answers):
    path = tmp_path / "ts.out"
    path.write_text(ORCA_G.format(g="-2.0").replace("NORMALLY", ""), encoding="utf-8")
    compound = window.add_output(str(path))
    assert compound.energy == -2.0 and compound.source.endswith("[no normal termination]")
    assert "no normal termination" in answers[1][-1]


def test_compound_table_edits_and_removal(window):
    window.add_compound()
    window.compounds.item(0, 0).setText("A")
    window.compounds.item(0, 1).setText("-1.5")
    assert (window.diagram.compounds[0].name, window.diagram.compounds[0].energy) == ("A", -1.5)
    window.compounds.item(0, 1).setText("not a number")
    assert window.diagram.compounds[0].energy == -1.5
    assert window.compounds.item(0, 1).text() == "-1.5000000000"
    window.compounds.selectRow(0)
    window.remove_compound()
    assert window.diagram.compounds == []


def test_from_open_document_reads_the_file_moleditpy_has_open(plugin, tmp_path, answers):
    window = plugin.menu["Extensions/Reaction Energy Diagram..."]()
    window.compound_from_document()
    assert "no output file open" in answers[1][-1]
    out = tmp_path / "int2.out"
    out.write_text(ORCA_G.format(g="-5.5"), encoding="utf-8")
    plugin.current_file = str(out)
    window.compound_from_document()
    assert [(c.name, c.energy) for c in window.diagram.compounds] == [("int2", -5.5)]


def test_dragging_a_label_stores_its_offset(window):
    add_levels(window, "0", "10")
    set_cell(window, 0, 0, "R")
    window.redraw()
    label = next(d for d in window.rendered.draggables if d.item == "label")
    drag(window, label, 50, -20)
    scale = 72.0 / window.figure.dpi
    assert window.diagram.pathways[0].levels[0].label_offset == pytest.approx(
        [50 * scale, -20 * scale], abs=0.01
    )
    window.redraw()
    again = next(d for d in window.rendered.draggables if d.item == "label")
    assert again.offset()[0] == pytest.approx(50 * scale, abs=0.01)


def test_dragging_a_value_and_resetting_it(window):
    add_levels(window, "0")
    window.redraw()
    value = next(d for d in window.rendered.draggables if d.item == "energy")
    drag(window, value, 10, 10)
    assert window.diagram.pathways[0].levels[0].energy_offset != [0.0, 0.0]
    window.reset_offset(0, 0, "energy")
    assert window.diagram.pathways[0].levels[0].energy_offset == [0.0, 0.0]


def test_hiding_and_showing_again(window):
    add_levels(window, "0", "5")
    set_cell(window, 0, 0, "R")
    window.set_shown(0, 0, "label", False)
    assert window.levels.item(0, 5).checkState() == Qt.CheckState.Unchecked
    window.redraw()
    assert all(d.item != "label" for d in window.rendered.draggables)
    window.levels.item(1, 6).setCheckState(Qt.CheckState.Unchecked)
    assert not window.diagram.pathways[0].levels[1].show_energy
    window.show_everything()
    assert window.diagram.pathways[0].levels[0].show_label
    assert window.diagram.pathways[0].levels[1].show_energy


def test_clicking_a_level_selects_its_row(window):
    add_levels(window, "0", "8", "3")
    window.levels.selectRow(0)
    window.redraw()
    window.canvas.draw()
    bar = next(a for a, key in window.rendered.bars.items() if key == (0, 2))
    x, y = window.rendered.axes.transData.transform((2.0, bar.get_ydata()[0]))
    window._on_press(MouseEvent("button_press_event", window.canvas, x, y, button=1))
    assert window.selected_row() == 2


def test_pathways_add_copy_steps_and_remove(window, monkeypatch, answers):
    from PySide6.QtWidgets import QInputDialog

    add_levels(window, "0", "10")
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Catalysed", True))
    window.add_pathway()
    second = window.diagram.pathways[1]
    assert second.name == "Catalysed" and len(second.levels) == 2
    assert second.color != window.diagram.pathways[0].color
    assert window.cmb_pathway.currentIndex() == 1
    queue, _ = answers
    queue.append(QMessageBox.StandardButton.Yes)
    window.remove_pathway()
    assert len(window.diagram.pathways) == 1
    window.remove_pathway()
    assert len(window.diagram.pathways) == 1


def test_level_order_and_removal(window):
    add_levels(window, "1", "2", "3")
    window.levels.selectRow(2)
    window.move_level(-1)
    assert [lv.energy for lv in window.diagram.pathways[0].levels] == ["1", "3", "2"]
    window.remove_level()
    assert [lv.energy for lv in window.diagram.pathways[0].levels] == ["1", "2"]


def test_style_widgets_write_the_style(window):
    window.style_widgets["connector"].setCurrentIndex(
        window.style_widgets["connector"].findData("curve")
    )
    window.style_widgets["fig_width"].setValue(3.3)
    window.style_widgets["show_barriers"].setChecked(True)
    window.style_widgets["quantity"].setText("ΔE")
    style = window.diagram.style
    assert (style.connector, style.fig_width, style.show_barriers, style.quantity) == (
        "curve",
        3.3,
        True,
        "ΔE",
    )
    window.redraw()
    assert window.canvas.width() == 330


def test_save_open_and_export(window, tmp_path, answers):
    add_levels(window, "0", "12.5")
    path = tmp_path / "profile"
    assert window._write(str(path))
    saved = tmp_path / "profile.pmeedg"
    data = json.loads(saved.read_text(encoding="utf-8"))
    assert data["format"] == model.FILE_FORMAT
    assert not window.session.dirty and window.windowTitle().endswith("profile.pmeedg")
    window.new_diagram()
    assert window.diagram.is_empty()
    assert window.open_path(str(saved))
    assert [lv.energy for lv in window.diagram.pathways[0].levels] == ["0", "12.5"]
    assert window.export(str(tmp_path / "fig.svg"))
    assert (tmp_path / "fig.svg").exists()
    (tmp_path / "bad.pmeedg").write_text("{", encoding="utf-8")
    assert not window.open_path(str(tmp_path / "bad.pmeedg"))
    assert "damaged" in answers[1][-1]


def test_unsaved_changes_are_asked_about(window, answers):
    queue, _seen = answers
    add_levels(window, "1")
    queue.append(QMessageBox.StandardButton.Cancel)
    window.new_diagram()
    assert not window.diagram.is_empty()
    queue.append(QMessageBox.StandardButton.Discard)
    window.new_diagram()
    assert window.diagram.is_empty()


def test_copy_image(window, qapp):
    add_levels(window, "0", "3")
    window.copy_image()
    assert not qapp.clipboard().image().isNull()


# ----------------------------------------------------------------- plugin


def test_initialize_registers_menu_opener_and_project_hooks(plugin):
    assert list(plugin.menu) == ["Extensions/Reaction Energy Diagram..."]
    assert list(plugin.openers) == [".pmeedg"]
    assert plugin.save_handler is not None and plugin.load_handler is not None
    first = plugin.menu["Extensions/Reaction Energy Diagram..."]()
    # File > New must not clear the diagram.
    add_levels(first, "0", "7")
    for reset in plugin.reset_handlers:
        reset()
    assert [lv.energy for lv in first.diagram.pathways[0].levels] == ["0", "7"]
    assert plugin.menu["Extensions/Reaction Energy Diagram..."]() is first


def test_the_diagram_survives_closing_the_window(plugin):
    window = plugin.menu["Extensions/Reaction Energy Diagram..."]()
    add_levels(window, "0", "7")
    window.close()
    plugin.windows.clear()
    again = plugin.menu["Extensions/Reaction Energy Diagram..."]()
    assert [lv.energy for lv in again.diagram.pathways[0].levels] == ["0", "7"]


def test_the_autosave_brings_the_diagram_back_after_a_restart(plugin, monkeypatch):
    window = plugin.menu["Extensions/Reaction Energy Diagram..."]()
    add_levels(window, "0", "9")
    window.close()
    monkeypatch.setattr(energy_diagram, "_session", None)
    session = energy_diagram.get_session()
    assert [lv.energy for lv in session.diagram.pathways[0].levels] == ["0", "9"]
    assert session.dirty


def test_project_storage_is_opt_in(plugin):
    window = plugin.menu["Extensions/Reaction Energy Diagram..."]()
    add_levels(window, "0", "4")
    assert plugin.save_handler() == {}
    window.act_project.setChecked(True)
    stored = plugin.save_handler()
    assert stored["diagram"]["pathways"][0]["levels"][1]["energy"] == "4"


def test_project_load_fills_an_empty_diagram_and_asks_before_replacing(plugin, answers):
    queue, seen = answers
    incoming = model.Diagram()
    incoming.pathways[0].levels = [model.Level("X", "3")]
    plugin.load_handler({"diagram": incoming.to_dict()})
    assert energy_diagram.get_session().diagram.pathways[0].levels[0].label == "X"
    assert seen == []

    other = model.Diagram()
    other.pathways[0].levels = [model.Level("Y", "1")]
    plugin.load_handler({"diagram": other.to_dict()})  # answered No
    assert energy_diagram.get_session().diagram.pathways[0].levels[0].label == "X"
    queue.append(QMessageBox.StandardButton.Yes)
    plugin.load_handler({"diagram": other.to_dict()})
    assert energy_diagram.get_session().diagram.pathways[0].levels[0].label == "Y"
    # A project without a diagram, or a damaged one, changes nothing.
    plugin.load_handler({})
    plugin.load_handler({"diagram": {"format": "other"}})
    assert energy_diagram.get_session().diagram.pathways[0].levels[0].label == "Y"


def stored(label, tick=True):
    diagram = model.Diagram(store_in_project=tick)
    diagram.pathways[0].levels = [model.Level(label, "3")]
    return {"diagram": diagram.to_dict()}


def test_a_project_keeps_its_diagram_when_another_one_stays_open(plugin, answers):
    window = plugin.menu["Extensions/Reaction Energy Diagram..."]()
    add_levels(window, "0", "4")
    window.act_project.setChecked(True)
    data = stored("X")
    plugin.load_handler(data)  # answered No
    assert len(window.diagram.pathways[0].levels) == 2
    assert not window.act_project.isChecked()
    assert plugin.save_handler() == data
    # Ticking the open one puts it in the project instead.
    window.act_project.setChecked(True)
    assert len(plugin.save_handler()["diagram"]["pathways"][0]["levels"]) == 2


def test_a_kept_diagram_goes_with_its_project(plugin, answers):
    window = plugin.menu["Extensions/Reaction Energy Diagram..."]()
    add_levels(window, "0", "4")
    plugin.load_handler(stored("X"))  # answered No
    plugin.reset_handlers[0]()
    assert plugin.save_handler() == {}


def test_the_diagram_of_one_project_is_not_written_into_the_next(plugin, monkeypatch, answers):
    window = plugin.menu["Extensions/Reaction Energy Diagram..."]()
    data = stored("X")
    plugin.load_handler(data)
    set_cell(window, 0, 0, "Y")
    window.undo()
    plugin.reset_handlers[0]()
    assert window.diagram.pathways[0].levels[0].label == "X"
    assert not window.act_project.isChecked()
    window.redo()  # the steps before File > New do not bring the tick back
    window.undo()
    assert plugin.save_handler() == {}
    plugin.load_handler(data)  # the same diagram again: nothing to ask
    assert answers[1] == [] and window.act_project.isChecked()
    # A restart closes the project as well.
    monkeypatch.setattr(energy_diagram, "_session", None)
    assert plugin.save_handler() == {}


def test_a_tick_not_saved_yet_survives_opening_other_files(plugin):
    window = plugin.menu["Extensions/Reaction Energy Diagram..."]()
    add_levels(window, "0", "4")
    window.act_project.setChecked(True)
    plugin.reset_handlers[0]()
    assert plugin.save_handler() != {}
    plugin.reset_handlers[0]()
    assert plugin.save_handler() == {}


def test_edits_of_a_stored_diagram_mark_the_project_modified(plugin, answers):
    window = plugin.menu["Extensions/Reaction Energy Diagram..."]()
    add_levels(window, "0", "4")
    assert plugin.modified == 0  # not in the project
    answers[0].append(QMessageBox.StandardButton.Yes)
    plugin.load_handler(stored("X"))
    before = plugin.modified
    for step in (lambda: add_levels(window, "5"), window.undo, window.redo):
        step()
        assert plugin.modified > before
        before = plugin.modified
    window.act_project.setChecked(False)
    assert plugin.modified > before


def test_the_file_opener_opens_pmeedg_files(plugin, tmp_path):
    d = model.Diagram()
    d.pathways[0].levels = [model.Level("Z", "2")]
    path = tmp_path / "z.pmeedg"
    path.write_text(json.dumps(d.to_dict()), encoding="utf-8")
    assert plugin.openers[".pmeedg"](str(path)) is True
    window = plugin.windows[energy_diagram.WINDOW_ID]
    assert window.diagram.pathways[0].levels[0].label == "Z"
    assert window.session.path == str(path)


def test_the_drop_handler_takes_only_pmeedg_files(plugin, tmp_path):
    assert len(plugin.drop_handlers) == 1
    handle = plugin.drop_handlers[0]
    assert handle(str(tmp_path / "x.mol")) is False
    assert energy_diagram.WINDOW_ID not in plugin.windows
    d = model.Diagram()
    d.pathways[0].levels = [model.Level("D", "1")]
    path = tmp_path / "D.PMEEDG"
    path.write_text(json.dumps(d.to_dict()), encoding="utf-8")
    assert handle(str(path)) is True
    assert plugin.windows[energy_diagram.WINDOW_ID].diagram.pathways[0].levels[0].label == "D"


def test_the_window_is_not_owned_by_the_main_window_but_closes_with_it(plugin, qapp):
    from PySide6.QtWidgets import QMainWindow

    class Main(QMainWindow):
        refuse = False

        def closeEvent(self, event):
            if self.refuse:
                event.ignore()
            else:
                event.accept()

    main = Main()
    main.show()
    plugin.main_window = main
    window = plugin.menu["Extensions/Reaction Energy Diagram..."]()
    # An owned window always stays above its owner on Windows.
    assert window.parent() is None
    assert window.isVisible()

    main.refuse = True
    main.close()
    qapp.processEvents()
    assert main.isVisible() and window.isVisible()

    main.refuse = False
    main.close()
    qapp.processEvents()
    assert not main.isVisible() and not window.isVisible()


def test_dropping_files_on_the_window(window, tmp_path, answers):
    out = tmp_path / "ts1.out"
    out.write_text(ORCA_G.format(g="-1.5"), encoding="utf-8")
    window.drop_paths([str(out)])
    assert [c.name for c in window.diagram.compounds] == ["ts1"]
    assert window.tabs.currentIndex() == 1

    d = model.Diagram()
    d.pathways[0].levels = [model.Level("Q", "3")]
    path = tmp_path / "q.pmeedg"
    path.write_text(json.dumps(d.to_dict()), encoding="utf-8")
    queue, _ = answers
    queue.append(QMessageBox.StandardButton.Discard)
    window.drop_paths([str(path)])
    assert window.diagram.pathways[0].levels[0].label == "Q"
    assert window.session.path == str(path)

    assert window._droppable("A.LOG") and window._droppable("b.pmeedg")
    assert not window._droppable("c.mol")


def test_structure_from_the_loaded_molecule(plugin, answers):
    pytest.importorskip("rdkit")
    from rdkit import Chem

    window = plugin.menu["Extensions/Reaction Energy Diagram..."]()
    add_levels(window, "0")
    window.structure_from_loaded()
    assert "No molecule" in answers[1][-1]
    plugin.current_molecule = Chem.AddHs(Chem.MolFromSmiles("OCC"))
    window.levels.selectRow(0)
    window.structure_from_loaded()
    assert window.diagram.pathways[0].levels[0].smiles == "CCO"

    plugin.current_molecule = Chem.MolFromSmiles("O")
    for choice, expected in (("", "CCO"), ("add", "CCO + O"), ("replace", "O")):
        window.ask_add_or_replace = lambda c=choice: c
        window.levels.selectRow(0)
        window.structure_from_loaded()
        assert window.diagram.pathways[0].levels[0].smiles == expected


# ------------------------------------------------------- result analyzers


@pytest.fixture
def orca_analyzer(monkeypatch, qapp):
    """A loaded 'ORCA Result Analyzer' plugin with one window showing TS-1.out."""
    import types

    from PySide6.QtWidgets import QDialog

    module = types.ModuleType("fake_orca_analyzer")
    module.__package__ = "fake_orca_analyzer"
    module.PLUGIN_NAME = "ORCA Result Analyzer"
    monkeypatch.setitem(__import__("sys").modules, "fake_orca_analyzer", module)
    dialog_class = type(
        "OrcaResultAnalyzerDialog", (QDialog,), {"__module__": "fake_orca_analyzer.gui"}
    )
    analyzer = dialog_class()
    analyzer.parser = types.SimpleNamespace(
        data={
            "scf_energy": -100.0,
            "thermal": {
                "electronic_energy": -100.0,
                "zpe": 0.05,
                "gibbs": -99.97,
                "gibbs_corr": 0.03,
            },
        }
    )
    analyzer.file_path = "/calc/TS-1.out"
    yield analyzer
    analyzer.close()
    analyzer.deleteLater()


def test_the_analyzer_button_is_hidden_without_an_analyzer(window):
    assert window.btn_from_analyzer.isHidden()


def test_the_analyzer_button_shows_when_an_analyzer_is_loaded(orca_analyzer, window):
    assert not window.btn_from_analyzer.isHidden()


def test_no_open_analyzer_file_is_explained(orca_analyzer, window, answers):
    window.compounds_from_analyzers()  # the analyzer window is not shown
    assert "Open the calculation in the ORCA" in answers[1][-1]
    assert window.diagram.compounds == []


def test_picking_values_from_an_open_analyzer(orca_analyzer, window, monkeypatch):
    from PySide6.QtWidgets import QDialog

    from energy_diagram import window as window_module

    orca_analyzer.show()
    seen = {}

    def run(dialog):
        seen["rows"] = [(v.key, dialog.table.item(r, 4).text()) for r, v in enumerate(dialog.found)]
        seen["ticked"] = [name for name, _ in dialog.chosen()]
        dialog.set_checked(next(r for r, v in enumerate(dialog.found) if v.key == "Gcorr"), True)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(window_module.AnalyzerValuesDialog, "exec", run)
    window.compounds_from_analyzers()
    assert seen["rows"] == [
        ("E", "TS_1_E"),
        ("EZPE", "TS_1_EZPE"),
        ("G", "TS_1"),
        ("ZPE", "TS_1_ZPE"),
        ("Gcorr", "TS_1_Gcorr"),
    ]
    assert seen["ticked"] == ["TS_1"]  # the quantity chosen under Take: is ticked
    assert [(c.name, c.energy, c.source) for c in window.diagram.compounds] == [
        ("TS_1", -99.97, "ORCA Result Analyzer G: TS-1.out"),
        ("TS_1_Gcorr", 0.03, "ORCA Result Analyzer Gcorr: TS-1.out"),
    ]
    # Picking again after a re-run updates the compounds instead of adding more.
    orca_analyzer.parser.data["thermal"]["gibbs"] = -99.98
    window.compounds_from_analyzers()
    assert len(window.diagram.compounds) == 2
    assert window.diagram.compounds[0].energy == -99.98


def test_the_picker_skips_rows_without_a_name_and_follows_take(orca_analyzer, qapp):
    from energy_diagram import analyzers
    from energy_diagram.window import AnalyzerValuesDialog

    orca_analyzer.show()
    (result,) = analyzers.open_results(qapp.topLevelWidgets())
    dialog = AnalyzerValuesDialog(analyzers.values(result), "E")
    assert [name for name, _ in dialog.chosen()] == ["TS_1"]
    assert dialog.chosen()[0][1].key == "E"
    dialog.table.item(0, dialog.COL_NAME).setText("  ")
    assert dialog.chosen() == []
    dialog.close()


# ------------------------------------------------------------------ style


def test_every_style_setting_has_a_control(window):
    from dataclasses import fields

    assert set(window.style_widgets) == {f.name for f in fields(model.Style)}


def test_the_text_grid_writes_each_role(window):
    w = window.style_widgets
    w["label_italic"].setChecked(True)
    w["energy_bold"].setChecked(True)
    w["tick_size"].setValue(7.5)
    w["title_font"].setCurrentIndex(w["title_font"].findData("DejaVu Serif"))
    w["barrier_color"].pick("#336699")
    style = window.diagram.style
    assert style.label_italic and style.energy_bold and style.tick_size == 7.5
    assert style.title_font == "DejaVu Serif"  # matplotlib's own fonts are always listed
    assert style.barrier_color == "#336699"
    w["barrier_color"].pick(model.PATHWAY_COLOR)
    assert style.barrier_color == model.PATHWAY_COLOR
    assert w["barrier_color"].text() == "Pathway"
    assert window.session.dirty


def test_a_font_missing_here_is_kept_from_the_file(window):
    window.diagram.style.font_family = "No Such Font 123"
    window.diagram.style.label_font = "Another Missing Font"
    window.refresh_all()
    assert window.style_widgets["font_family"].currentText() == "No Such Font 123"
    assert window.style_widgets["label_font"].currentData() == "Another Missing Font"
    assert window.style_widgets["energy_font"].currentText() == "Main font"


def test_style_controls_follow_an_opened_diagram_and_reset(window):
    window.diagram.style.quantity_italic = False
    window.diagram.style.y_step = 10.0
    window.diagram.style.background = "#abcdef"
    window.refresh_all()
    w = window.style_widgets
    assert not w["quantity_italic"].isChecked()
    assert w["y_step"].value() == 10.0
    assert w["background"].value == "#abcdef"
    window.reset_style()
    assert window.diagram.style == model.Style()
    assert w["quantity_italic"].isChecked() and w["y_step"].text() == "Automatic"


def test_the_canvas_draws_with_the_diagram_fonts(window, monkeypatch):
    import matplotlib

    seen = []
    original = window.figure.draw

    def draw(renderer):
        seen.append(matplotlib.rcParams["mathtext.it"])
        return original(renderer)

    monkeypatch.setattr(window.figure, "draw", draw)
    window.style_widgets["show_barriers"].setChecked(True)
    add_levels(window, "0", "10")
    window.redraw()
    window.canvas.draw()
    assert seen and seen[-1].endswith(":italic")
    assert matplotlib.rcParams["mathtext.fontset"] != "custom"


# ------------------------------------------------------------------ undo


def test_undo_and_redo_table_edits(window):
    assert not window.act_undo.isEnabled()
    add_levels(window, "0", "10")
    assert window.act_undo.isEnabled()
    window.remove_level()
    assert [lv.energy for lv in window.diagram.pathways[0].levels] == ["0"]
    window.undo()
    assert [lv.energy for lv in window.diagram.pathways[0].levels] == ["0", "10"]
    assert window.levels.rowCount() == 2
    assert window.act_redo.isEnabled()
    window.redo()
    assert [lv.energy for lv in window.diagram.pathways[0].levels] == ["0"]
    assert not window.act_redo.isEnabled()


def test_a_new_edit_drops_the_redo_steps(window):
    add_levels(window, "0", "10")
    window.undo()
    window.add_level()
    assert not window.act_redo.isEnabled()


def test_undo_puts_a_dragged_label_back(window):
    add_levels(window, "0", "10")
    set_cell(window, 0, 0, "R")
    window.redraw()
    label = next(d for d in window.rendered.draggables if d.item == "label")
    drag(window, label, 40, 0)
    assert window.diagram.pathways[0].levels[0].label_offset != [0.0, 0.0]
    window.undo()
    assert window.diagram.pathways[0].levels[0].label_offset == [0.0, 0.0]
    assert window.diagram.pathways[0].levels[0].label == "R"


def test_typing_a_style_field_undoes_as_one_step(window):
    field = window.style_widgets["title"]
    for text in ("A", "Ab", "Abc"):
        field.setText(text)
    window.style_widgets["fig_width"].setValue(5.0)
    window.style_widgets["fig_width"].setValue(5.5)
    window.undo()
    assert window.diagram.style.fig_width == 6.0
    assert window.diagram.style.title == "Abc"
    window.undo()
    assert window.diagram.style.title == ""
    assert window.style_widgets["title"].text() == ""


def test_opening_a_diagram_starts_a_new_history(window, tmp_path):
    add_levels(window, "0")
    path = tmp_path / "a.pmeedg"
    window.session.save(str(path))
    window.open_path(str(path))
    assert not window.act_undo.isEnabled()


def test_copy_values_as_a_table(window, qapp):
    add_levels(window, "0", "-5")
    set_cell(window, 0, 0, "R")
    window.copy_table()
    lines = qapp.clipboard().text().splitlines()
    assert lines[0].split("\t")[0] == "Pathway"
    assert lines[1].split("\t") == ["Pathway 1", "R", "Min", "0", "0.0"]
    assert lines[2].split("\t")[-1] == "-5.0"


# ----------------------------------------------------------------- wheel


def wheel(qapp, widget, delta, ctrl=False, pos=None):
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent

    pos = QPointF(pos or QPoint(10, 10))
    modifiers = Qt.KeyboardModifier.ControlModifier if ctrl else Qt.KeyboardModifier.NoModifier
    event = QWheelEvent(
        pos,
        QPointF(widget.mapToGlobal(pos.toPoint())),
        QPoint(0, 0),
        QPoint(0, delta),
        Qt.MouseButton.NoButton,
        modifiers,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    qapp.sendEvent(widget, event)
    qapp.processEvents()
    return event.isAccepted()


def test_zoom_resizes_the_view_but_not_the_export(window, qapp):
    window.show()
    window.redraw()
    width = window.canvas.width()
    window.set_zoom(2.0)
    assert window.canvas.width() == pytest.approx(2 * width, abs=2)
    assert window.figure._original_dpi == 200
    window.set_zoom(100)
    assert window.zoom == 4.0
    window.set_zoom(0)
    assert window.zoom == 0.25
    window.set_zoom(1.0)
    assert window.canvas.width() == pytest.approx(width, abs=1)
    window.zoom_to_fit()
    assert window.canvas.width() <= window.scroll.viewport().width()
    # Exports are drawn on their own figure at their own dpi.
    window.set_zoom(3.0)
    assert render_png_size(window) == render_png_size(window, zoom=1.0)


def render_png_size(win, zoom=None):
    from energy_diagram import render

    if zoom is not None:
        win.set_zoom(zoom)
    image = render.png_bytes(win.diagram, dpi=100)
    from PySide6.QtGui import QImage

    picture = QImage.fromData(image, "PNG")
    return picture.width(), picture.height()


def test_ctrl_wheel_zooms_and_a_plain_wheel_scrolls(window, qapp):
    window.resize(700, 400)
    window.show()
    window.set_zoom(3.0)
    qapp.processEvents()
    bar = window.scroll.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(0)
    # The canvas passes every wheel turn on (matplotlib used to swallow them,
    # so the figure could not be scrolled). Qt 6 does not pass synthetic wheel
    # events on to the parent, so the scroll area's viewport is fed directly.
    assert not wheel(qapp, window.canvas, -120)
    assert not wheel(qapp, window.canvas, 120, ctrl=True)
    viewport = window.scroll.viewport()
    wheel(qapp, viewport, -120)
    assert bar.value() > 0 and window.zoom == 3.0
    wheel(qapp, viewport, 120, ctrl=True)
    assert window.zoom == pytest.approx(3.0 * 1.25)


def test_the_wheel_does_not_change_settings_it_passes_over(window, qapp):
    window.show()
    window.tabs.setCurrentIndex(2)
    spin = window.findChild(QDoubleSpinBox)
    before = spin.value()
    wheel(qapp, spin, 120)
    assert spin.value() == before
    spin.setFocus()
    qapp.processEvents()
    if spin.hasFocus():  # offscreen windows may not take focus
        wheel(qapp, spin, 120)
        assert spin.value() != before
    add_levels(window, "0")
    kind = window.levels.cellWidget(0, 1 + 2)
    wheel(qapp, kind, -120)
    assert kind.currentIndex() == 0
