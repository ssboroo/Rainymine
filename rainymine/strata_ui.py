"""Native editor and diagnostics for a linked drillhole stratigraphy model."""
from collections import Counter
from copy import deepcopy
import math

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox,
    QFormLayout, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
    QPushButton, QScrollArea, QTableView, QTableWidget, QTableWidgetItem, QTabWidget,
    QVBoxLayout, QWidget)

from .core import Collar, write_records
from .i18n import language, tr
from .results_table import ResultTableModel
from .ribbon import RibbonButton
from .strata import traces
from .strata_analysis import predict_hole, validation_report
from .strata_model import build_strata, domain_report
from .workbench import icon


def label(mn, en):
    return en if language() == "en" else mn


def note(text):
    result = QLabel(text)
    result.setObjectName("selectionInfo")
    result.setWordWrap(True)
    result.setTextFormat(Qt.TextFormat.PlainText)
    return result


def defaults(project):
    link = project.workspace.get("linked_strata", {})
    saved = link.get("recipe", {})
    codes = list(dict.fromkeys(row.rock for row in sorted(
        project.lithology, key=lambda r: (r.hole_id, r.from_m))))
    if not 2 <= len(codes) <= 32:
        raise ValueError(label("2–32 төрлийн чулуулгийн литологи оруулна уу.",
                               "Load lithology with 2–32 distinct rock codes."))
    order = [c for c in saved.get("order", []) if c in codes]
    order.extend(c for c in codes if c not in order)
    if saved:
        return dict(saved, order=order)
    points = [p for trace in traces(project).values() for p in trace.positions]
    low = [math.floor(min(col)) for col in zip(*points)]
    high = [max(low[i]+1, math.ceil(max(col))) for i, col in enumerate(zip(*points))]
    size = [max(1, math.ceil((b-a) / 12)) for a, b in zip(low, high)]
    return dict(order=order, bounds=low+high, size=size, levels=0,
                estimate={"method": "idw"} if project.assays else None)


class StrataDialog(QDialog):
    def __init__(self, parent, project):
        super().__init__(parent)
        self.setWindowTitle(tr("Өрөмдлөгөөс давхарга үүсгэх"))
        self.resize(865, 565)
        recipe = defaults(project)
        root = QVBoxLayout(self)
        title = QLabel(label("Литологиос блок загвар байгуулах", "Build a block model from logged contacts"))
        title.setObjectName("brand")
        root.addWidget(title)
        body = QHBoxLayout()
        root.addLayout(body, 1)
        left = QVBoxLayout()
        body.addLayout(left, 4)
        left.addWidget(note(label("Чулуулгийг дээрээс доош эрэмбэлнэ үү. Нягтыг хоосон үлдээж болно.",
                                  "Confirm the rock sequence from top to bottom. Density is optional.")))
        self.table = QTableWidget(len(recipe["order"]), 2)
        self.table.setHorizontalHeaderLabels([label("Чулуулаг", "Rock"), label("Нягт, т/м³", "Density, t/m³")])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1, 115)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(35)
        for i, code in enumerate(recipe["order"]):
            item = QTableWidgetItem(code)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            item.setToolTip(code)
            self.table.setItem(i, 0, item)
            self.table.setItem(i, 1, QTableWidgetItem(str(recipe.get("densities", {}).get(code, ""))))
        self.table.selectRow(0)
        left.addWidget(self.table)
        buttons = QHBoxLayout()
        left.addLayout(buttons)
        for text, step in [(label("↑ Дээш", "↑ Up"), -1), (label("↓ Доош", "↓ Down"), 1)]:
            button = QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(lambda checked=False, d=step: self.move_row(d))
            buttons.addWidget(button)
        self.tabs = QTabWidget()
        body.addWidget(self.tabs, 6)
        grid = QGridLayout()
        self.page(label("Тор ба зааг", "Grid and contacts"), grid)
        self.grid_fields = []
        for i, axis in enumerate("XYZ", 1):
            grid.addWidget(QLabel(axis), 0, i)
            grid.setColumnStretch(i, 1)
        for j, name in enumerate(["Min (m)", "Max (m)", label("Хэмжээ (м)", "Size (m)")]):
            grid.addWidget(QLabel(name), j+1, 0)
            for i in range(3):
                field = QLineEdit(str((recipe["bounds"] + recipe["size"])[3*j+i]))
                field.setAccessibleName(name + " " + "XYZ"[i])
                self.grid_fields.append(field)
                grid.addWidget(field, j+1, i+1)
        self.levels = QComboBox()
        self.levels.addItems([label("Зөвхөн үндсэн блок", "Parent cells only"), "2 × 2 × 2", "4 × 4 × 4"])
        self.levels.setCurrentIndex(recipe.get("levels", 0))
        grid.addWidget(QLabel(label("Дэд блок", "Sub-blocks")), 4, 0)
        grid.addWidget(self.levels, 4, 1, 1, 3)
        self.edge = QLineEdit(str(recipe.get("max_edge", 0)))
        grid.addWidget(QLabel(label("TIN ирмэгийн дээд урт (м)", "Max TIN edge (m)")), 5, 0, 1, 3)
        grid.addWidget(self.edge, 5, 3)
        self.count = note("")
        grid.addWidget(self.count, 6, 0, 1, 4)
        grid.addWidget(note(label("0 бол ирмэгийн хязгааргүй. Зааг тус бүрд нэг хагарлын бүсэд нэг шулуунд үл орших 3-аас доошгүй цэг хэрэгтэй.",
                                  "0 disables the edge limit. Each contact needs ≥3 non-collinear picks in the same fault zone.")), 7, 0, 1, 4)
        grid.setRowStretch(8, 1)
        for field in self.grid_fields:
            field.textChanged.connect(self.count_cells)
        self.levels.currentIndexChanged.connect(self.count_cells)
        self.count_cells()

        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.page(label("Агуулгын үнэлгээ", "Grade estimation"), form)
        p = recipe.get("estimate") or {}
        self.method = QComboBox()
        for text, value in [(label("Зөвхөн геологи", "Geology only"), None), ("IDW", "idw"),
                            (label("Ойрын сорьц", "Nearest neighbour"), "nearest"),
                            (label("Ердийн кригинг (OK)", "Ordinary kriging"), "kriging")]:
            self.method.addItem(text, value)
        self.method.setCurrentIndex(max(0, self.method.findData(p.get("method"))))
        form.addRow(label("Арга", "Method"), self.method)
        self.settings = {}
        for name, key, default in [
                (label("Композит (м)", "Composite (m)"), "composite_length", 5),
                (label("Радиус X, Y, Z (м)", "Radii X, Y, Z (m)"), "radii", [200, 200, 100]),
                (label("Азимут, налуу, эргэлт (°)", "Azimuth, dip, roll (°)"), "search_angles", [90, 0, 0]),
                (label("Сорьцын доод тоо", "Min samples"), "minimum", 3),
                (label("Сорьцын дээд тоо", "Max samples"), "neighbors", 12),
                (label("Цооногийн доод тоо", "Min holes"), "minimum_holes", 1),
                (label("Нэг цооногийн дээд тоо", "Max per hole"), "max_per_hole", 6),
                ("Top cut (" + project.grade_unit + ")", "top_cut", ""),
                (label("IDW зэрэг", "IDW power"), "power", 2),
                ("Nugget", "nugget", 0), ("Partial sill", "partial_sill", 1),
                ("Range (m)", "range_m", 100),
                (label("Чиглэлийн 3 хүрээ (м, хоосон бол ижил)", "Three ranges (m, blank = isotropic)"), "variogram_ranges", ""),
                (label("Вариограммын азимут, налуу, эргэлт °", "Variogram azimuth, dip, roll °"), "variogram_angles", [90, 0, 0])]:
            value = p.get(key, default)
            field = QLineEdit(", ".join(map(str, value)) if isinstance(value, list)
                              else "" if value is None else str(value))
            self.settings[key] = field
            form.addRow(name, field)
        self.family = QComboBox()
        self.family.addItems(["spherical", "exponential", "gaussian"])
        self.family.setCurrentText(p.get("variogram_model", "spherical"))
        form.addRow(label("Вариограмм", "Variogram"), self.family)
        self.settings["variogram_ranges"].textChanged.connect(self.enable_method)
        self.method.currentIndexChanged.connect(self.enable_method)
        self.enable_method()
        root.addWidget(note(label("Идэвхтэй блок загвар болон түүнээс тооцсон тайланг солино. Эх хүснэгт хэвээр үлдэнэ. Ctrl+Z-ээр буцаана.",
                                  "Replaces the active grid and its derived reports. Source logs stay intact. Ctrl+Z restores the previous model.")))
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.build = box.button(QDialogButtonBox.StandardButton.Ok)
        self.build.setText(label("Загвар байгуулах", "Build model"))
        self.build.setDefault(True)
        box.button(QDialogButtonBox.StandardButton.Cancel).setText(label("Болих", "Cancel"))
        box.accepted.connect(self.validate_inputs)
        box.rejected.connect(self.reject)
        root.addWidget(box)

    def page(self, name, layout):
        page = QWidget()
        page.setLayout(layout)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        self.tabs.addTab(scroll, name)

    def move_row(self, step):
        row = self.table.currentRow()
        other = row + step
        if row < 0 or not 0 <= other < self.table.rowCount():
            return
        for column in range(2):
            a = self.table.takeItem(row, column)
            b = self.table.takeItem(other, column)
            self.table.setItem(row, column, b)
            self.table.setItem(other, column, a)
        self.table.selectRow(other)

    def enable_method(self):
        method = self.method.currentData()
        self.family.setEnabled(method == "kriging")
        for key, field in self.settings.items():
            active = bool(method)
            if key in ("range_m", "nugget", "partial_sill"):
                active = method == "kriging"
            if key in ("variogram_angles", "variogram_ranges", "range_m"):
                anisotropic = bool(self.settings["variogram_ranges"].text().strip())
                active = method == "kriging" and (key == "variogram_ranges" or
                                                 (key == "variogram_angles") == anisotropic)
            if key == "power":
                active = method == "idw"
            field.setEnabled(active)

    def grid_values(self):
        values = [float(field.text()) for field in self.grid_fields]
        if not all(map(math.isfinite, values)) or min(values[6:]) <= 0 or any(
                values[i] >= values[i+3] for i in range(3)):
            raise ValueError(label("Торны хязгаар, хэмжээг шалгана уу.", "Check grid extents and cell sizes."))
        total = math.prod(math.ceil((values[i+3]-values[i])/values[i+6]) for i in range(3))
        return values, total, total * 8**self.levels.currentIndex()

    def count_cells(self):
        try:
            _, total, fine = self.grid_values()
            self.count.setText(label(f"{total:,} үндсэн блок  ·  {fine:,} нарийн нүд",
                                     f"{total:,} parents  ·  {fine:,} finest cells"))
            self.count.setStyleSheet("color:#aa391b" if total > 50000 or fine > 250000 else "color:#066966")
        except (ValueError, OverflowError):
            self.count.setText(label("Торны утгуудыг шалгана уу.", "Check grid values."))

    def recipe(self):
        values, total, fine = self.grid_values()
        if total > 50000 or fine > 250000:
            raise ValueError(label("50,000 блок, 250,000 нарийн нүдний хязгаарт багтаана уу.",
                                   "Limit to 50,000 blocks and 250,000 finest cells."))
        order, densities = [], {}
        for i in range(self.table.rowCount()):
            rock = self.table.item(i, 0).text()
            order.append(rock)
            density = self.table.item(i, 1).text().strip()
            if density:
                densities[rock] = float(density)
        settings = None
        if self.method.currentData():
            settings = {"method": self.method.currentData()}
            for key, field in self.settings.items():
                if not field.isEnabled():
                    continue
                value = field.text().strip()
                if key == "variogram_ranges" and not value:
                    continue
                if key in ("radii", "search_angles", "variogram_ranges", "variogram_angles"):
                    values3 = [float(v) for v in value.split(",")]
                    if len(values3) != 3 or not all(map(math.isfinite, values3)):
                        raise ValueError(f"{key} · XYZ")
                    if key in ("radii", "variogram_ranges") and min(values3) <= 0:
                        raise ValueError(f"{key} > 0")
                    settings[key] = values3
                elif key in ("minimum", "neighbors", "minimum_holes", "max_per_hole"):
                    settings[key] = int(value)
                elif key != "top_cut" or value:
                    settings[key] = float(value)
            if self.family.isEnabled():
                settings["variogram_model"] = self.family.currentText()
        return dict(order=order, bounds=values[:6], size=values[6:], levels=self.levels.currentIndex(),
                    max_edge=float(self.edge.text()), estimate=settings, densities=densities)

    def validate_inputs(self):
        try:
            self.result_recipe = self.recipe()
        except (ValueError, OverflowError) as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            return
        self.accept()


def show_tables(window, title, tables, description, section=False):
    dialog = QDialog(window)
    dialog.setWindowTitle(title)
    area = window.screen().availableGeometry()
    dialog.resize(min(1180, int(area.width()*.94)), min(650, int(area.height()*.88)))
    layout = QVBoxLayout(dialog)
    layout.addWidget(note(description))
    tabs = QTabWidget()
    layout.addWidget(tabs, 1)
    if section:
        from .strata_section import StrataSection
        tabs.addTab(StrataSection(window.project), label("Огтлол", "Section"))
    for name, rows in tables:
        view = QTableView()
        columns = list(dict.fromkeys(k for row in rows for k in row))
        view.setModel(ResultTableModel(columns, rows, view))
        view.setAlternatingRowColors(True)
        view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        metrics = view.fontMetrics()
        view.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        for index, key in enumerate(columns):
            view.setColumnWidth(index, max(130, metrics.horizontalAdvance(key)+32))
        view.verticalHeader().setDefaultSectionSize(max(30, metrics.height()+12))
        tabs.addTab(view, name)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.button(QDialogButtonBox.StandardButton.Close).setText(tr("Хаах"))
    export = buttons.addButton(label("Хүснэгт экспортлох · CSV", "Export table · CSV"),
                               QDialogButtonBox.ButtonRole.ActionRole)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)

    def save():
        model = tabs.currentWidget().model()
        path = window.destination(title, "csv")
        if path:
            write_records(path, model.rows, model.columns)

    def available(index):
        export.setEnabled(index >= int(section) and bool(tables[index-int(section)][1]))

    available(0)
    tabs.currentChanged.connect(available)
    export.clicked.connect(lambda: window.guard(save))
    dialog.exec()


class StrataTools:
    def build_strata_ribbon(self):
        from PySide6.QtWidgets import QGroupBox
        group = QGroupBox("Давхаргын загвар")
        group.setObjectName("ribbonGroup")
        grid = QGridLayout(group)
        grid.setContentsMargins(5, 2, 5, 18)
        for i, (name, kind, callback) in enumerate([
                ("Өрөмдлөгөөс давхарга үүсгэх", "surface", self.strata_dialog),
                ("Давхарга шинэчлэх", "undo", self.strata_rebuild),
                ("Огтлол ба тайлан", "chart", self.strata_results),
                ("Заагийн хяналт", "grid", self.strata_validate),
                ("Цооног төлөвлөх", "holes", self.strata_plan),
                ("Домэйнээр тонн тооцох", "cube", self.strata_tonnage),
                ("Давхаргын биет үүсгэх", "cube", self.strata_solids),
                ("Давхаргыг дискэнд тооцох", "grid", self.strata_disk),
                ("Агуулгын хяналт", "chart", self.strata_grade_review),
                ("Судал ба атираа", "surface", self.lithology_rbf)]):
            button = RibbonButton()
            button.setText(name)
            button.setProperty("commandSource", name)
            button.setIcon(icon(kind))
            button.clicked.connect(lambda checked=False, cb=callback: self.guard(cb))
            grid.addWidget(button, i % 2, i // 2)
        self.ribbon.widget(2).widget().layout().insertWidget(0, group)

    def strata_dialog(self):
        dialog = StrataDialog(self, self.project)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.strata_run(dialog.result_recipe)

    def strata_rebuild(self):
        link = self.project.workspace.get("linked_strata")
        if not link:
            return self.strata_dialog()
        self.strata_run(deepcopy(link["recipe"]))

    def strata_run(self, recipe):
        if self.project.workspace.get("block_model"):
            answer = QMessageBox.question(self, tr("Давхаргын загвар"),
                label("Одоогийн блок загвар, түүнээс тооцсон тайлан, хуваарийг солих уу? Ctrl+Z-ээр буцааж болно.",
                      "Replace the active grid and its derived reports and schedules? Ctrl+Z restores them."),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
        source = self.project

        def apply(result):
            candidate, _ = result
            self.scene.mode = "lithology"
            self.commit(candidate)
            self.record_step("logged_strata", recipe)
            self.strata_results()

        self.launch_task(tr("Давхарга шинэчлэх"),
                         lambda cancel, progress: build_strata(source, recipe, cancel, progress),
                         apply, with_progress=True)

    def strata_results(self):
        link = self.project.workspace.get("linked_strata") or {}
        if link.get("state") != "current":
            raise ValueError(tr("Эхлээд давхаргын загвараа шинэчилнэ үү."))
        report = link["report"]
        counts = [dict(status=k, count=v) for k, v in report["status_counts"].items()]
        exclusions = [dict(reason=k, count=v) for k, v in report["skipped"].items()]
        n, samples = report["blocks"], report["composites"]
        title = label(f"{n:,} блок  ·  {samples:,} композит  ·  Блокийн төвөөр тооцсон, ангилаагүй",
                      f"{n:,} blocks  ·  {samples:,} composites  ·  Centre support, unclassified")
        tables = [(label("Зааг", "Contacts"), report["contacts"]),
                  (label("Блокийн төлөв", "Block status"), counts),
                  (label("Алгассан", "Excluded"), exclusions)]
        if "solid_balance" in report:
            tables.append((label("Эзлэхүүн", "Volumes"), report["solid_balance"]))
        show_tables(self, tr("Огтлол ба тайлан"), tables,
                    title + "  ·  " + link["run_sha256"][:12], section=True)

    def strata_solids(self):
        from .strata_solids import build_solids
        source = self.project

        def apply(result):
            candidate, rows = result
            self.commit(candidate)
            self.show_rows(label("Биет ба блокийн эзлэхүүн (м³)", "Solid and grid volumes (m³)"), rows)

        self.launch_task(tr("Давхаргын биет үүсгэх"), lambda cancel: build_solids(source, cancel), apply)

    def strata_disk(self):
        from PySide6.QtWidgets import QFileDialog
        from .strata_disk import create_strata_store
        project = self.project
        link = project.workspace.get("linked_strata") or {}
        if link.get("state") != "current":
            raise ValueError(tr("Эхлээд давхаргын загвараа шинэчилнэ үү."))
        if not project.crs_code:
            raise ValueError(label("Метрийн проекцтой CRS код хэрэгтэй.",
                                   "A projected metre CRS code is required."))
        settings = link["recipe"].get("estimate")
        if settings and settings["method"] != "idw":
            raise ValueError(label("IDW эсвэл зөвхөн геологи сонгон загвараа шинэчилнэ үү.",
                                   "Rebuild using IDW or geology only."))
        title = tr("Давхаргыг дискэнд тооцох")
        values = self.params(title + label(" · Тогтмол тор, дээд тал нь 50 сая блок",
                                            " · Regular grid, up to 50 million cells"),
                             {"NX": 100, "NY": 100, "NZ": 100})
        if not values:
            return
        counts = [int(values["N"+a]) for a in "XYZ"]
        path, _ = QFileDialog.getSaveFileName(self, title, "Strata.rmdb",
                                                "RAINYMINE block database (*.rmdb)")
        if not path:
            return

        def apply(report):
            self.link_disk(report["path"])
            self.show_rows(title + " · UNCLASSIFIED", [report])

        self.launch_task(title, lambda cancel, progress: create_strata_store(
            project, path, counts, cancel, progress), apply, with_progress=True)

    def strata_validate(self):
        source = self.project

        def apply(result):
            summary, contacts, logs = result
            matches = Counter(row["status"] for row in logs)
            text = label("Заагийн үнэлгээнд цооногийг ээлжлэн хасна. Интервалын төвийг бүтэн загвартай харьцуулна.",
                         "Contact predictions hold out one hole. Interval midpoints use the full model.")
            show_tables(self, tr("Заагийн хяналт"),
                        [(label("Алдаа (м)", "Error (m)"), summary),
                         (label("Цооног хасах", "Held-out holes"), contacts),
                         (label("Интервал", "Intervals"), logs)],
                        text + "    " + "  ·  ".join(f"{k} {n:,}" for k, n in matches.items()))

        self.launch_task(tr("Заагийн хяналт"), lambda cancel: validation_report(source, cancel), apply)

    def strata_grade_review(self):
        from .strata_review import grade_review
        title = tr("Агуулгын хяналт")
        width = label("Алхам (м)", "Lag width (m)")
        count = label("Алхмын тоо", "Lag count")
        settings = self.params(title, {width: 10, count: 15})
        if not settings:
            return
        project = self.project
        lag_width, lags = float(settings[width]), int(settings[count])

        def apply(report):
            description = label(
                "Цооног бүрийн агуулгыг ээлжлэн хасав. Геометр, вариограммын параметр тогтмол. "
                "Алдаа = таамаг − дээд хязгаар хэрэглэсэн сорьц. Стандарт алдаа зөвхөн кригингт хамаарна.",
                "Hole grades held out in turn with fixed geometry and parameters. "
                "Error = prediction − capped observation. Standard errors apply only to kriging.")
            tables = [(label("Домэйн", "Domains"), report["summary"]),
                      (label("Цооногийн хяналт", "Holdouts"), report["checks"]),
                      (label("Вариограмм", "Variogram"), report["lags"]),
                      (label("Хасагдсан", "Excluded"), [dict(reason=k, count=v)
                       for k, v in report["skipped"].items()])]
            show_tables(self, title + " · " + report["grade_unit"], tables, description)

        self.launch_task(title, lambda cancel: grade_review(project, lag_width, lags, cancel), apply)

    def strata_tonnage(self):
        model = self.project.workspace.get("block_model")
        if not model:
            raise ValueError(tr("Эхлээд давхаргын загвараа шинэчилнэ үү."))
        density = label("Орлуулах нягт (т/м³)", "Fallback density (t/m³)")
        limits = label("Захын агуулга", "Cutoffs") + f" ({self.project.grade_unit})"
        values = self.params(tr("Домэйнээр тонн тооцох"), {density: 2.7, limits: "0, 0.5, 1"})
        if values:
            cutoffs = [float(x) for x in values[limits].split(",")]
            if len(cutoffs) > 50:
                raise ValueError("Maximum 50 cutoffs")
            rows = domain_report(model, float(values[density]), cutoffs)
            self.show_rows(tr("Домэйнээр тонн тооцох") + " · UNCLASSIFIED · " + self.project.grade_unit, rows)

    def strata_plan(self):
        source = self.project
        link = source.workspace.get("linked_strata") or {}
        if link.get("state") != "current":
            raise ValueError(tr("Эхлээд давхаргын загвараа шинэчилнэ үү."))
        bounds = source.workspace["block_model"]["bounds"]
        plans = [s for s in source.workspace.get("strings", []) if s.get("planned_hole")]
        fields = {"ID": f"PLAN-{len(plans)+1:03}", "X": (bounds[0]+bounds[3])/2,
                  "Y": (bounds[1]+bounds[4])/2, "Z": bounds[5],
                  "MD (m)": bounds[5]-bounds[2], "Azimuth (°)": 0, "Dip (°)": -90}
        edits = self.params(tr("Цооног төлөвлөх"), fields)
        if not edits:
            return
        collar = Collar(edits["ID"].strip(), *(float(edits[k]) for k in list(fields)[1:]))
        if (any(h.hole_id == collar.hole_id for h in source.collars)
                or any(s["name"] == collar.hole_id for s in source.workspace.get("strings", []))):
            raise ValueError(label("Цооног эсвэл шугамын нэр давхардсан.", "Duplicate hole or string name."))

        def apply(rows):
            answer = QMessageBox.question(self, tr("Цооног төлөвлөх"),
                label("Төлөвлөсөн шулуун замналыг 3D шугам болгон хадгалах уу? Өрөмдлөгийн эх өгөгдөл өөрчлөгдөхгүй.",
                      "Save the proposed straight trace as a 3D line? Logged drillhole data stays unchanged."))
            if answer == QMessageBox.StandardButton.Yes:
                candidate = deepcopy(source)
                candidate.workspace.setdefault("strings", []).append(dict(
                    name=collar.hole_id, closed=False, planned_hole=True,
                    points=[[collar.x, collar.y, collar.z], [rows[-1]["to_"+a] for a in "xyz"]]))
                self.commit(candidate)
            self.show_rows(label("Таамагласан огтлолцол · цооног дагуух урт (м)",
                                 "Predicted intersections · downhole length (m)"), rows)

        self.launch_task(tr("Цооног төлөвлөх"), lambda cancel: predict_hole(source, collar, cancel), apply)
