"""Launch the local UI and API together, with a graceful stop for desktop users."""

import argparse
import json
import os
import shutil
import subprocess
import threading
import time
import webbrowser
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

import uvicorn

from .db import ROOT


def build_if_needed():
    index = ROOT / "dist/index.html"
    inputs = [
        ROOT / name
        for name in (
            "index.html",
            "vite.config.ts",
            "package.json",
            "package-lock.json",
            "tsconfig.json",
        )
    ]
    inputs.extend((ROOT / "src").rglob("*"))
    inputs.extend((ROOT / "public").rglob("*"))
    dist = index.parent
    if (
        index.is_file()
        and (dist / "pdfjs/LICENSE").is_file()
        and any((dist / "assets").glob("pdf.worker*.mjs"))
        and any((dist / "assets").glob("pdf-*.js"))
        and all(p.stat().st_mtime <= index.stat().st_mtime for p in inputs)
    ):
        return
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("需要 Node.js 和 npm 才能构建页面，建议使用 Node.js 24。")
    # An earlier checkout may already have Vite but lack the PDF worker.
    if any(
        not (ROOT / "node_modules" / name / "package.json").is_file()
        for name in ("vite", "pdfjs-dist", "@types/node")
    ):
        subprocess.run([npm, "ci", "--no-fund", "--no-audit"], check=True, cwd=ROOT)
    subprocess.run([npm, "run", "build"], check=True, cwd=ROOT)


def running(url):
    # Loopback traffic should not be sent through the computer's internet proxy.
    client = build_opener(ProxyHandler({}))
    try:
        with client.open(url + "/api/health", timeout=1) as r:
            return json.loads(r.read(512)).get("app") == "studyroom"
    except (OSError, ValueError, AttributeError):
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--stop", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("无效端口")
    host = "127.0.0.1"
    url = f"http://{host}:{args.port}"
    directory = Path(os.environ.get("STUDYROOM_DATA", ROOT / ".data"))
    marker = directory / f"studyroom-{args.port}.run"
    if args.stop:
        if marker.is_file():
            marker.unlink()
            for _ in range(24):
                if not running(url):
                    print("Studyroom 已关闭。")
                    return
                time.sleep(0.25)
            raise SystemExit("服务仍在完成请求，请稍后重试。")
        print("当前目录没有通过启动脚本运行的 Studyroom 服务。")
        return
    if running(url):
        print(f"Studyroom 已在运行，请访问 {url}")
        if not args.no_browser:
            webbrowser.open(url)
        return
    build_if_needed()
    directory.mkdir(parents=True, exist_ok=True)
    token = str(os.getpid())
    server = uvicorn.Server(
        uvicorn.Config(
            "server.main:app", host=host, port=args.port, access_log=False, proxy_headers=False
        )
    )

    def owns_marker():
        try:
            return marker.read_text(encoding="ascii") == token
        except FileNotFoundError:
            return False

    def watch():
        while not server.started and not server.should_exit:
            time.sleep(0.1)
        if not server.started:
            return
        marker.write_text(token, encoding="ascii")
        print(f"Studyroom 已就绪。浏览器地址为 {url}，按 Ctrl+C 可结束服务。", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        while not server.should_exit:
            if not owns_marker():
                server.should_exit = True
                return
            time.sleep(0.5)

    threading.Thread(target=watch, daemon=True).start()
    try:
        server.run()
    finally:
        if owns_marker():
            marker.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
