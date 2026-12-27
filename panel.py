from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QAbstractItemView, QComboBox, QDockWidget, QFrame, QHeaderView, QHBoxLayout,
    QLabel, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)


from .language import text


STYLE = '''
QWidget#body { background: #f4f7f7; }
QLabel { color: #344b52; background: transparent; }
QLabel#section { color: #0b6b60; font-weight: bold; padding-top: 3px; }
QLabel#planLabel { color: #537473; padding: 0 2px; }
QLabel#emptyState { color: #587674; background: #fbfdfd; border: 1px dashed #b9d4cf; border-radius: 8px; padding: 12px 8px; }
QFrame#divider { background: #d7e5e3; max-height: 1px; border: none; }
QPushButton, QComboBox, QSpinBox {
    color: #183d3c; background: white; border: 1px solid #c6d6d5;
    border-radius: 6px; padding: 5px 4px; min-height: 20px;
}
QPushButton:hover, QComboBox:hover, QSpinBox:hover { border-color: #148478; background: #ecfaf5; }
QPushButton:pressed { background: #c9ede4; }
QPushButton#secondary { background: #eef8f5; border-color: #9fcdc4; color: #0b5a51; font-weight: bold; }
QPushButton#secondary:hover { background: #def1ec; border-color: #148478; }
QPushButton#main { background: #08776a; color: white; border-color: #08776a; font-weight: bold; padding: 8px; }
QPushButton#main:hover { background: #065e54; }
QPushButton#area { background: #e7f6f1; border-color: #83c5b6; color: #0b5149; font-weight: bold; }
QPushButton#area:hover { background: #d5eee6; border-color: #148478; }
QPushButton#discard { background: #fff6ec; border-color: #e4ad72; color: #8a4b12; font-weight: bold; }
QPushButton#discard:hover { background: #ffead4; border-color: #c97f34; }
QPushButton#discard:disabled { background: #e7eded; color: #788989; border-color: #dae4e4; }
QPushButton#main:disabled, QPushButton:disabled, QComboBox:disabled { background: #e7eded; color: #788989; border-color: #dae4e4; }
QPushButton:focus, QComboBox:focus, QSpinBox:focus { border-color: #269f92; }
QWidget#metric { background: #113f40; border-radius: 10px; }
QWidget#metric QLabel { color: #c6e7df; }
QWidget#metric QLabel#value { color: white; font-size: 22pt; font-weight: bold; }
QLabel#areaSummary { color: #0f5d54; font-weight: bold; padding: 2px 2px; }
QLabel#hint { color: #17655e; }
QTableWidget { background: white; alternate-background-color: #f0f6f5; color: #203d43;
    border: 1px solid #d8e3e2; border-radius: 6px; selection-background-color: #c3ebe1; selection-color: #103e36; }
QTableWidget::item { padding: 4px 2px; }
QHeaderView::section { background: #e4eeec; color: #355651; padding: 7px 0; border: none; font-weight: bold; }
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
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(8)
        self.setMinimumWidth(380)

        def row(*widgets):
            group = QHBoxLayout()
            group.setSpacing(6)
            for widget in widgets:
                group.addWidget(widget)
            layout.addLayout(group)

        def stretch(*widgets):
            for widget in widgets:
                widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            row(*widgets)

        def section():
            heading = QLabel()
            heading.setObjectName('section')
            layout.addWidget(heading)
            return heading

        def divider():
            line = QFrame()
            line.setObjectName('divider')
            line.setFrameShape(QFrame.Shape.HLine)
            layout.addWidget(line)

        self.language = QComboBox()
        self.language.addItem('English', 'en')
        self.language.addItem('中文', 'zh')
        self.language.setCurrentIndex(text(0, 1))
        self.language.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.language.setMinimumContentsLength(6)
        self.language.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.snap = QLabel()
        self.tolerance = QSpinBox()
        self.tolerance.setRange(1, 100)
        self.tolerance.setValue(10)
        self.tolerance.setSuffix(' px')
        self.tolerance.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        row(self.language, self.snap, self.tolerance)

        self.route_heading = section()
        self.routes = QComboBox()
        self.routes.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.routes.setMinimumContentsLength(10)
        self.routes.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.zoom = QPushButton()
        row(self.routes, self.zoom)
        self.features = QComboBox()
        self.features.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.features.setMinimumContentsLength(10)
        layout.addWidget(self.features)
        self.open_saved = QPushButton()
        self.open_saved.setObjectName('secondary')
        layout.addWidget(self.open_saved)
        self.plan_label = QLabel()
        self.plan_label.setObjectName('planLabel')
        self.plan_label.setWordWrap(True)
        layout.addWidget(self.plan_label)
        divider()

        self.points_heading = section()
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
        self.hint = QLabel()
        self.hint.setObjectName('hint')
        self.hint.setWordWrap(True)
        self.hint.setMinimumHeight(self.hint.fontMetrics().lineSpacing() * 2 + 4)
        layout.addWidget(self.hint)
        self.empty_state = QLabel()
        self.empty_state.setObjectName('emptyState')
        self.empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_state.setWordWrap(True)
        self.empty_state.setMinimumHeight(96)
        layout.addWidget(self.empty_state, 1)
        self.table = QTableWidget(0, 4)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 44)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(30)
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
        stretch(self.undo, self.redo, self.clear)
        self.move_point = QPushButton()
        self.remove = QPushButton()
        stretch(self.move_point, self.remove)
        divider()

        self.area_heading = section()
        self.area_label = QLabel()
        self.area_label.setObjectName('areaSummary')
        self.area_label.setWordWrap(True)
        layout.addWidget(self.area_label)
        self.area_button = QPushButton()
        self.area_button.setObjectName('area')
        self.area_clear = QPushButton()
        stretch(self.area_button, self.area_clear)
        divider()

        self.output_heading = section()
        self.save = QPushButton()
        self.save.setObjectName('main')
        self.export = QPushButton()
        stretch(self.save, self.export)
        self.discard = QPushButton()
        self.discard.setObjectName('discard')
        self.discard.hide()
        layout.addWidget(self.discard)
        self.translate()

    def translate(self):
        self.setWindowTitle(text('Rest Points', '休息点沿线测距'))
        self.snap.setText(text('Snap', '吸附'))
        self.tolerance.setToolTip(text('Snap radius in pixels', '吸附半径（像素）'))
        self.route_heading.setText(text('1 · Route', '1 · 选择路线'))
        self.routes.setPlaceholderText(text('Choose a route layer', '请选择路线图层'))
        self.features.setPlaceholderText(text('Choose a route feature', '请选择路线要素'))
        self.zoom.setText(text('Zoom', '定位'))
        self.zoom.setToolTip(text('Zoom to the route and its stay areas', '缩放到路线及可逗留范围'))
        self.open_saved.setText(text('Open saved plan…', '打开已保存方案…'))
        self.open_saved.setToolTip(text(
            'Open a plan saved by this plugin and continue editing its points and stay areas',
            '打开本插件保存的方案，继续编辑其中的休息点和可逗留范围',
        ))
        self.points_heading.setText(text('2 · Rest points', '2 · 休息点布置'))
        self.toggle.setToolTip(text(
            'Start placing rest points on the route, or pause placing',
            '开始在路线上放置休息点，或暂停布点',
        ))
        self.table.setHorizontalHeaderLabels(text(
            ['Point', 'Gap', 'Chainage', 'Stay area'],
            ['点号', '距上一点', '起点里程', '可逗留面积'],
        ))
        self.table.setToolTip(text('Select to edit. Double-click to center.', '选中可编辑，双击居中定位。'))
        self.undo.setText(text('Undo', '撤销'))
        self.undo.setToolTip(text(
            'Undo the last point or stay-area edit. Backspace on the map also undoes points.',
            '撤销上一次点位或范围修改，地图布点时也可按退格键。',
        ))
        self.redo.setText(text('Redo', '重做'))
        self.redo.setToolTip(text('Redo the last undone edit', '恢复上一次撤销的修改'))
        self.clear.setText(text('Clear', '清空'))
        self.clear.setToolTip(text(
            'Remove all rest points and stay areas from this draft. Undo restores them.',
            '清空本轮全部休息点和可逗留范围，可撤销恢复。',
        ))
        self.move_point.setText(text('Move point', '移动选中点'))
        self.move_point.setToolTip(text(
            'Move the selected rest point to another place along the route',
            '将选中的休息点移动到路线上的新位置',
        ))
        self.remove.setText(text('Delete point', '删除选中点'))
        self.remove.setToolTip(text(
            'Delete the selected rest point and its stay area',
            '删除选中的休息点及其可逗留范围',
        ))
        self.area_heading.setText(text('3 · Stay area', '3 · 可逗留范围'))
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
        self.output_heading.setText(text('4 · Save & export', '4 · 保存与出图'))
        self.save.setText(text('Save GPKG', '保存 GPKG'))
        self.save.setToolTip(text(
            'Save the current plan as a new GeoPackage, including the route line so it can be reopened for editing',
            '将当前方案另存为新的 GeoPackage，内含游线，可再次打开继续编辑',
        ))
        self.export.setToolTip(text(
            'Export the draft or last saved plan as an A3 PDF or PNG',
            '将本轮方案或最近保存的方案导出为 A3 横版 PDF 或 PNG',
        ))
        self.discard.setText(text('Discard changes', '不保存修改'))
        self.discard.setToolTip(text(
            'Discard all unsaved edits and restore the plan as it was opened. The saved file is not changed.',
            '放弃本次所有未保存的修改，恢复到打开方案时的状态；已保存的文件不会被改动。',
        ))
        self.show_empty(has_route=False)

    def show_empty(self, has_route=True):
        if has_route:
            self.empty_state.setText(text(
                'No rest points yet.\nClick “Start placing points”, then click along the route.',
                '还没有休息点。\n点击“开始布点”，然后沿路线单击放置。',
            ))
        else:
            self.empty_state.setText(text(
                'No route yet.\nLoad a route layer in QGIS, or open a saved plan.',
                '还没有路线。\n请先在 QGIS 中加载路线图层，或打开已保存方案。',
            ))

    def set_plan_status(self, loaded_name=None, route_name=None, modified=False):
        if loaded_name:
            mark = text(' · unsaved edits', ' · 有未保存修改') if modified else ''
            prefix = text('Editing saved plan', '正在编辑已保存方案')
            self.plan_label.setText(f'{prefix} · {loaded_name}{mark}')
        elif route_name:
            self.plan_label.setText(text(f'New draft · {route_name}', f'新方案草稿 · {route_name}'))
        else:
            self.plan_label.setText(text(
                'No plan yet. Choose a route below or open a saved plan.',
                '尚无方案。请选择下方路线，或打开已保存方案。',
            ))

    def show_points(self, points, unit, area_labels=None, selected_row=None, has_route=True):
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
        has_points = bool(points)
        self.table.setVisible(has_points)
        self.empty_state.setVisible(not has_points)
        if not has_points:
            self.show_empty(has_route=has_route)
        self.summary.setText(text(
            f'Points: {len(points)}    ·    Total: {total:.2f} {unit}',
            f'已布置 {len(points)} 个点    ·    合计 {total:.2f} {unit}',
        ))
        if has_points:
            row = selected_row if selected_row is not None and 0 <= selected_row < len(points) else len(points) - 1
            self.table.selectRow(row)
            self.table.scrollToItem(self.table.item(row, 0))
