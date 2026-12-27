from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QComboBox, QDockWidget, QHeaderView, QHBoxLayout,
    QLabel, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)


from .language import text


STYLE = '''
QWidget#body { background: #f4f7f7; }
QLabel { color: #344b52; background: transparent; }
QLabel#heading { font-weight: bold; color: #183d3c; }
QPushButton, QComboBox, QSpinBox {
    color: #183d3c; background: white; border: 1px solid #c6d6d5;
    border-radius: 6px; padding: 5px 7px; min-height: 20px;
}
QPushButton:hover, QComboBox:hover, QSpinBox:hover { border-color: #148478; background: #ecfaf5; }
QPushButton:pressed { background: #c9ede4; }
QPushButton#main { background: #08776a; color: white; border-color: #08776a; font-weight: bold; padding: 8px; }
QPushButton#main:hover { background: #065e54; }
QPushButton#area { background: #e7f6f1; border-color: #83c5b6; color: #0b5149; font-weight: bold; }
QPushButton#area:hover { background: #d5eee6; border-color: #148478; }
QPushButton#main:disabled, QPushButton:disabled, QComboBox:disabled { background: #e7eded; color: #788989; border-color: #dae4e4; }
QPushButton:focus, QComboBox:focus, QSpinBox:focus { border-color: #269f92; }
QWidget#metric { background: #113f40; border-radius: 10px; }
QWidget#metric QLabel { color: #c6e7df; }
QWidget#metric QLabel#value { color: white; font-size: 22pt; font-weight: bold; }
QLabel#areaSummary { color: #0f5d54; font-weight: bold; padding: 2px 2px; }
QLabel#hint { color: #17655e; }
QTableWidget { background: white; alternate-background-color: #f0f6f5; color: #203d43;
    border: 1px solid #d8e3e2; border-radius: 6px; selection-background-color: #c3ebe1; selection-color: #103e36; }
QHeaderView::section { background: #e4eeec; color: #355651; padding: 6px 0; border: none; }
'''


class Panel(QDockWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName('RestPointDistanceDock')
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setWidget(scroll)
        body = QWidget()
        body.setObjectName('body')
        body.setStyleSheet(STYLE)
        scroll.setWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(9)
        self.setMinimumWidth(300)

        def row(*widgets):
            group = QHBoxLayout()
            group.setSpacing(6)
            for widget in widgets:
                group.addWidget(widget)
            layout.addLayout(group)

        self.routes = QComboBox()
        self.routes.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.routes.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.zoom = QPushButton()
        self.tolerance = QSpinBox()
        self.tolerance.setRange(1, 100)
        self.tolerance.setValue(10)
        self.tolerance.setSuffix(' px')
        self.tolerance.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.language = QComboBox()
        self.language.addItem('English', 'en')
        self.language.addItem('中文', 'zh')
        self.language.setCurrentIndex(text(0, 1))
        self.snap = QLabel()
        row(self.language, self.snap, self.tolerance)
        row(self.routes, self.zoom)
        self.features = QComboBox()
        self.features.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        layout.addWidget(self.features)
        self.toggle = QPushButton()
        self.toggle.setObjectName('main')
        layout.addWidget(self.toggle)
        metric = QWidget()
        metric.setObjectName('metric')
        stats = QVBoxLayout(metric)
        stats.setContentsMargins(14, 11, 14, 12)
        stats.setSpacing(3)
        self.caption = QLabel()
        self.value = QLabel()
        self.value.setObjectName('value')
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.value.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        for label in (self.caption, self.value, self.summary):
            stats.addWidget(label)
        layout.addWidget(metric)
        self.area_label = QLabel()
        self.area_label.setObjectName('areaSummary')
        self.area_label.setWordWrap(True)
        layout.addWidget(self.area_label)
        self.hint = QLabel()
        self.hint.setObjectName('hint')
        self.hint.setWordWrap(True)
        self.hint.setMinimumHeight(self.hint.fontMetrics().lineSpacing() * 2 + 4)
        layout.addWidget(self.hint)
        self.table = QTableWidget(0, 4)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 44)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setMinimumSize(0, 125)
        self.table.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.table, 1)
        self.undo = QPushButton()
        self.redo = QPushButton()
        self.clear = QPushButton()
        row(self.undo, self.redo, self.clear)
        self.move_point = QPushButton()
        self.remove = QPushButton()
        row(self.move_point, self.remove)
        self.area_button = QPushButton()
        self.area_button.setObjectName('area')
        self.area_clear = QPushButton()
        row(self.area_button, self.area_clear)
        self.save = QPushButton()
        self.save.setObjectName('main')
        self.export = QPushButton()
        row(self.save, self.export)
        self.translate()

    def translate(self):
        self.setWindowTitle(text('Rest Points', '休息点沿线测距'))
        self.routes.setPlaceholderText(text('Choose a route layer', '请选择路线图层'))
        self.features.setPlaceholderText(text('Choose a route feature', '请选择路线要素'))
        self.zoom.setText(text('Zoom', '定位'))
        self.zoom.setToolTip(text('Zoom to this route', '缩放到所选路线'))
        self.snap.setText(text('Snap', '吸附'))
        self.tolerance.setToolTip(text('Snap radius in pixels', '吸附半径（像素）'))
        self.table.setHorizontalHeaderLabels(text(
            ['Point', 'Gap', 'Chainage', 'Stay area'],
            ['点号', '距上一点', '起点里程', '可逗留面积'],
        ))
        self.table.setToolTip(text('Select to edit. Double-click to center.', '选中可编辑，双击居中定位。'))
        self.undo.setText(text('Undo', '撤销'))
        self.undo.setToolTip(text('Backspace on the map', '地图布点时按退格键撤销'))
        self.redo.setText(text('Redo', '重做'))
        self.clear.setText(text('Clear', '清空'))
        self.move_point.setText(text('Move point', '移动选中点'))
        self.remove.setText(text('Delete point', '删除选中点'))
        self.area_button.setToolTip(text(
            'Outline the dwellable area around the selected rest point',
            '圈画选中休息点的可逗留范围，完成后自动计算面积',
        ))
        self.area_button.setText(text('Draw stay area', '圈画可逗留范围'))
        self.area_clear.setText(text('Clear stay area', '清除可逗留范围'))
        self.area_clear.setToolTip(text(
            'Clear the outlined area of the selected point',
            '清除选中休息点已圈画的范围，操作可撤销',
        ))
        self.save.setText(text('Save GPKG', '保存 GPKG'))
        self.export.setToolTip(text('Export the draft or last save as an A3 PDF or PNG', '将本轮布点或最近保存的方案导出为 A3 横版 PDF 或 PNG'))

    def show_points(self, points, unit, area_labels=None, selected_row=None):
        area_labels = area_labels or ['—'] * len(points)
        self.table.setRowCount(0)
        self.table.setRowCount(len(points))
        total = 0.0
        for index, measure in enumerate(points):
            gap = abs(measure - points[index - 1]) if index else 0.0
            total += gap
            area_text = area_labels[index] if index < len(area_labels) else '—'
            values = (
                str(index + 1), f'{gap:.2f} {unit}' if index else '—',
                f'{measure:.2f} {unit}', area_text,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(index, column, item)
        self.summary.setText(text(f'Points: {len(points)}    ·    Total: {total:.2f} {unit}', f'已布置 {len(points)} 个点    ·    合计 {total:.2f} {unit}'))
        if points:
            row = selected_row if selected_row is not None and 0 <= selected_row < len(points) else len(points) - 1
            self.table.selectRow(row)
            self.table.scrollToItem(self.table.item(row, 0))
