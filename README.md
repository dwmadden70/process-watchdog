# Process Watchdog

A cross-platform desktop utility built with **Python 3.14+**, **PySide6 (Qt 6)**, and **psutil** that monitors system-wide or current-user processes across **Windows, Linux, and macOS**, highlights hung processes in **orange with bold black text**, and lets you safely terminate and restart them.

## Features

- **Cross-Platform Hung Detection**: Flags zombie processes, processes exceeding your configured CPU % threshold, and Windows `NOT RESPONDING` GUI applications.
- **Non-Blocking Background Scans**: Uses a `QThread` worker (`ScanWorker`) with an animated `Refreshing...` status button and wait cursor so the interface never freezes.
- **High-Visibility Highlighting**: Hung processes are highlighted with an `#FFA500` orange background and bold black text.
- **Live Search & Sortable Columns**: Filter instantly by process name, PID, or username, and click any column header to sort numerically or alphabetically.
- **Setup & Persistent Preferences (`QSettings`)**:
  - Configurable **Auto-Refresh** intervals (`30 secs`, `1 min`, `3 min`, `5 min`).
  - Synchronized **CPU % threshold** slider and spinner (`5.0%` – `100.0%`).
  - Opens as a window-modal dialog centered and constrained within the main window.
  - Preferences persist automatically across restarts via `QSettings`.
- **Safe Process Reset**: Confirmation dialog before terminating (`SIGTERM` / `TerminateProcess` with `SIGKILL` fallback) and restarting the application (including macOS `.app` bundles).

## Project Structure

```text
process-watchdog/
├── .github/
│   └── workflows/
│       └── release.yml        # Automated CI tests, Ruff checks, and multi-OS builds
├── src/
│   └── process_watchdog/
│       ├── __init__.py
│       ├── detector.py        # Cross-platform ProcessScanner and reset logic
│       ├── gui.py             # PySide6 GUI, Setup dialog, and QSettings persistence
│       └── main.py            # Application entry point
├── tests/
│   ├── test_detector.py       # Unit tests for process scanning and resets
│   └── test_gui.py            # Qt GUI, Setup dialog, and persistence tests
├── build.py                   # Cross-platform PyInstaller build helper
├── build_windows.bat          # One-click Windows standalone executable builder
├── pyproject.toml             # uv, Ruff, pytest, and build configuration
└── README.md
```

## Quick Start with `uv`

This project uses **[uv](https://docs.astral.sh/uv/)** for dependency management and **Ruff** for linting and formatting.

### 1. Install `uv`

- **Windows (PowerShell):**
  ```powershell
  winget install --id=astral-sh.uv -e
  ```
- **macOS / Linux:**
  ```bash
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

### 2. Sync Environment and Run

```bash
uv venv
uv sync --all-groups
uv run process-watchdog
```

## Development Commands

- **Run the test suite:**
  ```bash
  uv run pytest
  ```
- **Lint and check formatting with Ruff:**
  ```bash
  uv run ruff check .
  uv run ruff format --check .
  ```

## Building Standalone Executables (`dist/`)

End users without Python installed can run standalone executables built via PyInstaller.

- **Windows (local one-click script):**
  ```powershell
  .uild_windows.bat
  ```
  Outputs `dist\process-watchdog.exe`.

- **Any OS (local Python build script):**
  ```bash
  uv run python build.py
  ```

- **All Three OSes (GitHub Actions):**
  Push to `main` or push a version tag (e.g., `git tag v1.0.0 && git push --tags`) to trigger `.github/workflows/release.yml`, which builds `dist-windows`, `dist-linux`, and `dist-macos` artifacts in parallel.
