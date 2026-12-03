from __future__ import annotations

import math
from typing import ClassVar

from PySide6.QtCore import QPoint, QRect, QSettings, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QIcon,
    QMoveEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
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
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from process_watchdog.detector import ProcessInfo, ProcessScanner, reset_process


def _render_gear_pixmap(logical_size: int, scale: int = 1) -> QPixmap:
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

    pen = QPen(QColor("#1E293B"))
    pen.setWidthF(max(1.1, s * 0.065))
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(QBrush(QColor("#94A3B8")))
    painter.drawPath(path)

    painter.end()
    return pixmap


def create_gear_icon() -> QIcon:
    """Creates a multi-resolution QIcon so Qt never blurs or downscales the gear."""
    icon = QIcon()
    for size in (16, 20, 24, 32, 48):
        icon.addPixmap(_render_gear_pixmap(size, scale=1))
        icon.addPixmap(_render_gear_pixmap(size, scale=2))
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


class SetupDialog(QDialog):
    """Modal setup dialog confined within the parent window's bounds."""

    INTERVAL_OPTIONS: tuple[tuple[str, int]] = (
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
        current_interval_ms: int = DEFAULT_INTERVAL_MS,
        current_cpu_threshold: float = DEFAULT_CPU_THRESHOLD,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Setup")
        self.setModal(True)
        self.setWindowModality(Qt.WindowModality.WindowModal)

        parent_rect = self._parent_global_rect()
        max_w = max(1, parent_rect.width() - 32)
        max_h = max(1, parent_rect.height() - 32)
        self.setMaximumSize(max_w, max_h)
        self.resize(min(380, max_w), min(330, max_h))

        layout = QVBoxLayout(self)

        # Auto-Refresh interval section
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

        # CPU % threshold section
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
        self.cpu_spinbox.setMinimumWidth(85)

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

        self._center_in_parent()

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
        btn = self.interval_group.button(self.DEFAULT_INTERVAL_MS)
        if btn is not None:
            btn.setChecked(True)
        self.cpu_spinbox.setValue(self.DEFAULT_CPU_THRESHOLD)

    def selected_interval_ms(self) -> int:
        checked_id = self.interval_group.checkedId()
        return checked_id if checked_id > 0 else self.DEFAULT_INTERVAL_MS

    def selected_cpu_threshold(self) -> float:
        return round(self.cpu_spinbox.value(), 1)

    def _parent_global_rect(self) -> QRect:
        parent = self.parentWidget()
        if parent is None:
            return QRect(0, 0, 800, 600)
        top_left = parent.mapToGlobal(QPoint(0, 0))
        return QRect(top_left, parent.size())

    def _clamp_to_parent(self, pos: QPoint) -> QPoint:
        bounds = self._parent_global_rect()
        max_x = max(bounds.left(), bounds.right() - self.width() + 1)
        max_y = max(bounds.top(), bounds.bottom() - self.height() + 1)
        clamped_x = max(bounds.left(), min(pos.x(), max_x))
        clamped_y = max(bounds.top(), min(pos.y(), max_y))
        return QPoint(clamped_x, clamped_y)

    def _center_in_parent(self) -> None:
        bounds = self._parent_global_rect()
        centered = QPoint(
            bounds.left() + (bounds.width() - self.width()) // 2,
            bounds.top() + (bounds.height() - self.height()) // 2,
        )
        self.move(self._clamp_to_parent(centered))

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        bounds = self._parent_global_rect()
        self.setMaximumSize(max(1, bounds.width() - 32), max(1, bounds.height() - 32))
        self.resize(
            min(self.width(), self.maximumWidth()),
            min(self.height(), self.maximumHeight()),
        )
        self._center_in_parent()

    def moveEvent(self, event: QMoveEvent) -> None:
        super().moveEvent(event)
        clamped = self._clamp_to_parent(self.pos())
        if clamped != self.pos():
            self.move(clamped)


class WatchdogWindow(QMainWindow):
    DEFAULT_NAME_WIDTH = 160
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

        self._settings = self._create_settings()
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
        self.setup_btn.setIcon(create_gear_icon())
        self.setup_btn.setIconSize(QSize(16, 16))
        self.setup_btn.setToolTip("Configure Auto-Refresh and Hung Detection settings")
        self.setup_btn.clicked.connect(self._open_setup_dialog)
        toolbar.addWidget(self.setup_btn)

        toolbar.addStretch()

        self.reset_btn = QPushButton("Reset Selected Process")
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
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)

        header = self.table.horizontalHeader()
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(1, self.DEFAULT_NAME_WIDTH)

        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        layout.addWidget(self.table)

        # Status bar
        self.status_label = QLabel("Ready")
        self.statusBar().addWidget(self.status_label)

        if self.auto_refresh_chk.isChecked():
            self._auto_refresh_timer.start()

        self.refresh_processes()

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
        dialog = SetupDialog(
            parent=self,
            current_interval_ms=self._auto_refresh_interval_ms,
            current_cpu_threshold=self._cpu_threshold,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._apply_setup_values(
                dialog.selected_interval_ms(),
                dialog.selected_cpu_threshold(),
            )

    def _apply_setup_values(self, interval_ms: int, cpu_threshold: float) -> None:
        threshold_changed = not math.isclose(
            self._cpu_threshold, cpu_threshold, abs_tol=1e-6
        )
        self._auto_refresh_interval_ms = interval_ms
        self._cpu_threshold = cpu_threshold

        self._settings.setValue("auto_refresh_interval_ms", interval_ms)
        self._settings.setValue("cpu_threshold", cpu_threshold)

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

        orange_bg = QBrush(QColor("#FFA500"))
        black_fg = QBrush(QColor("#000000"))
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
                    item.setBackground(orange_bg)
                    item.setForeground(black_fg)
                    item.setFont(bold_font)
                self.table.setItem(row, col, item)

        self.table.setSortingEnabled(True)
        if sort_col >= 0:
            self.table.sortItems(sort_col, sort_order)

        self._adjust_table_and_window_width()
        self.table.setUpdatesEnabled(True)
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
        """Sizes columns to fit text (keeping Name compact unless text needs more) and expands window."""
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

        if target_width != self.width():
            self.resize(target_width, self.height())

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
