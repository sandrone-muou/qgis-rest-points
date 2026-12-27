# Rest Points for QGIS

English · [简体中文](README.zh-CN.md) · [Download the latest plugin ZIP](https://github.com/sandrone-muou/qgis-rest-points/releases/latest/download/qgis-rest-points.zip)

Place numbered rest points along a route, preview the distance from the previous stop, outline the stay area of each point with automatic area measurement, reopen saved plans for further editing, and export a printable A3 plan or editable GeoPackage. The plugin runs in QGIS 4.x and has been tested on Windows with QGIS 4.4.

## Install

1. Download **qgis-rest-points.zip** from [Releases](https://github.com/sandrone-muou/qgis-rest-points/releases). Use the plugin asset rather than GitHub's source archive.
2. In QGIS, open **Plugins → Manage and Install Plugins → Install from ZIP**. Select the downloaded ZIP and enable **Rest Points**.
3. Click the green route icon. English is the default. Use the language selector at the top of the panel to switch to Chinese. QGIS remembers your choice.

## Place and edit points

The panel is arranged in four numbered sections: **Route**, **Rest points**, **Stay area**, and **Save & export**. When there is no route or no point yet, an inline empty state tells you what to do next. Load a line layer and choose a continuous feature. A single available route is selected automatically. For a layer with many routes, select one feature in QGIS before opening the panel. Click **Zoom** to frame the route and any stay areas.

| Action | How |
| --- | --- |
| Place points | Click **Start placing points**. Move near the line until the orange marker appears. Left-click to confirm each stop. Adjust **Snap** from 1 to 100 pixels as needed. |
| Inspect distances | The dashed line and cursor label preview the next gap. The table lists confirmed gaps and chainages. Double-click a row to center the map. |
| Move or remove a stop | Select a row and click **Move point** or **Delete point**. When moving an interior stop, the two readings show gaps to the previous and next stops. |
| Pause or cancel a move | Right-click or press Esc. Click **Resume** to keep placing points. |
| Correct mistakes | Press Backspace on the map or click **Undo**. **Redo** reapplies edits. **Clear** removes all rest points and stay areas from the draft; Undo restores them until you change routes. |

Drafts live in the current project session. Save before closing the project or reloading the plugin. If the source line changes, finish or clear the draft to refresh the route.

## Outline and measure stay areas

Select a rest point in the table, then click **Draw stay area**. Left-click on the map to add boundary vertices. The draft outline and its area update as you move the cursor. Right-click, press Enter, or click near the first vertex to finish. Press Backspace to remove the last vertex, or Esc to cancel without changing the existing area.

At least three vertices are required. A self-intersecting outline is rejected with a warning and stays editable. After finishing, the area appears beside the point and in the **Stay area** column. Use **Clear stay area** to remove it; both drawing and clearing can be undone. Moving a point translates its outline with the point, and deleting a point removes its outline. Undo and redo restore points and outlines together.

Area is calculated in the route layer CRS. Projected routes such as EPSG:4547 report square metres (m²). Geographic routes use ellipsoidal area and also report m². Values are stored with two decimal places for display and full precision in the data.

## Export a plan

Click **Export sheet** after placing at least one point. Choose PDF or PNG and a new filename. The sheet uses the current interface language and visible map layers, fits the whole route and all outlined areas, and adds numbered stops, outlined stay areas with area labels, grid north, a scale bar, CRS and a spacing table. When any stay area exists, the table gains a **Stay area** column. Number badges are moved into free space whenever they would cover a stay area or its area label, and a leader line connects the badge back to its exact rest point. Hide unrelated layers before exporting. The draft stays editable.

Each landscape A3 sheet lists up to 22 points. PDF combines pages in one document. PNG writes one 300 dpi image per page (`plan.png`, `plan_02.png`, …). **Export last** uses the most recent GeoPackage save in this session when the draft is empty.

## Save editable data

With two or more points, click **Save GPKG**. Choose a new file. QGIS loads all four layers and clears the draft on success. Canceling or a failed write preserves it.

- `route_line`: one line feature with `route_name`, `route_length`, `unit`, `source_layer`, `source_fid`. It makes the saved file self-contained so the plan can be reopened in the plugin.
- `rest_points`: `point_no`, `chainage`, `distance_from_prev` (empty for the first stop), `stay_area`, `area_unit`, `area_method` (empty when the point has no outline).
- `route_segment`: `segment_no`, `from_point`, `to_point`, `from_chain`, `to_chain`, `distance`. Geometry follows click order.
- `stay_areas`: one polygon per outlined point with `point_no`, `stay_area`, `area_unit`, `area_method`.
- `rest_points`, `route_segment` and `stay_areas` include `unit`, `route_layer`, and `route_fid`. `area_method` is `planar` for projected CRS or `ellipsoidal` for geographic CRS.

Chainage is the planar distance from the first vertex. Gaps are absolute differences in chainage, including on loops. Backtracking adds to the total. Use a locally appropriate projected CRS for metric measurements. Geographic layers use degrees. Each feature must be a LineString or single-part MultiLineString.

## Reopen and edit a saved plan

Click **Open saved plan…** in the Route section and choose a GeoPackage saved by the plugin. The route line, all rest points with their chainages, and every outlined stay area are restored into the plugin. The panel header shows the file being edited and marks it with **unsaved edits** once you change a point or an outline. From there you can move, delete or add points, redraw or clear stay areas, undo and redo, zoom to the whole plan, export a sheet, or click **Save GPKG** to write the revised plan to a new file. Clearing every point while a saved plan is open keeps its route selected so the draft can be undone or reused.

Plans saved by version 2.3 or later contain the `route_line` layer, so they open independently of the original route layer. Older plugin saves (2.0–2.2) have no saved route line. For those, the plugin first looks for the original route layer in the project (matched by `route_layer` and `route_fid`); if it is not available, the route is rebuilt from the saved `route_segment` features. A rebuilt route starts at the first rest point and ends at the last one, so sections before the first point or after the last point are not included; the panel reports this in its message, and the next save writes a complete `route_line` layer. If a legacy file cannot be matched or rebuilt, the plugin asks you to open the original route layer first.

Opening a saved plan while the current draft has unsaved edits asks for confirmation first; cancelling keeps the draft unchanged. A file without the plugin's `rest_points` layer is rejected with an explanatory warning.

While a saved plan is open, a **Discard changes** button appears below **Save GPKG** and **Export sheet**. It stays disabled until you change a point or a stay area. Clicking it asks for confirmation, then discards every unsaved edit and restores the points and stay areas exactly as they were when the plan was opened. The saved GeoPackage is never modified by this action, and the restored plan can be edited again or left unchanged. Use **Clear** if you only want to remove all points while keeping them undoable; **Discard changes** resets the whole plan and clears the undo history.

## Build and release

Run `python build.py` with Python 3.10+ from the repository root. The installable ZIP is written beside the repository. The internal plugin directory retains its original name for upgrades.

Update `metadata.txt`, test the ZIP in QGIS, then commit and push. Push a matching version tag such as `v2.3.2` to trigger [GitHub Actions](.github/workflows/release.yml). It validates the tag, builds the ZIP, and publishes a GitHub Release with `SHA256SUMS.txt`.

## License

Rest Points is licensed under the [Apache License 2.0](LICENSE). Author: `sandrone-muou`.
