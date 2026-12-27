from pathlib import Path

from qgis.PyQt import sip
from qgis.PyQt.QtCore import Qt, QEvent, QObject, QTimer
from qgis.PyQt.QtGui import QAction, QIcon
from qgis.PyQt.QtWidgets import QFileDialog, QMessageBox
from qgis.core import (
    Qgis, QgsCoordinateTransform, QgsCsException, QgsFeatureRequest, QgsGeometry, QgsPointXY,
    QgsProject, QgsVectorLayer, QgsWkbTypes,
)

from .canvas import Overlays, PlacementTool, StayAreaTool
from .drawing import export_sheets
from .language import set_language, text
from .panel import Panel
from .route import Route, distance_unit, polyline, save_package
from .stay import (
    area_measure, clone_areas, format_area, polygon_geometry, translate_area,
    valid_area_polygon,
)
from .storage import ROUTE_FIELDS, load_plan


class RestPointDistancePlugin(QObject):
    def __init__(self, iface):
        super().__init__()
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.project = QgsProject.instance()
        self.route = None
        self.points = ()
        self.areas = ()
        self.history = []
        self.future = []
        self.moving = None
        self.area_target = None
        self.area_vertices = []
        self.area_cursor = None
        self.draft_area_text = '—'
        self.folder = None
        self.last_saved = None
        self.loaded_source = None
        self.loaded_layer_id = None
        self.loaded_baseline = None
        self.owned_layers = set()
        self.previous = None
        self.layers = {}
        self.connections = []
        self.refresh = QTimer(self)
        self.refresh.setSingleShot(True)
        self.refresh.timeout.connect(self.list_layers)

    def initGui(self):
        window = self.iface.mainWindow()
        icon = QIcon(str(Path(__file__).with_name('route.svg')))
        self.action = QAction(icon, text('Rest Points', '休息点沿线测距'), window)
        self.action.triggered.connect(self.open_dock)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu('Rest Points', self.action)
        self.panel = panel = Panel(window)
        self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, panel)
        panel.hide()
        panel.language.currentIndexChanged.connect(self.change_language)
        self.tool = PlacementTool(self)
        self.area_tool = StayAreaTool(self)
        self.overlay = Overlays(self.canvas)
        self.canvas.viewport().installEventFilter(self)
        panel.routes.activated.connect(self.list_features)
        panel.features.activated.connect(self.select_route)
        panel.zoom.clicked.connect(self.zoom)
        panel.toggle.clicked.connect(self.toggle)
        panel.undo.clicked.connect(self.undo)
        panel.redo.clicked.connect(self.redo)
        panel.clear.clicked.connect(self.clear)
        panel.move_point.clicked.connect(self.move_selected)
        panel.remove.clicked.connect(self.delete_selected)
        panel.open_saved.clicked.connect(self.open_saved)
        panel.area_button.clicked.connect(self.start_area)
        panel.area_clear.clicked.connect(self.clear_selected_area)
        panel.save.clicked.connect(self.save)
        panel.export.clicked.connect(self.export)
        panel.discard.clicked.connect(self.discard_changes)
        panel.table.itemSelectionChanged.connect(self.selection_changed)
        panel.table.cellDoubleClicked.connect(self.center)
        panel.visibilityChanged.connect(self.visibility)
        self.connections = [
            (self.project.layersAdded, self.schedule), (self.project.layersRemoved, self.schedule),
            (self.project.cleared, self.new_project), (self.canvas.extentsChanged, self.redraw),
            (self.canvas.destinationCrsChanged, self.redraw), (self.canvas.mapToolSet, self.tool_changed),
        ]
        for signal, handler in self.connections:
            signal.connect(handler)
        self.update_panel()

    def unload(self):
        self.refresh.stop()
        for layer in self.layers.values():
            self.watch(layer, False)
        for signal, handler in self.connections:
            signal.disconnect(handler)
        self.canvas.viewport().removeEventFilter(self)
        self.panel.visibilityChanged.disconnect(self.visibility)
        self.pause()
        self.overlay.dispose()
        self.tool.deleteLater()
        self.area_tool.deleteLater()
        self.iface.removeDockWidget(self.panel)
        self.panel.deleteLater()
        self.iface.removeToolBarIcon(self.action)
        self.iface.removePluginMenu('Rest Points', self.action)
        self.action.deleteLater()

    def change_language(self):
        selected = self.panel.table.currentRow()
        set_language(self.panel.language.currentData())
        self.panel.translate()
        self.action.setText(self.panel.windowTitle())
        if self.points:
            self.update_panel()
            if selected >= 0:
                self.panel.table.selectRow(selected)
        else:
            self.list_features()

    def open_dock(self):
        self.panel.show()
        self.panel.raise_()
        self.list_layers()

    def visibility(self, visible):
        if visible:
            self.schedule()
        else:
            self.pause()
            self.overlay.draw(None, (), -1)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Leave and self.active:
            self.end_preview()
        return False

    @property
    def active(self):
        return self.canvas.mapTool() is self.tool

    @property
    def area_active(self):
        return self.canvas.mapTool() is self.area_tool

    def schedule(self, *args):
        if self.panel.isVisible():
            self.refresh.start(50)

    def watch(self, layer, enabled):
        if sip.isdeleted(layer):
            return
        for signal in (layer.editingStopped, layer.crsChanged, layer.nameChanged, layer.dataSourceChanged):
            if enabled:
                signal.connect(self.schedule)
            else:
                signal.disconnect(self.schedule)

    def stale(self):
        if not self.route:
            return False
        layer_id, feature_id = self.route.key
        layer = self.project.mapLayer(layer_id)
        if not layer or self.route.crs != layer.crs():
            return True
        line = polyline(layer.getFeature(feature_id).geometry())
        return line is None or not self.route.line.equals(line)

    def new_project(self):
        self.pause()
        self.last_saved = None
        self.route = None
        self.loaded_source = None
        self.loaded_layer_id = None
        self.loaded_baseline = None
        self.owned_layers.clear()
        self.reset()
        self.schedule()

    def list_layers(self):
        self.refresh.stop()
        if self.points:
            self.redraw()
            if self.stale():
                self.pause()
                self.panel.hint.setText(text('Route changed. Save or clear this draft to refresh.', '原路线已变化。本轮沿用原线，保存或清空后刷新。'))
            return
        choices = self.panel.routes
        before = choices.currentData()
        choices.clear()
        layers = {}
        for layer in self.project.layerTreeRoot().layerOrder():
            if not isinstance(layer, QgsVectorLayer) or not layer.isValid():
                continue
            if layer.geometryType() != Qgis.GeometryType.Line:
                continue
            names = set(layer.fields().names())
            if {'segment_no', 'from_point', 'to_point', 'from_chain', 'to_chain'}.issubset(names):
                continue
            if set(ROUTE_FIELDS).issubset(names) and (not self.route or self.route.key[0] != layer.id()):
                continue
            layers[layer.id()] = layer
            if layer.id() not in self.layers:
                self.watch(layer, True)
            if layer.featureCount():
                choices.addItem(layer.name(), layer.id())
        for key in self.layers.keys() - layers.keys():
            self.watch(self.layers[key], False)
        self.layers = layers
        index = -1
        if self.route and self.route.key[0] in layers:
            index = choices.findData(self.route.key[0])
        if index < 0 and before:
            index = choices.findData(before)
        active = self.iface.activeLayer()
        if index < 0 and active:
            index = choices.findData(active.id())
        choices.setCurrentIndex(0 if choices.count() == 1 else index)
        self.list_features()

    def list_features(self):
        features = self.panel.features
        features.clear()
        layer = self.project.mapLayer(self.panel.routes.currentData() or '')
        if layer and layer.crs().isValid():
            unit = distance_unit(layer.crs())
            selected = layer.selectedFeatureIds()
            name = next((key for key in ('road_id', 'name', '名称') if key in layer.fields().names()), None)
            request = QgsFeatureRequest()
            if name:
                request.setSubsetOfAttributes([name], layer.fields())
            else:
                request.setNoAttributes()
            for feature in layer.getFeatures(request):
                line = feature.geometry()
                if line.isEmpty() or (line.isMultipart() and line.constGet().numGeometries() != 1):
                    continue
                length = line.length()
                if length <= 0 or QgsWkbTypes.isCurvedType(line.wkbType()):
                    continue
                title = str(feature[name]) if name and feature[name] else text('Route', '路线')
                features.addItem(f'{title}  ·  #{feature.id()}  ·  {length:.2f} {unit}', str(feature.id()))
            index = -1
            if self.route and self.route.key[0] == layer.id():
                index = features.findData(str(self.route.key[1]))
            if index < 0 and len(selected) == 1:
                index = features.findData(str(selected[0]))
            features.setCurrentIndex(0 if features.count() == 1 else index)
        features.setVisible(features.count() > 1)
        self.select_route()

    def select_route(self):
        layer = self.project.mapLayer(self.panel.routes.currentData() or '')
        feature_id = self.panel.features.currentData()
        current = None
        if layer and feature_id is not None and layer.crs().isValid():
            feature = layer.getFeature(int(feature_id))
            line = polyline(feature.geometry())
            if line:
                current = Route(layer, feature, line)
        if self.route and (not current or current.key != self.route.key or current.crs != self.route.crs
                           or not current.line.equals(self.route.line)):
            self.pause()
            self.history.clear()
            self.future.clear()
            self.detach_loaded()
        self.route = current
        self.update_panel()

    def detach_loaded(self):
        layer_id = self.loaded_layer_id
        self.loaded_layer_id = None
        self.loaded_source = None
        self.loaded_baseline = None
        if layer_id and layer_id in self.owned_layers:
            self.owned_layers.discard(layer_id)
            if self.project.mapLayer(layer_id) is not None:
                self.project.removeMapLayer(layer_id)

    def zoom(self):
        if not self.route:
            return
        extent = self.route.line.boundingBox()
        for area in self.areas:
            if area is not None and not area.isNull() and not area.isEmpty():
                extent.combineExtentWith(area.boundingBox())
        extent.grow(max(extent.width(), extent.height()) * 0.08)
        try:
            extent = self.route.transform(self.canvas).transformBoundingBox(extent)
        except QgsCsException:
            self.panel.hint.setText(text('Check the project and route CRS.', '无法定位，请检查项目和路线坐标系。'))
            return
        self.canvas.setExtent(extent)
        self.canvas.refresh()

    def open_saved(self):
        default = self.folder or Path(self.project.homePath() or Path.home())
        filename, _ = QFileDialog.getOpenFileName(
            self.panel, text('Open saved plan', '打开已保存方案'), str(default), 'GeoPackage (*.gpkg)',
        )
        if filename:
            self.open_saved_path(Path(filename))

    def confirm_replace(self):
        if not self.is_dirty():
            return True
        answer = QMessageBox.question(
            self.panel,
            text('Replace current draft?', '替换当前草稿？'),
            text(
                'The current draft has unsaved rest points. Opening a saved plan replaces it. Continue?',
                '当前草稿中有尚未保存的休息点，打开已保存方案会替换当前内容。是否继续？',
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def is_dirty(self):
        if not self.loaded_source:
            return bool(self.points)
        if self.loaded_baseline is None:
            return True
        points, areas = self.loaded_baseline
        if self.points != points or len(self.areas) != len(areas):
            return True
        for current, base in zip(self.areas, areas):
            if (current is None) != (base is None):
                return True
            if current is not None and current.asWkb() != base.asWkb():
                return True
        return False

    def discard_changes(self):
        if not self.loaded_source or self.loaded_baseline is None:
            return
        if not self.is_dirty():
            self.panel.hint.setText(text('No unsaved changes to discard.', '没有需要放弃的未保存修改。'))
            return
        answer = QMessageBox.question(
            self.panel,
            text('Discard changes?', '不保存修改？'),
            text(
                'Discard all unsaved edits and restore the plan as it was opened? The saved file will not be changed.',
                '放弃本次所有未保存的修改，恢复到打开方案时的状态？已保存的文件不会被改动。',
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self.area_active:
            self.cancel_area()
        self.pause()
        points, areas = self.loaded_baseline
        self.points = points
        self.areas = clone_areas(areas)
        self.moving = None
        self.history.clear()
        self.future.clear()
        self.update_panel()
        self.panel.hint.setText(text(
            'Discarded unsaved edits. Restored the plan as it was opened; the saved file was not changed.',
            '已不保存本次修改，恢复到打开方案时的状态；已保存的文件未被改动。',
        ))

    def open_saved_path(self, filename):
        path = Path(filename)
        if not self.confirm_replace():
            return False
        if self.area_active:
            self.cancel_area()
        try:
            plan = load_plan(path)
        except (OSError, ValueError, RuntimeError) as error:
            QMessageBox.warning(self.panel, text('Open failed', '打开失败'), str(error))
            return False
        self.pause()
        old_layer_id = self.loaded_layer_id
        self.route = plan.route
        self.points = plan.points
        self.areas = plan.areas
        self.moving = None
        self.history.clear()
        self.future.clear()
        self.last_saved = None
        self.loaded_source = plan.source
        route_layer_id = plan.route.key[0]
        if plan.added_layer is not None:
            self.owned_layers.add(route_layer_id)
        self.loaded_layer_id = route_layer_id if route_layer_id in self.owned_layers else None
        self.loaded_baseline = (self.points, clone_areas(self.areas))
        self.folder = plan.source.parent
        if old_layer_id and old_layer_id != route_layer_id and old_layer_id in self.owned_layers:
            self.owned_layers.discard(old_layer_id)
            if self.project.mapLayer(old_layer_id) is not None:
                self.project.removeMapLayer(old_layer_id)
        self.update_panel()
        self.zoom()
        if self.points:
            self.panel.table.selectRow(0)
        count = len(self.points)
        area_count = sum(area is not None for area in self.areas)
        message = text(
            f'Opened saved plan · {count} rest points · {area_count} stay areas. Edit, then Save GPKG to a new file.',
            f'已打开保存的方案 · {count} 个休息点 · {area_count} 个可逗留范围。编辑后可另存为新文件。',
        )
        if plan.warnings:
            message += ' ' + plan.warnings[0]
        self.panel.hint.setText(message)
        self.panel.hint.setToolTip('\n'.join(plan.warnings) if plan.warnings else str(path))
        return True

    def center(self, row, column):
        try:
            self.canvas.setCenter(self.route.transform(self.canvas).transform(self.route.point(self.points[row])))
        except QgsCsException:
            self.panel.hint.setText(text('Check the project and route CRS.', '无法定位，请检查项目和路线坐标系。'))
            return
        self.canvas.refresh()

    def toggle(self):
        if self.area_active:
            self.cancel_area()
        elif self.active:
            self.pause()
        elif self.route:
            if not self.points and self.stale():
                self.list_layers()
                self.panel.hint.setText(text('Route changed. Confirm the route and restart.', '路线发生变化，请确认当前路线后重新开始。'))
                return
            self.previous = self.canvas.mapTool()
            self.canvas.setMapTool(self.tool)
            self.canvas.setFocus()

    def pause(self):
        if self.area_active:
            self.cancel_area()
        if self.active:
            self.canvas.unsetMapTool(self.tool)
            if self.previous and not sip.isdeleted(self.previous) and self.previous not in (self.tool, self.area_tool):
                self.canvas.setMapTool(self.previous)
        self.previous = None

    def restore_previous_tool(self):
        if not self.area_active:
            return
        restore = self.previous
        if restore and not sip.isdeleted(restore) and restore is not self.area_tool:
            self.canvas.setMapTool(restore)
        else:
            self.canvas.unsetMapTool(self.area_tool)
        if self.canvas.mapTool() is not self.tool:
            self.previous = None

    def drop_area_draft(self):
        self.area_vertices = []
        self.area_cursor = None
        self.area_target = None
        self.draft_area_text = '—'
        self.overlay.hide_area_draft()

    def area_hint(self):
        if self.area_target is None:
            return ''
        count = len(self.area_vertices)
        number = self.area_target + 1
        if count < 3:
            return text(
                f'Point {number}: click to add boundary vertices ({count}, at least 3). Right-click or Enter to finish, Backspace to undo a vertex, Esc to cancel.',
                f'为第 {number} 点圈画：左键添加边界点（已有 {count} 个，至少 3 个）。右键或回车完成，退格撤回一点，Esc 取消。',
            )
        return text(
            f'Point {number}: {count} boundary vertices. Right-click or Enter to finish, Backspace to undo a vertex, Esc to cancel.',
            f'为第 {number} 点圈画：已有 {count} 个边界点。右键或回车完成，退格撤回一点，Esc 取消。',
        )

    def area_point(self, position):
        return self.route.transform(self.canvas).transform(
            position, QgsCoordinateTransform.TransformDirection.Reverse,
        )

    def start_area(self):
        if not self.route:
            return
        row = self.panel.table.currentRow()
        if row < 0 or row >= len(self.points):
            self.panel.hint.setText(text('Select a rest point first.', '请先选中一个休息点。'))
            return
        if self.area_active and self.area_target == row:
            self.cancel_area()
            return
        if self.area_active:
            self.drop_area_draft()
        current = self.canvas.mapTool()
        if current is not self.area_tool:
            if current is self.tool:
                if not self.previous:
                    self.previous = self.tool
            else:
                self.previous = current
            self.canvas.setMapTool(self.area_tool)
        self.area_target = row
        self.area_vertices = []
        self.area_cursor = None
        self.draft_area_text = '—'
        self.end_preview()
        self.redraw()
        self.canvas.setFocus()

    def cancel_area(self):
        if not self.area_active and self.area_target is None:
            return
        self.drop_area_draft()
        self.restore_previous_tool()
        self.end_preview()
        self.redraw()

    def preview_area(self, position):
        if not self.area_active or self.route is None or self.area_target is None:
            return
        try:
            vertex = self.area_point(position)
        except QgsCsException:
            return
        self.area_cursor = QgsPointXY(vertex)
        self.refresh_area_draft()

    def draft_polygon(self):
        vertices = list(self.area_vertices)
        if self.area_cursor is not None and (not vertices or self.area_cursor != vertices[-1]):
            vertices.append(self.area_cursor)
        if len(vertices) < 3:
            return None, 'few'
        geometry = polygon_geometry(vertices)
        if not valid_area_polygon(geometry):
            return None, 'invalid'
        return geometry, 'ok'

    def refresh_area_draft(self):
        if not self.area_active or self.route is None or self.area_target is None:
            return
        geometry, state = self.draft_polygon()
        if state == 'ok':
            measured = area_measure(geometry, self.route.crs)
            tip = format_area(measured[0], measured[1]) if measured else '—'
            self.draft_area_text = tip
        elif state == 'invalid':
            tip = text('Boundary crosses itself', '边界不能自相交')
            self.draft_area_text = tip
        else:
            tip = text(
                f'Boundary vertices: {len(self.area_vertices)}',
                f'已添加边界点：{len(self.area_vertices)}',
            )
            self.draft_area_text = '—'
        self.overlay.show_area_draft(self.route, self.area_vertices, self.area_cursor, tip)
        self.panel.caption.setText(text('Draft stay area', '草稿可逗留面积'))
        self.panel.value.setText(self.draft_area_text)
        self.panel.hint.setText(self.area_hint())

    def add_area_vertex(self, position):
        if not self.area_active or self.route is None or self.area_target is None:
            return
        try:
            vertex = QgsPointXY(self.area_point(position))
        except QgsCsException:
            return
        transform = self.route.transform(self.canvas)
        pixel_tolerance = self.canvas.mapUnitsPerPixel()
        if self.area_vertices:
            last = transform.transform(self.area_vertices[-1])
            if last.distance(position) <= 3 * pixel_tolerance:
                return
        if len(self.area_vertices) >= 3:
            first = transform.transform(self.area_vertices[0])
            if first.distance(position) <= 12 * pixel_tolerance:
                self.finish_area()
                return
        self.area_vertices.append(vertex)
        self.area_cursor = vertex
        self.refresh_area_draft()

    def undo_area_vertex(self):
        if not self.area_active or self.area_target is None:
            return
        if self.area_vertices:
            self.area_vertices.pop()
        self.refresh_area_draft()

    def finish_area(self):
        if not self.area_active or self.route is None or self.area_target is None:
            return
        target = self.area_target
        number = target + 1
        if len(self.area_vertices) < 3:
            self.panel.hint.setText(text(
                'Add at least 3 boundary vertices before finishing.',
                '至少添加 3 个边界点后再完成圈画。',
            ))
            return
        geometry = polygon_geometry(self.area_vertices)
        if not valid_area_polygon(geometry):
            self.refresh_area_draft()
            self.panel.hint.setText(text(
                'The outline crosses itself. Undo a vertex or keep drawing.',
                '边界发生自相交，请退格撤回一点或继续调整。',
            ))
            return
        measured = area_measure(geometry, self.route.crs)
        areas = list(self.areas) + [None] * max(0, len(self.points) - len(self.areas))
        areas[target] = QgsGeometry(geometry)
        self.drop_area_draft()
        self.restore_previous_tool()
        self.change(self.points, tuple(areas))
        if target < self.panel.table.rowCount():
            self.panel.table.selectRow(target)
        if measured is not None:
            summary = format_area(measured[0], measured[1])
            self.panel.hint.setText(text(
                f'Point {number} · Stay area {summary}',
                f'第 {number} 点 · 可逗留面积 {summary}',
            ))

    def clear_selected_area(self):
        row = self.panel.table.currentRow()
        if row < 0 or row >= len(self.points) or row >= len(self.areas) or self.areas[row] is None:
            return
        if self.area_active:
            self.cancel_area()
        areas = list(self.areas)
        areas[row] = None
        self.change(self.points, tuple(areas))
        self.panel.hint.setText(text(
            'Stay area cleared. Click Undo to restore.',
            '已清除可逗留范围，可点击“撤销”恢复。',
        ))

    def tool_changed(self, current, old=None):
        if self.tool in (current, old):
            self.moving = None
            self.end_preview()
        if self.area_tool in (current, old):
            if old is self.area_tool and current is not self.area_tool:
                self.drop_area_draft()
            self.end_preview()
            self.redraw()

    def cancel(self):
        if self.moving is None:
            self.pause()
        else:
            self.moving = None
            self.end_preview()

    def selection_changed(self):
        row = self.panel.table.currentRow()
        selected = row >= 0 and row < len(self.points)
        self.panel.move_point.setEnabled(selected)
        self.panel.remove.setEnabled(selected)
        self.panel.area_button.setEnabled(selected and self.route is not None)
        self.panel.area_clear.setEnabled(selected and row < len(self.areas) and self.areas[row] is not None)
        drawing = self.area_active and self.area_target == row
        self.panel.area_button.setText(text('Cancel outline', '取消圈画') if drawing else text('Draw stay area', '圈画可逗留范围'))
        if selected and self.route:
            area = self.areas[row] if row < len(self.areas) else None
            measured = area_measure(area, self.route.crs) if area is not None else None
            if measured is not None:
                self.panel.area_label.setText(text(
                    f'Point {row + 1} · Stay area {format_area(measured[0], measured[1])}',
                    f'第 {row + 1} 点 · 可逗留面积 {format_area(measured[0], measured[1])}',
                ))
            else:
                self.panel.area_label.setText(text(
                    f'Point {row + 1} · No stay area yet',
                    f'第 {row + 1} 点 · 暂无可逗留面积',
                ))
        else:
            self.panel.area_label.setText(text(
                'Select a point to outline and measure its stay area.',
                '选中休息点后，可圈画并自动计算可逗留面积。',
            ))
        if self.moving is not None and self.moving != row:
            self.cancel()
        if self.area_active and self.area_target is not None and self.area_target != row:
            self.cancel_area()
            return
        self.redraw()

    def redraw(self):
        if self.panel.isVisible():
            try:
                self.overlay.draw(self.route, self.points, self.panel.table.currentRow(), self.areas, self.area_target)
                if self.area_active and self.area_target is not None:
                    self.refresh_area_draft()
            except QgsCsException:
                self.overlay.draw(None, (), -1)
                self.panel.hint.setText(text('Check the project and route CRS.', '坐标转换失败，请检查项目和路线坐标系。'))

    def update_panel(self):
        panel = self.panel
        selected_row = panel.table.currentRow()
        area_labels = ['—'] * len(self.points)
        if self.route:
            for index, area in enumerate(self.areas):
                if index >= len(self.points):
                    break
                if area is None:
                    continue
                measured = area_measure(area, self.route.crs)
                if measured is not None:
                    area_labels[index] = format_area(measured[0], measured[1])
        panel.table.blockSignals(True)
        panel.show_points(
            self.points, self.route.unit if self.route else text('m', '米'),
            area_labels, selected_row, has_route=self.route is not None,
        )
        panel.table.blockSignals(False)
        panel.set_plan_status(
            self.loaded_source.name if self.loaded_source else None,
            self.route.name if self.route else None,
            modified=self.is_dirty() if self.loaded_source else False,
        )
        panel.plan_label.setToolTip(str(self.loaded_source) if self.loaded_source else '')
        panel.routes.setEnabled(not self.points)
        panel.features.setEnabled(not self.points)
        panel.toggle.setEnabled(bool(self.route))
        panel.zoom.setEnabled(bool(self.route))
        panel.save.setEnabled(len(self.points) >= 2)
        panel.export.setEnabled(bool(self.points or self.last_saved))
        panel.export.setText(text('Export last', '导出上轮图纸') if not self.points and self.last_saved else text('Export sheet', '导出图纸'))
        panel.discard.setVisible(self.loaded_source is not None)
        panel.discard.setEnabled(self.loaded_source is not None and self.is_dirty())
        panel.undo.setEnabled(bool(self.history))
        panel.redo.setEnabled(bool(self.future))
        panel.clear.setEnabled(bool(self.points))
        self.selection_changed()
        self.end_preview()

    def end_preview(self):
        self.overlay.hide_preview()
        panel = self.panel
        count = len(self.points)
        if self.area_active:
            panel.toggle.setText(text('Cancel outline', '取消圈画'))
            panel.caption.setText(text('Draft stay area', '草稿可逗留面积'))
            panel.value.setText(self.draft_area_text or '—')
            panel.hint.setText(self.area_hint())
            return
        idle = text('Resume', '继续布点') if count else text('Start placing points', '开始布点')
        panel.toggle.setText(text('Pause', '暂停布点') if self.active else idle)
        if self.route and count >= 2:
            panel.caption.setText(text(f'Point {count - 1} → {count}', f'第 {count - 1} 点 → 第 {count} 点'))
            panel.value.setText(f'{abs(self.points[-1] - self.points[-2]):.2f} {self.route.unit}')
        else:
            panel.caption.setText(text('Previous gap', '距上一点') if count else text('Route length', '路线全长'))
            panel.value.setText(f'{self.route.line.length():.2f} {self.route.unit}' if self.route and not count else '—')
        if not self.route:
            if not panel.routes.count():
                hint = text('Load a route layer in QGIS, or open a saved plan.', '请加载路线图层，或打开已保存方案。')
            elif panel.routes.currentIndex() < 0:
                hint = text('Choose a route layer.', '请选择要布点的路线图层。')
            elif panel.features.count():
                hint = text('Choose a route from the list.', '图层包含多条路线，请从下拉列表中选择。')
            else:
                hint = text('Choose a continuous line with a valid CRS.', '请选择有效的连续折线，检查图层坐标系。')
        elif self.active:
            hint = self.placement_hint()
        elif count:
            hint = text('Paused. Edit points or click Resume.', '已暂停。可编辑点位，或点击“继续布点”。')
        else:
            hint = text('Click Start, then click on the route.', '点击“开始布点”，然后在路线上单击。')
        panel.hint.setText(hint)

    def placement_hint(self):
        if self.moving is not None:
            return text(f'Move point {self.moving + 1} · Right-click to cancel', f'单击新位置移动第 {self.moving + 1} 点，右键取消。')
        return text(f'Place point {len(self.points) + 1} · Right-click to pause', f'左键放置第 {len(self.points) + 1} 点 · 右键暂停')

    def snap(self, position):
        try:
            return self.route.snap(self.canvas, position, self.panel.tolerance.value())
        except QgsCsException:
            return None

    def hover(self, position):
        measure = self.snap(position)
        if measure is None:
            self.end_preview()
            return
        index = len(self.points) if self.moving is None else self.moving
        self.panel.hint.setText(self.placement_hint())
        neighbors = []
        if index:
            neighbors.append(self.points[index - 1])
        if index + 1 < len(self.points):
            neighbors.append(self.points[index + 1])
        distances = [f'{abs(measure - other):.2f} {self.route.unit}' for other in neighbors]
        if distances:
            self.panel.caption.setText(text('From previous point', '距上一点') if index else text('To next point', '距下一点'))
            self.panel.value.setText(distances[0])
            readout = '  /  '.join(distances)
        else:
            readout = text('Chainage', '里程') + f' {measure:.2f} {self.route.unit}'
        self.overlay.show_preview(self.route, measure, neighbors, f'#{index + 1}   {readout}')

    def place(self, position):
        measure = self.snap(position)
        if measure is None:
            self.end_preview()
            self.panel.hint.setText(text('Click when the orange snap marker appears.', '请靠近路线，看到橙色吸附点后再单击。'))
            return
        if any(abs(measure - other) <= 1e-9 for other in self.points):
            self.panel.hint.setText(text('Point already placed here. Choose another spot.', '该位置已有休息点，请换一个位置。'))
            return
        points = list(self.points)
        areas = list(self.areas) + [None] * max(0, len(self.points) - len(self.areas))
        index = self.moving
        if index is None:
            points.append(measure)
            areas.append(None)
        else:
            previous = points[index]
            points[index] = measure
            if index < len(areas) and areas[index] is not None:
                start = self.route.point(previous)
                end = self.route.point(measure)
                areas[index] = translate_area(areas[index], QgsPointXY(end.x() - start.x(), end.y() - start.y()))
        self.change(tuple(points), tuple(areas))
        if index is not None:
            self.panel.table.selectRow(index)
        else:
            self.panel.table.selectRow(len(self.points) - 1)

    def change(self, points, areas=None):
        points = tuple(points)
        if areas is None:
            areas = tuple(self.areas) + (None,) * max(0, len(points) - len(self.areas))
        areas = tuple(areas) + (None,) * max(0, len(points) - len(areas))
        areas = areas[:len(points)]
        self.history.append((self.points, clone_areas(self.areas)))
        self.future.clear()
        self.points = points
        self.areas = areas
        self.moving = None
        self.update_panel()
        if not points:
            self.schedule()

    def move_selected(self):
        if self.area_active:
            self.cancel_area()
        if not self.active:
            self.toggle()
        self.moving = self.panel.table.currentRow()
        self.end_preview()
        self.canvas.setFocus()

    def delete_selected(self):
        if self.area_active:
            self.cancel_area()
        index = self.panel.table.currentRow()
        self.change(self.points[:index] + self.points[index + 1:], self.areas[:index] + self.areas[index + 1:])

    def clear(self):
        if self.area_active:
            self.cancel_area()
        self.change((), ())
        if self.stale():
            self.list_layers()
            return
        self.panel.hint.setText(text('Cleared. Click Undo to restore.', '本轮已清空，可点击“撤销”恢复。'))

    def undo(self):
        if self.history:
            if self.area_active:
                self.cancel_area()
            self.moving = None
            self.future.append((self.points, clone_areas(self.areas)))
            self.points, self.areas = self.history.pop()
            self.update_panel()
            if not self.points:
                self.schedule()

    def redo(self):
        if self.future:
            if self.area_active:
                self.cancel_area()
            self.moving = None
            self.history.append((self.points, clone_areas(self.areas)))
            self.points, self.areas = self.future.pop()
            self.update_panel()

    def reset(self):
        if self.area_active or self.area_target is not None:
            self.cancel_area()
        self.points = ()
        self.areas = ()
        self.moving = None
        self.history.clear()
        self.future.clear()
        self.update_panel()

    def suggested_path(self, route, suffix, extension):
        folder = self.folder or Path(self.project.homePath() or Path.home())
        name = ''.join(char if char not in '<>:"/\\|?*' else '_' for char in route.name)
        path = folder / f'{name}_{suffix}.{extension}'
        number = 2
        while path.exists():
            path = folder / f'{name}_{suffix}_{number}.{extension}'
            number += 1
        return path

    def export(self):
        self.end_preview()
        if self.area_active:
            self.cancel_area()
        route, points, areas = (self.route, self.points, self.areas) if self.points else self.last_saved
        default = self.suggested_path(route, text('RestPoints', '休息点布置图'), 'pdf')
        filename, selected = QFileDialog.getSaveFileName(
            self.panel, text('Export A3 sheet', '导出 A3 横版图纸') + f' · {route.name} · {len(points)}', str(default),
            'PDF (*.pdf);;PNG (*.png)', options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not filename:
            return
        path = Path(filename)
        extension = '.png' if selected.startswith('PNG') else '.pdf'
        if path.suffix.lower() not in ('.pdf', '.png'):
            path = Path(filename + extension)
        elif path == default and extension == '.png':
            path = path.with_suffix(extension)
        self.panel.export.setEnabled(False)
        self.panel.hint.setText(text('Rendering A3 sheet…', '正在绘制 A3 图纸…'))
        self.panel.hint.repaint()
        try:
            pages = export_sheets(path, self.canvas, route, points, areas)
        except (OSError, ValueError, RuntimeError, QgsCsException) as error:
            self.end_preview()
            QMessageBox.warning(self.panel, text('Export failed', '图纸导出失败'), str(error))
            return
        finally:
            self.panel.export.setEnabled(True)
        self.folder = path.parent
        self.panel.hint.setText(text(f'Pages exported: {pages}', f'已导出 {pages} 页') + f' · {path.name}')
        self.panel.hint.setToolTip(str(path))

    def save(self):
        if self.area_active:
            self.cancel_area()
        self.end_preview()
        path = self.suggested_path(self.route, text('Stops', '休息点'), 'gpkg')
        filename, _ = QFileDialog.getSaveFileName(
            self.panel, text('Save to a new file', '另存为新文件'), str(path), 'GeoPackage (*.gpkg)',
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not filename:
            return
        path = Path(filename if filename.lower().endswith('.gpkg') else filename + '.gpkg')
        try:
            save_package(path, self.route, self.points, self.areas)
        except (ValueError, OSError, RuntimeError) as error:
            QMessageBox.warning(self.panel, text('Save failed. Draft retained.', '保存遇到问题，布点已保留'), str(error))
            return
        self.folder = path.parent
        count = len(self.points)
        area_count = sum(area is not None for area in self.areas)
        self.last_saved = (self.route, self.points, clone_areas(self.areas))
        old_layer_id = self.loaded_layer_id
        self.loaded_layer_id = None
        self.loaded_source = None
        self.loaded_baseline = None
        if old_layer_id and old_layer_id in self.owned_layers:
            self.owned_layers.discard(old_layer_id)
        if old_layer_id and self.project.mapLayer(old_layer_id) is not None:
            self.route = None
            self.project.removeMapLayer(old_layer_id)
        self.refresh.stop()
        self.reset()
        self.list_layers()
        self.panel.hint.setText(text(
            f'Saved {count} points, {count - 1} segments, {area_count} stay areas and the route line. Use Open saved plan to revise it.',
            f'已保存 {count} 个点、{count - 1} 段、{area_count} 个可逗留范围及游线。如需修改，可点“打开已保存方案”。',
        ))
        self.panel.hint.setToolTip(str(path))
