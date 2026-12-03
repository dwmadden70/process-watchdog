from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGroupBox, QMessageBox

from process_watchdog.detector import ProcessInfo
from process_watchdog.gui import THEMES, SetupDialog, WatchdogWindow


@pytest.fixture(autouse=True)
def isolated_qsettings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Directs QSettings to a temporary directory so user settings stay clean."""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    monkeypatch.setattr(
        WatchdogWindow,
        "_create_settings",
        lambda self: QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat),
    )


def _sample_processes() -> list[ProcessInfo]:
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


def test_gui_highlights_hung_processes(qtbot) -> None:
    mock_scanner = MagicMock()
    mock_scanner.scan.return_value = _sample_processes()

    window = WatchdogWindow(scanner=mock_scanner)
    qtbot.addWidget(window)
    _wait_for_scan(qtbot, window)

    assert window.table.rowCount() == 2
    assert window.refresh_btn.text() == "Refresh"

    light = THEMES["light"]
    hung_item = window.table.item(0, 1)
    assert hung_item.text() == "frozen_app.exe"
    assert hung_item.background().color() == QColor(light.hung_bg)
    assert hung_item.foreground().color() == QColor(light.hung_fg)
    assert hung_item.font().bold() is True

    healthy_item = window.table.item(1, 1)
    assert healthy_item.text() == "healthy_app.exe"
    assert healthy_item.font().bold() is False


def test_gui_search_filter_and_auto_refresh_toggle(qtbot) -> None:
    mock_scanner = MagicMock()
    mock_scanner.scan.return_value = _sample_processes()

    window = WatchdogWindow(scanner=mock_scanner)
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


def test_gui_setup_dialog_modal_confined_and_persistent(qtbot) -> None:
    mock_scanner = MagicMock()
    mock_scanner.scan.return_value = _sample_processes()

    window = WatchdogWindow(scanner=mock_scanner)
    window.resize(720, 560)
    window.show()
    qtbot.addWidget(window)
    _wait_for_scan(qtbot, window)

    assert not window.setup_btn.icon().isNull()

    dialog = SetupDialog(
        parent=window,
        current_theme=window._theme_name,
        current_interval_ms=window._auto_refresh_interval_ms,
        current_cpu_threshold=window._cpu_threshold,
    )
    qtbot.addWidget(dialog)
    assert dialog.isModal() is True
    assert dialog.parentWidget() is window

    # Verify Appearance (Light / Dark) is the first option group in Setup
    groups = dialog.findChildren(QGroupBox)
    assert groups[0].title() == "Appearance"
    assert len(dialog.theme_group.buttons()) == 2
    assert dialog.selected_theme() == "light"

    assert len(dialog.interval_group.buttons()) == 4
    assert dialog.interval_group.exclusive() is True

    # Verify dialog stays strictly centered and constrained inside parent window bounds
    window.move(window.pos() + QPoint(80, 60))
    dialog.show()
    expected_x = (window.width() - dialog.width()) // 2
    expected_y = (window.height() - dialog.height()) // 2
    assert abs(dialog.x() - expected_x) <= 1
    assert abs(dialog.y() - expected_y) <= 1

    # Attempted moves snap back to center inside the parent window
    dialog.move(QPoint(-500, -500))
    assert dialog.x() == expected_x
    assert dialog.y() == expected_y
    dialog.move(QPoint(5000, 5000))
    assert dialog.x() == expected_x
    assert dialog.y() == expected_y
    assert dialog.x() >= 0
    assert dialog.y() >= 0
    assert dialog.x() + dialog.width() <= window.width()
    assert dialog.y() + dialog.height() <= window.height()

    # Select Dark mode, 30 secs, and set CPU threshold to 75.0% via slider
    dialog._theme_buttons["dark"].setChecked(True)
    assert dialog.selected_theme() == "dark"
    dialog.interval_group.button(30_000).setChecked(True)
    dialog.cpu_slider.setValue(750)
    assert dialog.cpu_spinbox.value() == 75.0

    window._apply_setup_values(
        dialog.selected_interval_ms(),
        dialog.selected_cpu_threshold(),
        theme=dialog.selected_theme(),
    )
    _wait_for_scan(qtbot, window)

    dark = THEMES["dark"]
    assert window._theme_name == "dark"
    assert window.table.item(0, 1).background().color() == QColor(dark.hung_bg)
    assert window.table.item(0, 1).foreground().color() == QColor(dark.hung_fg)
    assert window._auto_refresh_timer.interval() == 30_000
    assert window.auto_refresh_chk.text() == "Auto-Refresh (30s)"
    assert window._cpu_threshold == 75.0
    assert mock_scanner.scan.call_args.kwargs["cpu_threshold"] == 75.0

    # Simulate app restart and confirm QSettings restored values including Dark mode
    window2 = WatchdogWindow(scanner=mock_scanner)
    qtbot.addWidget(window2)
    _wait_for_scan(qtbot, window2)

    assert window2._theme_name == "dark"
    assert window2.table.item(0, 1).background().color() == QColor(dark.hung_bg)
    assert window2._auto_refresh_timer.interval() == 30_000
    assert window2.auto_refresh_chk.text() == "Auto-Refresh (30s)"
    assert window2._cpu_threshold == 75.0


def test_gui_column_sorting_and_dynamic_width(qtbot) -> None:
    mock_scanner = MagicMock()
    mock_scanner.scan.return_value = _sample_processes()

    window = WatchdogWindow(scanner=mock_scanner)
    window.show()
    qtbot.addWidget(window)
    _wait_for_scan(qtbot, window)

    initial_width = window.width()
    assert window.table.isSortingEnabled() is True

    # Name column expands so total column width matches viewport width
    total_cols = sum(
        window.table.columnWidth(c) for c in range(window.table.columnCount())
    )
    assert total_cols == window.table.viewport().width()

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
    assert window.width() >= initial_width


@patch("process_watchdog.gui.QMessageBox.information")
@patch("process_watchdog.gui.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes)
@patch("process_watchdog.gui.reset_process", return_value=(True, "Successfully restarted frozen_app.exe"))
def test_gui_select_and_reset_process(
    mock_reset: MagicMock,
    _mock_question: MagicMock,
    _mock_info: MagicMock,
    qtbot,
) -> None:
    mock_scanner = MagicMock()
    mock_scanner.scan.return_value = _sample_processes()

    window = WatchdogWindow(scanner=mock_scanner)
    qtbot.addWidget(window)
    _wait_for_scan(qtbot, window)

    assert window.reset_btn.isEnabled() is False

    window.table.selectRow(0)
    assert window.reset_btn.isEnabled() is True

    qtbot.mouseClick(window.reset_btn, Qt.MouseButton.LeftButton)
    _wait_for_scan(qtbot, window)

    mock_reset.assert_called_once()
    assert mock_reset.call_args[0][0].pid == 101
