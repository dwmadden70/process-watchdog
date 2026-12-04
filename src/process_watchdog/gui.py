from __future__ import annotations

import math
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from PySide6.QtCore import (
    QEventLoop,
    QPoint,
    QRect,
    QSettings,
    QSize,
    Qt,
    QThread,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QIcon,
    QKeyEvent,
    QKeySequence,
    QMoveEvent,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QPolygonF,
    QResizeEvent,
    QShortcut,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSlider,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from process_watchdog.detector import ProcessInfo, ProcessScanner, reset_process


@dataclass(frozen=True)
class ThemePalette:
    """WCAG 3.0 (APCA Lc >= 75 body / >= 60 controls) compliant color tokens."""

    name: str
    window_bg: str
    surface_bg: str
    surface_alt_bg: str
    control_bg: str
    control_hover_bg: str
    text_primary: str
    text_secondary: str
    text_disabled: str
    border: str
    gridline: str
    accent_bg: str
    accent_fg: str
    danger_bg: str
    danger_hover_bg: str
    danger_fg: str
    hung_bg: str
    hung_fg: str
    gear_stroke: str
    gear_fill: str


THEMES: dict[str, ThemePalette] = {
    "light": ThemePalette(
        name="light",
        window_bg="#F8FAFC",
        surface_bg="#FFFFFF",
        surface_alt_bg="#F1F5F9",
        control_bg="#E2E8F0",
        control_hover_bg="#CBD5E1",
        text_primary="#0F172A",      # Lc 102 on #FFFFFF
        text_secondary="#475569",    # Lc 76 on #FFFFFF
        text_disabled="#64748B",
        border="#64748B",            # Lc 54 non-text contrast
        gridline="#CBD5E1",
        accent_bg="#1D4ED8",         # Lc 79 with #FFFFFF
        accent_fg="#FFFFFF",
        danger_bg="#B91C1C",         # Lc 84 with #FFFFFF
        danger_hover_bg="#991B1B",
        danger_fg="#FFFFFF",
        hung_bg="#FBBF24",           # Lc 76 with #0F172A
        hung_fg="#0F172A",
        gear_stroke="#0F172A",
        gear_fill="#64748B",
    ),
    "dark": ThemePalette(
        name="dark",
        window_bg="#0F172A",
        surface_bg="#1E293B",
        surface_alt_bg="#172033",
        control_bg="#334155",
        control_hover_bg="#475569",
        text_primary="#F1F5F9",      # Lc 87 on #1E293B
        text_secondary="#94A3B8",    # Lc 60 on #1E293B
        text_disabled="#64748B",
        border="#94A3B8",            # Lc 49 non-text contrast
        gridline="#334155",
        accent_bg="#1D4ED8",         # Lc 79 with #FFFFFF
        accent_fg="#FFFFFF",
        danger_bg="#B91C1C",         # Lc 84 with #FFFFFF
        danger_hover_bg="#DC2626",
        danger_fg="#FFFFFF",
        hung_bg="#F59E0B",           # Lc 78 with #090D16
        hung_fg="#090D16",
        gear_stroke="#F1F5F9",
        gear_fill="#475569",
    ),
}

_ARROW_ICON_CACHE: dict[tuple[str, str], str] = {}


def _get_arrow_icon_path(direction: str, color: str) -> str:
    """Renders and caches a crisp directional triangle PNG for QSS sub-controls."""
    cache_key = (direction, color)
    cached = _ARROW_ICON_CACHE.get(cache_key)
    if cached and Path(cached).exists():
        return cached

    size = 16
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(QColor(color)))

    if direction == "up":
        pts = QPolygonF(
            [
                QPoint(8, 4),
                QPoint(13, 11),
                QPoint(3, 11),
            ]
        )
    else:
        pts = QPolygonF(
            [
                QPoint(3, 5),
                QPoint(13, 5),
                QPoint(8, 12),
            ]
        )

    painter.drawPolygon(pts)
    painter.end()

    safe_color = color.lstrip("#")
    out_dir = Path(tempfile.gettempdir()) / "process_watchdog_icons"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"arrow_{direction}_{safe_color}.png"
    pixmap.save(str(out_path), "PNG")

    posix_path = out_path.as_posix()
    _ARROW_ICON_CACHE[cache_key] = posix_path
    return posix_path


def build_stylesheet(theme: ThemePalette) -> str:
    """Generates a unified QSS stylesheet meeting WCAG 3.0 contrast standards."""
    up_arrow_path = _get_arrow_icon_path("up", theme.text_primary)
    down_arrow_path = _get_arrow_icon_path("down", theme.text_primary)

    return f"""
        QMainWindow, QDialog, QWidget {{
            background-color: {theme.window_bg};
            color: {theme.text_primary};
        }}
        QWidget#setupBackdrop {{
            background-color: rgba(2, 6, 23, 145);
        }}
        QFrame#setupDialogFrame {{
            background-color: {theme.window_bg};
            border: 2px solid {theme.border};
            border-radius: 8px;
        }}
        QFrame#setupHeaderBar {{
            background-color: {theme.control_bg};
            border-bottom: 1px solid {theme.border};
            border-top-left-radius: 6px;
            border-top-right-radius: 6px;
        }}
        QLabel#setupTitleLabel {{
            font-weight: 700;
            color: {theme.text_primary};
            background-color: transparent;
        }}
        QPushButton#setupCloseBtn {{
            background-color: transparent;
            border: 1px solid transparent;
            border-radius: 4px;
            font-weight: 700;
            padding: 2px 8px;
            color: {theme.text_primary};
        }}
        QPushButton#setupCloseBtn:hover {{
            background-color: {theme.danger_bg};
            color: {theme.danger_fg};
        }}
        QGroupBox {{
            border: 1px solid {theme.border};
            border-radius: 6px;
            margin-top: 10px;
            padding-top: 10px;
            font-weight: 600;
            color: {theme.text_primary};
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            left: 10px;
            padding: 0 4px;
            color: {theme.text_primary};
        }}
        QLabel {{
            color: {theme.text_primary};
            background-color: transparent;
        }}
        QPushButton {{
            background-color: {theme.control_bg};
            color: {theme.text_primary};
            border: 1px solid {theme.border};
            border-radius: 4px;
            padding: 5px 12px;
            font-weight: 500;
        }}
        QPushButton:hover {{
            background-color: {theme.control_hover_bg};
        }}
        QPushButton:disabled {{
            background-color: {theme.surface_alt_bg};
            color: {theme.text_disabled};
            border-color: {theme.gridline};
        }}
        QPushButton#dangerButton {{
            background-color: {theme.danger_bg};
            color: {theme.danger_fg};
            border: 1px solid {theme.danger_bg};
            font-weight: 600;
        }}
        QPushButton#dangerButton:hover {{
            background-color: {theme.danger_hover_bg};
        }}
        QPushButton#dangerButton:disabled {{
            background-color: {theme.surface_alt_bg};
            color: {theme.text_disabled};
            border-color: {theme.gridline};
        }}
        QLineEdit {{
            background-color: {theme.surface_bg};
            color: {theme.text_primary};
            border: 1px solid {theme.border};
            border-radius: 4px;
            padding: 4px 8px;
            selection-background-color: {theme.accent_bg};
            selection-color: {theme.accent_fg};
        }}
        QComboBox {{
            background-color: {theme.surface_bg};
            color: {theme.text_primary};
            border: 1px solid {theme.border};
            border-radius: 4px;
            padding: 4px 26px 4px 8px;
        }}
        QComboBox::drop-down {{
            subcontrol-origin: padding;
            subcontrol-position: top right;
            width: 22px;
            background-color: {theme.control_bg};
            border-left: 1px solid {theme.border};
            border-top-right-radius: 3px;
            border-bottom-right-radius: 3px;
        }}
        QComboBox::drop-down:hover {{
            background-color: {theme.control_hover_bg};
        }}
        QComboBox::down-arrow {{
            image: url("{down_arrow_path}");
            width: 10px;
            height: 10px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {theme.surface_bg};
            color: {theme.text_primary};
            selection-background-color: {theme.accent_bg};
            selection-color: {theme.accent_fg};
        }}
        QDoubleSpinBox {{
            background-color: {theme.surface_bg};
            color: {theme.text_primary};
            border: 1px solid {theme.border};
            border-radius: 4px;
            padding: 4px 26px 4px 8px;
            selection-background-color: {theme.accent_bg};
            selection-color: {theme.accent_fg};
        }}
        QDoubleSpinBox::up-button {{
            subcontrol-origin: border;
            subcontrol-position: top right;
            width: 22px;
            background-color: {theme.control_bg};
            border-left: 1px solid {theme.border};
            border-bottom: 1px solid {theme.border};
            border-top-right-radius: 3px;
        }}
        QDoubleSpinBox::up-button:hover {{
            background-color: {theme.control_hover_bg};
        }}
        QDoubleSpinBox::up-arrow {{
            image: url("{up_arrow_path}");
            width: 10px;
            height: 10px;
        }}
        QDoubleSpinBox::down-button {{
            subcontrol-origin: border;
            subcontrol-position: bottom right;
            width: 22px;
            background-color: {theme.control_bg};
            border-left: 1px solid {theme.border};
            border-bottom-right-radius: 3px;
        }}
        QDoubleSpinBox::down-button:hover {{
            background-color: {theme.control_hover_bg};
        }}
        QDoubleSpinBox::down-arrow {{
            image: url("{down_arrow_path}");
            width: 10px;
            height: 10px;
        }}
        QCheckBox, QRadioButton {{
            color: {theme.text_primary};
            spacing: 8px;
            background-color: transparent;
        }}
        QRadioButton::indicator {{
            width: 14px;
            height: 14px;
            border-radius: 8px;
            border: 2px solid {theme.border};
            background-color: {theme.surface_bg};
        }}
        QRadioButton::indicator:hover {{
            border-color: {theme.text_primary};
        }}
        QRadioButton::indicator:checked {{
            border: 2px solid {theme.text_primary};
            background-color: qradialgradient(
                cx: 0.5, cy: 0.5, radius: 0.45,
                fx: 0.5, fy: 0.5,
                stop: 0 #FFFFFF,
                stop: 0.55 #FFFFFF,
                stop: 0.65 {theme.accent_bg},
                stop: 1.0 {theme.accent_bg}
            );
        }}
        QCheckBox::indicator {{
            width: 14px;
            height: 14px;
            border-radius: 3px;
            border: 2px solid {theme.border};
            background-color: {theme.surface_bg};
        }}
        QCheckBox::indicator:hover {{
            border-color: {theme.text_primary};
        }}
        QCheckBox::indicator:checked {{
            border: 2px solid {theme.text_primary};
            background-color: {theme.accent_bg};
        }}
        QSlider::groove:horizontal {{
            height: 6px;
            background: {theme.control_bg};
            border: 1px solid {theme.border};
            border-radius: 3px;
        }}
        QSlider::handle:horizontal {{
            background: {theme.accent_bg};
            border: 1px solid {theme.text_primary};
            width: 14px;
            margin: -5px 0;
            border-radius: 7px;
        }}
        QTableWidget {{
            background-color: {theme.surface_bg};
            alternate-background-color: {theme.surface_alt_bg};
            color: {theme.text_primary};
            gridline-color: {theme.gridline};
            border: 1px solid {theme.border};
            selection-background-color: {theme.accent_bg};
            selection-color: {theme.accent_fg};
        }}
        QTableWidget::item:selected {{
            background-color: {theme.accent_bg};
            color: {theme.accent_fg};
        }}
        QHeaderView::section {{
            background-color: {theme.control_bg};
            color: {theme.text_primary};
            border: none;
            border-right: 1px solid {theme.border};
            border-bottom: 1px solid {theme.border};
            padding: 5px 8px;
            font-weight: 600;
        }}
        QStatusBar {{
            background-color: {theme.window_bg};
            color: {theme.text_secondary};
            border-top: 1px solid {theme.gridline};
        }}
    """


def _render_gear_pixmap(
    logical_size: int,
    scale: int = 1,
    stroke_color: str = "#0F172A",
    fill_color: str = "#64748B",
) -> QPixmap:
    """Renders a sharp, high-contrast 6-tooth mechanical gear at an exact pixel size."""
    px = logical_size * scale
    pixmap = QPixmap(px, px)
    pixmap.setDevicePixelRatio(float(scale))
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    s = float(logical_size)
    cx, cy = s / 2.0, s / 2.0
    outer_r = s * 0.44
    root_r = s * 0.31
    hole_r = s * 0.14
    teeth = 6

    path = QPainterPath()
    path.setFillRule(Qt.FillRule.OddEvenFill)

    step = (2.0 * math.pi) / teeth
    for i in range(teeth):
        base = i * step - math.pi / 2.0
        a0 = base - step * 0.24
        a1 = base - step * 0.15
        a2 = base + step * 0.15
        a3 = base + step * 0.24
        a4 = base + step * 0.50

        pts = [
            (cx + root_r * math.cos(a0), cy + root_r * math.sin(a0)),
            (cx + outer_r * math.cos(a1), cy + outer_r * math.sin(a1)),
            (cx + outer_r * math.cos(a2), cy + outer_r * math.sin(a2)),
            (cx + root_r * math.cos(a3), cy + root_r * math.sin(a3)),
            (cx + root_r * math.cos(a4), cy + root_r * math.sin(a4)),
        ]
        if i == 0:
            path.moveTo(*pts[0])
        else:
            path.lineTo(*pts[0])
        for x, y in pts[1:]:
            path.lineTo(x, y)

    path.closeSubpath()
    path.addEllipse(QPoint(round(cx), round(cy)), hole_r, hole_r)

    pen = QPen(QColor(stroke_color))
    pen.setWidthF(max(1.1, s * 0.065))
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(QBrush(QColor(fill_color)))
    painter.drawPath(path)

    painter.end()
    return pixmap


def create_gear_icon(theme: ThemePalette | None = None) -> QIcon:
    """Creates a multi-resolution QIcon adapted to the active theme contrast."""
    active = theme or THEMES["light"]
    icon = QIcon()
    for size in (16, 20, 24, 32, 48):
        icon.addPixmap(
            _render_gear_pixmap(
                size, scale=1, stroke_color=active.gear_stroke, fill_color=active.gear_fill
            )
        )
        icon.addPixmap(
            _render_gear_pixmap(
                size, scale=2, stroke_color=active.gear_stroke, fill_color=active.gear_fill
            )
        )
    return icon


class SortableTableItem(QTableWidgetItem):
    """Table item that sorts by a raw UserRole value (e.g., int/float) when provided."""

    def __lt__(self, other: QTableWidgetItem) -> bool:
        left = self.data(Qt.ItemDataRole.UserRole)
        right = other.data(Qt.ItemDataRole.UserRole)
        if left is not None and right is not None:
            return left < right
        return super().__lt__(other)


class ScanWorker(QThread):
    finished = Signal(list)

    def __init__(
        self,
        scanner: ProcessScanner,
        user_only: bool,
        cpu_threshold: float = 90.0,
    ) -> None:
        super().__init__()
        self.scanner = scanner
        self.user_only = user_only
        self.cpu_threshold = cpu_threshold

    def run(self) -> None:
        processes = self.scanner.scan(
            user_only=self.user_only,
            cpu_threshold=self.cpu_threshold,
        )
        self.finished.emit(processes)


class SetupDialog(QFrame):
    """Embedded modal setup panel strictly centered inside its parent window."""

    THEME_OPTIONS: tuple[tuple[str, str], ...] = (
        ("Light", "light"),
        ("Dark", "dark"),
    )
    DEFAULT_THEME = "light"

    INTERVAL_OPTIONS: tuple[tuple[str, int], ...] = (
        ("30 secs", 30_000),
        ("1 min", 60_000),
        ("3 min", 180_000),
        ("5 min", 300_000),
    )
    DEFAULT_INTERVAL_MS = 300_000
    DEFAULT_CPU_THRESHOLD = 90.0

    def __init__(
        self,
        parent: QWidget,
        current_theme: str = DEFAULT_THEME,
        current_interval_ms: int = DEFAULT_INTERVAL_MS,
        current_cpu_threshold: float = DEFAULT_CPU_THRESHOLD,
    ) -> None:
        self._backdrop: QWidget | None = None
        if parent is not None:
            self._backdrop = QWidget(parent)
            self._backdrop.setObjectName("setupBackdrop")
            self._backdrop.setGeometry(parent.rect())
            self._backdrop.hide()

        super().__init__(parent)
        self.setObjectName("setupDialogFrame")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._result = int(QDialog.DialogCode.Rejected)
        self._event_loop: QEventLoop | None = None

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        # Fixed header bar (non-draggable so dialog stays strictly centered)
        header_bar = QFrame(self)
        header_bar.setObjectName("setupHeaderBar")
        header_layout = QHBoxLayout(header_bar)
        header_layout.setContentsMargins(12, 6, 8, 6)

        title_label = QLabel("Setup")
        title_label.setObjectName("setupTitleLabel")
        header_layout.addWidget(title_label)
        header_layout.addStretch()

        close_btn = QPushButton("✕")
        close_btn.setObjectName("setupCloseBtn")
        close_btn.setToolTip("Close Setup")
        close_btn.clicked.connect(self.reject)
        header_layout.addWidget(close_btn)
        outer_layout.addWidget(header_bar)

        # Body content
        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(10)

        # 1. Appearance / Theme section (First Option)
        theme_group = QGroupBox("Appearance")
        theme_layout = QHBoxLayout(theme_group)
        self.theme_group = QButtonGroup(self)
        self.theme_group.setExclusive(True)
        self._theme_buttons: dict[str, QRadioButton] = {}

        normalized_theme = current_theme if current_theme in THEMES else self.DEFAULT_THEME
        for idx, (label, theme_key) in enumerate(self.THEME_OPTIONS):
            radio = QRadioButton(label)
            self.theme_group.addButton(radio, idx)
            self._theme_buttons[theme_key] = radio
            theme_layout.addWidget(radio)
            if theme_key == normalized_theme:
                radio.setChecked(True)

        theme_layout.addStretch()
        self.theme_group.idToggled.connect(self._on_theme_preview_toggled)
        layout.addWidget(theme_group)

        # 2. Auto-Refresh interval section
        refresh_group = QGroupBox("Auto-Refresh Times")
        refresh_layout = QVBoxLayout(refresh_group)
        self.interval_group = QButtonGroup(self)
        self.interval_group.setExclusive(True)

        matched = False
        for label, ms in self.INTERVAL_OPTIONS:
            radio = QRadioButton(label)
            self.interval_group.addButton(radio, ms)
            refresh_layout.addWidget(radio)
            if ms == current_interval_ms:
                radio.setChecked(True)
                matched = True

        if not matched:
            default_btn = self.interval_group.button(self.DEFAULT_INTERVAL_MS)
            if default_btn is not None:
                default_btn.setChecked(True)

        layout.addWidget(refresh_group)

        # 3. CPU % threshold section
        threshold_group = QGroupBox("Hung Detection Threshold (CPU %)")
        threshold_layout = QHBoxLayout(threshold_group)

        self.cpu_slider = QSlider(Qt.Orientation.Horizontal)
        self.cpu_slider.setRange(50, 1000)  # 5.0% to 100.0% in 0.1% increments
        self.cpu_slider.setSingleStep(10)
        self.cpu_slider.setPageStep(50)

        self.cpu_spinbox = QDoubleSpinBox()
        self.cpu_spinbox.setRange(5.0, 100.0)
        self.cpu_spinbox.setDecimals(1)
        self.cpu_spinbox.setSingleStep(1.0)
        self.cpu_spinbox.setSuffix(" %")
        self.cpu_spinbox.setMinimumWidth(92)

        self.cpu_slider.valueChanged.connect(self._on_slider_changed)
        self.cpu_spinbox.valueChanged.connect(self._on_spinbox_changed)

        clamped_threshold = max(5.0, min(100.0, float(current_cpu_threshold)))
        self.cpu_spinbox.setValue(clamped_threshold)

        threshold_layout.addWidget(self.cpu_slider)
        threshold_layout.addWidget(self.cpu_spinbox)
        layout.addWidget(threshold_group)

        # Bottom action buttons
        btn_row = QHBoxLayout()
        self.restore_btn = QPushButton("Restore Defaults")
        self.restore_btn.clicked.connect(self._restore_defaults)
        btn_row.addWidget(self.restore_btn)

        btn_row.addStretch()

        button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        btn_row.addWidget(button_box)
        layout.addLayout(btn_row)

        # Force standard icons to appear in BOTH PowerShell and Bash:
        ok_btn = button_box.button(QDialogButtonBox.StandardButton.Ok)
        cancel_btn = button_box.button(QDialogButtonBox.StandardButton.Cancel)

        if ok_btn is not None:
            ok_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DialogApplyButton))
        if cancel_btn is not None:
            cancel_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DialogCancelButton))

        outer_layout.addWidget(body)

        self.setStyleSheet(build_stylesheet(THEMES[normalized_theme]))
        self.hide()
        self.sync_to_parent()

    def isModal(self) -> bool:
        return True

    def result(self) -> int:
        return self._result

    def exec(self) -> int:
        self._result = int(QDialog.DialogCode.Rejected)
        self.show()
        self.setFocus()
        loop = QEventLoop(self)
        self._event_loop = loop
        loop.exec()
        self._event_loop = None
        return self._result

    def accept(self) -> None:
        self._finish(int(QDialog.DialogCode.Accepted))

    def reject(self) -> None:
        self._finish(int(QDialog.DialogCode.Rejected))

    def _finish(self, code: int) -> None:
        self._result = code
        self.hide()
        if self._backdrop is not None:
            self._backdrop.hide()
        if self._event_loop is not None and self._event_loop.isRunning():
            self._event_loop.exit(code)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.accept()
            return
        super().keyPressEvent(event)

    def _on_theme_preview_toggled(self, _btn_id: int, checked: bool) -> None:
        if checked:
            self.setStyleSheet(build_stylesheet(THEMES[self.selected_theme()]))

    def _on_slider_changed(self, raw_val: int) -> None:
        target = round(raw_val / 10.0, 1)
        if not math.isclose(self.cpu_spinbox.value(), target, abs_tol=1e-6):
            self.cpu_spinbox.blockSignals(True)
            self.cpu_spinbox.setValue(target)
            self.cpu_spinbox.blockSignals(False)

    def _on_spinbox_changed(self, val: float) -> None:
        target = round(val * 10)
        if self.cpu_slider.value() != target:
            self.cpu_slider.blockSignals(True)
            self.cpu_slider.setValue(target)
            self.cpu_slider.blockSignals(False)

    def _restore_defaults(self) -> None:
        theme_btn = self._theme_buttons.get(self.DEFAULT_THEME)
        if theme_btn is not None:
            theme_btn.setChecked(True)
        btn = self.interval_group.button(self.DEFAULT_INTERVAL_MS)
        if btn is not None:
            btn.setChecked(True)
        self.cpu_spinbox.setValue(self.DEFAULT_CPU_THRESHOLD)

    def selected_theme(self) -> str:
        for theme_key, btn in self._theme_buttons.items():
            if btn.isChecked():
                return theme_key
        return self.DEFAULT_THEME

    def selected_interval_ms(self) -> int:
        checked_id = self.interval_group.checkedId()
        return checked_id if checked_id > 0 else self.DEFAULT_INTERVAL_MS

    def selected_cpu_threshold(self) -> float:
        return round(self.cpu_spinbox.value(), 1)

    def _parent_local_rect(self) -> QRect:
        parent = self.parentWidget()
        if parent is None:
            return QRect(0, 0, 800, 600)
        return parent.rect()

    def _center_in_parent(self) -> None:
        bounds = self._parent_local_rect()
        centered_x = max(0, (bounds.width() - self.width()) // 2)
        centered_y = max(0, (bounds.height() - self.height()) // 2)
        super().move(centered_x, centered_y)

    def sync_to_parent(self) -> None:
        """Keeps backdrop fitted and dialog strictly centered inside the parent window."""
        bounds = self._parent_local_rect()
        if self._backdrop is not None:
            self._backdrop.setGeometry(bounds)
        max_w = max(1, bounds.width() - 32)
        max_h = max(1, bounds.height() - 32)
        self.setMaximumSize(max_w, max_h)
        self.resize(min(390, max_w), min(430, max_h))
        self._center_in_parent()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._backdrop is not None:
            self._backdrop.show()
            self._backdrop.raise_()
        self.sync_to_parent()
        self.raise_()

    def moveEvent(self, event: QMoveEvent) -> None:
        super().moveEvent(event)
        bounds = self._parent_local_rect()
        expected = QPoint(
            max(0, (bounds.width() - self.width()) // 2),
            max(0, (bounds.height() - self.height()) // 2),
        )
        if self.pos() != expected:
            super().move(expected)


class WatchdogWindow(QMainWindow):
    DEFAULT_NAME_WIDTH = 160
    DEFAULT_THEME = "light"
    DEFAULT_AUTO_REFRESH_MS = 300_000
    DEFAULT_CPU_THRESHOLD = 90.0

    INTERVAL_LABELS: ClassVar[dict[int, str]] = {
        30_000: "30s",
        60_000: "1m",
        180_000: "3m",
        300_000: "5m",
    }

    def __init__(self, scanner: ProcessScanner | None = None) -> None:
        super().__init__()
        self.setWindowTitle("Process Watchdog")
        self.resize(700, 560)

        self.scanner = scanner or ProcessScanner()
        self.processes: list[ProcessInfo] = []
        self._process_by_pid: dict[int, ProcessInfo] = {}
        self._worker: ScanWorker | None = None
        self._dot_count = 0
        self._active_setup_dialog: SetupDialog | None = None

        self._settings = self._create_settings()
        saved_theme = str(self._settings.value("theme", self.DEFAULT_THEME)).lower()
        self._theme_name = saved_theme if saved_theme in THEMES else self.DEFAULT_THEME

        self._auto_refresh_interval_ms = int(
            self._settings.value("auto_refresh_interval_ms", self.DEFAULT_AUTO_REFRESH_MS)
        )
        if self._auto_refresh_interval_ms not in self.INTERVAL_LABELS:
            self._auto_refresh_interval_ms = self.DEFAULT_AUTO_REFRESH_MS

        self._cpu_threshold = float(
            self._settings.value("cpu_threshold", self.DEFAULT_CPU_THRESHOLD)
        )
        auto_refresh_enabled = self._settings.value(
            "auto_refresh_enabled", False, type=bool
        )

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(300)
        self._anim_timer.timeout.connect(self._update_refresh_animation)

        self._auto_refresh_timer = QTimer(self)
        self._auto_refresh_timer.setInterval(self._auto_refresh_interval_ms)
        self._auto_refresh_timer.timeout.connect(self.refresh_processes)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        # Top toolbar
        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel("Scope:"))

        self.scope_combo = QComboBox()
        self.scope_combo.addItems(["System-Wide", "Current User"])
        self.scope_combo.currentIndexChanged.connect(self.refresh_processes)
        toolbar.addWidget(self.scope_combo)

        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setMinimumWidth(115)
        self.refresh_btn.clicked.connect(self.refresh_processes)
        toolbar.addWidget(self.refresh_btn)

        self.auto_refresh_chk = QCheckBox(self._auto_refresh_label())
        self.auto_refresh_chk.setChecked(bool(auto_refresh_enabled))
        self.auto_refresh_chk.toggled.connect(self._on_auto_refresh_toggled)
        toolbar.addWidget(self.auto_refresh_chk)

        self.setup_btn = QPushButton("Setup")
        self.setup_btn.setIconSize(QSize(16, 16))
        self.setup_btn.setToolTip("Configure Theme, Auto-Refresh, and Hung Detection settings")
        self.setup_btn.clicked.connect(self._open_setup_dialog)
        toolbar.addWidget(self.setup_btn)

        toolbar.addStretch()

        self.reset_btn = QPushButton("Reset Process")
        self.reset_btn.setObjectName("dangerButton")
        self.reset_btn.setEnabled(False)
        self.reset_btn.clicked.connect(self._on_reset_clicked)
        toolbar.addWidget(self.reset_btn)

        layout.addLayout(toolbar)

        # Search filter bar
        filter_bar = QHBoxLayout()
        filter_bar.addWidget(QLabel("Filter:"))
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search by process name, PID, or user...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._populate_table)
        filter_bar.addWidget(self.search_input)
        layout.addLayout(filter_bar)

        # Process table
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["PID", "Name", "User", "Status", "CPU %"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)

        header = self.table.horizontalHeader()
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(1, self.DEFAULT_NAME_WIDTH)

        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.itemActivated.connect(lambda item: self._on_reset_clicked())
        layout.addWidget(self.table)

        # Status bar
        self.status_label = QLabel("Ready")
        self.statusBar().addWidget(self.status_label)

        self._apply_theme(self._theme_name, refresh_rows=False)

        if self.auto_refresh_chk.isChecked():
            self._auto_refresh_timer.start()

        self._setup_shortcuts()
        self.refresh_processes()

    @property
    def current_theme(self) -> ThemePalette:
        return THEMES[self._theme_name]

    def _apply_theme(self, theme_name: str, refresh_rows: bool = True) -> None:
        self._theme_name = theme_name if theme_name in THEMES else self.DEFAULT_THEME
        palette_tokens = self.current_theme

        qt_palette = self.palette()
        qt_palette.setColor(QPalette.ColorRole.Window, QColor(palette_tokens.window_bg))
        qt_palette.setColor(QPalette.ColorRole.WindowText, QColor(palette_tokens.text_primary))
        qt_palette.setColor(QPalette.ColorRole.Base, QColor(palette_tokens.surface_bg))
        qt_palette.setColor(
            QPalette.ColorRole.AlternateBase, QColor(palette_tokens.surface_alt_bg)
        )
        qt_palette.setColor(QPalette.ColorRole.Text, QColor(palette_tokens.text_primary))
        qt_palette.setColor(
            QPalette.ColorRole.PlaceholderText, QColor(palette_tokens.text_secondary)
        )
        qt_palette.setColor(QPalette.ColorRole.Button, QColor(palette_tokens.control_bg))
        qt_palette.setColor(QPalette.ColorRole.ButtonText, QColor(palette_tokens.text_primary))
        qt_palette.setColor(QPalette.ColorRole.Highlight, QColor(palette_tokens.accent_bg))
        qt_palette.setColor(QPalette.ColorRole.HighlightedText, QColor(palette_tokens.accent_fg))
        self.setPalette(qt_palette)

        self.setStyleSheet(build_stylesheet(palette_tokens))
        self.setup_btn.setIcon(create_gear_icon(palette_tokens))

        if refresh_rows and self.processes:
            self._populate_table()

    def _create_settings(self) -> QSettings:
        return QSettings("ProcessWatchdog", "ProcessWatchdog")

    def _auto_refresh_label(self) -> str:
        short = self.INTERVAL_LABELS.get(self._auto_refresh_interval_ms, "5m")
        return f"Auto-Refresh ({short})"

    def _on_auto_refresh_toggled(self, checked: bool) -> None:
        self._settings.setValue("auto_refresh_enabled", checked)
        if checked:
            self._auto_refresh_timer.start()
        else:
            self._auto_refresh_timer.stop()

    def _open_setup_dialog(self) -> None:
        if self._active_setup_dialog is not None and self._active_setup_dialog.isVisible():
            self._active_setup_dialog.raise_()
            return

        dialog = SetupDialog(
            parent=self,
            current_theme=self._theme_name,
            current_interval_ms=self._auto_refresh_interval_ms,
            current_cpu_threshold=self._cpu_threshold,
        )
        self._active_setup_dialog = dialog
        try:
            if dialog.exec() == int(QDialog.DialogCode.Accepted):
                self._apply_setup_values(
                    dialog.selected_interval_ms(),
                    dialog.selected_cpu_threshold(),
                    theme=dialog.selected_theme(),
                )
        finally:
            self._active_setup_dialog = None
            if dialog._backdrop is not None:
                dialog._backdrop.deleteLater()
            dialog.deleteLater()

    def _apply_setup_values(
        self,
        interval_ms: int,
        cpu_threshold: float,
        theme: str | None = None,
    ) -> None:
        threshold_changed = not math.isclose(
            self._cpu_threshold, cpu_threshold, abs_tol=1e-6
        )
        self._auto_refresh_interval_ms = interval_ms
        self._cpu_threshold = cpu_threshold

        self._settings.setValue("auto_refresh_interval_ms", interval_ms)
        self._settings.setValue("cpu_threshold", cpu_threshold)

        if theme is not None:
            resolved_theme = theme if theme in THEMES else self.DEFAULT_THEME
            self._settings.setValue("theme", resolved_theme)
            self._apply_theme(resolved_theme, refresh_rows=not threshold_changed)

        self._auto_refresh_timer.setInterval(interval_ms)
        self.auto_refresh_chk.setText(self._auto_refresh_label())

        if threshold_changed:
            self.refresh_processes()

    def _update_refresh_animation(self) -> None:
        self._dot_count = (self._dot_count % 3) + 1
        self.refresh_btn.setText(f"Refreshing{'.' * self._dot_count}")

    def refresh_processes(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return

        self.refresh_btn.setEnabled(False)
        self.scope_combo.setEnabled(False)
        self.reset_btn.setEnabled(False)
        self._dot_count = 1
        self.refresh_btn.setText("Refreshing.")
        self.status_label.setText("Scanning processes...")
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        self._anim_timer.start()

        user_only = self.scope_combo.currentText() == "Current User"
        self._worker = ScanWorker(
            self.scanner,
            user_only,
            cpu_threshold=self._cpu_threshold,
        )
        self._worker.finished.connect(self._on_scan_finished)
        self._worker.start()

    def _on_scan_finished(self, processes: list[ProcessInfo]) -> None:
        self._anim_timer.stop()
        QApplication.restoreOverrideCursor()

        self.refresh_btn.setText("Refresh")
        self.refresh_btn.setEnabled(True)
        self.scope_combo.setEnabled(True)

        self.processes = processes
        self._process_by_pid = {p.pid: p for p in processes}
        self._populate_table()

    def _populate_table(self) -> None:
        query = self.search_input.text().strip().lower()
        filtered = [
            p
            for p in self.processes
            if not query
            or query in p.name.lower()
            or query in str(p.pid)
            or query in p.username.lower()
        ]

        header = self.table.horizontalHeader()
        sort_col = header.sortIndicatorSection()
        sort_order = header.sortIndicatorOrder()

        self.table.setUpdatesEnabled(False)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        hung_count = 0

        theme = self.current_theme
        hung_bg = QBrush(QColor(theme.hung_bg))
        hung_fg = QBrush(QColor(theme.hung_fg))
        bold_font = QFont()
        bold_font.setBold(True)

        for row, proc in enumerate(filtered):
            self.table.insertRow(row)
            if proc.is_hung:
                hung_count += 1

            status_text = "HUNG" if proc.is_hung else proc.status
            cells = [
                (str(proc.pid), proc.pid),
                (proc.name, proc.name.lower()),
                (proc.username, proc.username.lower()),
                (status_text, status_text.lower()),
                (f"{proc.cpu_percent:.1f}%", proc.cpu_percent),
            ]

            for col, (text, sort_key) in enumerate(cells):
                item = SortableTableItem(text)
                item.setData(Qt.ItemDataRole.UserRole, sort_key)
                if col in (0, 4):
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                if proc.is_hung:
                    item.setBackground(hung_bg)
                    item.setForeground(hung_fg)
                    item.setFont(bold_font)
                self.table.setItem(row, col, item)

        self.table.setSortingEnabled(True)
        if sort_col >= 0:
            self.table.sortItems(sort_col, sort_order)

        self._adjust_table_and_window_width()
        self.table.setUpdatesEnabled(True)
        self._expand_name_column_to_fit()
        QTimer.singleShot(0, self._expand_name_column_to_fit)
        self._on_selection_changed()

        if query:
            self.status_label.setText(
                f"Showing {len(filtered)} of {len(self.processes)} processes ({hung_count} hung in view)"
            )
        else:
            self.status_label.setText(
                f"Showing {len(self.processes)} processes ({hung_count} hung detected)"
            )

    def _adjust_table_and_window_width(self) -> None:
        """Sizes columns to fit text and expands window when needed, then fits Name to viewport."""
        self.table.resizeColumnsToContents()

        if self.table.columnWidth(1) < self.DEFAULT_NAME_WIDTH:
            self.table.setColumnWidth(1, self.DEFAULT_NAME_WIDTH)

        for col in range(self.table.columnCount()):
            self.table.setColumnWidth(col, self.table.columnWidth(col) + 14)

        total_cols_width = sum(
            self.table.columnWidth(col) for col in range(self.table.columnCount())
        )
        scrollbar_and_margins = self.table.verticalScrollBar().sizeHint().width() + 40
        desired_width = total_cols_width + scrollbar_and_margins

        screen = self.screen()
        max_width = int(screen.availableGeometry().width() * 0.9) if screen else 1400
        target_width = min(desired_width, max_width)

        if target_width > self.width():
            self.resize(target_width, self.height())

        self._expand_name_column_to_fit()

    def _expand_name_column_to_fit(self) -> None:
        """Adjusts the Name column so total column width matches the table viewport without overflow."""
        viewport_width = self.table.viewport().width()
        if viewport_width <= 0:
            return

        other_cols_width = sum(
            self.table.columnWidth(col)
            for col in range(self.table.columnCount())
            if col != 1
        )
        available_for_name = viewport_width - other_cols_width
        if available_for_name >= 60 and self.table.columnWidth(1) != available_for_name:
            self.table.setColumnWidth(1, available_for_name)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._expand_name_column_to_fit()
        if self._active_setup_dialog is not None and self._active_setup_dialog.isVisible():
            self._active_setup_dialog.sync_to_parent()

    def _selected_process(self) -> ProcessInfo | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        pid_item = self.table.item(row, 0)
        if pid_item is None:
            return None
        pid = pid_item.data(Qt.ItemDataRole.UserRole)
        return self._process_by_pid.get(pid)

    def _on_selection_changed(self) -> None:
        self.reset_btn.setEnabled(self._selected_process() is not None)

    def _on_reset_clicked(self) -> None:
        proc = self._selected_process()
        if proc is None:
            return

        confirm_text = (
            f"Are you sure you want to terminate and restart:\n\n"
            f"Name: {proc.name}\n"
            f"PID: {proc.pid}\n"
            f"Status: {proc.status}\n\n"
            f"Any unsaved data in that application will be lost."
        )
        reply = QMessageBox.question(
            self,
            "Confirm Process Reset",
            confirm_text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        success, message = reset_process(proc)
        if success:
            QMessageBox.information(self, "Process Reset", message)
        else:
            QMessageBox.warning(self, "Reset Failed", message)

        self.refresh_processes()

    def _setup_shortcuts(self) -> None:
        """Registers window-wide keyboard shortcuts and updates tooltips."""
        # Refresh (F5 and Ctrl+R)
        for seq in ("F5", "Ctrl+R"):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            sc.activated.connect(self._trigger_refresh_shortcut)
        self.refresh_btn.setToolTip("Refresh process list (F5 or Ctrl+R)")

        # Focus search filter (Ctrl+F)
        focus_search = QShortcut(QKeySequence.StandardKey.Find, self)
        focus_search.setContext(Qt.ShortcutContext.WindowShortcut)
        focus_search.activated.connect(self._focus_search_input)
        self.search_input.setToolTip("Filter processes (Ctrl+F)")

        # Clear filter or return focus to table (Esc)
        escape_sc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        escape_sc.setContext(Qt.ShortcutContext.WindowShortcut)
        escape_sc.activated.connect(self._handle_escape_shortcut)

        # Reset selected process (Delete / Ctrl+Backspace)
        for seq in ("Delete", "Ctrl+Delete"):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            sc.activated.connect(self._trigger_reset_shortcut)
        self.reset_btn.setToolTip("Terminate and restart selected process (Delete)")

        # Open Setup dialog (Ctrl+,)
        setup_sc = QShortcut(QKeySequence("Ctrl+,"), self)
        setup_sc.setContext(Qt.ShortcutContext.WindowShortcut)
        setup_sc.activated.connect(self._open_setup_dialog)
        self.setup_btn.setToolTip(
            "Configure Theme, Auto-Refresh, and Hung Detection settings (Ctrl+,)"
        )

        # Toggle Scope between System-Wide and Current User (Ctrl+U)
        scope_sc = QShortcut(QKeySequence("Ctrl+U"), self)
        scope_sc.setContext(Qt.ShortcutContext.WindowShortcut)
        scope_sc.activated.connect(self._toggle_scope)
        self.scope_combo.setToolTip("Toggle process scope (Ctrl+U)")

        # Toggle Auto-Refresh (Ctrl+Shift+A)
        auto_sc = QShortcut(QKeySequence("Ctrl+Shift+A"), self)
        auto_sc.setContext(Qt.ShortcutContext.WindowShortcut)
        auto_sc.activated.connect(self.auto_refresh_chk.toggle)
        self.auto_refresh_chk.setToolTip("Toggle automatic refresh (Ctrl+Shift+A)")

        # Quit application (Ctrl+Q)
        quit_sc = QShortcut(QKeySequence.StandardKey.Quit, self)
        quit_sc.setContext(Qt.ShortcutContext.WindowShortcut)
        quit_sc.activated.connect(self.close)

    def _trigger_refresh_shortcut(self) -> None:
        if self.refresh_btn.isEnabled() and self._active_setup_dialog is None:
            self.refresh_processes()

    def _focus_search_input(self) -> None:
        if self._active_setup_dialog is None:
            self.search_input.setFocus()
            self.search_input.selectAll()

    def _handle_escape_shortcut(self) -> None:
        # Let SetupDialog handle Escape when open
        if self._active_setup_dialog is not None and self._active_setup_dialog.isVisible():
            return
        if self.search_input.text():
            self.search_input.clear()
        elif self.search_input.hasFocus():
            self.table.setFocus()

    def _trigger_reset_shortcut(self) -> None:
        if (
            self.reset_btn.isEnabled()
            and self._active_setup_dialog is None
            and not self.search_input.hasFocus()
        ):
            self._on_reset_clicked()

    def _toggle_scope(self) -> None:
        if self.scope_combo.isEnabled() and self._active_setup_dialog is None:
            next_idx = (self.scope_combo.currentIndex() + 1) % self.scope_combo.count()
            self.scope_combo.setCurrentIndex(next_idx)
