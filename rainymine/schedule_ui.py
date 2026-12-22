"""Re-openable, read-only schedule tables with machine-readable CSV headings."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox, QLabel,
                               QTableView, QTabWidget, QVBoxLayout)

from .core import write_records
from .i18n import tr
from .icons import icon
from .results_table import ResultTableModel


COLUMNS = {
    "received_t": "Овоолгад (т)", "to_stockpile_t": "Овоолгад (т)", "closing_t": "Үлдэгдэл (т)",
    "closing_metal_t": "Үлдсэн металл (т)", "hauled_t": "Тээвэрлэсэн (т)",
    "recovered_metal_t": "Авсан металл (т)", "revenue": "Орлого", "cost": "Зардал",
    "cash_flow": "Мөнгөн урсгал", "discounted_cash_flow": "Хорогдуулсан урсгал",
    "period": "Үе", "mined_t": "Олборлолт (т)", "feed_t": "Боловсруулах (т)",
    "below_cutoff_t": "Заагаас доош (т)", "unestimated_t": "Үнэлээгүй (т)",
    "feed_grade": "Тэжээлийн агуулга", "grade_unit": "Нэгж", "contained_metal_t": "Металл (т)",
    "block_id": "Блокийн ID", "grade": "Агуулга", "tonnes": "Тонн",
    "fallback_density": "Орлуулсан эсэх", "density_t_m3": "Нягт (т/м³)",
    "process_tonnes": "Боловсруулах (т)", "value": "Утга", "predecessors": "Өмнөх ID",
    "reason": "Шалтгаан", "parameter": "Параметр"
}


class ScheduleTable(ResultTableModel):
    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        label = super().headerData(section, orientation, role)
        if orientation == Qt.Orientation.Horizontal and label in COLUMNS:
            return tr(COLUMNS[label])
        return label


class ScheduleDialog(QDialog):
    def __init__(self, parent, plan):
        super().__init__(parent)
        self.setWindowTitle(tr('Хуваарийн тайлан'))
        self.resize(1050, 560)
        layout = QVBoxLayout(self)
        totals = plan['period_balance']
        summary = '     ·     '.join(f"{tr(COLUMNS[key])}  {sum(t[key] for t in totals):,.2f}"
                                   for key in ('mined_t', 'feed_t', 'unestimated_t'))
        summary += f"     ·     {tr('Хуваарилаагүй (т)')}  {plan['unscheduled_t']:,.2f}"
        label = QLabel(summary)
        label.setWordWrap(True)
        label.setObjectName('scheduleSummary')
        layout.addWidget(label)
        self.tabs = QTabWidget()
        self.tables = []
        layout.addWidget(self.tabs, 1)
        self.add_table('Үеийн баланс', totals)
        self.add_table('Блокууд', plan['rows'])
        self.add_table('Хуваарилаагүй', plan.get('unscheduled') or
                       [dict(id=k, reason='not_selected') for k in plan.get('unselected', [])])
        details = {**plan.get("assumptions", {}), **{k:v for k, v in plan.items()
                   if isinstance(v, (int, float, str, bool))}}
        self.add_table('Тооцооны нөхцөл', [dict(parameter=k, value=v) for k, v in details.items()])
        note = QLabel(tr("Босоо дараалал. Үнэлээгүй блокийг боловсруулахгүй. Налуу, овоолго, тээврийн сүлжээг тусад нь шалгана."))
        if plan.get("stockpile"):
            note.setText(tr("Нэг овоолго, бүрэн холилдоно. Олборлолтын дараа үлдсэн тээврийн хүчин чадлаар авна. Хөрөнгө оруулалт, татвар ороогүй."))
        note.setWordWrap(True)
        layout.addWidget(note)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        save = box.addButton(tr("CSV экспорт"), QDialogButtonBox.ButtonRole.ActionRole)
        save.setIcon(icon("export"))
        save.clicked.connect(self.export)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    def add_table(self, name, rows):
        if not rows:
            return
        fields = list(dict.fromkeys(key for row in rows for key in row))
        table = QTableView()
        model = ScheduleTable(fields, rows, table)
        table.setModel(model)
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        table.verticalHeader().setDefaultSectionSize(max(30, table.fontMetrics().height()+12))
        table.verticalHeader().hide()
        for i, field in enumerate(fields):
            table.setColumnWidth(i, max(94, table.fontMetrics().horizontalAdvance(tr(COLUMNS.get(field, field)))+30))
        self.tabs.addTab(table, tr(name))
        self.tables.append((fields, rows))

    def export(self):
        fields, rows = self.tables[self.tabs.currentIndex()]
        owner = self.parent()
        path = owner.destination(self.windowTitle(), 'csv')
        if path:
            owner.guard(lambda:write_records(path, rows, fields))


def show_plan(parent, plan):
    dialog = ScheduleDialog(parent, plan)
    dialog.exec()
    dialog.deleteLater()
