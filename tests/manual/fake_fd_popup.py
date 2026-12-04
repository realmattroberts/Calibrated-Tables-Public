"""A stand-in for FanDuel's "Stay Logged In" reminder, built the same way (Qt Quick,
a Loader named buttonLoader holding a custom button), placed off-screen.

    python tests/manual/fake_fd_popup.py [x y]

Prints "hwnd N" when shown; its window title becomes "CLICKED" when the button is pressed.
"""
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickView

QML = b"""
import QtQuick
import QtQuick.Window
Rectangle {
    width: 500; height: 222; color: "#2b2f36"
    Text { x: 30; y: 30; color: "white"; text: "You have been playing for 30 minutes." }
    MouseArea { anchors.fill: parent; onPressed: (m) => { Window.window.title = "PRESS " + m.x + " " + m.y } }
    Loader {
        objectName: "buttonLoader"
        Accessible.role: Accessible.Grouping    // FanDuel's items show up as UI Automation "Group"s
        x: 186; y: 168; width: 127; height: 34
        sourceComponent: Rectangle {      // FanDuel's buttons are custom items like this, not Qt Controls
            color: "#1fb57d"; radius: 4
            Accessible.role: Accessible.Button
            Text { anchors.centerIn: parent; text: "Stay Logged In" }
            MouseArea { anchors.fill: parent; onClicked: { Window.window.title = "CLICKED" } }
        }
    }
}
"""


def main() -> None:
    app = QGuiApplication(sys.argv)
    x = int(sys.argv[1]) if len(sys.argv) > 1 else -20000
    y = int(sys.argv[2]) if len(sys.argv) > 2 else 3000
    qml = Path(tempfile.mkdtemp()) / "popup.qml"
    qml.write_bytes(QML)
    view = QQuickView()
    view.setTitle("FanduelCA Poker")
    view.setFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)   # borderless, like FanDuel's
    view.setSource(QUrl.fromLocalFile(str(qml)))
    if view.status() == QQuickView.Status.Error:
        print("QML error:", view.errors(), flush=True)
        sys.exit(2)
    view.resize(500, 222)
    view.setPosition(x, y)
    view.show()
    print(f"hwnd {int(view.winId())}", flush=True)
    app.exec()


if __name__ == "__main__":
    main()
