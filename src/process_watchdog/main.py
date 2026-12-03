import sys

from PySide6.QtWidgets import QApplication

from process_watchdog.gui import WatchdogWindow


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = WatchdogWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
