# Rest Points for QGIS

English · [简体中文](README.zh-CN.md) · [Download the latest plugin ZIP](https://github.com/sandrone-muou/qgis-rest-points/releases/latest/download/qgis-rest-points.zip)

Place numbered rest points along a route, preview the distance from the previous stop, outline the stay area of each point with automatic area measurement, and export a printable A3 plan or editable GeoPackage. The plugin runs in QGIS 4.x and has been tested on Windows with QGIS 4.4.

## Install

1. Download **qgis-rest-points.zip** from [Releases](https://github.com/sandrone-muou/qgis-rest-points/releases). Use the plugin asset rather than GitHub's source archive.
2. In QGIS, open **Plugins → Manage and Install Plugins → Install from ZIP**. Select the downloaded ZIP and enable **Rest Points**.
3. Click the green route icon. English is the default. Use the language selector at the top of the panel to switch to Chinese. QGIS remembers your choice.

## Place and edit points

Load a line layer and choose a continuous feature. A single available route is selected automatically. For a layer with many routes, select one feature in QGIS before opening the panel. Click **Zoom** to frame the route.

| Action | How |
| --- | --- |
| Place points | Click **Start placing points**. Move near the line until the orange marker appears. Left-click to confirm each stop. Adjust **Snap** from 1 to 100 pixels as needed. |
| Inspect distances | The dashed line and cursor label preview the next gap. The table lists confirmed gaps and chainages. Double-click a row to center the map. |
| Move or remove a stop | Select a row and click **Move point** or **Delete point**. When moving an interior stop, the two readings show gaps to the previous and next stops. |
| Pause or cancel a move | Right-click or press Esc. Click **Resume** to keep placing points. |
| Correct mistakes | Press Backspace on the map or click **Undo**. **Redo** reapplies edits. Clearing a draft can also be undone until you change routes. |

Drafts live in the current project session. Save before closing the project or reloading the plugin. If the source line changes, finish or clear the draft to refresh the route.

## Outline and measure stay areas

Select a rest point in the table, then click **Draw stay area**. Left-click on the map to add boundary vertices. The draft outline and its area update as you move the cursor. Right-click, press Enter, or click near the first vertex to finish. Press Backspace to remove the last vertex, or Esc to cancel without changing the existing area.

At least three vertices are required. A self-intersecting outline is rejected with a warning and stays editable. After finishing, the area appears beside the point and in the **Stay area** column. Use **Clear stay area** to remove it; both drawing and clearing can be undone. Moving a point translates its outline with the point, and deleting a point removes its outline. Undo and redo restore points and outlines together.

Area is calculated in the route layer CRS. Projected routes such as EPSG:4547 report square metres (m²). Geographic routes use ellipsoidal area and also report m². Values are stored with two decimal places for display and full precision in the data.

## Export a plan

Click **Export sheet** after placing at least one point. Choose PDF or PNG and a new filename. The sheet uses the current interface language and visible map layers, fits the whole route and all outlined areas, and adds numbered stops, outlined stay areas with area labels, grid north, a scale bar, CRS and a spacing table. When any stay area exists, the table gains a **Stay area** column. Hide unrelated layers before exporting. The draft stays editable.

Each landscape A3 sheet lists up to 22 points. PDF combines pages in one document. PNG writes one 300 dpi image per page (`plan.png`, `plan_02.png`, …). **Export last** uses the most recent GeoPackage save in this session when the draft is empty.

## Save editable data

With two or more points, click **Save GPKG**. Choose a new file. QGIS loads all three layers and clears the draft on success. Canceling or a failed write preserves it.

- `rest_points`: `point_no`, `chainage`, `distance_from_prev` (empty for the first stop), `stay_area`, `area_unit`, `area_method` (empty when the point has no outline).
- `route_segment`: `segment_no`, `from_point`, `to_point`, `from_chain`, `to_chain`, `distance`. Geometry follows click order.
- `stay_areas`: one polygon per outlined point with `point_no`, `stay_area`, `area_unit`, `area_method`.
- All layers include `unit`, `route_layer`, and `route_fid`. `area_method` is `planar` for projected CRS or `ellipsoidal` for geographic CRS.

Chainage is the planar distance from the first vertex. Gaps are absolute differences in chainage, including on loops. Backtracking adds to the total. Use a locally appropriate projected CRS for metric measurements. Geographic layers use degrees. Each feature must be a LineString or single-part MultiLineString.

## Build and release

Run `python build.py` with Python 3.10+ from the repository root. The installable ZIP is written beside the repository. The internal plugin directory retains its original name for upgrades.

Update `metadata.txt`, test the ZIP in QGIS, then commit and push. Push a matching version tag such as `v2.2.0` to trigger [GitHub Actions](.github/workflows/release.yml). It validates the tag, builds the ZIP, and publishes a GitHub Release with `SHA256SUMS.txt`.

## License

Rest Points is licensed under the [Apache License 2.0](LICENSE). Author: `sandrone-muou`.
