"""Readable native ribbon commands: wrapped captions without elision."""
from PySide6.QtCore import Qt, QSize, QRect, QEvent
from PySide6.QtGui import QIcon, QPainter, QPalette
from PySide6.QtWidgets import QToolButton, QStyle, QStyleOptionToolButton, QSizePolicy


class RibbonButton(QToolButton):
    """Keep the full action text for localization, search and accessibility.

    Qt's text-under-icon toolbutton can elide even explicit multiline captions.
    Paint a native button with an icon beside a measured, word-wrapped caption.
    Width grows for translations rather than shrinking the font or clipping text.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('ribbonCommand')
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setIconSize(QSize(22, 22))

    def set_scale(self, scale):
        side = round(22*scale/100)
        self.setIconSize(QSize(side, side))
        self.fit_caption()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        from PySide6.QtWidgets import QScrollArea
        parent = self.parentWidget()
        while parent and not isinstance(parent, QScrollArea):
            parent = parent.parentWidget()
        if parent:
            parent.ensureWidgetVisible(self, 6, 0)

    def caption(self):
        return ' '.join(self.text().split())

    def caption_rect(self):
        return QRect(16+self.iconSize().width(), 6, self.width()-self.iconSize().width()-24, self.height()-12)

    def caption_bounds(self, width=None):
        return self.fontMetrics().boundingRect(
            QRect(0, 0, (width or self.width())-self.iconSize().width()-24, 1000),
            Qt.TextFlag.TextWordWrap, self.caption())

    def fit_caption(self):
        if not self.caption():
            return
        width = round(self.iconSize().width()*5.8)
        longest = max(self.fontMetrics().horizontalAdvance(word)
                      for word in self.caption().split())
        width = max(width, longest+self.iconSize().width()+28)
        while self.caption_bounds(width).height() > self.fontMetrics().lineSpacing()*2:
            width += 12
        height = max(34, self.iconSize().height()+12, self.caption_bounds(width).height()+12)
        self.setFixedSize(width, height)
        self.setAccessibleName(self.caption())
        self.setToolTip(self.caption())
        self.updateGeometry()
        self.update()

    def setText(self, text):
        super().setText(text)
        self.fit_caption()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self.fit_caption()

    def paintEvent(self, event):
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        option.text = ''
        option.icon = QIcon()
        painter = QPainter(self)
        self.style().drawComplexControl(QStyle.ComplexControl.CC_ToolButton,
                                       option, painter, self)
        mode = QIcon.Mode.Normal if self.isEnabled() else QIcon.Mode.Disabled
        side = self.iconSize().width()
        self.icon().paint(painter, QRect(8, (self.height()-side)//2, side, side),
                          Qt.AlignmentFlag.AlignCenter, mode)
        group = QPalette.ColorGroup.Active if self.isEnabled() else QPalette.ColorGroup.Disabled
        painter.setPen(self.palette().color(group, QPalette.ColorRole.ButtonText))
        painter.setFont(self.font())
        painter.drawText(self.caption_rect(),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter |
                         Qt.TextFlag.TextWordWrap, self.caption())
