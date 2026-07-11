# Compatibility Note

This build was prepared and checked on July 10, 2026.

- Installed Anki detected: 25.09.4, build d52ca669
- Python in Anki bundle: 3.13.5
- PyQt6: 6.9.1
- Qt6: 6.9.1
- Add-on version: 0.1.0

API checks used:

- Tools menu action: `QAction` imported from `aqt.qt`, added to `mw.form.menuTools`
- Qt imports: only through `aqt.qt`
- Collection access: read-only `mw.col`, `col.decks`, `col.models`, and parameterized `col.db.all()` / `col.db.scalar()`
- Background analysis: `aqt.operations.QueryOp` for read-only collection work
- Configuration: `mw.addonManager.getConfig()` and `mw.addonManager.writeConfig()`

Known limitation: the add-on package was syntax-checked and pure logic was unit-tested in this workspace, but the GUI was not launched inside a live Anki collection here. Install in Anki and run the manual acceptance checklist for final desktop verification.

Read-only confirmation: the source contains no collection write SQL and calls no Anki update/save methods for notes, cards, decks, scheduling, tags, revlog, or schema. It writes only the add-on configuration through Anki's add-on manager.
