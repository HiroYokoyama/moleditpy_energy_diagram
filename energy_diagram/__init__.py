"""Reaction Energy Diagram: publication-quality energy profiles in their own window.

Energies are typed in, or read from ORCA / Gaussian / GAMESS output files, and
drawn as an energy-level diagram whose labels can be dragged into place,
hidden, and exported as PNG, TIFF, SVG, PDF or EPS. Diagrams are saved as
``.pmeedg`` files, and optionally inside the MoleditPy project.

The diagram is not part of the molecule document: File > New and opening
other files leave it alone, because the energies are collected by visiting
one calculation after another.
"""

import logging
import os

PLUGIN_NAME = "Reaction Energy Diagram"
PLUGIN_VERSION = "0.3.4"
PLUGIN_AUTHOR = "HiroYokoyama"
PLUGIN_DESCRIPTION = (
    "Draw publication-quality reaction energy diagrams in a separate window: energies typed "
    "in or read from ORCA/Gaussian/GAMESS outputs, draggable and hideable labels, several "
    "pathways, barrier arrows and structures; saved as .pmeedg or in the project."
)
PLUGIN_CATEGORY = "Visualization"
PLUGIN_TAGS = ["Visualization", "Analysis"]
PLUGIN_DEPENDENCIES = ["matplotlib"]
PLUGIN_OPTIONAL_DEPENDENCIES = []
PLUGIN_SUPPORTED_MOLEDITPY_VERSION = ">=5.0.0, <6.0.0"

SETTINGS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")
WINDOW_ID = "energy_diagram_window"
FILE_EXTENSION = ".pmeedg"

logger = logging.getLogger(__name__)

_context = None
_session = None
_window = None
_kept = None  # the open project's diagram while another one is in the window


def get_session():
    """The one diagram, created (and restored from its autosave) on first use."""
    global _session
    if _session is None:
        from .session import Session

        _session = Session(SETTINGS_FILE)
    return _session


def open_window():
    """Show the diagram window, creating it if needed.

    Not named ``run``: the host adds a Plugins-menu entry for any module
    exposing ``run()``, which would duplicate the one registered below.
    """
    global _window
    window = _context.get_window(WINDOW_ID) if _context is not None else _window
    if window is not None:
        window.show()
        window.raise_()
        window.activateWindow()
        return window
    from .window import DiagramWindow

    # No parent: on Windows a window with an owner is always kept above it,
    # so the diagram could never go behind the editor. Instead it follows the
    # main window out when that one really closes.
    window = DiagramWindow(get_session(), context=_context, parent=None)
    _follow_main_window(window)
    if _context is not None:
        _context.register_window(WINDOW_ID, window)
    else:
        _window = window
    window.show()
    return window


def _follow_main_window(window):
    """Close *window* once the main window has closed (not when closing was cancelled)."""
    main = _context.get_main_window() if _context is not None else None
    if main is None:
        return
    from PySide6.QtCore import QEvent, QObject, QTimer

    class _CloseWatcher(QObject):
        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.Close:
                # The main window may still refuse (unsaved changes, Cancel):
                # look again once the close has been decided.
                QTimer.singleShot(0, self._check)
            return False

        def _check(self):
            try:
                if not main.isVisible():
                    window.close()
            except RuntimeError:  # either C++ object already gone
                pass

    # A child of the diagram window: Qt drops the filter when the window goes.
    main.installEventFilter(_CloseWatcher(window))


def is_diagram_file(path) -> bool:
    return isinstance(path, str) and path.lower().endswith(FILE_EXTENSION)


def open_file(path):
    """File opener for .pmeedg: open it in the diagram window."""
    window = open_window()
    if not window.confirm_discard():
        return True
    window.open_path(path)
    return True


def handle_drop(path):
    """Drop handler: a .pmeedg dropped on the main window opens in the diagram window."""
    if not is_diagram_file(path):
        return False
    return open_file(path)


def save_project_state():
    session = get_session()
    stored = session.diagram.store_in_project and not session.diagram.is_empty()
    session.set_in_project(stored)
    if not stored:
        return {} if _kept is None else {"diagram": _kept}
    return {"diagram": session.diagram.to_dict()}


def reset_project_state():
    """Another document: the diagram stays open but no longer belongs to a project."""
    global _kept
    _kept = None
    session = get_session()
    if session.in_project:
        session.leave_project()


def load_project_state(data):
    """Take a diagram stored in a project, without silently replacing work."""
    global _kept
    _kept = None
    if not isinstance(data, dict) or not isinstance(data.get("diagram"), dict):
        return
    from .model import Diagram

    try:
        incoming = Diagram.from_dict(data["diagram"])
    except ValueError as exc:
        logger.warning("%s: the project's diagram was not loaded: %s", PLUGIN_NAME, exc)
        _kept = data["diagram"]
        return
    session = get_session()
    current = session.diagram
    if not current.is_empty() and not _same(current, incoming) and not _ask_replace():
        # The project keeps its own diagram, and the open one stays out of it
        # until the user ticks "store in project" again.
        _kept = data["diagram"]
        session.leave_project()
        return
    session.replace(incoming, path="", dirty=False)
    session.set_in_project(True)
    window = _context.get_window(WINDOW_ID) if _context is not None else _window
    if window is not None:
        window.refresh_all()


def _same(a, b) -> bool:
    """Equal diagrams, whether or not they are stored in a project."""
    return {**a.to_dict(), "store_in_project": True} == {**b.to_dict(), "store_in_project": True}


def _ask_replace() -> bool:
    from PySide6.QtWidgets import QMessageBox

    parent = _context.get_main_window() if _context is not None else None
    answer = QMessageBox.question(
        parent,
        PLUGIN_NAME,
        "This project contains an energy diagram. Replace the diagram that is open now?\n"
        "(Save the open one first if you want to keep it. With No, the project keeps its own "
        "diagram.)",
    )
    return answer == QMessageBox.StandardButton.Yes


def initialize(context):
    global _context
    _context = context
    context.add_menu_action("Extensions/Reaction Energy Diagram...", open_window)
    context.register_file_opener(FILE_EXTENSION, open_file)
    context.register_drop_handler(handle_drop, priority=100)
    context.register_save_handler(save_project_state)
    context.register_load_handler(load_project_state)
    # File > New does not clear the diagram (energies are gathered across several
    # documents), but it takes it out of the project that was open.
    context.register_document_reset_handler(reset_project_state)
