from __future__ import annotations

from .config import ADDON_NAME, VERSION


def _open_dialog() -> None:
    from aqt import mw
    from aqt.utils import showInfo

    if not mw or not mw.col:
        showInfo("Open an Anki profile and collection before using Difficult Word Exporter.")
        return

    from .dialog import DifficultWordExporterDialog

    dialog = DifficultWordExporterDialog(mw)
    dialog.exec()


def _install_menu_action() -> None:
    try:
        from aqt import mw
        from aqt.qt import QAction, qconnect
    except Exception:
        return

    if not mw:
        return
    action = QAction(ADDON_NAME, mw)
    qconnect(action.triggered, _open_dialog)
    mw.form.menuTools.addAction(action)


_install_menu_action()

__all__ = ["ADDON_NAME", "VERSION"]

