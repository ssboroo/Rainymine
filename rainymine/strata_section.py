"""Interactive orthogonal sections through actual model leaf extents."""
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QWidget, QComboBox, QDoubleSpinBox, QVBoxLayout,
                               QHBoxLayout, QLabel, QSlider, QToolTip)

from .i18n import language
from .scene import rock_color


class StrataSection(QWidget):
    def __init__(self, project):
        super().__init__()
        self.model = project.workspace["block_model"]
        codes = sorted({r.rock for r in project.lithology})
        palette = {name: QColor.fromRgbF(*rock_color(i)) for i, name in enumerate(codes)}
        en = language() == "en"
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.axis = QComboBox()
        self.axis.addItems(["XZ  ·  Y", "YZ  ·  X", "XY  ·  Z"])
        self.rock = QComboBox()
        self.rock.addItem("All rocks" if en else "Бүх чулуулаг", None)
        for rock in codes:
            self.rock.addItem(rock, rock)
        self.position = QDoubleSpinBox()
        self.position.setDecimals(5)
        self.position.setSuffix(" m")
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.setAccessibleName("Section position")
        controls.addWidget(self.axis)
        controls.addWidget(self.position)
        controls.addWidget(self.slider, 1)
        controls.addWidget(self.rock)
        self.canvas = SectionCanvas(self.model, palette, project.grade_unit)
        layout.addWidget(self.canvas, 1)
        self.legend = QLabel()
        self.legend.setWordWrap(True)
        self.legend.setTextFormat(Qt.TextFormat.RichText)
        self.legend.setProperty("userText", True)
        import html
        self.legend.setText(" &nbsp; ".join(
            f'<span style="color:{color.name()}">■</span> {html.escape(rock)}'
            for rock, color in palette.items()))
        layout.addWidget(self.legend)
        self.axis.currentIndexChanged.connect(self.change_axis)
        self.rock.currentIndexChanged.connect(self.refresh)
        self.position.valueChanged.connect(self.refresh)
        self.slider.valueChanged.connect(self.slide)
        self.change_axis()

    def change_axis(self):
        self.axes = [(0, 2, 1), (1, 2, 0), (0, 1, 2)][self.axis.currentIndex()]
        axis = self.axes[2]
        bounds = self.model["bounds"]
        self.low, self.high = bounds[axis], bounds[axis+3]
        self.position.blockSignals(True)
        self.position.setRange(self.low, self.high)
        self.position.setSingleStep(self.model["size"][axis] / 2**self.model["subblock_levels"])
        self.position.setValue((self.high+self.low)/2)
        self.position.blockSignals(False)
        self.refresh()

    def slide(self, value):
        self.position.setValue(self.low+(self.high-self.low)*value/1000)

    def refresh(self):
        pos = self.position.value()
        self.slider.blockSignals(True)
        self.slider.setValue(round((pos-self.low)*1000/(self.high-self.low)))
        self.slider.blockSignals(False)
        self.canvas.slice(self.axes, pos, self.rock.currentData())


class SectionCanvas(QWidget):
    def __init__(self, model, palette, unit):
        super().__init__()
        self.model, self.palette, self.unit = model, palette, unit
        self.setMinimumSize(380, 200)
        self.setMouseTracking(True)
        self.hits = []

    def slice(self, axes, pos, selected):
        self.axes = axes
        self.visible = []
        key = "xyz"[axes[2]]
        high = self.model["bounds"][axes[2]+3]
        for block in self.model["blocks"]:
            if selected and block["domain"] != selected:
                continue
            low_edge = block[key] - block["d"+key]/2
            top_edge = block[key] + block["d"+key]/2
            if low_edge-1e-8 <= pos < top_edge-1e-8 or (pos >= high-1e-8 and top_edge >= high-1e-8):
                self.visible.append(block)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#f1f6f8"))
        i, j, _ = self.axes
        x, y = "xyz"[i], "xyz"[j]
        bounds = self.model["bounds"]
        width, height = bounds[i+3]-bounds[i], bounds[j+3]-bounds[j]
        scale = min((self.width()-165)/width, (self.height()-82)/height)
        left = (self.width()-width*scale)/2 + 24
        top = (self.height()-height*scale)/2
        painter.setPen(QColor("#3a5462"))
        painter.drawText(QRectF(left-85, top-10, 78, 20), Qt.AlignmentFlag.AlignRight, f"{bounds[j+3]:.1f}")
        painter.drawText(QRectF(left-85, top+height*scale-8, 78, 20),
                         Qt.AlignmentFlag.AlignRight, f"{bounds[j]:.1f}")
        painter.drawText(QRectF(left-44, top+height*scale+8, 100, 20),
                         Qt.AlignmentFlag.AlignCenter, f"{bounds[i]:.1f}")
        if width*scale >= 110:
            painter.drawText(QRectF(left+width*scale-50, top+height*scale+8, 100, 20),
                             Qt.AlignmentFlag.AlignCenter, f"{bounds[i+3]:.1f}")
        painter.drawText(12, 20, f"{y.upper()} ↑    {x.upper()} →    m     1:1")
        painter.fillRect(QRectF(left, top, width*scale, height*scale), QColor("#ffffff"))
        self.hits = []
        outline = QPen(QColor(255, 255, 255, 125), .7)
        for b in self.visible:
            w, h = b["d"+x], b["d"+y]
            rect = QRectF(left+(b[x]-w/2-bounds[i])*scale,
                          top+(bounds[j+3]-b[y]-h/2)*scale, w*scale, h*scale)
            color = self.palette.get(b["domain"], QColor("#e1e8ed"))
            if b["status"] == "crossed_contacts":
                color = QColor("#d12e4e")
            painter.setBrush(color)
            painter.setPen(outline if min(w, h)*scale > 3 else Qt.PenStyle.NoPen)
            painter.drawRect(rect)
            self.hits.append((rect, b))
        painter.end()

    def mouseMoveEvent(self, event):
        import html
        for rect, block in self.hits:
            if rect.contains(event.position()):
                grade = block["grade"]
                value = "—" if grade is None else f"{grade:.4g} {self.unit}"
                text = (f"{block['domain'] or '—'}  ·  {value}  ·  {block['status']}\n"
                        + "   ".join(f"{a.upper()} {block[a]:.2f}" for a in "xyz"))
                QToolTip.showText(event.globalPosition().toPoint(),
                                  "<pre>"+html.escape(text)+"</pre>", self)
                return
        QToolTip.hideText()
