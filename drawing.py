import math
import os
import tempfile
from pathlib import Path

from qgis.PyQt.QtCore import QMarginsF, QPointF, QRectF, QSize, Qt
from qgis.PyQt.QtGui import (
    QColor, QFont, QImage, QPageLayout, QPageSize, QPainter, QPainterPath, QPdfWriter, QPen, QPolygonF,
)
from qgis.core import Qgis, QgsMapRendererSequentialJob, QgsMapSettings

from .language import text
from .stay import area_measure, format_area


DPI = 300
ROWS = 22
MAP = QRectF(130, 375, 2850, 2280)
INK = '#133b3d'
TEAL = '#08776a'
MUTED = '#466868'
CENTER = Qt.AlignmentFlag.AlignCenter
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


def base_map(canvas, route, areas=()):
    settings = QgsMapSettings(canvas.mapSettings())
    settings.setDestinationCrs(route.crs)
    settings.setRotation(0)
    settings.setDevicePixelRatio(1)
    settings.setOutputDpi(DPI)
    settings.setOutputSize(QSize(3370, 2696))
    settings.setBackgroundColor(QColor('#edf3ef'))
    settings.setFlag(Qgis.MapSettingsFlag.DrawSelection, False)
    extent = route.line.boundingBox()
    for area in areas:
        if area is not None and not area.isNull() and not area.isEmpty():
            extent.combineExtentWith(area.boundingBox())
    extent.grow(max(extent.width(), extent.height()) * 0.10)
    settings.setExtent(extent)
    if not settings.hasValidSettings():
        raise ValueError(text('Invalid route extent.', '路线范围无效。'))
    job = QgsMapRendererSequentialJob(settings)
    job.start()
    job.waitForFinished()
    image = job.renderedImage()
    if job.errors() or image.isNull():
        details = '\n'.join(error.message for error in job.errors())
        raise RuntimeError(text('Map rendering failed. Check visible layers.', '地图绘制失败，请检查可见图层。') + '\n' + details)
    return image, settings.visibleExtent()


def label(painter, rect, value, size=36, color=INK, bold=False, align=LEFT):
    font = QFont(painter.font())
    font.setPixelSize(size)
    font.setBold(bold)
    painter.setFont(font)
    painter.setPen(QColor(color))
    content = painter.fontMetrics().elidedText(str(value), Qt.TextElideMode.ElideRight, int(rect.width()))
    painter.drawText(rect, align, content)


def _circle_hits_rect(center, radius, rect):
    nearest_x = min(max(center.x(), rect.left()), rect.right())
    nearest_y = min(max(center.y(), rect.top()), rect.bottom())
    dx = center.x() - nearest_x
    dy = center.y() - nearest_y
    return dx * dx + dy * dy <= radius * radius


def _segment_hits_rect(start, end, rect):
    dx = end.x() - start.x()
    dy = end.y() - start.y()
    low, high = 0.0, 1.0
    for p, q in (
        (-dx, start.x() - rect.left()), (dx, rect.right() - start.x()),
        (-dy, start.y() - rect.top()), (dy, rect.bottom() - start.y()),
    ):
        if p == 0:
            if q < 0:
                return False
            continue
        ratio = q / p
        if p < 0:
            if ratio > high:
                return False
            low = max(low, ratio)
        else:
            if ratio < low:
                return False
            high = min(high, ratio)
    return low <= high


def _circle_hits_polygons(center, radius, polygons):
    circle_box = QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2)
    for ring_points, bbox, path in polygons:
        if not bbox.intersects(circle_box):
            continue
        if path.contains(center):
            return True
        if any((point.x() - center.x()) ** 2 + (point.y() - center.y()) ** 2 <= radius * radius for point in ring_points):
            return True
        ellipse = QPainterPath()
        ellipse.addEllipse(center, radius, radius)
        if path.intersects(ellipse):
            return True
    return False


def marker_positions(anchors, areas=(), tags=()):
    marker_radius = 40
    polygons = []
    for ring_points in areas:
        path = QPainterPath()
        path.addPolygon(QPolygonF(ring_points))
        path.closeSubpath()
        bbox = QRectF(path.boundingRect()).adjusted(-marker_radius, -marker_radius, marker_radius, marker_radius)
        polygons.append((ring_points, bbox, path))
    tag_rects = [QRectF(box).adjusted(-6, -6, 6, 6) for box in tags]
    bounds = MAP.adjusted(48, 48, -48, -48)
    radii = [0] + list(range(80, 1201, 40))
    angles = [step * math.pi / 12 for step in range(24)]
    used = []
    positions = []
    for anchor in anchors:
        def conflicts(candidate, radius):
            score = 0
            if _circle_hits_polygons(candidate, marker_radius + 2, polygons):
                score += 1000
            for rect in tag_rects:
                if _circle_hits_rect(candidate, marker_radius + 4, rect):
                    score += 1000
                elif radius > 0 and _segment_hits_rect(anchor, candidate, rect):
                    score += 100
            nearest = min((math.hypot(candidate.x() - pos.x(), candidate.y() - pos.y()) for pos in used), default=10000)
            if nearest < 88:
                score += 500
            return score, nearest

        chosen = None
        fallback = anchor
        fallback_key = None
        for radius in radii:
            candidates = [anchor] if radius == 0 else [
                anchor + QPointF(radius * math.cos(angle), radius * math.sin(angle)) for angle in angles
            ]
            free = []
            for candidate in candidates:
                if not bounds.contains(candidate):
                    continue
                score, nearest = conflicts(candidate, radius)
                key = (score, -nearest)
                if fallback_key is None or key < fallback_key:
                    fallback_key = key
                    fallback = candidate
                if score == 0:
                    free.append((nearest, candidate))
            if free:
                free.sort(key=lambda item: -item[0])
                chosen = free[0][1]
                break
        if chosen is None:
            chosen = fallback
        used.append(chosen)
        positions.append(chosen)
    return positions


def draw_area_tag(painter, ring, content):
    font = QFont(painter.font())
    font.setPixelSize(30)
    font.setBold(True)
    painter.setFont(font)
    metrics = painter.fontMetrics()
    width = metrics.horizontalAdvance(content) + 30
    height = metrics.height() + 12
    xs = [point.x() for point in ring]
    ys = [point.y() for point in ring]
    left = (min(xs) + max(xs)) / 2 - width / 2
    left = min(max(left, MAP.left() + 12), MAP.right() - width - 12)
    top = max(ys) + 14
    if top + height > MAP.bottom() - 12:
        top = min(ys) - 14 - height
    box = QRectF(left, top, width, height)
    painter.setBrush(QColor(255, 255, 255, 228))
    painter.setPen(QPen(QColor(TEAL), 3))
    painter.drawRoundedRect(box, 10, 10)
    painter.setPen(QColor('#0b5149'))
    painter.drawText(box, CENTER, content)
    return box


def draw_map(painter, route, points, image, extent, areas=()):
    def project(point):
        return QPointF(MAP.left() + (point.x() - extent.xMinimum()) * MAP.width() / extent.width(),
                       MAP.top() + (extent.yMaximum() - point.y()) * MAP.height() / extent.height())

    painter.drawImage(MAP, image)
    painter.fillRect(MAP, QColor(255, 255, 255, 32))
    rings = []
    for area in areas:
        if area is None or area.isNull() or area.isEmpty():
            continue
        polygons = area.asMultiPolygon() if area.isMultipart() else [area.asPolygon()]
        for polygon in polygons:
            if not polygon or len(polygon[0]) < 3:
                continue
            points_in_ring = [project(point) for point in polygon[0]]
            ring = QPolygonF(points_in_ring)
            painter.setBrush(QColor(8, 119, 106, 58))
            painter.setPen(QPen(QColor(TEAL), 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPolygon(ring)
            rings.append((area, points_in_ring))
    path = QPolygonF([project(point) for point in route.line.asPolyline()])
    for color, width in [('white', 23), (TEAL, 12)]:
        painter.setPen(QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPolyline(path)
    tag_boxes = []
    for area, points_in_ring in rings:
        measured = area_measure(area, route.crs)
        if measured is None:
            continue
        tag_boxes.append(draw_area_tag(painter, points_in_ring, format_area(measured[0], measured[1])))
    anchors = [project(route.point(value)) for value in points]
    positions = marker_positions(anchors, [ring for _, ring in rings], tag_boxes)
    for anchor, position in zip(anchors, positions):
        if anchor != position:
            painter.setPen(QPen(QColor(INK), 5))
            painter.drawLine(anchor, position)
            painter.setBrush(QColor('#ffc768'))
            painter.drawEllipse(anchor, 10, 10)
    for index, position in enumerate(positions, 1):
        painter.setBrush(QColor('#ffc768'))
        painter.setPen(QPen(QColor(INK), 5))
        painter.drawEllipse(position, 36, 36)
        label(painter, QRectF(position.x()-35, position.y()-34, 70, 68), index, 34 if index < 100 else 26, INK, True, CENTER)
    painter.fillRect(QRectF(2840, 397, 112, 172), QColor('white'))
    label(painter, QRectF(2840, 397, 112, 65), 'N', 42, INK, True, CENTER)
    painter.setBrush(QColor(INK))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawPolygon(QPolygonF([QPointF(2896, 458), QPointF(2930, 545), QPointF(2896, 525), QPointF(2862, 545)]))
    target = extent.width() / 6
    power = 10 ** math.floor(math.log10(target))
    scale = max(value * power for value in (1, 2, 5) if value * power <= target)
    length = MAP.width() * scale / extent.width()
    painter.fillRect(QRectF(150, 2505, length+100, 130), QColor('white'))
    label(painter, QRectF(160, 2505, length+80, 75), f'{scale:g} {route.unit}', 34, INK, True, CENTER)
    painter.fillRect(QRectF(200, 2587, length, 16), QColor(INK))
    painter.fillRect(QRectF(200 + length/2, 2590, length/2-3, 10), QColor('white'))


def draw_page(painter, route, points, image, extent, page, count, areas=()):
    if not painter.isActive():
        raise OSError(text('Cannot open drawing device.', '无法创建绘图设备。'))
    painter.save()
    try:
        painter.setWindow(0, 0, 4200, 2970)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(QRectF(0, 0, 4200, 2970), QColor('white'))
        painter.fillRect(QRectF(130, 115, 22, 192), QColor(TEAL))
        label(painter, QRectF(205, 86, 2660, 135), text('Rest point plan', '休息点布置图'), 91, INK, True)
        label(painter, QRectF(207, 218, 2660, 98), route.name, 49, MUTED)
        label(painter, QRectF(3020, 104, 1050, 86), text('ROUTE LENGTH', '路线全长'), 34, MUTED, True, RIGHT)
        label(painter, QRectF(3020, 180, 1050, 126), f'{route.line.length():,.2f} {route.unit}', 68, TEAL, True, RIGHT)
        draw_map(painter, route, points, image, extent, areas)
        painter.fillRect(QRectF(3050, 375, 1020, 127), QColor(INK))
        label(painter, QRectF(3090, 375, 940, 127), text(f'Rest points  /  {len(points)}', f'休息点明细  /  {len(points)} 个'), 49, 'white', True)
        area_unit = None
        for area in areas:
            if area is not None:
                measured = area_measure(area, route.crs)
                if measured is not None:
                    area_unit = measured[1]
                    break
        has_areas = area_unit is not None
        if has_areas:
            columns = [(3060, 110), (3180, 250), (3440, 298), (3748, 302)]
            titles = text(['ID', 'Gap', 'Chainage', 'Stay area'], ['点号', '距上一点', '起点里程', '可逗留面积'])
        else:
            columns = [(3060, 160), (3230, 398), (3638, 422)]
            titles = text(['ID', 'Gap', 'Chainage'], ['点号', '距上一点', '起点里程'])
        for (left, width), title in zip(columns, titles):
            label(painter, QRectF(left, 510, width, 100), title, 36, MUTED, True, CENTER)
        for row, index in enumerate(range(page*ROWS, min((page+1)*ROWS, len(points)))):
            top = 615 + row*86
            if row % 2 == 0:
                painter.fillRect(QRectF(3050, top, 1020, 86), QColor('#eef5f3'))
            gap = f'{abs(points[index] - points[index-1]):.2f}' if index else '—'
            values = [index+1, gap, f'{points[index]:.2f}']
            if has_areas:
                area = areas[index] if index < len(areas) else None
                measured = area_measure(area, route.crs) if area is not None else None
                values.append(format_area(measured[0], measured[1]) if measured is not None else '—')
            for (left, width), value in zip(columns, values):
                label(painter, QRectF(left, top, width, 86), value, 31 if has_areas else 37, INK, False, CENTER)
        note = text('Plan distances', '平面距离单位') + f' · {route.unit}'
        if has_areas:
            note += '   /   ' + text('Stay area', '可逗留面积') + f' · {area_unit}'
        label(painter, QRectF(3050, 2535, 1020, 105), note, 33, MUTED)
        painter.fillRect(QRectF(130, 2725, 3940, 4), QColor('#b5ceca'))
        label(painter, QRectF(130, 2750, 2630, 98), f'{route.crs.authid() or route.crs.description()}   /   A3   /   ' + text('Grid north up', '坐标北朝上'), 36, MUTED)
        label(painter, QRectF(3050, 2750, 1020, 98), text('Sheet', '图纸') + f'   {page+1:02d} / {count:02d}', 39, INK, True, RIGHT)
    finally:
        painter.restore()


def export_sheets(path, canvas, route, points, areas=()):
    pages = math.ceil(len(points) / ROWS)
    pdf = path.suffix.lower() == '.pdf'
    targets = [path] if pdf else [path if index == 0 else path.with_name(f'{path.stem}_{index+1:02d}.png') for index in range(pages)]
    for target in targets:
        if target.exists():
            raise FileExistsError(text('Choose a new filename: ', '文件已存在，请更名：') + target.name)
    image, extent = base_map(canvas, route, areas)
    with tempfile.TemporaryDirectory(dir=str(path.parent)) as folder:
        drafts = [Path(folder) / target.name for target in targets]
        if pdf:
            writer = QPdfWriter(str(drafts[0]))
            writer.setResolution(DPI)
            writer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A3), QPageLayout.Orientation.Landscape, QMarginsF()))
            writer.setTitle(route.name + ' · ' + text('Rest point plan', '休息点布置图'))
            with QPainter(writer) as painter:
                for page in range(pages):
                    if page and not writer.newPage():
                        raise OSError(text('Cannot append a PDF page.', '无法添加 PDF 页面。'))
                    draw_page(painter, route, points, image, extent, page, pages, areas)
            del writer
        else:
            for page, draft in enumerate(drafts):
                sheet = QImage(round(420*DPI/25.4), round(297*DPI/25.4), QImage.Format.Format_RGB32)
                sheet.setDotsPerMeterX(round(DPI/0.0254))
                sheet.setDotsPerMeterY(round(DPI/0.0254))
                with QPainter(sheet) as painter:
                    draw_page(painter, route, points, image, extent, page, pages, areas)
                if not sheet.save(str(draft), 'PNG'):
                    raise OSError(text('Cannot save PNG.', '无法保存 PNG。'))
        published = []
        try:
            for draft, target in zip(drafts, targets):
                if os.name == 'nt':
                    draft.rename(target)
                else:
                    os.link(draft, target)
                published.append(target)
        except OSError:
            for target in published:
                target.unlink(missing_ok=True)
            raise
    return pages
