"""Bilingual, printable diagnostics preview. No remote resources or links."""
from html import escape
from pathlib import Path

from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QTextBrowser,
                               QVBoxLayout, QMessageBox)

from .device_check import desktop_snapshot, run_device_check, save_report
from .icons import icon
from .i18n import tr


TITLES = {
    "graphics": ("OpenGL дүрслэгч таних", "Identify OpenGL renderer"),
    "native": ("Оновчлолын хөдөлгүүр", "Native optimization engine"),
    "sample": ("Цооног · блок · эзлэхүүн · олборлолт · тэжээл", "Holes · blocks · volume · mined · feed"),
    "project": ("Төсөл хадгалах, дахин нээх", "Save and reopen project"),
    "recovery": ("Нөөцөөс сэргээх", "Restore recovery snapshot"),
    "csv": ("CSV бичих, мөр бүрийг тулгах", "Write CSV and compare every row"),
}
HINTS = {
    "graphics": ("3D харагдацыг нээгээд дахин шалгана уу. CPU дүрслэлийн горимыг мөн туршиж болно.",
                 "Open the 3D view and retry. You can also test the CPU renderer."),
    "native": ("Программын багцыг бүрэн задалсан эсэхийг шалгана уу.",
               "Check that the application package was extracted completely."),
    "sample": ("Жишээ өгөгдөл болон тооцооны хөдөлгүүрийг шалгана уу.",
               "Check the bundled examples and calculation engine."),
    "storage": ("Түр хавтасны бичих эрх, дискний зайг шалгана уу.",
                "Check write access to temporary storage and available disk space."),
}


def report_html(report):
    def choose(mn, en):
        return en if report["display"]["language"] == "en" else mn

    def text(value):
        return escape(str(value)) if value is not None else "—"

    system, display = report["system"], report["display"]
    graphics = display["opengl"]
    checks = report["checks"]
    count = sum(item["status"] == "passed" for item in checks)
    states = {"passed": (choose("Тэнцсэн", "Passed"), "#006b5b"),
              "failed": (choose("Алдаа", "Failed"), "#ad392d"),
              "skipped": (choose("Алгассан", "Skipped"), "#85520c")}
    title = choose("Төхөөрөмжийн шалгалт", "Device check")
    lead = choose("Тэнцсэн шалгалт", "Local checks passed")
    kind = choose("Суулгац / зөөврийн багц", "Packaged application") if report["packaged"] else choose("Эх код", "Source")
    out = [f"""<!doctype html><html lang="{choose('mn','en')}"><head><meta charset="utf-8">
    <title>RAINYMINE · {title}</title>
    <style>body{{font-family:'Segoe UI',sans-serif;color:#193548;background:#fff;margin:20px auto;max-width:950px;padding:12px}}
    h1{{font-size:1.5em}}h2{{font-size:1.1em;color:#145376;margin-top:20px}}
    table{{width:100%;border-collapse:collapse}}th,td{{padding:9px;text-align:left;vertical-align:top;border-bottom:1px solid #d4e2e9}}
    th{{background:#eaf1f5}}p{{line-height:1.4}}small{{color:#436276}}</style></head><body>
    <p><b>RAINYMINE &nbsp; {text(report['version'])}</b> &nbsp; · &nbsp; {kind} &nbsp; · &nbsp; {text(report['timestamp_utc'])}</p>
    <h1>{title}</h1><p style="color:#124f61"><b>{lead} &nbsp; {count} / {len(checks)}</b></p>
    <table width="100%" cellpadding="6" cellspacing="0"><tr bgcolor="#edf4f6">
    <th>{choose('Шалгалт','Check')}</th><th>{choose('Төлөв','Result')}</th>
    <th>{choose('Хэмжилт','Measurement')}</th><th>{choose('мс','ms')}</th></tr>"""]
    for i, item in enumerate(checks):
        key = item["key"]
        label, color = states[item["status"]]
        detail = text(item["detail"])
        if item["status"] == "failed":
            detail += "<br>" + choose(*HINTS.get(key, HINTS["storage"]))
        elif item["status"] == "skipped":
            detail = choose("Жишээ тооцоолол амжилтгүй", "Example failed")
        shade = '#f3f7fa' if i % 2 else '#ffffff'
        out.append(f'<tr bgcolor="{shade}"><td>{choose(*TITLES[key])}</td>'
                   f'<td style="color:{color}"><b>{label}</b></td><td>{detail}</td>'
                   f'<td>{text(item.get("elapsed_ms"))}</td></tr>')
    out.append(f'</table><h2>{choose("Туршсан орчин","Test environment")}</h2>')
    for caption, value in (
        (choose("Үйлдлийн систем", "Operating system"),
         " ".join(str(system[k]) for k in ("os","release","build","architecture") if system.get(k))),
        (choose("Логик CPU · санах ой", "Logical CPUs · memory"),
         f"{system['logical_cpu'] or '—'} · {system['ram_gib'] or '—'} GiB"),
        ("OpenGL", " · ".join(graphics.get(k, '—') for k in ("vendor", "renderer", "version"))),
        ("Qt · VTK", f"{display['qt']} · {display['vtk']}"),
        (choose("Дэлгэц · 3D цонх", "Logical screen · 3D viewport"),
         " · ".join(" × ".join(map(str, display[k] or [])) for k in ("screen_logical", "viewport"))),
        (choose("Дэлгэц · интерфэйс", "Display · interface"),
         f"{display['device_pixel_ratio']*100:.0f}% · {display['scale_percent']}%")):
        out.append(f'<p><b>{caption}</b> &nbsp; {text(value)}</p>')
    out.append('<h2>'+choose("Тусдаа баталгаажуулах ажил", "Separate review required")+'</h2>')
    out.append('<p>'+choose(
        "Энэ шалгалтад зохиомол жишээ хэрэглэв. Бодит Windows төхөөрөмж, драйвер, шинэчлэлт ба буцаалт, лиценз идэвхжүүлэлт, бодит ордын хараат бус хяналт, түгээлтийн нөхцөл ба гарын үсгийг тусад нь баталгаажуулна.",
        "This check uses synthetic data. Physical Windows devices, drivers, upgrades and rollback, license activation, independent deposit review, distribution approval and signing require separate verification.")+'</p>')
    out.append('</body></html>')
    return "".join(out)


class DeviceDialog(QDialog):
    def __init__(self, parent, report):
        super().__init__(parent)
        self.report = report
        self.setWindowTitle(tr("Төхөөрөмжийн шалгалт"))
        self.resize(880, 705)
        layout = QVBoxLayout(self)
        self.preview = QTextBrowser()
        self.preview.setOpenExternalLinks(False)
        self.preview.setOpenLinks(False)
        self.preview.setHtml(report_html(report))
        self.preview.setAccessibleName(self.windowTitle())
        layout.addWidget(self.preview)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.button(QDialogButtonBox.StandardButton.Close).setText(tr("Хаах"))
        box.rejected.connect(self.reject)
        for suffix in ("html", "json"):
            button = box.addButton(tr("Хадгалах") + " " + suffix.upper(), QDialogButtonBox.ButtonRole.ActionRole)
            button.setIcon(icon("export"))
            button.clicked.connect(lambda checked=False, ext=suffix:self.export(ext))
        layout.addWidget(box)

    def export(self, suffix):
        filename, _ = QFileDialog.getSaveFileName(
            self, self.windowTitle(), "Rainymine-DeviceCheck."+suffix, f"{suffix.upper()} (*.{suffix})")
        if not filename:
            return
        path = Path(filename)
        if path.suffix.lower() != "."+suffix:
            path = Path(filename + "." + suffix)
            if path.exists() and QMessageBox.question(self, self.windowTitle(),
                    tr("Өмнөх тайланг солих уу?")) != QMessageBox.StandardButton.Yes:
                return
        self.parent().guard(lambda: save_report(path, self.report))


def start_check(window):
    display = desktop_snapshot(window)

    def show(report):
        dialog = DeviceDialog(window, report)
        dialog.exec()
        dialog.deleteLater()

    window.launch_task(tr("Төхөөрөмжийн шалгалт"), lambda cancel:run_device_check(display, cancel), show)
