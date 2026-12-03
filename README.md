# Process Watchdog

A cross-platform desktop utility built with **PySide6 (Qt 6)** and **psutil** that monitors system-wide or current-user processes across **Windows, Linux, and macOS**, highlights hung or unresponsive processes, and lets you safely terminate and restart them with a single click.

---

## Features

* **Cross-Platform Hung Detection (`detector.py`)**:
  * **Windows**: Detects frozen GUI applications (`NOT RESPONDING`) in a single non-blocking batch `tasklist` call.
  * **Windows, Linux & macOS**: Flags zombie processes (`STATUS_ZOMBIE`) and sustained CPU spikes above a configurable threshold.
* **High-Visibility Highlighting**: Hung processes are highlighted with an **orange background (`#FFA500`) and bold black text**.
* **Safe One-Click Process Reset**: Terminates the selected process gracefully (`SIGTERM`), escalates to force-kill (`SIGKILL` / `TerminateProcess`) if unresponsive, and restarts it using its original command line (or `open -n` for macOS `.app` bundles).
* **Responsive Background Scanning**: Runs scans in a `QThread` with an animated `"Refreshing..."` indicator and busy cursor so the UI never freezes.
* **Live Search & Clickable Column Sorting**: Filter immediately by process name, PID, or username, and click any column header to sort numerically or alphabetically.
* **Setup Dialog & Persistent Preferences (`QSettings`)**:
  * Click the gear icon button to configure **Auto-Refresh intervals** (`30 secs`, `1 min`, `3 min`, or `5 min`) and customize the **CPU % hung detection threshold** (`5.0%` – `100.0%`).
  * Preferences are saved automatically across restarts via `QSettings`.

---

## Project Structure

```text
process-watchdog/
├── .github/
│   └── workflows/
│       └── release.yml          # Builds standalone Windows, Linux, and macOS executables
├── src/
│   └── process_watchdog/
│       ├── __init__.py
│       ├── detector.py          # Cross-platform ProcessScanner and reset logic
│       ├── gui.py               # PySide6 main window, Setup dialog, and QSettings
│       └── main.py              # Application entry point
├── tests/
│   ├── test_detector.py         # Unit tests for process scanning and resets
│   └── test_gui.py              # GUI, Setup dialog, and QSettings persistence tests
├── build.py                     # Local PyInstaller build script for dist/
├── pyproject.toml
├── requirements.txt
└── README.md
```

---

## Installation & Running from Source

1. **Create and activate a virtual environment**:
   ```bash
   python -m venv .venv
   # Windows:
   .venv\Scripts\activate
   # Linux / macOS:
   source .venv/bin/activate
   ```

2. **Install dependencies**:
   ```bash
   pip install -e ".[dev]"
   ```

3. **Launch the application**:
   ```bash
   process-watchdog
   ```

4. **Run the automated test suite**:
   ```bash
   pytest
   ```

---

## Building Standalone Executables (`dist/`)

End users who do not have Python installed can run standalone executables compiled with **PyInstaller**:

* **Local Build (current OS)**:
  ```bash
  pip install pyinstaller
  python build.py
  ```
  Outputs the executable to `dist/process-watchdog.exe` (Windows), `dist/process-watchdog.app` (macOS), or `dist/process-watchdog` (Linux).

* **Cross-Platform Builds via GitHub Actions**:
  Push to `main` or push a version tag (e.g., `git tag v1.0.0 && git push --tags`) to trigger `.github/workflows/release.yml`, which builds `dist-windows`, `dist-linux`, and `dist-macos` artifacts in parallel.
