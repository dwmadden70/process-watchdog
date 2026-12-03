from pathlib import Path
from unittest.mock import MagicMock, patch
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QMessageBox
from process_watchdog.detector import ProcessInfo
from process_watchdog.gui import WatchdogWindow


def _make_settings(tmp_path: Path) -> QSettings:
    """Creates an isolated INI-backed QSettings instance for tests."""
    return QSettings(str(tmp_path / "watchdog_test.ini"), QSettings.Format.IniFormat)


def _sample_processes():
    return [
        ProcessInfo(
            pid=101,
            name="frozen_app.exe",
            username="alice",
            status="running",
            cpu_percent=95.2,
            cmdline=["frozen_app.exe"],
            is_hung=True,
        ),
        ProcessInfo(
            pid=20,
            name="healthy_app.exe",
            username="bob",
            status="running",
            cpu_percent=1.5,
            cmdline=["healthy_app.exe"],
            is_hung=False,
        ),
    ]


def _wait_for_scan(qtbot, window: WatchdogWindow) -> None:
    """Waits until the background ScanWorker finishes and re-enables Refresh."""
    qtbot.waitUntil(lambda: window.refresh_btn.isEnabled(), timeout=3000)


def test_gui_highlights_hung_processes(qtbot, tmp_path):
    mock_scanner = MagicMock()
    mock_scanner.scan.return_value = _sample_processes()

    window = WatchdogWindow(scanner=mock_scanner, settings=_make_settings(tmp_path))
    qtbot.addWidget(window)
    _wait_for_scan(qtbot, window)

    assert window.table.rowCount() == 2
    assert window.refresh_btn.text() == "Refresh"

    hung_item = window.table.item(0, 1)
    assert hung_item.text() == "frozen_app.exe"
    assert hung_item.background().color() == QColor("#FFA500")
    assert hung_item.foreground().color() == QColor("#000000")
    assert hung_item.font().bold() is True

    healthy_item = window.table.item(1, 1)
    assert healthy_item.text() == "healthy_app.exe"
    assert healthy_item.font().bold() is False


def test_gui_search_filter_and_auto_refresh_toggle(qtbot, tmp_path):
    mock_scanner = MagicMock()
    mock_scanner.scan.return_value = _sample_processes()

    window = WatchdogWindow(scanner=mock_scanner, settings=_make_settings(tmp_path))
    qtbot.addWidget(window)
    _wait_for_scan(qtbot, window)

    # Filter by name
    window.search_input.setText("frozen")
    assert window.table.rowCount() == 1
    assert window.table.item(0, 1).text() == "frozen_app.exe"

    # Filter by PID
    window.search_input.setText("20")
    assert window.table.rowCount() == 1
    assert window.table.item(0, 0).text() == "20"

    # Clear filter restores all rows
    window.search_input.clear()
    assert window.table.rowCount() == 2

    # Verify default 5-minute auto-refresh toggle starts/stops timer
    assert window._auto_refresh_timer.isActive() is False
    assert window._auto_refresh_timer.interval() == 300_000

    window.auto_refresh_chk.setChecked(True)
    assert window._auto_refresh_timer.isActive() is True

    window.auto_refresh_chk.setChecked(False)
    assert window._auto_refresh_timer.isActive() is False


def test_setup_dialog_modal_confined_cpu_sync_and_persistence(qtbot, tmp_path):
    settings_path = tmp_path / "persist.ini"
    mock_scanner = MagicMock()
    mock_scanner.scan.return_value = _sample_processes()

    window = WatchdogWindow(
        scanner=mock_scanner,
        settings=QSettings(str(settings_path), QSettings.Format.IniFormat),
    )
    qtbot.addWidget(window)
    window.show()
    _wait_for_scan(qtbot, window)

    # Gear icon should be populated
    assert window.setup_btn.icon().isNull() is False

    dialog = window._create_setup_dialog()
    qtbot.addWidget(dialog)
    dialog.show()

    # Modal & exclusive radio group with 4 options
    assert dialog.isModal() is True
    assert dialog.button_group.exclusive() is True
    assert len(dialog.button_group.buttons()) == 4

    # Attempting to move dialog outside parent window gets clamped inside parent
    parent_origin = window.mapToGlobal(QPoint(0, 0))
    dialog.move(parent_origin.x() + 5000, parent_origin.y() + 5000)
    assert dialog.x() + dialog.width() <= parent_origin.x() + window.width()
    assert dialog.y() + dialog.height() <= parent_origin.y() + window.height()

    # Verify slider and spinbox synchronize bidirectionally
    dialog.cpu_slider.setValue(755)  # 75.5%
    assert dialog.cpu_spinbox.value() == 75.5

    dialog.cpu_spinbox.setValue(62.0)
    assert dialog.cpu_slider.value() == 620

    # Select 30 secs (30,000 ms) and accept
    dialog._radios[30_000].setChecked(True)
    dialog.accept()

    window.auto_refresh_chk.setChecked(True)
    window.apply_setup(
        interval_ms=dialog.selected_interval_ms(),
        cpu_threshold=dialog.selected_cpu_threshold(),
    )
    _wait_for_scan(qtbot, window)

    assert window._auto_refresh_timer.interval() == 30_000
    assert window.auto_refresh_chk.text() == "Auto-Refresh (30s)"
    assert mock_scanner.scan.call_args.kwargs["cpu_threshold"] == 62.0

    # Simulate application restart with a new WatchdogWindow reading the same QSettings
    window2 = WatchdogWindow(
        scanner=mock_scanner,
        settings=QSettings(str(settings_path), QSettings.Format.IniFormat),
    )
    qtbot.addWidget(window2)
    _wait_for_scan(qtbot, window2)

    assert window2._auto_refresh_interval_ms == 30_000
    assert window2.auto_refresh_chk.isChecked() is True
    assert window2.auto_refresh_chk.text() == "Auto-Refresh (30s)"
    assert window2._cpu_threshold == 62.0
    assert mock_scanner.scan.call_args.kwargs["cpu_threshold"] == 62.0


def test_gui_column_sorting_and_dynamic_width(qtbot, tmp_path):
    mock_scanner = MagicMock()
    mock_scanner.scan.return_value = _sample_processes()

    window = WatchdogWindow(scanner=mock_scanner, settings=_make_settings(tmp_path))
    qtbot.addWidget(window)
    _wait_for_scan(qtbot, window)

    initial_width = window.width()
    assert window.table.isSortingEnabled() is True

    window.table.sortItems(0, Qt.SortOrder.AscendingOrder)
    assert window.table.item(0, 0).text() == "20"
    assert window.table.item(1, 0).text() == "101"

    mock_scanner.scan.return_value = [
        ProcessInfo(
            pid=303,
            name="extremely_long_enterprise_background_worker_service_process.exe",
            username="alice",
            status="running",
            cpu_percent=2.0,
            cmdline=["worker.exe"],
            is_hung=False,
        )
    ]
    window.refresh_processes()
    _wait_for_scan(qtbot, window)

    assert window.table.columnWidth(1) > WatchdogWindow.DEFAULT_NAME_WIDTH
    assert window.width() > initial_width


@patch("process_watchdog.gui.QMessageBox.information")
@patch("process_watchdog.gui.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes)
@patch("process_watchdog.gui.reset_process", return_value=(True, "Successfully restarted frozen_app.exe"))
def test_gui_select_and_reset_process(mock_reset, _mock_question, _mock_info, qtbot, tmp_path):
    mock_scanner = MagicMock()
    mock_scanner.scan.return_value = _sample_processes()

    window = WatchdogWindow(scanner=mock_scanner, settings=_make_settings(tmp_path))
    qtbot.addWidget(window)
    _wait_for_scan(qtbot, window)

    assert window.reset_btn.isEnabled() is False

    window.table.selectRow(0)
    assert window.reset_btn.isEnabled() is True

    qtbot.mouseClick(window.reset_btn, Qt.MouseButton.LeftButton)
    _wait_for_scan(qtbot, window)

    mock_reset.assert_called_once()
    assert mock_reset.call_args[0][0].pid == 101
