from typing import Dict, List, Optional, Tuple
from PySide6.QtCore import QPoint, QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QCursor, QFont, QIcon, QPainter, QPen, QPixmap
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


AUTO_REFRESH_OPTIONS: List[Tuple[str, int, str]] = [
    ("30 secs", 30 * 1000, "30s"),
    ("1 min", 60 * 1000, "1m"),
    ("3 min", 3 * 60 * 1000, "3m"),
    ("5 min", 5 * 60 * 1000, "5m"),
]
DEFAULT_REFRESH_INTERVAL_MS = 5 * 60 * 1000
DEFAULT_CPU_THRESHOLD = 90.0


def create_gear_icon(size: int = 18) -> QIcon:
    """Draws a crisp, antialiased high-DPI gear icon."""
    dpr = 2
    px = QPixmap(size * dpr, size * dpr)
    px.setDevicePixelRatio(dpr)
    px.fill(Qt.GlobalColor.transparent)

    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.translate(size / 2.0, size / 2.0)

    color = QColor("#2C3E50")
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(color))

    # Draw 8 gear teeth around the perimeter
    num_teeth = 8
    for i in range(num_teeth):
        painter.save()
        painter.rotate(i * (360.0 / num_teeth))
        painter.drawRoundedRect(-1.5, -8.2, 3.0, 3.2, 0.7, 0.7)
        painter.restore()

    # Outer ring and hollow center
    painter.setPen(QPen(color, 2.3))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(-4.6, -4.6, 9.2, 9.2)

    painter.end()
    return QIcon(px)


class SetupDialog(QDialog):
    """Modal configuration dialog confined within the parent window's bounds."""

    def __init__(
        self,
        parent: QWidget,
        current_interval_ms: int,
        current_cpu_threshold: float,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Setup")
        self.setModal(True)
        self.setWindowModality(Qt.WindowModality.WindowModal)

        layout = QVBoxLayout(self)

        # Auto-Refresh interval group
        refresh_group = QGroupBox("Auto-Refresh Interval")
        refresh_layout = QVBoxLayout(refresh_group)

        self.button_group = QButtonGroup(self)
        self.button_group.setExclusive(True)
        self._radios: Dict[int, QRadioButton] = {}

        matched_existing = False
        for label, interval_ms, _short in AUTO_REFRESH_OPTIONS:
            radio = QRadioButton(label)
            self.button_group.addButton(radio, interval_ms)
            refresh_layout.addWidget(radio)
            self._radios[interval_ms] = radio
            if interval_ms == current_interval_ms:
                radio.setChecked(True)
                matched_existing = True

        if not matched_existing:
            self._radios[DEFAULT_REFRESH_INTERVAL_MS].setChecked(True)

        layout.addWidget(refresh_group)

        # CPU % threshold slider + spinner group
        cpu_group = QGroupBox("Hung Detection Threshold (CPU %)")
        cpu_layout = QVBoxLayout(cpu_group)

        cpu_desc = QLabel("Flag processes exceeding this CPU percentage as hung:")
        cpu_desc.setWordWrap(True)
        cpu_layout.addWidget(cpu_desc)

        controls_row = QHBoxLayout()
        self.cpu_slider = QSlider(Qt.Orientation.Horizontal)
        self.cpu_slider.setRange(50, 1000)  # Represents 5.0% to 100.0% in 0.1% steps
        self.cpu_slider.setSingleStep(10)
        self.cpu_slider.setPageStep(50)

        self.cpu_spinbox = QDoubleSpinBox()
        self.cpu_spinbox.setRange(5.0, 100.0)
        self.cpu_spinbox.setSingleStep(1.0)
        self.cpu_spinbox.setDecimals(1)
        self.cpu_spinbox.setSuffix(" %")

        clamped_cpu = max(5.0, min(100.0, float(current_cpu_threshold)))
        self.cpu_spinbox.setValue(clamped_cpu)
        self.cpu_slider.setValue(int(round(clamped_cpu * 10)))

        self.cpu_slider.valueChanged.connect(self._on_slider_changed)
        self.cpu_spinbox.valueChanged.connect(self._on_spinbox_changed)

        controls_row.addWidget(self.cpu_slider, stretch=1)
        controls_row.addWidget(self.cpu_spinbox)
        cpu_layout.addLayout(controls_row)

        layout.addWidget(cpu_group)

        # Dialog buttons (including Reset Defaults)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.RestoreDefaults
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        restore_btn = buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults)
        if restore_btn is not None:
            restore_btn.clicked.connect(self._restore_defaults)
        layout.addWidget(buttons)

        self._confine_to_parent(center=True)

    def _on_slider_changed(self, raw_val: int) -> None:
        self.cpu_spinbox.blockSignals(True)
        self.cpu_spinbox.setValue(raw_val / 10.0)
        self.cpu_spinbox.blockSignals(False)

    def _on_spinbox_changed(self, val: float) -> None:
        self.cpu_slider.blockSignals(True)
        self.cpu_slider.setValue(int(round(val * 10)))
        self.cpu_slider.blockSignals(False)

    def _restore_defaults(self) -> None:
        self._radios[DEFAULT_REFRESH_INTERVAL_MS].setChecked(True)
        self.cpu_spinbox.setValue(DEFAULT_CPU_THRESHOLD)

    def selected_interval_ms(self) -> int:
        checked_id = self.button_group.checkedId()
        return checked_id if checked_id > 0 else DEFAULT_REFRESH_INTERVAL_MS

    def selected_cpu_threshold(self) -> float:
        return round(self.cpu_spinbox.value(), 1)

    def _parent_global_rect(self):
        parent = self.parentWidget()
        if parent is None:
            return None
        top_left = parent.mapToGlobal(QPoint(0, 0))
        return top_left, parent.width(), parent.height()

    def _confine_to_parent(self, center: bool = False) -> None:
        bounds = self._parent_global_rect()
        if bounds is None:
            return
        top_left, p_width, p_height = bounds

        max_w = max(220, p_width - 24)
        max_h = max(220, p_height - 24)
        self.setMaximumSize(max_w, max_h)
        self.adjustSize()

        dlg_w = min(max(self.width(), 320), max_w)
        dlg_h = min(self.height(), max_h)
        self.resize(dlg_w, dlg_h)

        if center:
            x = top_left.x() + (p_width - dlg_w) // 2
            y = top_left.y() + (p_height - dlg_h) // 2
        else:
            x = max(top_left.x(), min(self.x(), top_left.x() + p_width - dlg_w))
            y = max(top_left.y(), min(self.y(), top_left.y() + p_height - dlg_h))

        if self.x() != x or self.y() != y:
            self.move(x, y)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._confine_to_parent(center=True)

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        self._confine_to_parent(center=False)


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
        cpu_threshold: float = DEFAULT_CPU_THRESHOLD,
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


class WatchdogWindow(QMainWindow):
    DEFAULT_NAME_WIDTH = 160
    SETTINGS_ORG = "ProcessWatchdog"
    SETTINGS_APP = "ProcessWatchdog"

    def __init__(
        self,
        scanner: Optional[ProcessScanner] = None,
        settings: Optional[QSettings] = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle("Process Watchdog")
        self.resize(720, 560)

        self.scanner = scanner or ProcessScanner()
        self.settings = settings or QSettings(self.SETTINGS_ORG, self.SETTINGS_APP)

        # Load persisted preferences
        saved_interval = int(
            self.settings.value("auto_refresh_interval_ms", DEFAULT_REFRESH_INTERVAL_MS)
        )
        valid_intervals = {opt[1] for opt in AUTO_REFRESH_OPTIONS}
        self._auto_refresh_interval_ms = (
            saved_interval if saved_interval in valid_intervals else DEFAULT_REFRESH_INTERVAL_MS
        )

        saved_enabled = self.settings.value("auto_refresh_enabled", False)
        if isinstance(saved_enabled, str):
            auto_refresh_enabled = saved_enabled.lower() in ("true", "1", "yes")
        else:
            auto_refresh_enabled = bool(saved_enabled)

        saved_cpu = float(self.settings.value("cpu_threshold", DEFAULT_CPU_THRESHOLD))
        self._cpu_threshold = max(5.0, min(100.0, saved_cpu))

        self.processes: List[ProcessInfo] = []
        self._process_by_pid: dict[int, ProcessInfo] = {}
        self._worker: Optional[ScanWorker] = None
        self._dot_count = 0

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
        self.auto_refresh_chk.setChecked(auto_refresh_enabled)
        self.auto_refresh_chk.toggled.connect(self._on_auto_refresh_toggled)
        toolbar.addWidget(self.auto_refresh_chk)

        if auto_refresh_enabled:
            self._auto_refresh_timer.start()

        self.setup_btn = QPushButton()
        self.setup_btn.setIcon(create_gear_icon(18))
        self.setup_btn.setToolTip("Setup")
        self.setup_btn.setAccessibleName("Setup")
        self.setup_btn.setFixedSize(30, 30)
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

        self.refresh_processes()

    def _save_settings(self) -> None:
        self.settings.setValue("auto_refresh_interval_ms", self._auto_refresh_interval_ms)
        self.settings.setValue("auto_refresh_enabled", self.auto_refresh_chk.isChecked())
        self.settings.setValue("cpu_threshold", self._cpu_threshold)
        self.settings.sync()

    def _auto_refresh_label(self) -> str:
        for _label, ms, short in AUTO_REFRESH_OPTIONS:
            if ms == self._auto_refresh_interval_ms:
                return f"Auto-Refresh ({short})"
        return "Auto-Refresh (5m)"

    def _create_setup_dialog(self) -> SetupDialog:
        return SetupDialog(
            self,
            current_interval_ms=self._auto_refresh_interval_ms,
            current_cpu_threshold=self._cpu_threshold,
        )

    def _open_setup_dialog(self) -> None:
        dialog = self._create_setup_dialog()
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.apply_setup(
                interval_ms=dialog.selected_interval_ms(),
                cpu_threshold=dialog.selected_cpu_threshold(),
            )

    def apply_setup(self, interval_ms: int, cpu_threshold: float) -> None:
        threshold_changed = abs(cpu_threshold - self._cpu_threshold) > 1e-6
        self._auto_refresh_interval_ms = interval_ms
        self._cpu_threshold = cpu_threshold

        self._auto_refresh_timer.setInterval(interval_ms)
        self.auto_refresh_chk.setText(self._auto_refresh_label())
        if self.auto_refresh_chk.isChecked():
            self._auto_refresh_timer.start()

        self._save_settings()

        if threshold_changed:
            self.refresh_processes()

    def _on_auto_refresh_toggled(self, checked: bool) -> None:
        if checked:
            self._auto_refresh_timer.start()
        else:
            self._auto_refresh_timer.stop()
        self._save_settings()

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
            user_only=user_only,
            cpu_threshold=self._cpu_threshold,
        )
        self._worker.finished.connect(self._on_scan_finished)
        self._worker.start()

    def _on_scan_finished(self, processes: List[ProcessInfo]) -> None:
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
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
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
        scrollbar_and_margins = (
            self.table.verticalScrollBar().sizeHint().width() + 40
        )
        desired_width = total_cols_width + scrollbar_and_margins

        screen = self.screen()
        max_width = int(screen.availableGeometry().width() * 0.9) if screen else 1400
        target_width = min(desired_width, max_width)

        if target_width != self.width():
            self.resize(target_width, self.height())

    def _selected_process(self) -> Optional[ProcessInfo]:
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

        reply = QMessageBox.question(
            self,
            "Confirm Process Reset",
            (
                f"Are you sure you want to terminate and restart:\n\n"
                f"Name: {proc.name}\n"
                f"PID: {proc.pid}\n"
                f"Status: {proc.status}\n\n"
                f"Any unsaved data in that application will be lost."
            ),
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
