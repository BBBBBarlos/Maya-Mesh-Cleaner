# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

Python rigging tools that run **inside Autodesk Maya** (Python 3.12, PySide6). There is no build system, test suite, or linter. Code can only be executed in a Maya session, because `maya.cmds`, `maya.OpenMaya` and `maya.OpenMayaUI` exist only there.

`vendor/mayaSDK/` contains Maya SDK stubs (`maya`, `pymel`, `PySide6`, `shiboken6`, `flux`) for IDE autocompletion only. `.env` adds `./src` and `./vendor/mayaSDK` to `PYTHONPATH`, and `.vscode/settings.json` loads it. Do not edit or import-depend on anything in `vendor/` at runtime.

## Installing / running in Maya

- Drag `Install.mel` into the Maya viewport. It uses the `whatIs ScriptLocator` trick to find its own path, then adds a shelf button to the current shelf for each `AddPluginToShelf("<ScriptName>", "<Label>")` call at the bottom of the file.
- The shelf button appends `src/` to `sys.path` and runs `exec(open("src/mayaRiggingTools/tools/<ScriptName>.py").read())`. Because of this, **each tool script must create and `.show()` its widget at module level**, as `limbRigger.py` does at the end.
- Button icons are looked up as `Assets/icons/<ScriptName>.png`, with `pythonFamily.png` as the fallback. The script filename, icon filename, and `AddPluginToShelf` name must match. Shelf registration currently uses `"LimbRigger"`, but the file is `limbRigger.py`. This works on case-insensitive Windows only.
- To add a new tool: create `src/mayaRiggingTools/tools/<Name>.py`, optionally add `Assets/icons/<Name>.png`, and add an `AddPluginToShelf` line to `Install.mel`.

## Architecture

- `core/mayaUtilities.py`: stateless `maya.cmds` helpers for building controllers and handling vectors. Controller naming conventions: `AC_FK_<joint>` / `AC_IK_<joint>` for controllers, and a `<ctrl>_GRP` offset group above each one. Positions are passed around as `maya.OpenMaya.MVector`.
- `core/mayaWidget.py`: `QMayaWidget`, the base class for all tool UIs. It parents itself to the Maya main window (through `MQtUtil.mainWindow()` + `shiboken6.wrapInstance`) and deletes any existing child widget with the same object name, so only one instance of each tool window exists. **Each subclass must override `GetWidgetHash()` with its own unique string.**
- `tools/*.py`: each tool keeps the rig logic in a plain class (e.g. `LimbRigger`, which raises `LimbRiggerException` for user errors) and the UI in a `QMayaWidget` subclass. The UI catches that exception and shows it with `QMessageBox`.
- Tools call `importlib.reload(...)` on core modules at the top of the file. Maya caches imports between shelf-button runs, so add a reload for any core module you edit.

## Gotchas

- The end of `core/mayaWidget.py` currently has leftover test code (`testWidget = QMainWindow()` ... `.show()`). It runs on every import.
- `LimbRigger.RigLimb()` is unfinished. The TODO comments at the end of the method list the remaining steps: FK visibility expression, wrist orient-constraint weight blending, and grouping under `<nameBase>_Rig_GRP`.
