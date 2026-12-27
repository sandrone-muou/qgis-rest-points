from pathlib import Path

from qgis.PyQt.QtCore import QMetaType
from qgis.core import (
    Qgis, QgsFeature, QgsField, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayer,
)

from .language import text
from .route import Route, distance_unit, polyline
from .stay import valid_area_polygon


ROUTE_FIELDS = ('route_name', 'route_length', 'unit', 'source_layer', 'source_fid')


class LoadedPlan:
    def __init__(self, route, points, areas, source, warnings=(), added_layer=None):
        self.route = route
        self.points = points
        self.areas = areas
        self.source = source
        self.warnings = list(warnings)
        self.added_layer = added_layer


def open_layer(path, name):
    layer = QgsVectorLayer(f'{path}|layername={name}', name, 'ogr')
    return layer if layer.isValid() else None


def _close(first, second, tolerance):
    return QgsPointXY(first).distance(QgsPointXY(second)) <= tolerance


def reconstruct_route(segments):
    """Merge saved route segments into one increasing-chainage polyline.

    Returns (geometry, first_chainage) or (None, None) when the pieces do not
    form a continuous route.
    """
    pieces = []
    for from_chain, to_chain, geometry in segments:
        line = polyline(geometry)
        if line is None:
            continue
        low, high = (from_chain, to_chain) if from_chain <= to_chain else (to_chain, from_chain)
        if high - low <= 0:
            continue
        oriented = line if from_chain <= to_chain else QgsGeometry(line.constGet().reversed())
        pieces.append((low, high, oriented))
    if not pieces:
        return None, None
    pieces.sort(key=lambda piece: (piece[0], piece[1]))
    first_chain = min(piece[0] for piece in pieces)
    last_chain = max(piece[1] for piece in pieces)
    tolerance = max(1e-6, (last_chain - first_chain) * 1e-6)
    vertices = []
    covered = None
    for low, high, line in pieces:
        length = line.length()
        if length <= 0:
            continue
        if covered is not None and high <= covered + tolerance:
            continue
        start = 0.0
        if covered is not None:
            if low > covered + tolerance:
                return None, None
            start = length * max(0.0, min(1.0, (covered - low) / (high - low)))
        curve = line.constGet().curveSubstring(start, length)
        part = polyline(QgsGeometry(curve))
        if part is None:
            continue
        points = part.asPolyline()
        if not vertices:
            vertices.extend(points)
        elif _close(vertices[-1], points[0], tolerance):
            vertices.extend(points[1:])
        elif _close(vertices[-1], points[-1], tolerance):
            vertices.extend(reversed(points[:-1]))
        else:
            return None, None
        covered = high
    if not vertices or covered is None or covered < last_chain - tolerance:
        return None, None
    return QgsGeometry.fromPolylineXY(vertices), first_chain


def _matching_chainages(records, line, offset):
    length = line.length()
    tolerance = max(1e-4, length * 1e-4)
    shifted = [chainage - offset for _, chainage in records]
    if any(value < -tolerance or value > length + tolerance for value in shifted):
        return None
    return tuple(min(max(value, 0.0), length) for value in shifted)


def _read_areas(stays, records, warnings):
    areas = {number: None for number, _ in records}
    if stays is None:
        return areas
    if 'point_no' not in stays.fields().names():
        warnings.append(text(
            'The stay_areas layer has no point_no field; its outlines were skipped.',
            'stay_areas 图层缺少 point_no 字段，已跳过其中的范围。',
        ))
        return areas
    known = {number for number, _ in records}
    for feature in stays.getFeatures():
        number = feature['point_no']
        if number is None or int(number) not in known:
            continue
        geometry = feature.geometry()
        if geometry is None or geometry.isNull() or geometry.isEmpty():
            continue
        if geometry.type() == Qgis.GeometryType.Polygon and valid_area_polygon(geometry):
            areas[int(number)] = QgsGeometry(geometry)
        else:
            warnings.append(text(
                f'Skipped an invalid stay area for point {int(number)}.',
                f'已跳过第 {int(number)} 点无效的可逗留范围。',
            ))
    return areas


def load_plan(filename):
    path = Path(filename)
    if not path.is_file():
        raise OSError(text('File not found: ', '找不到文件：') + str(path))
    project = QgsProject.instance()
    stops = open_layer(path, 'rest_points')
    if stops is None:
        raise ValueError(text(
            'This is not a rest point plan saved by the plugin: the rest_points layer is missing.',
            '这不是本插件保存的方案：文件中缺少 rest_points 图层。',
        ))
    crs = stops.crs()
    names = set(stops.fields().names())
    if not crs.isValid() or not {'point_no', 'chainage'}.issubset(names):
        raise ValueError(text(
            'The rest_points layer is missing a valid CRS or required fields.',
            'rest_points 图层缺少有效坐标系或必要字段。',
        ))
    records = []
    source_name = None
    source_fid = None
    declares_areas = False
    for feature in stops.getFeatures():
        number = feature['point_no']
        chainage = feature['chainage']
        if number is None or chainage is None:
            raise ValueError(text(
                'Some rest points are missing a number or chainage.',
                '部分休息点缺少点号或里程。',
            ))
        records.append((int(number), float(chainage)))
        if source_name is None and 'route_layer' in names and feature['route_layer']:
            source_name = str(feature['route_layer'])
        if source_fid is None and 'route_fid' in names and feature['route_fid'] is not None:
            source_fid = int(feature['route_fid'])
        if 'stay_area' in names and feature['stay_area'] is not None:
            declares_areas = True
    records.sort(key=lambda item: item[0])
    if not records:
        raise ValueError(text('The saved plan contains no rest points.', '该方案中没有休息点。'))
    if [number for number, _ in records] != list(range(1, len(records) + 1)):
        raise ValueError(text(
            'Rest point numbers must run from 1 without duplicates.',
            '休息点点号必须从 1 开始连续且不能重复。',
        ))
    warnings = []

    outline = open_layer(path, 'route_line')
    outline_feature = None
    outline_name = None
    if outline is not None:
        if outline.crs() != crs:
            outline = None
            warnings.append(text(
                'The saved route line CRS differs from the rest points and was ignored.',
                '保存的游线与休息点坐标系不一致，已忽略游线图层。',
            ))
        else:
            outline_names = set(outline.fields().names())
            for feature in outline.getFeatures():
                line = polyline(feature.geometry())
                if line is None:
                    continue
                outline_feature = feature
                if 'route_name' in outline_names and feature['route_name']:
                    outline_name = str(feature['route_name'])
                break
    route = None
    added_layer = None

    if outline is not None and outline_feature is not None:
        line = polyline(outline_feature.geometry())
        points = _matching_chainages(records, line, 0.0)
        if points is not None:
            name = outline_name or source_name or path.stem
            layer = outline
            source = f'{path}|layername=route_line'
            for existing in project.mapLayers().values():
                if isinstance(existing, QgsVectorLayer) and existing.isValid() and existing.source() == source:
                    layer = existing
                    break
            else:
                project.addMapLayer(layer)
                added_layer = layer
            feature = next((item for item in layer.getFeatures() if item.id() == outline_feature.id()),
                           layer.getFeature(outline_feature.id()))
            route = Route(layer, feature, line, name=name)

    if route is None and source_name:
        for layer in project.mapLayersByName(source_name):
            if (not isinstance(layer, QgsVectorLayer) or not layer.isValid()
                    or layer.geometryType() != Qgis.GeometryType.Line or layer.crs() != crs):
                continue
            feature = layer.getFeature(source_fid) if source_fid is not None else None
            if feature is None or not feature.isValid():
                if layer.featureCount() != 1:
                    continue
                feature = next(layer.getFeatures())
            line = polyline(feature.geometry())
            if line is None:
                continue
            points = _matching_chainages(records, line, 0.0)
            if points is None:
                continue
            route = Route(layer, feature, line, name=layer.name())
            break

    if route is None:
        legs = open_layer(path, 'route_segment')
        segments = []
        if legs is not None:
            leg_names = set(legs.fields().names())
            if {'from_chain', 'to_chain'}.issubset(leg_names):
                for feature in legs.getFeatures():
                    if feature['from_chain'] is None or feature['to_chain'] is None:
                        continue
                    segments.append((float(feature['from_chain']), float(feature['to_chain']), feature.geometry()))
        line, offset = reconstruct_route(segments)
        if line is not None:
            points = _matching_chainages(records, line, offset)
            if points is not None:
                name = source_name or path.stem
                layer = QgsVectorLayer('LineString', f'{path.stem} · ' + text('Route', '游线'), 'memory')
                layer.setCrs(crs)
                types = QMetaType.Type
                layer.dataProvider().addAttributes([
                    QgsField('route_name', types.QString), QgsField('route_length', types.Double),
                    QgsField('unit', types.QString), QgsField('source_layer', types.QString),
                    QgsField('source_fid', types.LongLong),
                ])
                layer.updateFields()
                feature = QgsFeature(layer.fields())
                feature.setGeometry(QgsGeometry(line))
                feature.setAttributes([name, line.length(), distance_unit(crs), name, source_fid if source_fid is not None else -1])
                if not layer.dataProvider().addFeature(feature):
                    raise OSError(text('Could not rebuild the route layer.', '无法重建游线图层。'))
                project.addMapLayer(layer)
                added_layer = layer
                route = Route(layer, feature, line, name=name)
                warnings.append(text(
                    'This plan has no saved route line. The route was rebuilt from its segments, so sections before the first or after the last rest point are not included.',
                    '该方案没有保存游线，已根据路线片段重建；首个休息点之前和末个休息点之后的路线不会包含在内。',
                ))

    if route is None:
        raise ValueError(text(
            'Could not restore the route. Open the original route layer in the project, or use a plan saved by version 2.3 or later.',
            '无法恢复游线。请在项目中打开原路线图层，或使用 2.3 及以上版本保存的方案。',
        ))

    stays = open_layer(path, 'stay_areas')
    area_map = _read_areas(stays, records, warnings)
    if stays is None and declares_areas:
        warnings.append(text(
            'The file lists stay areas on its points but has no stay_areas layer; those outlines were not restored.',
            '文件中记录了可逗留面积，但缺少 stay_areas 图层，未能恢复范围几何。',
        ))
    areas = tuple(area_map[number] for number, _ in records)
    return LoadedPlan(route, points, areas, path, warnings, added_layer)
