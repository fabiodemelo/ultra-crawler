"""Launch Ultra - Web Crawler as a native window or local browser."""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from crawler.app import UI_DIR, app
from crawler.store import project_root

ENGINE_URL = "http://127.0.0.1:3002/health"
ENGINE_PORT = 3002
ENGINE_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"
)
ENGINE_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

ICON_PNG = UI_DIR / "icon.png"


APP_TITLE = "Ultra - Web Crawler"


def _set_app_identity() -> None:
    """macOS shows the interpreter name in the menu bar/Dock for unbundled
    apps. Override the bundle and process names so the app presents itself."""
    try:
        from Foundation import NSBundle, NSProcessInfo
    except ImportError:
        return
    try:
        NSProcessInfo.processInfo().setProcessName_(APP_TITLE)
    except Exception:
        pass
    try:
        bundle = NSBundle.mainBundle()
        if bundle:
            info = bundle.localizedInfoDictionary() or bundle.infoDictionary()
            if info:
                info["CFBundleName"] = APP_TITLE
                info["CFBundleDisplayName"] = APP_TITLE
    except Exception:
        pass


def _set_dock_icon() -> None:
    _set_app_identity()
    if not ICON_PNG.exists():
        return
    try:
        from AppKit import NSApplication, NSImage
    except ImportError:
        return
    image = NSImage.alloc().initWithContentsOfFile_(str(ICON_PNG))
    if image is not None:
        NSApplication.sharedApplication().setApplicationIconImage_(image)


def _free_port(host: str, preferred: int) -> int:
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        probe.bind((host, preferred))
        probe.close()
        return preferred
    except OSError:
        probe.close()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((host, 0))
            return int(sock.getsockname()[1])


def _serve(host: str, port: int) -> uvicorn.Server:
    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 8
    while time.time() < deadline:
        if server.started:
            return server
        time.sleep(0.05)
    raise RuntimeError(f"desktop API did not start on {host}:{port}")


GITHUB_URL = "https://github.com/fabiodemelo/ultra-crawler"
DEMELOS_URL = "https://www.demelos.com/"
ISSUES_URL = f"{GITHUB_URL}/issues"


def _dispatch_js(expr: str) -> None:
    """Run JS in the live window; menus fire long after the window exists."""
    try:
        import webview

        if webview.windows:
            webview.windows[0].evaluate_js(expr)
    except Exception:
        pass


def menu_reload() -> None:
    _dispatch_js("location.reload()")


def menu_help() -> None:
    _dispatch_js("window.dispatchEvent(new CustomEvent('ultra-menu', { detail: 'help' }))")


def menu_check_update() -> None:
    _dispatch_js("window.dispatchEvent(new CustomEvent('ultra-menu', { detail: 'check-update' }))")


def menu_update_now() -> None:
    _dispatch_js("window.dispatchEvent(new CustomEvent('ultra-menu', { detail: 'update' }))")


def menu_github() -> None:
    webbrowser.open(GITHUB_URL)


def menu_issues() -> None:
    webbrowser.open(ISSUES_URL)


def menu_demelos() -> None:
    webbrowser.open(DEMELOS_URL)


def _build_menus():
    try:
        from webview.menu import Menu, MenuAction, MenuSeparator
    except ImportError:
        return []
    return [
        Menu(
            "View",
            [
                MenuAction("Reload", menu_reload),
                MenuSeparator(),
                MenuAction("Check for Updates…", menu_check_update),
                MenuAction("Update Now", menu_update_now),
            ],
        ),
        Menu(
            "Help",
            [
                MenuAction("Help & About", menu_help),
                MenuSeparator(),
                MenuAction("GitHub Repository", menu_github),
                MenuAction("Report an Issue", menu_issues),
                MenuAction("demelos LLC", menu_demelos),
            ],
        ),
    ]


def _open_window(url: str) -> None:
    try:
        import webview
    except ImportError as exc:
        raise RuntimeError(
            "pywebview is not installed. Run: uv pip install pywebview"
        ) from exc
    _set_app_identity()
    webview.create_window(
        title=APP_TITLE,
        url=url,
        width=1320,
        height=860,
        min_size=(960, 640),
        background_color="#090909",
        text_select=True,
        menu=_build_menus(),
    )
    webview.start(_set_dock_icon, debug=False)


def _engine_binary() -> Path | None:
    """Locate firecrawl-local: env override, bundled binary, then repo vendor."""
    override = os.environ.get("FIRECRAWL_LOCAL_BIN")
    if override and Path(override).exists():
        return Path(override)
    candidates = []
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        candidates.append(
            base / "vendor" / "firecrawl" / "apps" / "local" / "target" / "release" / "firecrawl-local"
        )
    candidates.append(
        Path(__file__).resolve().parent.parent
        / "vendor" / "firecrawl" / "apps" / "local" / "target" / "release" / "firecrawl-local"
    )
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def _engine_healthy(timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(ENGINE_URL, timeout=timeout):
            return True
    except Exception:
        return False


def _ensure_engine() -> None:
    """Start the bundled firecrawl-local engine when nothing answers on 3002.

    Mirrors scripts/start-local.sh. Non-fatal: if the binary is missing the
    app still runs and the UI reports the engine offline.
    """
    if _engine_healthy():
        return
    binary = _engine_binary()
    if binary is None:
        print("Ultra: firecrawl-local not found; engine offline.", flush=True)
        return
    data_dir = project_root() / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    log_file = data_dir / "firecrawl-local.log"
    env = dict(os.environ)
    env.setdefault("FIRECRAWL_CLOUD", "off")
    env.setdefault("FIRECRAWL_CHROME_PATH", ENGINE_CHROME)
    env.setdefault("FIRECRAWL_LOCAL_USER_AGENT", ENGINE_USER_AGENT)
    print(f"Ultra: starting engine {binary}", flush=True)
    try:
        with open(log_file, "ab") as log:
            subprocess.Popen(
                [str(binary), "serve", "--host", "127.0.0.1", "--port", str(ENGINE_PORT)],
                stdout=log,
                stderr=log,
                start_new_session=True,
                env=env,
            )
    except OSError as exc:
        print(f"Ultra: engine launch failed: {exc}", flush=True)
        return
    deadline = time.time() + 25
    while time.time() < deadline:
        if _engine_healthy():
            return
        time.sleep(0.5)
    print("Ultra: engine did not become healthy in time.", flush=True)


def run(host: str = "127.0.0.1", port: int = 8765, web: bool = False) -> int:
    if not (UI_DIR / "index.html").exists():
        raise FileNotFoundError(f"desktop UI missing: {UI_DIR}")
    _ensure_engine()
    port = _free_port(host, port)
    server = _serve(host, port)
    url = f"http://{host}:{port}/"
    print(f"{APP_TITLE}: {url}", flush=True)
    try:
        if web:
            webbrowser.open(url)
            while not server.should_exit:
                time.sleep(0.4)
            return 0
        try:
            _open_window(url)
        except RuntimeError as exc:
            print(exc)
            print("Opening in the default browser instead.")
            webbrowser.open(url)
            while not server.should_exit:
                time.sleep(0.4)
        return 0
    finally:
        server.should_exit = True


def cmd_desktop(args: argparse.Namespace) -> int:
    return run(host=args.host, port=args.port, web=args.web)


def add_desktop_parser(sub: argparse._SubParsersAction) -> None:
    parser = sub.add_parser(
        "desktop",
        help="Open Ultra - Web Crawler",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--web",
        action="store_true",
        help="Open in the browser instead of a native window",
    )
    parser.set_defaults(func=cmd_desktop)
