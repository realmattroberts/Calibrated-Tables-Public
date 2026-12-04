"""Fake poker tables for testing without a real client.

    python tests/manual/fake_tables.py [base_x base_y] [--on-top] [--min W H]

--min: tables won't go below W x H physical px of client area (like GG's tables).

Reads commands on stdin, one per line:
    open N           open N more tables
    close I          close table I
    buttons I on|off show/hide the fake action buttons on table I
    stubborn I W H N the next N times table I is resized, it goes back to W x H
                     (physical px of client area) a moment later, like a busy client
    panel            open a tall window that isn't table-shaped (a stand-in for Chrome)
    quit
Prints "opened I HWND" for each table it opens.
"""
import queue
import sys
import threading

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QWidget


class FakeTable(QWidget):
    def __init__(self, i: int, x: int, y: int, on_top: bool = False, min_px: tuple[int, int] | None = None) -> None:
        super().__init__(None, Qt.WindowType.WindowStaysOnTopHint if on_top else Qt.WindowType.Window)
        self.i, self.buttons = i, False
        self.stubborn, self.stub_size = 0, QSize()
        self.setWindowTitle(f"NLH Test {i:02d} - $1 / $2")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        if min_px:
            dpr = QApplication.primaryScreen().devicePixelRatio()
            self.setMinimumSize(round(min_px[0] / dpr), round(min_px[1] / dpr))
        self.resize(965, 697)
        self.move(x, y)

    def make_stubborn(self, w_px: int, h_px: int, n: int) -> None:
        dpr = QApplication.primaryScreen().devicePixelRatio()
        self.stub_size, self.stubborn = QSize(round(w_px / dpr), round(h_px / dpr)), n

    def resizeEvent(self, e) -> None:
        if self.stubborn and e.size() != self.stub_size:
            self.stubborn -= 1
            QTimer.singleShot(150, lambda: self.resize(self.stub_size))

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0b3d2e"))
        p.setPen(QColor("white"))
        p.drawText(20, 30, self.windowTitle())
        if self.buttons:
            w, h = self.width(), self.height()
            for k in range(3):
                p.fillRect(QRectF(w * (0.62 + k * 0.125), h * 0.88, w * 0.11, h * 0.09), QColor("#b3262c"))


def main() -> None:
    app = QApplication(sys.argv)
    bx = int(sys.argv[1]) if len(sys.argv) > 1 else -20000
    by = int(sys.argv[2]) if len(sys.argv) > 2 else 3000
    on_top = "--on-top" in sys.argv
    min_px = None
    if "--min" in sys.argv:
        k = sys.argv.index("--min")
        min_px = (int(sys.argv[k + 1]), int(sys.argv[k + 2]))
    tables: dict[int, FakeTable] = {}
    cmds: queue.Queue[str] = queue.Queue()
    threading.Thread(target=lambda: [cmds.put(l.strip()) for l in sys.stdin], daemon=True).start()
    counter = [0]

    def pump() -> None:
        while not cmds.empty():
            parts = cmds.get().split()
            if not parts:
                continue
            if parts[0] == "open":
                for _ in range(int(parts[1])):
                    counter[0] += 1
                    i = counter[0]
                    t = FakeTable(i, bx + 40 * i, by + 30 * i, on_top, min_px)
                    t.show()
                    tables[i] = t
                    print(f"opened {i} {int(t.winId())}", flush=True)
            elif parts[0] == "close":
                t = tables.pop(int(parts[1]), None)
                if t:
                    t.close()
            elif parts[0] == "buttons":
                t = tables.get(int(parts[1]))
                if t:
                    t.buttons = parts[2] == "on"
                    t.update()
            elif parts[0] == "panel":
                counter[0] += 1
                p = QWidget()
                p.setWindowTitle("Stand-in window")
                p.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
                p.setGeometry(bx, by, 300, 800)
                p.show()
                tables[counter[0]] = p
                print(f"opened {counter[0]} {int(p.winId())}", flush=True)
            elif parts[0] == "stubborn":
                t = tables.get(int(parts[1]))
                if t:
                    t.make_stubborn(int(parts[2]), int(parts[3]), int(parts[4]))
            elif parts[0] == "quit":
                app.quit()

    QTimer(app, interval=50, timeout=pump).start()
    app.exec()


if __name__ == "__main__":
    main()
