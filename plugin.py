from pathlib import Path

from qgis.PyQt import sip
from qgis.PyQt.QtCore import Qt, QEvent, QObject, QTimer
from qgis.PyQt.QtGui import QAction, QIcon
from qgis.PyQt.QtWidgets import QFileDialog, QMessageBox
from qgis.core import Qgis, QgsCsException, QgsFeatureRequest, QgsProject, QgsVectorLayer, QgsWkbTypes

from .canvas import Overlays, PlacementTool
from .drawing import export_sheets
from .language import set_language, text
from .panel import Panel
from .route import Route, distance_unit, polyline, save_package


class RestPointDistancePlugin(QObject):
    def __init__(self, iface):
        super().__init__()
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.project = QgsProject.instance()
        self.route = None
        self.points = ()
        self.history = []
        self.future = []
        self.moving = None
        self.folder = None
        self.last_saved = None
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
        panel.save.clicked.connect(self.save)
        panel.export.clicked.connect(self.export)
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
            if {'segment_no', 'from_point', 'to_point', 'from_chain', 'to_chain'}.issubset(layer.fields().names()):
                continue
            layers[layer.id()] = layer
            if layer.id() not in self.layers:
                self.watch(layer, True)
            if layer.featureCount():
                choices.addItem(layer.name(), layer.id())
        for key in self.layers.keys() - layers.keys():
            self.watch(self.layers[key], False)
        self.layers = layers
        index = choices.findData(before) if before else -1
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
        self.route = current
        self.update_panel()

    def zoom(self):
        if self.route:
            extent = self.route.line.boundingBox()
            extent.grow(max(extent.width(), extent.height()) * 0.08)
            try:
                extent = self.route.transform(self.canvas).transformBoundingBox(extent)
            except QgsCsException:
                self.panel.hint.setText(text('Check the project and route CRS.', '无法定位，请检查项目和路线坐标系。'))
                return
            self.canvas.setExtent(extent)
            self.canvas.refresh()

    def center(self, row, column):
        try:
            self.canvas.setCenter(self.route.transform(self.canvas).transform(self.route.point(self.points[row])))
        except QgsCsException:
            self.panel.hint.setText(text('Check the project and route CRS.', '无法定位，请检查项目和路线坐标系。'))
            return
        self.canvas.refresh()

    def toggle(self):
        if self.active:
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
        if self.active:
            self.canvas.unsetMapTool(self.tool)
            if self.previous and not sip.isdeleted(self.previous):
                self.canvas.setMapTool(self.previous)
        self.previous = None

    def tool_changed(self, current, old=None):
        if self.tool in (current, old):
            self.moving = None
            self.end_preview()

    def cancel(self):
        if self.moving is None:
            self.pause()
        else:
            self.moving = None
            self.end_preview()

    def selection_changed(self):
        selected = bool(self.panel.table.selectedItems())
        self.panel.move_point.setEnabled(selected)
        self.panel.remove.setEnabled(selected)
        if self.moving is not None and self.moving != self.panel.table.currentRow():
            self.cancel()
        self.redraw()

    def redraw(self):
        if self.panel.isVisible():
            try:
                self.overlay.draw(self.route, self.points, self.panel.table.currentRow())
            except QgsCsException:
                self.overlay.draw(None, (), -1)
                self.panel.hint.setText(text('Check the project and route CRS.', '坐标转换失败，请检查项目和路线坐标系。'))

    def update_panel(self):
        panel = self.panel
        panel.table.blockSignals(True)
        panel.show_points(self.points, self.route.unit if self.route else text('m', '米'))
        panel.table.blockSignals(False)
        panel.routes.setEnabled(not self.points)
        panel.features.setEnabled(not self.points)
        panel.toggle.setEnabled(bool(self.route))
        panel.zoom.setEnabled(bool(self.route))
        panel.save.setEnabled(len(self.points) >= 2)
        panel.export.setEnabled(bool(self.points or self.last_saved))
        panel.export.setText(text('Export last', '导出上轮图纸') if not self.points and self.last_saved else text('Export sheet', '导出图纸'))
        panel.undo.setEnabled(bool(self.history))
        panel.redo.setEnabled(bool(self.future))
        panel.clear.setEnabled(bool(self.points))
        self.selection_changed()
        self.end_preview()

    def end_preview(self):
        self.overlay.hide_preview()
        panel = self.panel
        count = len(self.points)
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
                hint = text('Load a route layer to start.', '请先加载路线图层。')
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
        index = self.moving
        if index is None:
            points.append(measure)
        else:
            points[index] = measure
        self.change(tuple(points))
        if index is not None:
            self.panel.table.selectRow(index)

    def change(self, points):
        self.history.append(self.points)
        self.future.clear()
        self.points = points
        self.moving = None
        self.update_panel()
        if not points:
            self.schedule()

    def move_selected(self):
        if not self.active:
            self.toggle()
        self.moving = self.panel.table.currentRow()
        self.end_preview()
        self.canvas.setFocus()

    def delete_selected(self):
        index = self.panel.table.currentRow()
        self.change(self.points[:index] + self.points[index + 1:])

    def clear(self):
        self.change(())
        if self.stale():
            self.list_layers()
            return
        self.panel.hint.setText(text('Cleared. Click Undo to restore.', '本轮已清空，可点击“撤销”恢复。'))

    def undo(self):
        if self.history:
            self.moving = None
            self.future.append(self.points)
            self.points = self.history.pop()
            self.update_panel()
            if not self.points:
                self.schedule()

    def redo(self):
        if self.future:
            self.moving = None
            self.history.append(self.points)
            self.points = self.future.pop()
            self.update_panel()

    def reset(self):
        self.points = ()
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
        route, points = (self.route, self.points) if self.points else self.last_saved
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
            pages = export_sheets(path, self.canvas, route, points)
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
            save_package(path, self.route, self.points)
        except (ValueError, OSError, RuntimeError) as error:
            QMessageBox.warning(self.panel, text('Save failed. Draft retained.', '保存遇到问题，布点已保留'), str(error))
            return
        self.folder = path.parent
        count = len(self.points)
        self.last_saved = (self.route, self.points)
        self.refresh.stop()
        self.reset()
        self.list_layers()
        self.panel.hint.setText(text(f'Saved {count} points and {count - 1} segments.', f'已保存 {count} 个点、{count - 1} 段。可开始下一轮。'))
        self.panel.hint.setToolTip(str(path))
