from qgis.core import Qgis, QgsDistanceArea, QgsGeometry, QgsProject, QgsUnitTypes


_AREA_UNITS = {
    QgsUnitTypes.DistanceMeters: 'm²',
    QgsUnitTypes.DistanceKilometers: 'km²',
    QgsUnitTypes.DistanceCentimeters: 'cm²',
    QgsUnitTypes.DistanceMillimeters: 'mm²',
    QgsUnitTypes.DistanceFeet: 'ft²',
    QgsUnitTypes.DistanceYards: 'yd²',
    QgsUnitTypes.DistanceMiles: 'mi²',
    QgsUnitTypes.DistanceNauticalMiles: 'NM²',
}


def area_measure(geometry, crs):
    """Return (value, unit, method) for a polygon in the route CRS."""
    if geometry is None or geometry.isEmpty() or geometry.isNull():
        return None
    if crs.isGeographic():
        calculator = QgsDistanceArea()
        calculator.setSourceCrs(crs, QgsProject.instance().transformContext())
        ellipsoid = crs.ellipsoidAcronym() or QgsProject.instance().ellipsoid() or 'EPSG:7030'
        calculator.setEllipsoid(ellipsoid)
        return calculator.measureArea(geometry), 'm²', 'ellipsoidal'
    unit = _AREA_UNITS.get(crs.mapUnits(), QgsUnitTypes.toAbbreviatedString(crs.mapUnits()) + '²')
    return geometry.area(), unit, 'planar'


def format_area(value, unit='m²'):
    if value is None:
        return '—'
    return f'{value:,.2f} {unit}'


def polygon_geometry(vertices):
    if vertices is None or len(vertices) < 3:
        return None
    geometry = QgsGeometry.fromPolygonXY([list(vertices)])
    if geometry is None or geometry.isNull() or geometry.isEmpty():
        return None
    return geometry


def valid_area_polygon(geometry):
    if geometry is None or geometry.isNull() or geometry.isEmpty():
        return False
    if geometry.type() != Qgis.GeometryType.Polygon:
        return False
    return geometry.isGeosValid() and geometry.area() > 0


def translate_area(geometry, delta):
    if geometry is None or geometry.isNull():
        return None
    translated = QgsGeometry(geometry)
    translated.translate(delta.x(), delta.y())
    return translated


def clone_areas(areas):
    return tuple(QgsGeometry(area) if area is not None else None for area in areas)
