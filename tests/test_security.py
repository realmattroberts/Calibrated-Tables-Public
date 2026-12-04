"""Static checks: no network imports, no registry, network modules excluded from the build."""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "calibrated_tables"

# Modules that would give the program a network stack or a registry write.
# ``email`` and ``http`` are excluded from the exe as well; see the spec.
FORBIDDEN_ROOTS = frozenset({
    "socket", "ssl", "http", "urllib", "xmlrpc", "ftplib", "smtplib", "imaplib",
    "poplib", "nntplib", "telnetlib", "webbrowser", "requests", "httpx", "aiohttp",
    "winreg",
})

SPEC_EXCLUDES = (
    "socket", "ssl", "http", "urllib", "xmlrpc", "ftplib", "smtplib", "imaplib",
    "poplib", "webbrowser", "PySide6.QtNetwork", "PySide6.QtWebSockets",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
)


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.append(node.module)
    return found


class Source(unittest.TestCase):
    def test_package_does_not_import_network_or_registry(self):
        for path in PKG.glob("*.py"):
            for name in _imports(path):
                root = name.split(".")[0]
                self.assertNotIn(root, FORBIDDEN_ROOTS, f"{path.name} imports {name}")
                self.assertFalse(name.startswith("PySide6.QtNetwork"), f"{path.name} imports {name}")
                self.assertFalse(name.startswith("PySide6.QtWebSockets"), path.name)

    def test_spec_excludes_network_modules(self):
        text = (ROOT / "Calibrated Tables.spec").read_text(encoding="utf-8")
        for name in SPEC_EXCLUDES:
            self.assertIn(f'"{name}"', text, name)
        self.assertIn("uac_admin=False", text)

    def test_version(self):
        from calibrated_tables import __version__
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")
