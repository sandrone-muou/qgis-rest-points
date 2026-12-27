import os
import tempfile
from pathlib import Path

from qgis.PyQt.QtCore import QMetaType
from qgis.core import (
    QgsCoordinateTransform, QgsFeature, QgsField, QgsFillSymbol, QgsGeometry,
    QgsLineString, QgsLineSymbol, QgsMarkerSymbol, QgsProject,
    QgsSingleSymbolRenderer, QgsUnitTypes, QgsVectorFileWriter, QgsVectorLayer,
)

from .language import text
from .stay import area_measure


def polyline(geometry):
    if geometry.isNull() or geometry.isEmpty():
        return None
    curve = geometry.constGet()
    if geometry.isMultipart():
        if curve.numGeometries() != 1:
            return None
        curve = curve.geometryN(0)
    if isinstance(curve, QgsLineString) and curve.length() > 0:
        vertices = geometry.asMultiPolyline()[0] if geometry.isMultipart() else geometry.asPolyline()
        return QgsGeometry.fromPolylineXY(vertices)
    return None


def distance_unit(crs):
    units = crs.mapUnits()
    return text('m', '米') if units == QgsUnitTypes.DistanceMeters else QgsUnitTypes.toAbbreviatedString(units)


class Route:
    def __init__(self, layer, feature, line, name=None):
        self.key = (layer.id(), feature.id())
        self.name = name or layer.name()
        self.crs = layer.crs()
        self.line = line

    @property
    def unit(self):
        return distance_unit(self.crs)

    def point(self, measure):
        return self.line.interpolate(measure).asPoint()

    def segment(self, start, end):
        curve = self.line.constGet().curveSubstring(min(start, end), max(start, end))
        return QgsGeometry(curve if start <= end else curve.reversed())

    def transform(self, canvas):
        return QgsCoordinateTransform(self.crs, canvas.mapSettings().destinationCrs(), QgsProject.instance())

    def snap(self, canvas, position, tolerance):
        transform = self.transform(canvas)
        location = transform.transform(position, QgsCoordinateTransform.TransformDirection.Reverse)
        squared, nearest, _, _ = self.line.closestSegmentWithContext(location)
        if squared < 0:
            return None
        mapped = transform.transform(nearest)
        if mapped.distance(position) > tolerance * canvas.mapUnitsPerPixel():
            return None
        measure = self.line.lineLocatePoint(QgsGeometry.fromPointXY(nearest))
        return measure if measure >= 0 else None

    def output(self, points, areas=()):
        types = QMetaType.Type
        areas = tuple(areas) + (None,) * max(0, len(points) - len(areas))
        source = [('unit', types.QString), ('route_layer', types.QString), ('route_fid', types.LongLong)]
        origin = [self.unit, self.name, self.key[1]]
        route_line = QgsVectorLayer('LineString', 'route_line', 'memory')
        stops = QgsVectorLayer('Point', 'rest_points', 'memory')
        legs = QgsVectorLayer('LineString', 'route_segment', 'memory')
        stays = QgsVectorLayer('Polygon', 'stay_areas', 'memory')
        for layer, fields in [
            (route_line, [
                ('route_name', types.QString), ('route_length', types.Double),
                ('unit', types.QString), ('source_layer', types.QString), ('source_fid', types.LongLong),
            ]),
            (stops, [
                ('point_no', types.Int), ('chainage', types.Double), ('distance_from_prev', types.Double),
                ('stay_area', types.Double), ('area_unit', types.QString), ('area_method', types.QString), *source,
            ]),
            (legs, [('segment_no', types.Int), ('from_point', types.Int), ('to_point', types.Int),
                    ('distance', types.Double), *source, ('from_chain', types.Double), ('to_chain', types.Double)]),
            (stays, [
                ('point_no', types.Int), ('stay_area', types.Double),
                ('area_unit', types.QString), ('area_method', types.QString), *source,
            ]),
        ]:
            layer.setCrs(self.crs)
            layer.dataProvider().addAttributes([QgsField(name, kind) for name, kind in fields])
            layer.updateFields()
        outline = QgsFeature(route_line.fields())
        outline.setGeometry(QgsGeometry(self.line))
        outline.setAttributes([self.name, self.line.length(), self.unit, self.name, self.key[1]])
        if not route_line.dataProvider().addFeature(outline):
            raise ValueError(text('Could not create the route line.', '生成游线失败'))
        for index, current in enumerate(points):
            gap = None
            if index:
                previous = points[index - 1]
                gap = abs(current - previous)
                leg = QgsFeature(legs.fields())
                leg.setGeometry(self.segment(previous, current))
                leg.setAttributes([index, index, index + 1, gap, *origin, previous, current])
                if not legs.dataProvider().addFeature(leg):
                    raise ValueError(text('Could not create route segment.', '生成路线片段失败'))
            area = areas[index] if index < len(areas) else None
            measured = area_measure(area, self.crs) if area is not None else None
            if measured is not None:
                stay = QgsFeature(stays.fields())
                stay.setGeometry(QgsGeometry(area))
                stay.setAttributes([index + 1, measured[0], measured[1], measured[2], *origin])
                if not stays.dataProvider().addFeature(stay):
                    raise ValueError(text('Could not create stay area.', '生成可逗留范围失败'))
            stop = QgsFeature(stops.fields())
            stop.setGeometry(self.line.interpolate(current))
            stop.setAttributes([
                index + 1, current, gap,
                *(measured if measured is not None else (None, None, None)), *origin,
            ])
            if not stops.dataProvider().addFeature(stop):
                raise ValueError(text('Could not create rest point.', '生成休息点失败'))
        return route_line, stops, legs, stays


def save_package(path, route, points, areas=()):
    path = Path(path)
    if path.exists():
        raise FileExistsError(text('Choose a new filename. This file already exists.', '文件已存在，请换一个新文件名。'))
    project = QgsProject.instance()
    writer = QgsVectorFileWriter
    with tempfile.TemporaryDirectory(dir=str(path.parent)) as folder:
        draft = Path(folder) / 'result.gpkg'
        for index, layer in enumerate(route.output(points, areas)):
            options = writer.SaveVectorOptions()
            options.driverName = 'GPKG'
            options.layerName = layer.name()
            if index:
                options.actionOnExistingFile = writer.ActionOnExistingFile.CreateOrOverwriteLayer
            result = writer.writeAsVectorFormatV3(layer, str(draft), project.transformContext(), options)
            if result[0] != writer.WriterError.NoError:
                raise OSError(result[1] or text('Could not write GeoPackage.', '无法写入 GeoPackage'))
        if os.name == 'nt':
            draft.rename(path)
        else:
            os.link(draft, path)
    outline = QgsVectorLayer(f'{path}|layername=route_line', f'{path.stem} · ' + text('Route', '游线'), 'ogr')
    stops = QgsVectorLayer(f'{path}|layername=rest_points', f'{path.stem} · ' + text('Rest points', '休息点'), 'ogr')
    legs = QgsVectorLayer(f'{path}|layername=route_segment', f'{path.stem} · ' + text('Segments', '相邻路段'), 'ogr')
    stays = QgsVectorLayer(f'{path}|layername=stay_areas', f'{path.stem} · ' + text('Stay areas', '可逗留范围'), 'ogr')
    area_count = sum(area is not None for area in areas)
    if (not outline.isValid() or outline.featureCount() != 1
            or not stops.isValid() or not legs.isValid() or stops.featureCount() != len(points)
            or legs.featureCount() != len(points) - 1 or not stays.isValid()
            or stays.featureCount() != area_count):
        raise OSError(text('Check the exported layers.', '文件已写出，请检查图层是否完整。') + f'\n{path}')
    outline.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple({
        'line_color': '#466868', 'line_width': '1.2',
    })))
    stops.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple({
        'name': 'circle', 'color': '#08776a', 'outline_color': 'white', 'outline_width': '0.45', 'size': '3.8',
    })))
    legs.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple({
        'line_color': '#08776a', 'line_width': '0.9',
    })))
    stays.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple({
        'color': '8,119,106,60', 'outline_color': '#08776a',
        'outline_width': '0.5', 'outline_style': 'solid',
    })))
    added = project.addMapLayers([outline, stays, legs, stops])
    if len(added) != 4:
        project.removeMapLayers([layer.id() for layer in added])
        raise OSError(text('Saved. Load the file manually.', '文件已保存，请手动加载。') + f'\n{path}')
