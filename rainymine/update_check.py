"""Opt-in release notices. No executable download or changes to installed files."""
import json
import re
import time

from . import __version__

API = "https://api.github.com/repos/ssboroo/Rainymine/releases/latest"
RELEASES = "https://github.com/ssboroo/Rainymine/releases"
MAX_BYTES = 256 * 1024


def release_notice(data, current=__version__):
    if not isinstance(data, bytes) or len(data) > MAX_BYTES:
        raise ValueError("Invalid release payload")
    release = json.loads(data)
    if not isinstance(release, dict):
        raise ValueError("Invalid release metadata")
    if release.get("draft") is not False or release.get("prerelease") is not False:
        return None
    stable = r"v?(0|[1-9][0-9]{0,7})\.(0|[1-9][0-9]{0,7})\.(0|[1-9][0-9]{0,7})"
    tag = release.get("tag_name")
    remote = re.fullmatch(stable, tag) if isinstance(tag, str) else None
    local = re.fullmatch(stable + r"(-rc\.[0-9]+)?", current)
    if not remote or not local:
        raise ValueError("Unknown release tag")
    latest = tuple(map(int, remote.groups()))
    installed = tuple(map(int, local.groups()[:3]))
    if latest > installed or (latest == installed and local[4]):
        return tag
    return None


def install_actions(window):
    from PySide6.QtCore import QSettings, QTimer, QUrl
    from PySide6.QtGui import QDesktopServices, QAction
    from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
    from PySide6.QtWidgets import QMessageBox
    from .icons import icon
    from .strata_ui import label

    settings = QSettings("Rainy Studio", "RAINYMINE")
    manual = QAction(icon("download"), "Шинэ хувилбар шалгах", window)
    daily = QAction(icon("check"), "GitHub-аас өдөрт нэг удаа шалгах", window)
    daily.setCheckable(True)
    daily.setChecked(settings.value("updates/enabled", False, type=bool))
    window.help_menu.addActions([manual, daily])
    manager = QNetworkAccessManager(window)

    def check(automatic=False):
        if not manual.isEnabled():
            return
        now = int(time.time())
        last = settings.value("updates/checked", 0, type=int)
        if automatic and (not daily.isChecked() or 0 <= now-last < 86400):
            return
        manual.setEnabled(False)
        settings.setValue("updates/checked", now)
        request = QNetworkRequest(QUrl(API))
        request.setTransferTimeout(12000)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        request.setRawHeader(b"User-Agent", b"Rainymine-Release-Check")
        reply = manager.get(request)
        reply.readyRead.connect(lambda: reply.abort() if reply.bytesAvailable() > MAX_BYTES else None)

        def finish():
            manual.setEnabled(True)
            reply.deleteLater()
            if automatic and not daily.isChecked():
                return
            code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            title = label("Хувилбар шалгах", "Release check")
            try:
                if code == 404:
                    notice = None
                elif code == 200:
                    notice = release_notice(bytes(reply.read(MAX_BYTES+1)))
                else:
                    raise ValueError("Release check unavailable")
            except (ValueError, RecursionError):
                if not automatic:
                    QMessageBox.warning(window, title, label("Шалгаж чадсангүй. Холболтоо шалгана уу.",
                                                            "Could not check releases. Check the connection."))
                return
            if notice:
                text = label(f"{notice} гарсан байна. GitHub дахь хувилбаруудыг харах уу?",
                             f"{notice} is available. Open releases on GitHub?")
                if QMessageBox.question(window, title, text) == QMessageBox.StandardButton.Yes:
                    QDesktopServices.openUrl(QUrl(RELEASES))
            elif not automatic:
                QMessageBox.information(window, title, label("Шинэ тогтвортой хувилбар олдсонгүй.",
                                                             "No newer stable release found."))

        reply.finished.connect(finish)

    manual.triggered.connect(lambda: check(False))
    daily.toggled.connect(lambda enabled: settings.setValue("updates/enabled", enabled))
    timer = QTimer(window)
    timer.timeout.connect(lambda: check(True))
    timer.start(3600000)
    first = QTimer(window)
    first.setSingleShot(True)
    first.timeout.connect(lambda: check(True))
    first.start(15000)
