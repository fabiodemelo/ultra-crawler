"""Launch Ultra - Web Crawler as a native window or local browser."""

from __future__ import annotations

import argparse
import socket
import threading
import time
import webbrowser

import uvicorn

from crawler.app import UI_DIR, app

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
    )
    webview.start(_set_dock_icon, debug=False)


def run(host: str = "127.0.0.1", port: int = 8765, web: bool = False) -> int:
    if not (UI_DIR / "index.html").exists():
        raise FileNotFoundError(f"desktop UI missing: {UI_DIR}")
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
