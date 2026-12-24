from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QLabel
from qgis.core import Qgis
from qgis.gui import QgsMapTool, QgsRubberBand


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
        self.tip.setText(text)
        self.tip.adjustSize()
        left = int(pixel.x()) + 18
        top = int(pixel.y()) - self.tip.height() - 14
        if left + self.tip.width() > self.viewport.width():
            left = int(pixel.x()) - self.tip.width() - 18
        if top < 0:
            top = int(pixel.y()) + 14
        self.tip.move(max(0, left), max(0, top))
        self.tip.raise_()
        self.tip.show()

    def draw(self, route, points, selected):
        self.hide_preview()
        self.track.reset(Qgis.GeometryType.Line)
        self.confirmed.reset(Qgis.GeometryType.Line)
        while len(self.labels) > len(points):
            label = self.labels.pop()
            label.hide()
            label.deleteLater()
        if not route:
            return
        self.track.setToGeometry(route.line, route.crs)
        if len(points) > 1:
            self.confirmed.setToGeometry(route.segment(min(points), max(points)), route.crs)
        transform = route.transform(self.canvas)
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
            if index == selected:
                label.raise_()

    def dispose(self):
        self.draw(None, [], -1)
        self.tip.deleteLater()
        for band in (self.track, self.confirmed, self.cursor, self.preview):
            self.canvas.scene().removeItem(band)
