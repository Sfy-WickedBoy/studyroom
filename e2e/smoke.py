# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.50,<2"]
# ///
"""Browser journey against the built app and a local, deterministic model stand-in."""

import json
import os
import socket
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
SCREENSHOTS = ROOT / "tmp" / "screens"
KEY = "test-only-fake-credential"
captured = []


class Model(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_POST(self):
        assert self.path == "/v1/chat/completions"
        assert self.headers.get("Authorization") == "Bearer " + KEY
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        prompt = json.loads(request["messages"][1]["content"])
        captured.append(prompt)
        content = {
            "summary": "先复盘特征值，再归纳方程组的求解步骤。",
            "units": [
                {
                    "ref": 1,
                    "topic": "特征值求解",
                    "goal": "写出特征方程，独立解出特征值。",
                    "exercise": "构造一个二阶矩阵并求出两个特征值。",
                    "weight": 2,
                }
            ],
        }
        if "sources" in prompt:
            # Tutor replies must cite a literal slice sent by this particular request.
            source = prompt["sources"][0]
            content = {
                "items": [
                    {
                        "ref": source["ref"],
                        "quote": source["text"],
                        "answer": "先访问左子树，然后访问根节点，最后访问右子树。",
                    }
                ]
            }
        data = json.dumps({"choices": [{"message": {"content": json.dumps(content)}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@contextmanager
def local_services():
    if not (ROOT / "dist/index.html").is_file():
        raise RuntimeError("先执行 npm run build")
    with TemporaryDirectory() as temp, ThreadingHTTPServer(("127.0.0.1", 0), Model) as fake:
        thread = threading.Thread(target=fake.serve_forever, daemon=True)
        thread.start()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        env = {
            **os.environ,
            "STUDYROOM_DATA": temp,
            "STUDYROOM_AI_BASE_URL": f"http://127.0.0.1:{fake.server_port}/v1",
            "STUDYROOM_AI_MODEL": "classroom-test",
        }
        proc = subprocess.Popen(
            [
                str(PYTHON),
                "-m",
                "uvicorn",
                "server.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            cwd=ROOT,
            env=env,
        )
        try:
            for _ in range(180):
                if proc.poll() is not None:
                    raise RuntimeError("API server failed to start")
                try:
                    with urlopen(base + "/api/health", timeout=0.4) as res:
                        if res.status == 200:
                            break
                except OSError:
                    time.sleep(0.15)
            else:
                raise TimeoutError("local service")
            yield base, Path(temp) / "studyroom.sqlite3"
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            fake.shutdown()
            thread.join(timeout=3)


def personal_journey(browser, base):
    context = browser.new_context(locale="zh-CN", timezone_id="Asia/Shanghai")
    page = context.new_page()
    page.set_default_timeout(6500)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    def credentials(name, action):
        modal = page.get_by_role("dialog")
        modal.get_by_label("用户名").fill(name)
        modal.locator('input[type="password"]').fill("test-personal-password")
        click(action)
        expect(modal).not_to_be_visible()
        expect(page.locator(".hero-copy h2")).to_contain_text(name)

    def logout():
        page.locator(".profile").click()
        click("退出登录")
        expect(page.locator(".profile")).to_contain_text("体验空间")

    def screen(width, filename=None):
        page.set_viewport_size({"width": width, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        if filename:
            page.screenshot(path=SCREENSHOTS / filename, animations="disabled", full_page=True)

    try:
        page.goto(base)
        expect(page.locator(".plan-builder")).to_be_visible()
        screen(390, "mobile-guest.png")
        screen(1360)
        page.locator(".profile").click()
        credentials("小周", "注册并进入")
        page.reload()
        expect(page.locator(".plan-builder")).to_be_visible()
        screen(1360, "personal.png")
        for width in (320, 360, 390, 540, 700, 768, 945, 1024, 1120, 1440, 1728):
            screen(width)
        screen(390, "mobile-personal.png")
        selected = page.locator(".suggestions [aria-pressed=true]")
        expect(selected).to_have_count(0)
        expect(page.locator('input[type="date"]')).to_have_value("")
        click("7 天后")
        click("创建计划")
        expect(page.get_by_role("alert")).to_contain_text("复习科目")
        click("高等数学")
        click("高等数学")
        expect(selected).to_have_count(0)
        click("大学物理")
        click("换一组")
        click("电路分析")
        click("换一组")
        expect(selected).to_have_count(1)
        field = page.locator("#first-course-input")
        field.fill("通信原理、信号与系统")
        field.press("Enter")
        click("移除通信原理")
        expect(page.locator(".course-chip")).to_have_count(3)
        page.get_by_role("spinbutton").fill("120")
        page.get_by_placeholder("例如 大二上学期期末复习").fill("工科期末")
        screen(320)
        screen(390, "mobile-selected.png")
        screen(1360, "selected.png")
        screen(390)
        click("创建计划")
        expect(page.locator(".plan-card")).to_have_count(3)
        for name in ("大学物理", "电路分析", "信号与系统"):
            expect(page.locator(".plan-grid")).to_contain_text("工科期末 · " + name)
        click("打开计划 工科期末 · 大学物理")
        expect(page.locator(".plan-top")).to_contain_text("每天 120 分钟")
        expect(page.locator(".plan-progress")).to_contain_text("已完成 0 / 0 项任务")
        expect(page.locator(".chips")).not_to_contain_text("电路分析")
        screen(1360)
        logout()
        page.locator(".profile").click()
        credentials("小杨", "注册并进入")
        expect(page.locator(".plan-builder")).to_be_visible()
        expect(page.get_by_text("工科期末")).to_have_count(0)
        click("数据结构")
        logout()
        expect(selected).to_have_count(0)
        click("登录 / 注册")
        credentials("小周", "登录")
        expect(page.locator(".plan-card")).to_have_count(3)
        expect(page.locator(".plan-grid")).to_contain_text("工科期末")
        click("新建计划")
        modal = page.get_by_role("dialog")
        modal.locator("#course-input").fill("大学英语，线性代数，高等数学")
        modal.get_by_label("合并为一份计划").check()
        modal.get_by_role("button", name="创建计划").click()
        page.once("dialog", lambda d: d.accept())
        click("按科目拆分")
        expect(page.locator(".plan-card")).to_have_count(6)
        click("打开计划 大学英语")
        expect(page.locator(".plan-top")).to_contain_text("每天 90 分钟")
        assert not errors, errors
        print("First-plan selection, account switching and responsive checks passed.")
    finally:
        context.close()


def journey(browser, base):
    context = browser.new_context(
        viewport={"width": 1360, "height": 900},
        locale="zh-CN",
        timezone_id="Asia/Shanghai",
        device_scale_factor=1.25,
    )
    page = context.new_page()
    page.set_default_timeout(6500)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "response",
        lambda r: errors.append(str(r.status) + " " + r.url) if r.status >= 400 else None,
    )
    page.goto(base)

    def button(name, root=None):
        return (root or page).get_by_role("button", name=name, exact=True)

    def click(name, root=None):
        button(name, root).click()

    def shot(name):
        page.screenshot(path=SCREENSHOTS / (name + ".png"), animations="disabled", full_page=False)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name

    def dialog(title):
        element = page.get_by_role("dialog", name=title, exact=True)
        expect(element).to_be_visible()
        return element

    try:
        expect(page.get_by_role("heading", name="复习总览")).to_be_visible()
        expect(page.locator(".suggestions [aria-pressed=true]")).to_have_count(0)
        expect(page.locator(".plan-card")).to_have_count(0)
        shot("guest")
        click("查看示例")
        expect(page.get_by_text("正在查看访客示例", exact=False)).to_be_visible()
        shot("overview")
        click("开始复习")
        item = dialog("复习任务")
        click("开始计时", item)
        click("暂停", item)
        item.get_by_role("button", name="高等数学期末复习重点.pdf").click()
        expect(dialog("资料详情")).to_contain_text("Calculus")
        shot("example-preview")
        click("完成", dialog("资料详情"))
        click("标记完成", item)
        expect(page.get_by_text("2/4", exact=True)).to_be_visible()
        page.reload()
        expect(page.get_by_text("2/4", exact=True)).to_be_visible()
        page.get_by_role("button", name="体验空间").click()
        register = dialog("创建个人账号")
        expect(register.get_by_role("checkbox")).to_have_count(0)
        register.get_by_label("用户名").fill("陈同学")
        register.locator('input[type="password"]').fill("example-pass")
        click("注册并进入", register)
        expect(page.get_by_text("创建第一份复习计划")).to_be_visible()
        expect(button("查看示例")).to_have_count(0)
        expect(page.locator(".plan-card, .task-row, .recent-file")).to_have_count(0)
        shot("empty")
        click("上传资料")
        upload = dialog("上传资料")
        upload.locator('input[type="file"]').set_input_files(
            [
                {
                    "name": "课堂笔记.txt",
                    "mimeType": "text/plain",
                    "buffer": "行列式、矩阵的特征值和特征向量。".encode(),
                },
                {
                    "name": "专题二.md",
                    "mimeType": "text/markdown",
                    "buffer": "随机变量的数学期望和正态分布。".encode(),
                },
                {
                    "name": "日常安排.txt",
                    "mimeType": "text/plain",
                    "buffer": "明天在操场散步。".encode(),
                },
            ]
        )
        expect(button("查看资料库", upload)).to_be_enabled()
        shot("upload")
        click("完成", upload)
        click("添加复习计划")
        form = dialog("新建复习计划")
        form.get_by_placeholder("例如 大二上学期期末复习").fill("数学期末冲刺")
        form.locator("#course-input").fill("线性代数，概率论")
        form.get_by_label("合并为一份计划").check()
        day = (datetime.now(timezone(timedelta(hours=8))) + timedelta(days=4)).date()
        form.locator('input[type="date"]').fill(day.isoformat())
        shot("create")
        click("创建计划", form)
        expect(page.get_by_text("计划资料 2", exact=True)).to_be_visible()
        shot("plan-materials")
        page.get_by_role("button", name="课堂笔记.txt").click()
        preview = dialog("资料详情")
        expect(preview).to_contain_text("特征值")
        expect(preview).to_contain_text("线性代数")
        with page.expect_download() as info:
            preview.get_by_role("link", name="下载原件").click()
        assert info.value.path().read_text("utf-8").startswith("行列式")
        click("完成", preview)
        click("生成日程")
        schedule = dialog("生成复习日程")
        click("生成预览", schedule)
        draft = dialog("日程预览")
        expect(draft).to_contain_text("5 天")
        shot("preview")
        click("采用日程", draft)
        expect(page.get_by_text("复习日程 10", exact=True)).to_be_visible()
        expect(page.get_by_role("checkbox").nth(1)).to_be_visible()
        page.get_by_role("checkbox").nth(1).click()
        expect(page.get_by_text("已完成 1 / 10 项任务")).to_be_visible()
        shot("schedule")
        click("AI 设置")
        settings = dialog("AI 设置")
        settings.get_by_role("combobox").select_option("custom")
        settings.locator("#secret-key").fill(KEY)
        shot("ai")
        click("应用设置", settings)
        click("重新规划")
        schedule = dialog("生成复习日程")
        expect(schedule).to_contain_text("自定义服务")
        click("发送并生成预览", schedule)
        draft = dialog("日程预览")
        expect(draft).to_contain_text("特征值求解")
        assert len(captured) == 1 and len(captured[0]["materials"]) == 2
        assert "操场" not in str(captured)
        click("采用日程", draft)
        expect(page.get_by_text("AI 规划", exact=True)).to_be_visible()
        expect(page.get_by_text("已完成 1 / 10 项任务")).to_be_visible()
        click("复习日历", page.get_by_role("navigation"))
        expect(page.get_by_text("计划截止日")).to_be_visible()
        shot("calendar")
        page.keyboard.press("Control+k")
        search = dialog("全局搜索")
        search.get_by_role("searchbox").fill("日常安排")
        search.get_by_role("button", name="日常安排").click()
        details = dialog("资料详情")
        expect(details).to_contain_text("待归类")
        click("调整归类", details)
        details.locator("select").select_option(index=2)
        click("保存归类", details)
        expect(details).not_to_be_visible()
        page.keyboard.press("Escape")
        click("资料库", page.get_by_role("navigation"))
        expect(page.get_by_text("全部资料 3", exact=True)).to_be_visible()
        expect(page.get_by_text("待归类 0", exact=True)).to_be_visible()
        shot("library")
        page.get_by_role("searchbox", name="搜索文件名或正文").fill("数学期望")
        expect(page.locator(".file-row")).to_have_count(1)
        page.locator(".file-row").click()
        expect(dialog("资料详情").locator("mark")).to_have_text("数学期望")
        shot("content-search")
        click("完成", dialog("资料详情"))
        page.reload()
        click("AI 设置")
        expect(dialog("AI 设置").locator("#secret-key")).to_have_value("")
        page.keyboard.press("Escape")
        second_tab = page.context.new_page()
        second_tab.goto(base)
        expect(second_tab.get_by_role("button", name="打开计划 数学期末冲刺")).to_be_visible()
        page.get_by_role("button", name="我的账号").click()
        click("退出登录", dialog("我的账号"))
        expect(page.get_by_text("体验空间", exact=True)).to_be_visible()
        expect(page.get_by_text("数学期末冲刺")).to_have_count(0)
        expect(second_tab.get_by_text("体验空间", exact=True)).to_be_visible()
        expect(second_tab.get_by_text("数学期末冲刺")).to_have_count(0)
        page.get_by_role("button", name="体验空间").click()
        click("已有账号？登录")
        login = dialog("登录 Studyroom")
        login.get_by_label("用户名").fill("陈同学")
        login.locator('input[type="password"]').fill("example-pass")
        click("登录", login)
        expect(button("打开计划 数学期末冲刺")).to_be_visible()
        expect(second_tab.get_by_role("button", name="打开计划 数学期末冲刺")).to_be_visible()
        second_tab.close()
        page.set_viewport_size({"width": 390, "height": 844})
        shot("mobile")
        click("打开菜单")
        click("复习日历", page.get_by_role("navigation"))
        expect(page.get_by_text("计划截止日")).to_be_visible()
        shot("mobile-calendar")
        click("上传资料")
        click("粘贴文字", dialog("上传资料"))
        page.locator("textarea").fill("矩阵的行列式和特征向量")
        click("保存并归类")
        expect(dialog("上传资料")).to_contain_text("线性代数")
        shot("mobile-upload")
        click("完成", dialog("上传资料"))
        click("打开菜单")
        click("复习计划", page.get_by_role("navigation"))
        click("新建计划")
        dialog("新建复习计划")
        shot("mobile-create")
        click("取消", dialog("新建复习计划"))
        click("打开计划 数学期末冲刺")
        click("编辑计划")
        edit = dialog("编辑复习计划")
        edit.get_by_placeholder("例如 大二上学期期末复习").fill("考前两周")
        click("保存修改", edit)
        expect(page.get_by_text("考前两周", exact=True).last).to_be_visible()
        click("编辑计划")
        click("删除计划", dialog("编辑复习计划"))
        click("确认删除", dialog("删除复习计划"))
        expect(page.get_by_text("创建第一份复习计划")).to_be_visible()
        click("打开菜单")
        page.get_by_role("navigation").get_by_role("button", name="资料库").click()
        expect(page.get_by_text("待归类 4", exact=True)).to_be_visible()
        page.locator(".file-row").first.click()
        click("删除", dialog("资料详情"))
        click("确认删除", dialog("资料详情"))
        expect(page.get_by_text("待归类 3", exact=True)).to_be_visible()
        assert not errors, errors
        print("Desktop and mobile journeys passed. Model requests:", len(captured))
    except Exception:
        print("Page state:", page.locator("body").inner_text()[-1900:])
        print("Browser errors:", errors)
        shot("failure")
        raise
    finally:
        context.close()


if __name__ == "__main__":
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)
    with local_services() as (base, _), sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=os.getenv("PW_CHROMIUM"))
        personal_journey(browser, base)
        journey(browser, base)
        browser.close()
