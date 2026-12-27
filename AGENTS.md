# Repository Guidelines

## Project Structure

`__init__.py` exposes `classFactory`. Keep plugin lifecycle, selection, and edit history in `plugin.py`, dock widgets in `panel.py`, and mouse events and map overlays in `canvas.py`. `route.py` handles snapping, distances and GeoPackage export. `storage.py` loads saved plans back into the plugin. `stay.py` handles stay-area polygons and area measurement. `drawing.py` renders A3 plans. `route.svg` supplies the toolbar icon. Keep `metadata.txt`, `README.md` and `README.zh-CN.md` consistent.

## Development and Packaging

Run PowerShell from the repository root. Use QGIS 4.x and its bundled Python. Check the local installation with:

```powershell
$qgisPython = 'D:\G\program\qgis\bin\python-qgis.bat'
& $qgisPython -c "from qgis.core import Qgis; print(Qgis.QGIS_VERSION)"
```

Run `python build.py` to build the ZIP beside the repository. Maintain the file list in `build.py`. Keep `QGIS_休息点沿线测距/` as the archive root for upgrades. After testing and committing, push a `vX.Y.Z` tag matching `metadata.txt` to publish through `.github/workflows/release.yml`.

In QGIS, open **Plugins → Manage and Install Plugins → Install from ZIP**, select the archive, and enable **Rest Points**.

## Coding Style

Use four spaces, `PascalCase` classes, `snake_case` functions and variables, and descriptive names. Import Qt through `qgis.PyQt`. Use `language.text(english, chinese)` for interface and drawing text. Preserve GeoPackage layer and field names. No formatter or linter is configured.

## Testing

The repository has no automated suite or coverage threshold. Test the packaged plugin in QGIS. For scripted interaction checks, use `qgis.PyQt.QtTest.QTest` to send events to the canvas viewport so tests exercise the mouse handlers.

- Place four points on a bent route. Check live distances, reverse placement, moving a middle point, undo, and redo.
- Select a point and outline its stay area. Check the live preview, the three-vertex minimum, rejection of self-intersecting outlines, vertex backspace, Esc cancel and completion by right-click or Enter.
- Check that area values use the route CRS, moving a point translates its outline, deleting a point removes it, and undo/redo restores points and outlines together.
- Check English and Chinese labels, direct PDF and PNG exports, and pagination beyond 22 points.
- Save to a new file. Verify `route_line`, `rest_points`, `route_segment` and `stay_areas` features, area fields, cleared overlays, and immediate reuse. Cancel a second save and confirm the draft remains editable. Export the last saved plan and confirm the stay-area column appears.
- Reopen the saved file with **Open saved plan…**. Verify the route line, point chainages and stay areas come back, edits can be made and saved to another new file, and an unmodified reopen is not reported as dirty.
- Export a plan with points inside small stay areas. Verify number badges and leader lines do not cover stay-area polygons or area labels, badges keep their spacing, and isolated points stay on their anchors.
- Check legacy files without `route_line`: the original project route is used when present, otherwise the route is rebuilt from `route_segment` with a warning, including plans whose points were placed in reverse order.
- Check an invalid file and cancelling the unsaved-draft confirmation leave the current draft unchanged. Switch languages after opening a plan and confirm the status label, buttons and messages update.
- While editing a saved plan, change points and stay areas, then cancel and confirm **Discard changes**. Verify the plan returns to the opened state, the dirty marker and undo history clear, the saved file is untouched, and discarding also works after clearing all points or while an outline is in progress.

## Commits and Pull Requests

Use concise imperative subjects such as `Fix multi-point rest placement clicks`. For every version update, rebuild the ZIP, test the changes, and create one Git commit, for example `Release 2.0.0: redesign map placement`. Track only plugin source, assets, metadata, docs, license, release tooling and repository rules. Keep archives, test outputs, and external files outside Git.

Describe the user-visible change, link relevant issues, and report the QGIS version and test results. Include screenshots for interface changes.
