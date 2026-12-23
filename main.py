import sys

from PySide6.QtWidgets import QApplication

from airmath.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Math-Hand")
    cam = 0
    if len(sys.argv) > 1:
        try:
            cam = int(sys.argv[1])
        except ValueError:
            pass
    win = MainWindow(camera_index=cam)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
