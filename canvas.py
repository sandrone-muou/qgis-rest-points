from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QLabel
from qgis.core import Qgis, QgsGeometry
from qgis.gui import QgsMapTool, QgsRubberBand

from .stay import area_measure, format_area, polygon_geometry


class PlacementTool(QgsMapTool):
    def __init__(self, controller):
        super().__init__(controller.canvas)
        self.controller = controller
        self.setCursor(Qt.CursorShape.CrossCursor)

    def canvasMoveEvent(self, event):
        self.controller.hover(self.toMapCoordinates(event.pos()))

    def canvasReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.controller.place(self.toMapCoordinates(event.pos()))
        elif event.button() == Qt.MouseButton.RightButton:
            self.controller.cancel()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.controller.cancel()
        elif event.key() == Qt.Key.Key_Backspace:
            self.controller.undo()
        else:
            super().keyPressEvent(event)


class StayAreaTool(QgsMapTool):
    def __init__(self, controller):
        super().__init__(controller.canvas)
        self.controller = controller
        self.setCursor(Qt.CursorShape.CrossCursor)

    def canvasMoveEvent(self, event):
        self.controller.preview_area(self.toMapCoordinates(event.pos()))

    def canvasReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.controller.add_area_vertex(self.toMapCoordinates(event.pos()))
        elif event.button() == Qt.MouseButton.RightButton:
            self.controller.finish_area()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.controller.finish_area()
        elif event.key() == Qt.Key.Key_Backspace:
            self.controller.undo_area_vertex()
        elif event.key() == Qt.Key.Key_Escape:
            self.controller.cancel_area()
        else:
            super().keyPressEvent(event)


class Overlays:
    def __init__(self, canvas):
        self.canvas = canvas
        self.viewport = canvas.viewport()
        self.labels = []
        self.tip = self.label('#123b3c')
        self.tip.setMargin(5)
        self.tip.hide()
        self.track = self.band('#73909b', 2)
        self.confirmed = self.band('#08776a', 4)
        self.preview = self.band('#ef8a20', 4)
        self.preview.setLineStyle(Qt.PenStyle.DashLine)
        self.cursor = QgsRubberBand(canvas, Qgis.GeometryType.Point)
        self.cursor.setColor(QColor('#f59928'))
        self.cursor.setIcon(QgsRubberBand.IconType.ICON_CIRCLE)
        self.cursor.setIconSize(13)
        self.cursor.setWidth(3)
        self.area_tip = self.label('#b14d18')
        self.area_tip.setMargin(5)
        self.area_tip.hide()
        self.stay_fill = self.polygon_band('#08776a', 2, QColor(8, 119, 106, 55))
        self.stay_selected = self.polygon_band('#b14d18', 3, QColor(245, 153, 40, 82))
        self.area_draft_polygon = self.polygon_band('#ef8a20', 3, QColor(245, 153, 40, 85))
        self.area_draft_line = self.band('#ef8a20', 3)
        self.area_draft_line.setLineStyle(Qt.PenStyle.DashLine)
        self.area_draft_points = QgsRubberBand(canvas, Qgis.GeometryType.Point)
        self.area_draft_points.setColor(QColor('#ef8a20'))
        self.area_draft_points.setIcon(QgsRubberBand.IconType.ICON_CIRCLE)
        self.area_draft_points.setIconSize(11)
        self.area_draft_points.setWidth(2)
        self.area_labels = []

    def label(self, color):
        label = QLabel(self.viewport)
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet(f'background: {color}; border: 2px solid white; border-radius: 10px; color: white; font-weight: bold;')
        return label

    def band(self, color, width):
        band = QgsRubberBand(self.canvas, Qgis.GeometryType.Line)
        band.setColor(QColor(color))
        band.setSecondaryStrokeColor(QColor(255, 255, 255, 210))
        band.setWidth(width)
        return band

    def polygon_band(self, color, width, fill):
        band = QgsRubberBand(self.canvas, Qgis.GeometryType.Polygon)
        band.setStrokeColor(QColor(color))
        band.setFillColor(fill)
        band.setWidth(width)
        return band

    def _place_tip(self, label, text, pixel):
        label.setText(text)
        label.adjustSize()
        left = int(pixel.x()) + 18
        top = int(pixel.y()) - label.height() - 14
        if left + label.width() > self.viewport.width():
            left = int(pixel.x()) - label.width() - 18
        if top < 0:
            top = int(pixel.y()) + 14
        label.move(max(0, left), max(0, top))
        label.raise_()
        label.show()

    def hide_preview(self):
        self.tip.hide()
        self.cursor.hide()
        self.preview.hide()

    def show_preview(self, route, measure, neighbors, text):
        self.preview.reset(Qgis.GeometryType.Line)
        for other in neighbors:
            if other != measure:
                self.preview.addGeometry(route.segment(other, measure), route.crs)
        self.cursor.setToGeometry(route.line.interpolate(measure), route.crs)
        pixel = self.canvas.getCoordinateTransform().transform(route.transform(self.canvas).transform(route.point(measure)))
        self._place_tip(self.tip, text, pixel)

    def hide_area_draft(self):
        self.area_tip.hide()
        self.area_draft_polygon.hide()
        self.area_draft_line.hide()
        self.area_draft_points.hide()

    def show_area_draft(self, route, vertices, cursor, text):
        self.hide_area_draft()
        chain = list(vertices)
        if cursor is not None and (not chain or cursor != chain[-1]):
            chain.append(cursor)
        if len(chain) >= 3:
            geometry = polygon_geometry(chain)
            if geometry is not None:
                self.area_draft_polygon.setToGeometry(geometry, route.crs)
                self.area_draft_polygon.show()
        if len(chain) >= 2:
            self.area_draft_line.setToGeometry(QgsGeometry.fromPolylineXY(chain), route.crs)
            self.area_draft_line.show()
        transform = route.transform(self.canvas)
        self.area_draft_points.reset(Qgis.GeometryType.Point)
        for vertex in chain:
            self.area_draft_points.addPoint(transform.transform(vertex), False)
        if chain:
            self.area_draft_points.show()
        anchor = cursor if cursor is not None else (vertices[-1] if vertices else None)
        if anchor is not None:
            pixel = self.canvas.getCoordinateTransform().transform(transform.transform(anchor))
            self._place_tip(self.area_tip, text, pixel)

    def draw(self, route, points, selected, areas=(), area_target=None):
        self.hide_preview()
        self.hide_area_draft()
        self.track.reset(Qgis.GeometryType.Line)
        self.confirmed.reset(Qgis.GeometryType.Line)
        self.stay_fill.reset(Qgis.GeometryType.Polygon)
        self.stay_selected.reset(Qgis.GeometryType.Polygon)
        while len(self.labels) > len(points):
            label = self.labels.pop()
            label.hide()
            label.deleteLater()
        while len(self.area_labels) > max(len(points), len(areas)):
            label = self.area_labels.pop()
            label.hide()
            label.deleteLater()
        if not route:
            return
        self.track.setToGeometry(route.line, route.crs)
        if len(points) > 1:
            self.confirmed.setToGeometry(route.segment(min(points), max(points)), route.crs)
        transform = route.transform(self.canvas)
        for index, area in enumerate(areas):
            if area is None or index == area_target:
                if index < len(self.area_labels):
                    self.area_labels[index].hide()
                continue
            target = self.stay_selected if index == selected else self.stay_fill
            target.addGeometry(area, route.crs)
            while len(self.area_labels) <= index:
                self.area_labels.append(self.label('#eef8f4'))
            label = self.area_labels[index]
            measured = area_measure(area, route.crs)
            if measured is None:
                label.hide()
                continue
            value, unit, _ = measured
            selected_style = index == selected
            label.setText(format_area(value, unit))
            if selected_style:
                label.setStyleSheet('background: #fff3df; border: 2px solid #b14d18; border-radius: 7px; color: #8a370c; font-weight: bold; padding: 2px 5px;')
            else:
                label.setStyleSheet('background: #f1fbf8; border: 2px solid #08776a; border-radius: 7px; color: #0b5149; font-weight: bold; padding: 2px 5px;')
            label.adjustSize()
            centroid = area.centroid().asPoint()
            pixel = self.canvas.getCoordinateTransform().transform(transform.transform(centroid))
            label.move(round(pixel.x()) - label.width() // 2, round(pixel.y()) - label.height() // 2 + 12)
            label.show()
        for index, measure in enumerate(points):
            if index == len(self.labels):
                self.labels.append(self.label('#08776a'))
            label = self.labels[index]
            label.setText(str(index + 1))
            color = '#b14d18' if index == selected else '#08776a'
            label.setStyleSheet(f'background: {color}; border: 2px solid white; border-radius: 11px; color: white; font-weight: bold;')
            label.resize(max(23, label.sizeHint().width() + 6), max(23, label.sizeHint().height()))
            pixel = self.canvas.getCoordinateTransform().transform(transform.transform(route.point(measure)))
            label.move(round(pixel.x()) - label.width() // 2, round(pixel.y()) - label.height() // 2)
            label.show()
            label.raise_()

    def dispose(self):
        self.draw(None, [], -1)
        self.tip.deleteLater()
        self.area_tip.deleteLater()
        for label in self.area_labels:
            label.deleteLater()
        for band in (
            self.track, self.confirmed, self.cursor, self.preview,
            self.stay_fill, self.stay_selected, self.area_draft_polygon,
            self.area_draft_line, self.area_draft_points,
        ):
            self.canvas.scene().removeItem(band)
