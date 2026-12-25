# PyInstaller spec for Ultra - Web Crawler (onedir .app bundle).
# Build from the repo root:  pyinstaller --noconfirm packaging/ultra.spec

import re
from pathlib import Path

root = Path(SPECPATH).parent.resolve()
pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
version = (re.search(r'^version = "([^"]+)"', pyproject, re.M) or [None, "0.0.0"])[1]

datas = [
    (
        str(root / "crawler" / "desktop_ui"),
        os.path.join("crawler", "desktop_ui"),
    ),
    (
        str(root / "config" / "sources.yaml"),
        os.path.join("crawler", "config"),
    ),
    (
        str(root / "vendor" / "firecrawl" / "apps" / "local" / "target" / "release" / "firecrawl-local"),
        os.path.join("vendor", "firecrawl", "apps", "local", "target", "release"),
    ),
]

a = Analysis(
    [str(root / "packaging" / "desktop_entry.py")],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "webview",
        "webview.platforms.cocoa",
        "uvicorn.logging",
        "uvicorn.loops.auto",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan.on",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="UltraCrawler",
    debug=False,
    strip=False,
    upx=False,
    console=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="UltraCrawler",
)

app = BUNDLE(
    coll,
    name="Ultra - Web Crawler.app",
    icon=str(root / "crawler" / "desktop_ui" / "icon.icns"),
    bundle_identifier="com.demelos.ultra-crawler",
    info_plist={
        "CFBundleName": "Ultra - Web Crawler",
        "CFBundleDisplayName": "Ultra - Web Crawler",
        "CFBundleShortVersionString": version,
        "CFBundleVersion": version,
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "12.0",
        "LSApplicationCategoryType": "public.app-category.developer-tools",
    },
    entitlements=str(root / "packaging" / "entitlements.plist"),
)