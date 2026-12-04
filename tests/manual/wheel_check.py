"""Checks "scroll anywhere to change the bet": a wheel turn passed to a fake table's bet
box (a Qt Quick item that only reacts when the wheel arrives over it), off-screen.

    python tests/manual/wheel_check.py
"""
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from calibrated_tables import wheel, win32  # noqa: E402

QML = b"""
import QtQuick
import QtQuick.Window
Rectangle {
    width: 965; height: 697; color: "#0b3d2e"
    property int total: 0
    Rectangle {                       // the bet amount box, at (0.92, 0.86) like BetMGM's
        objectName: "betBox"
        x: 965 * 0.92 - 40; y: 697 * 0.86 - 12; width: 80; height: 24; color: "white"
        MouseArea {                   // how Qt Quick bet boxes usually take the wheel
            anchors.fill: parent; hoverEnabled: true
            onWheel: (e) => { parent.parent.total += e.angleDelta.y; Window.window.title = "WHEEL " + parent.parent.total }
        }
    }
}
"""

VIEWER = r'''
import sys
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickView
app = QGuiApplication(sys.argv)
v = QQuickView()
v.setTitle("fake table")
v.setFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
v.setSource(QUrl.fromLocalFile(sys.argv[1]))
v.resize(965, 697)
v.setPosition(-20000, 3000)
v.show()
print("hwnd", int(v.winId()), flush=True)
app.exec()
'''


def main() -> int:
    tmp = Path(tempfile.mkdtemp())
    (tmp / "table.qml").write_bytes(QML)
    (tmp / "viewer.py").write_text(VIEWER)
    p = subprocess.Popen([sys.executable, str(tmp / "viewer.py"), str(tmp / "table.qml")],
                         stdout=subprocess.PIPE, text=True)
    hwnd = int(p.stdout.readline().split()[1])
    time.sleep(1.0)
    cr = win32.client_rect(hwnd)
    bx, by = round(cr.x + 0.92 * cr.w), round(cr.y + 0.86 * cr.h)
    far_x, far_y = cr.x + 200, cr.y + 200                 # "pointer" over the felt, far from the bet box
    ok = True
    wheel.send_wheel(hwnd, far_x, far_y, 120 << 16, far_x, far_y)    # control: at the felt, nothing should happen
    time.sleep(0.4)
    t0 = win32.title(hwnd)
    print(("PASS" if t0 == "fake table" else "FAIL") + f" a turn delivered over the felt does nothing ({t0!r})")
    ok &= t0 == "fake table"
    wheel.send_wheel(hwnd, bx, by, 120 << 16, far_x, far_y)          # what the hook does: pass it to the bet box
    time.sleep(0.4)
    wheel.send_wheel(hwnd, bx, by, (-120 & 0xFFFF) << 16, far_x, far_y)
    time.sleep(0.4)
    wheel.send_wheel(hwnd, bx, by, 120 << 16, far_x, far_y)
    time.sleep(0.4)
    t1 = win32.title(hwnd)
    print(("PASS" if t1 == "WHEEL 120" else "FAIL") + f" turns passed to the bet box arrive, up and down ({t1!r})")
    ok &= t1 == "WHEEL 120"
    win32.user32.PostMessageW(hwnd, 0x0010, 0, 0)
    p.wait(timeout=5)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
