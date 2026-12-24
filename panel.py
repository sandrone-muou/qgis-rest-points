from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QComboBox, QDockWidget, QHeaderView, QHBoxLayout,
    QLabel, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)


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
QPushButton#main:disabled, QPushButton:disabled, QComboBox:disabled { background: #e7eded; color: #788989; border-color: #dae4e4; }
QPushButton:focus, QComboBox:focus, QSpinBox:focus { border-color: #269f92; }
QWidget#metric { background: #113f40; border-radius: 10px; }
QWidget#metric QLabel { color: #c6e7df; }
QWidget#metric QLabel#value { color: white; font-size: 22pt; font-weight: bold; }
QLabel#hint { color: #17655e; }
QTableWidget { background: white; alternate-background-color: #f0f6f5; color: #203d43;
    border: 1px solid #d8e3e2; border-radius: 6px; selection-background-color: #c3ebe1; selection-color: #103e36; }
QHeaderView::section { background: #e4eeec; color: #355651; padding: 6px 0; border: none; }
'''


class Panel(QDockWidget):
    def __init__(self, parent):
        super().__init__('休息点沿线测距', parent)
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
        self.routes.setPlaceholderText('请选择路线')
        self.zoom = QPushButton('定位')
        self.zoom.setToolTip('缩放到所选路线')
        self.tolerance = QSpinBox()
        self.tolerance.setRange(1, 100)
        self.tolerance.setValue(10)
        self.tolerance.setSuffix(' px')
        self.tolerance.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.tolerance.setToolTip('鼠标离路线多近时自动吸附（像素）')
        title = QLabel('布点路线')
        title.setObjectName('heading')
        title.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row(title, QLabel('吸附'), self.tolerance)
        row(self.routes, self.zoom)
        self.features = QComboBox()
        self.features.setPlaceholderText('请选择一条路线要素')
        self.features.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        layout.addWidget(self.features)
        self.toggle = QPushButton('开始布点')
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
        self.hint = QLabel()
        self.hint.setObjectName('hint')
        self.hint.setWordWrap(True)
        self.hint.setMinimumHeight(self.hint.fontMetrics().lineSpacing() * 2 + 4)
        layout.addWidget(self.hint)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(['点号', '距上一点', '起点里程'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 54)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setMinimumSize(0, 125)
        self.table.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.table.setToolTip('选中一行可移动或删除该点，双击可居中定位')
        layout.addWidget(self.table, 1)
        self.undo = QPushButton('撤销')
        self.undo.setToolTip('地图布点时按退格键撤销')
        self.redo = QPushButton('重做')
        self.clear = QPushButton('清空')
        row(self.undo, self.redo, self.clear)
        self.move_point = QPushButton('移动选中点')
        self.remove = QPushButton('删除选中点')
        row(self.move_point, self.remove)
        self.save = QPushButton('保存为 GeoPackage')
        self.save.setObjectName('main')
        layout.addWidget(self.save)

    def show_points(self, points, unit):
        self.table.setRowCount(0)
        self.table.setRowCount(len(points))
        total = 0.0
        for index, measure in enumerate(points):
            gap = abs(measure - points[index - 1]) if index else 0.0
            total += gap
            values = (str(index + 1), f'{gap:.2f} {unit}' if index else '—', f'{measure:.2f} {unit}')
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(index, column, item)
        self.summary.setText(f'已布置 {len(points)} 个点    ·    合计 {total:.2f} {unit}')
        if points:
            self.table.selectRow(len(points) - 1)
            self.table.scrollToBottom()
