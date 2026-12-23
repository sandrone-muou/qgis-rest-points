import math
import os

from qgis.PyQt.QtCore import QMetaType, Qt
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import (
    QAction,
    QComboBox,
    QDockWidget,
    QFileDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from qgis.core import (
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureRequest,
    QgsField,
    QgsGeometry,
    QgsLineSymbol,
    QgsLineString,
    QgsMarkerSymbol,
    QgsPointXY,
    QgsProject,
    QgsSingleSymbolRenderer,
    QgsUnitTypes,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.gui import QgsMapTool, QgsRubberBand


class RestPointDistancePlugin:
    def __init__(self, iface):
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.action = None
        self.dock = None
        self.map_tool = None
        self.original_map_tool = None
        self.route_layer = None
        self.route_feature_id = None
        self.route_geometry = None
        self.route_line = None
        self.route_crs = None
        self.route_transform = None
        self.distance_unit = None
        self.distance_unit_name = None
        self.snap_tolerance_pixels = 10
        self.placed_points = []
        self.point_band = None
        self.segment_bands = []
        self.preview_point_band = None
        self.preview_segment_band = None
        self.preview_distance = None

    def initGui(self):
        self.action = QAction('休息点沿线测距', self.iface.mainWindow())
        self.action.triggered.connect(self.open_dock)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu('休息点沿线测距', self.action)
        self._build_dock()

    def unload(self):
        self._stop_map_tool()
        self._clear_bands()
        if self.dock is not None:
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
        if self.action is not None:
            self.iface.removeToolBarIcon(self.action)
            self.iface.removePluginMenu('休息点沿线测距', self.action)
            self.action.deleteLater()
            self.action = None

    def _build_dock(self):
        self.dock = QDockWidget('休息点沿线测距', self.iface.mainWindow())
        self.dock.setObjectName('RestPointDistanceDock')
        panel = QWidget(self.dock)
        layout = QVBoxLayout(panel)

        layout.addWidget(QLabel('路线要素'))
        self.route_combo = QComboBox(panel)
        layout.addWidget(self.route_combo)

        self.refresh_button = QPushButton('刷新路线列表', panel)
        self.refresh_button.clicked.connect(self.refresh_routes)
        layout.addWidget(self.refresh_button)

        self.tolerance_label = QLabel('吸附容差（像素）', panel)
        layout.addWidget(self.tolerance_label)
        self.tolerance_spin = QSpinBox(panel)
        self.tolerance_spin.setRange(1, 100)
        self.tolerance_spin.setValue(10)
        self.tolerance_spin.setSuffix(' px')
        self.tolerance_spin.valueChanged.connect(self._set_tolerance)
        layout.addWidget(self.tolerance_spin)

        self.start_button = QPushButton('开始布置休息点', panel)
        self.start_button.clicked.connect(self.start_placement)
        layout.addWidget(self.start_button)

        self.reset_button = QPushButton('清除并重新布置', panel)
        self.reset_button.clicked.connect(self.reset_placement)
        self.reset_button.setEnabled(False)
        layout.addWidget(self.reset_button)

        self.undo_button = QPushButton('撤销上一个选点', panel)
        self.undo_button.clicked.connect(self.undo_last_point)
        self.undo_button.setEnabled(False)
        layout.addWidget(self.undo_button)

        self.distance_label = QLabel('沿线距离：等待布置', panel)
        self.distance_label.setWordWrap(True)
        layout.addWidget(self.distance_label)

        self.status_label = QLabel('选择路线后开始点选。', panel)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.save_button = QPushButton('保存 GeoPackage 成果', panel)
        self.save_button.clicked.connect(self.save_result)
        self.save_button.setEnabled(False)
        layout.addWidget(self.save_button)

        panel.setLayout(layout)
        self.dock.setWidget(panel)
        self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
        self.refresh_routes()

    def open_dock(self):
        self.dock.show()
        self.dock.raise_()
        self.refresh_routes()

    def refresh_routes(self):
        previous = self.route_combo.currentData()
        self.route_combo.clear()
        candidates = self._route_candidates()
        for layer, feature in candidates:
            label = '{} · 要素 {}'.format(layer.name(), feature.id())
            self.route_combo.addItem(label, '{}|{}'.format(layer.id(), feature.id()))

        if previous is not None:
            index = self.route_combo.findData(previous)
            if index >= 0:
                self.route_combo.setCurrentIndex(index)

        self.start_button.setEnabled(bool(candidates))
        if not candidates:
            self.status_label.setText('项目中没有可用的单要素连续线。请加载路线图层后刷新。')
        elif len(candidates) == 1:
            self.status_label.setText('已自动识别唯一路线。')
            self.route_combo.setCurrentIndex(0)
        else:
            if previous is None or self.route_combo.findData(previous) < 0:
                self.route_combo.setCurrentIndex(-1)
            self.status_label.setText('发现多条路线，请从列表中选择一条。')

    def _route_candidates(self):
        candidates = []
        for layer in QgsProject.instance().mapLayers().values():
            if not isinstance(layer, QgsVectorLayer) or not layer.isValid():
                continue
            if QgsWkbTypes.geometryType(layer.wkbType()) != QgsWkbTypes.GeometryType.LineGeometry:
                continue
            for feature in layer.getFeatures():
                geometry = feature.geometry()
                if geometry.isNull() or geometry.isEmpty() or geometry.length() <= 0:
                    continue
                if geometry.isMultipart() and len(geometry.asMultiPolyline()) != 1:
                    continue
                if not geometry.isMultipart() and not geometry.asPolyline():
                    continue
                candidates.append((layer, feature))
        return candidates

    def _set_tolerance(self, value):
        self.snap_tolerance_pixels = value

    @staticmethod
    def _distance_unit_name(unit):
        names = {
            QgsUnitTypes.DistanceMeters: '米',
            QgsUnitTypes.DistanceKilometers: '千米',
            QgsUnitTypes.DistanceFeet: '英尺',
            QgsUnitTypes.DistanceNauticalMiles: '海里',
            QgsUnitTypes.DistanceYards: '码',
            QgsUnitTypes.DistanceMiles: '英里',
            QgsUnitTypes.DistanceDegrees: '度',
            QgsUnitTypes.DistanceCentimeters: '厘米',
            QgsUnitTypes.DistanceMillimeters: '毫米',
        }
        return names.get(unit, QgsUnitTypes.toAbbreviatedString(unit))

    def start_placement(self):
        selected = self.route_combo.currentData()
        if selected is None:
            QMessageBox.information(self.dock, '没有可用路线', '请先选择一条路线要素。')
            return

        layer_id, feature_id_text = str(selected).rsplit('|', 1)
        feature_id = int(feature_id_text)
        layer = QgsProject.instance().mapLayer(layer_id)
        request = QgsFeatureRequest().setFilterFid(feature_id)
        feature = next(layer.getFeatures(request), None) if layer else None
        if layer is None or feature is None:
            QMessageBox.warning(self.dock, '路线已变化', '所选路线已从项目移除，请刷新路线列表。')
            self.refresh_routes()
            return

        self.route_layer = layer
        self.route_feature_id = feature_id
        self.route_geometry = QgsGeometry(feature.geometry())
        self.route_crs = layer.crs()
        if self.route_geometry.isMultipart():
            self.route_line = self.route_geometry.constGet().geometryN(0).clone()
            route_vertices = self.route_geometry.asMultiPolyline()[0]
        else:
            self.route_line = self.route_geometry.constGet().clone()
            route_vertices = self.route_geometry.asPolyline()
        if not isinstance(self.route_line, QgsLineString) or len(route_vertices) < 2:
            QMessageBox.warning(self.dock, '路线类型不支持', '请选择由至少两个顶点组成的连续折线。')
            return

        self.distance_unit = self.route_crs.mapUnits()
        self.distance_unit_name = self._distance_unit_name(self.distance_unit)
        canvas_crs = self.canvas.mapSettings().destinationCrs()
        self.route_transform = QgsCoordinateTransform(canvas_crs, self.route_crs, QgsProject.instance())
        self._stop_map_tool()
        self.reset_placement()
        self.original_map_tool = self.canvas.mapTool()
        self.map_tool = RestPointMapTool(self.canvas, self)
        self.canvas.setMapTool(self.map_tool)
        self.status_label.setText('请在地图上点选第一个休息点。')

    def _snap_canvas_point(self, canvas_point):
        route_point = self.route_transform.transform(canvas_point)
        squared_distance, snapped_point, _, _ = self.route_geometry.closestSegmentWithContext(route_point)
        if squared_distance < 0:
            return None

        canvas_snap = self.route_transform.transform(snapped_point, QgsCoordinateTransform.TransformDirection.Reverse)
        pixel_point = self.canvas.getCoordinateTransform().transform(canvas_point)
        pixel_snap = self.canvas.getCoordinateTransform().transform(canvas_snap)
        pixel_distance = math.hypot(pixel_point.x() - pixel_snap.x(), pixel_point.y() - pixel_snap.y())
        if pixel_distance > self.snap_tolerance_pixels:
            return None

        chainage = self.route_geometry.lineLocatePoint(QgsGeometry.fromPointXY(snapped_point))
        if chainage < 0:
            return None
        return snapped_point, chainage

    def handle_canvas_click(self, canvas_point):
        try:
            snapped = self._snap_canvas_point(canvas_point)
            if snapped is None:
                self.status_label.setText('点击位置超出吸附范围，请靠近路线后重试。')
                return
            snapped_point, chainage = snapped
            self.placed_points.append((snapped_point, chainage))
            self._clear_preview()
            self._update_bands()
            self.undo_button.setEnabled(True)
            if len(self.placed_points) == 1:
                self.distance_label.setText('沿线距离：等待第二个休息点')
                self.status_label.setText('第一个点已确定。移动光标可预览第二点距离，点击确认。')
            else:
                distance = abs(self.placed_points[-1][1] - self.placed_points[-2][1])
                self.distance_label.setText('第 {} 段沿线距离：{:.2f} {}'.format(
                    len(self.placed_points) - 1, distance, self.distance_unit_name,
                ))
                self.status_label.setText('已布置 {} 个休息点。继续点击可增加点位，或保存成果。'.format(
                    len(self.placed_points),
                ))
                self.save_button.setEnabled(True)
                self.reset_button.setEnabled(True)
        except Exception as error:
            self.status_label.setText('点位处理失败：{}'.format(error))

    def handle_canvas_move(self, canvas_point):
        if not self.placed_points:
            self._clear_preview()
            return
        try:
            snapped = self._snap_canvas_point(canvas_point)
            if snapped is None:
                self._clear_preview()
                self.distance_label.setText('沿线距离：光标超出吸附范围')
                return
            self._show_preview(snapped[0], snapped[1])
        except Exception as error:
            self._clear_preview()
            self.status_label.setText('预览计算失败：{}'.format(error))

    def _show_preview(self, route_point, chainage):
        self._clear_preview()
        _, first_chainage = self.placed_points[-1]
        distance = abs(chainage - first_chainage)
        segment = self.route_line.curveSubstring(min(first_chainage, chainage), max(first_chainage, chainage))
        segment_geometry = QgsGeometry(segment)
        segment_geometry.transform(QgsCoordinateTransform(
            self.route_crs,
            self.canvas.mapSettings().destinationCrs(),
            QgsProject.instance(),
        ))
        self.preview_segment_band = QgsRubberBand(self.canvas, QgsWkbTypes.GeometryType.LineGeometry)
        self.preview_segment_band.setColor(QColor('#1769aa'))
        self.preview_segment_band.setWidth(3)
        self.preview_segment_band.setToGeometry(segment_geometry, None)
        self.preview_segment_band.show()

        self.preview_point_band = QgsRubberBand(self.canvas, QgsWkbTypes.GeometryType.PointGeometry)
        self.preview_point_band.setColor(QColor('#1769aa'))
        self.preview_point_band.setIcon(QgsRubberBand.IconType.ICON_CIRCLE)
        self.preview_point_band.setIconSize(12)
        self.preview_point_band.setWidth(2)
        canvas_point = self.route_transform.transform(route_point, QgsCoordinateTransform.TransformDirection.Reverse)
        self.preview_point_band.addPoint(canvas_point)
        self.preview_point_band.show()

        self.preview_distance = distance
        self.distance_label.setText('沿线距离（光标预览）：{:.2f} {}'.format(distance, self.distance_unit_name))
        self.status_label.setText('移动光标调整第二点位置，单击地图确认。')

    def _update_bands(self):
        self._clear_bands()
        for previous, current in zip(self.placed_points, self.placed_points[1:]):
            first_measure = previous[1]
            second_measure = current[1]
            segment = self.route_line.curveSubstring(min(first_measure, second_measure), max(first_measure, second_measure))
            segment_band = QgsRubberBand(self.canvas, QgsWkbTypes.GeometryType.LineGeometry)
            segment_band.setColor(QColor('#1769aa'))
            segment_band.setWidth(3)
            segment_geometry = QgsGeometry(segment)
            segment_geometry.transform(QgsCoordinateTransform(self.route_crs, self.canvas.mapSettings().destinationCrs(), QgsProject.instance()))
            segment_band.setToGeometry(segment_geometry, None)
            segment_band.show()
            self.segment_bands.append(segment_band)

        self.point_band = QgsRubberBand(self.canvas, QgsWkbTypes.GeometryType.PointGeometry)
        self.point_band.setColor(QColor('#d73027'))
        self.point_band.setIcon(QgsRubberBand.IconType.ICON_CIRCLE)
        self.point_band.setIconSize(12)
        self.point_band.setWidth(2)
        for route_point, _ in self.placed_points:
            canvas_point = self.route_transform.transform(route_point, QgsCoordinateTransform.TransformDirection.Reverse)
            self.point_band.addPoint(canvas_point, False)
        self.point_band.show()

    def reset_placement(self):
        self.placed_points = []
        self._clear_bands()
        self._clear_preview()
        self.distance_label.setText('沿线距离：等待布置')
        self.save_button.setEnabled(False)
        self.reset_button.setEnabled(False)
        self.undo_button.setEnabled(False)
        if self.map_tool is not None and self.canvas.mapTool() is self.map_tool:
            self.status_label.setText('请在地图上点选第一个休息点。')

    def undo_last_point(self):
        if not self.placed_points:
            return
        self.placed_points.pop()
        self._clear_preview()
        self._update_bands()
        self.save_button.setEnabled(False)
        self.reset_button.setEnabled(bool(self.placed_points))
        self.undo_button.setEnabled(bool(self.placed_points))
        if self.placed_points:
            self.distance_label.setText('沿线距离：等待第二个休息点')
            self.status_label.setText('已撤销第二点。移动光标预览距离，单击确认。')
        else:
            self.distance_label.setText('沿线距离：等待布置')
            self.reset_button.setEnabled(False)
            self.status_label.setText('已撤销第一个点，请重新点选。')

    def _clear_preview(self):
        if self.preview_point_band is not None:
            self.preview_point_band.reset(QgsWkbTypes.GeometryType.PointGeometry)
            self.preview_point_band = None
        if self.preview_segment_band is not None:
            self.preview_segment_band.reset(QgsWkbTypes.GeometryType.LineGeometry)
            self.preview_segment_band = None
        self.preview_distance = None

    def _clear_bands(self):
        if self.point_band is not None:
            self.point_band.reset(QgsWkbTypes.GeometryType.PointGeometry)
            self.point_band = None
        for segment_band in self.segment_bands:
            segment_band.reset(QgsWkbTypes.GeometryType.LineGeometry)
        self.segment_bands = []
        self._clear_preview()

    def _stop_map_tool(self):
        if self.map_tool is not None and self.canvas.mapTool() is self.map_tool:
            if self.original_map_tool is not None:
                self.canvas.setMapTool(self.original_map_tool)
            else:
                self.canvas.unsetMapTool(self.map_tool)
        self.map_tool = None
        self.original_map_tool = None

    def save_result(self):
        if len(self.placed_points) < 2:
            return
        default_name = '休息点沿线距离.gpkg'
        path, _ = QFileDialog.getSaveFileName(self.dock, '保存休息点成果', default_name, 'GeoPackage (*.gpkg)')
        if not path:
            return
        if not path.lower().endswith('.gpkg'):
            path += '.gpkg'
        if os.path.exists(path):
            answer = QMessageBox.question(self.dock, '覆盖文件', '文件已存在，是否覆盖？')
            if answer != QMessageBox.StandardButton.Yes:
                return
            try:
                os.remove(path)
            except OSError as error:
                QMessageBox.critical(self.dock, '无法覆盖文件', str(error))
                return

        point_layer, segment_layer, distance = self._create_output_layers()
        result = self._write_layer(point_layer, path, 'rest_points', overwrite_file=True)
        if result[0] != QgsVectorFileWriter.WriterError.NoError:
            QMessageBox.critical(self.dock, '保存失败', result[1])
            return
        result = self._write_layer(segment_layer, path, 'route_segment', overwrite_file=False)
        if result[0] != QgsVectorFileWriter.WriterError.NoError:
            QMessageBox.critical(self.dock, '保存失败', result[1])
            return

        saved_points = QgsVectorLayer('{}|layername=rest_points'.format(path), '休息点', 'ogr')
        saved_segment = QgsVectorLayer('{}|layername=route_segment'.format(path), '两点间路线片段', 'ogr')
        if not saved_points.isValid() or not saved_segment.isValid():
            QMessageBox.critical(self.dock, '加载失败', '文件已写出，但 QGIS 无法重新加载其中的图层。')
            return
        saved_points.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple({
            'name': 'circle', 'color': '215,48,39,255', 'outline_color': '255,255,255,255',
            'outline_width': '0.4', 'size': '3',
        })))
        saved_segment.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple({
            'line_color': '23,105,170,255', 'line_width': '0.8',
        })))
        QgsProject.instance().addMapLayer(saved_segment)
        QgsProject.instance().addMapLayer(saved_points)
        point_count = len(self.placed_points)
        segment_count = point_count - 1
        self.reset_placement()
        self.distance_label.setText('成果已保存，临时标记已清除')
        self.status_label.setText('已保存并加载成果：{}。可直接开始新一轮布点。'.format(path))
        QMessageBox.information(self.dock, '保存完成', '共保存 {} 个休息点、{} 段路线片段\n相邻点位距离合计 {:.2f} {}。'.format(
            point_count, segment_count, distance, self.distance_unit_name,
        ))

    def _create_output_layers(self):
        point_layer = QgsVectorLayer('Point?crs={}'.format(self.route_crs.authid()), 'rest_points', 'memory')
        point_provider = point_layer.dataProvider()
        point_provider.addAttributes([
            QgsField('point_no', QMetaType.Type.Int),
            QgsField('chainage', QMetaType.Type.Double),
            QgsField('distance_from_prev', QMetaType.Type.Double),
            QgsField('unit', QMetaType.Type.QString),
            QgsField('route_layer', QMetaType.Type.QString),
            QgsField('route_fid', QMetaType.Type.LongLong),
        ])
        point_layer.updateFields()
        distances = [
            abs(current[1] - previous[1])
            for previous, current in zip(self.placed_points, self.placed_points[1:])
        ]
        distance = sum(distances)
        point_features = []
        for index, (point, chainage) in enumerate(self.placed_points, start=1):
            feature = QgsFeature(point_layer.fields())
            feature.setGeometry(QgsGeometry.fromPointXY(point))
            distance_from_previous = distances[index - 2] if index > 1 else None
            feature.setAttributes([
                index, chainage, distance_from_previous, self.distance_unit_name,
                self.route_layer.name(), self.route_feature_id,
            ])
            point_features.append(feature)
        point_provider.addFeatures(point_features)
        point_layer.updateExtents()
        point_layer.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple({
            'name': 'circle', 'color': '215,48,39,255', 'outline_color': '255,255,255,255',
            'outline_width': '0.4', 'size': '3',
        })))

        segment_layer = QgsVectorLayer('LineString?crs={}'.format(self.route_crs.authid()), 'route_segment', 'memory')
        segment_provider = segment_layer.dataProvider()
        segment_provider.addAttributes([
            QgsField('segment_no', QMetaType.Type.Int),
            QgsField('from_point', QMetaType.Type.Int),
            QgsField('to_point', QMetaType.Type.Int),
            QgsField('distance', QMetaType.Type.Double),
            QgsField('unit', QMetaType.Type.QString),
            QgsField('route_layer', QMetaType.Type.QString),
            QgsField('route_fid', QMetaType.Type.LongLong),
            QgsField('from_chain', QMetaType.Type.Double),
            QgsField('to_chain', QMetaType.Type.Double),
        ])
        segment_layer.updateFields()
        segment_features = []
        for segment_number, (previous, current) in enumerate(
            zip(self.placed_points, self.placed_points[1:]), start=1,
        ):
            from_chain = previous[1]
            to_chain = current[1]
            segment = self.route_line.curveSubstring(min(from_chain, to_chain), max(from_chain, to_chain))
            feature = QgsFeature(segment_layer.fields())
            feature.setGeometry(QgsGeometry(segment))
            feature.setAttributes([
                segment_number,
                segment_number,
                segment_number + 1,
                abs(to_chain - from_chain),
                self.distance_unit_name,
                self.route_layer.name(),
                self.route_feature_id,
                from_chain,
                to_chain,
            ])
            segment_features.append(feature)
        segment_provider.addFeatures(segment_features)
        segment_layer.updateExtents()
        return point_layer, segment_layer, distance

    @staticmethod
    def _write_layer(layer, path, layer_name, overwrite_file):
        options = QgsVectorFileWriter.SaveVectorOptions()
        options.driverName = 'GPKG'
        options.fileEncoding = 'UTF-8'
        options.layerName = layer_name
        options.actionOnExistingFile = (
            QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteFile
            if overwrite_file
            else QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
        )
        return QgsVectorFileWriter.writeAsVectorFormatV3(
            layer,
            path,
            QgsProject.instance().transformContext(),
            options,
        )


class RestPointMapTool(QgsMapTool):
    def __init__(self, canvas, plugin):
        super().__init__(canvas)
        self.plugin = plugin
        self.setCursor(Qt.CursorShape.CrossCursor)

    def canvasReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.plugin.handle_canvas_click(self.toMapCoordinates(event.pos()))

    def canvasMoveEvent(self, event):
        self.plugin.handle_canvas_move(self.toMapCoordinates(event.pos()))
