from unittest.mock import MagicMock, patch
import psutil
from process_watchdog.detector import ProcessInfo, ProcessScanner, reset_process


def _make_mock_proc(pid, name, username, status, cpu, cmdline):
    proc = MagicMock()
    proc.info = {
        "pid": pid,
        "name": name,
        "username": username,
        "status": status,
        "cmdline": cmdline,
    }
    proc.cpu_percent.return_value = cpu
    return proc


@patch("process_watchdog.detector.get_windows_unresponsive_pids", return_value={202})
@patch("process_watchdog.detector.psutil.process_iter")
def test_scanner_detects_hung_and_filters_user(mock_iter, _mock_win):
    mock_iter.return_value = [
        _make_mock_proc(101, "healthy.exe", "alice", psutil.STATUS_RUNNING, 5.0, ["healthy.exe"]),
        _make_mock_proc(202, "frozen_ui.exe", "alice", psutil.STATUS_RUNNING, 1.0, ["frozen_ui.exe"]),
        _make_mock_proc(303, "cpu_hog.exe", "bob", psutil.STATUS_RUNNING, 98.5, ["cpu_hog.exe"]),
    ]

    scanner = ProcessScanner()
    all_procs = scanner.scan(user_only=False)
    assert len(all_procs) == 3

    hung_pids = {p.pid for p in all_procs if p.is_hung}
    assert hung_pids == {202, 303}

    with patch("process_watchdog.detector.getpass.getuser", return_value="alice"):
        alice_procs = scanner.scan(user_only=True)
        assert {p.pid for p in alice_procs} == {101, 202}


@patch("process_watchdog.detector.subprocess.Popen")
@patch("process_watchdog.detector.psutil.Process")
def test_reset_process_terminates_and_restarts(mock_proc_cls, mock_popen):
    mock_proc = MagicMock()
    mock_proc_cls.return_value = mock_proc

    info = ProcessInfo(
        pid=999,
        name="app.exe",
        username="alice",
        status="running",
        cpu_percent=95.0,
        cmdline=["/usr/bin/app", "--flag"],
        is_hung=True,
    )

    ok, msg = reset_process(info)
    assert ok is True
    mock_proc.terminate.assert_called_once()
    mock_popen.assert_called_once()
