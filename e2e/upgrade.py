# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.50,<2"]
# ///
"""A student journey across all five upgrades. Only a temporary DB and a loopback model."""

import os
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta, timezone

from playwright.sync_api import expect, sync_playwright
from smoke import KEY, SCREENSHOTS, captured, local_services


def lecture(context):
    """Two pages with the same search term, rendered locally with Chinese fonts."""
    source = context.new_page()
    source.set_content(
        """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
        <style>body{font:20px/1.8 sans-serif;margin:55px;color:#182342}
        section{break-before:page}h1{font-size:32px;color:#304dd0}</style>
        <h1>第一章 树的结构</h1><p>二叉树是每个节点最多有两个子节点的树。</p>
        <p>先序遍历的访问次序是根节点、左子树、右子树。</p>
        <section><h1>第二章 遍历顺序</h1><p>二叉树的遍历有不同的次序。</p>
        <p>中序遍历先访问左子树，然后访问根节点，最后访问右子树。</p></section></html>"""
    )
    data = source.pdf(format="A4", print_background=True)
    source.close()
    # Exceed PDF.js' two-chunk threshold without changing either page. The
    # existing object offsets remain valid when comments precede the xref table.
    trailer = re.search(rb"startxref\s+(\d+)\s+%%EOF", data)
    assert trailer
    table = int(trailer[1])
    assert data[table:].startswith(b"xref")
    comments = (b"%" + b" " * 126 + b"\n") * 8192
    return (
        data[:table]
        + comments
        + data[table : trailer.start(1)]
        + str(table + len(comments)).encode()
        + data[trailer.end(1) :]
    )


def journey(browser, base, database):
    ctx = browser.new_context(
        locale="zh-CN", timezone_id="Asia/Shanghai", viewport={"width": 1360, "height": 910}
    )
    pdf = lecture(ctx)
    page = ctx.new_page()
    page.set_default_timeout(10000)
    errors, requests, ranges = [], [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda req: requests.append(req.url))
    page.on(
        "response",
        lambda r: ranges.append(r.headers.get("content-range")) if r.status == 206 else None,
    )
    page.on(
        "response",
        lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None,
    )

    def click(name, parent=None):
        (parent or page).get_by_role("button", name=name, exact=True).click()

    def dialog(title):
        panel = page.get_by_role("dialog", name=title, exact=True)
        expect(panel).to_be_visible()
        return panel

    def nav(name):
        if page.get_by_role("button", name="打开菜单").is_visible():
            click("打开菜单")
        page.get_by_role("navigation").get_by_role("button", name=name).click()

    def shot(label, width=1360):
        page.set_viewport_size({"width": width, "height": 870})
        if label.startswith("pdf"):
            # Let the responsive PDF canvas finish rendering at the new width.
            page.wait_for_function("""() => {
                const pane = document.querySelector('.pdf-sheet[aria-busy="false"]')
                const sheet = pane?.querySelector('canvas:not([hidden])')
                return sheet && sheet.clientWidth > 0 && sheet.clientWidth <= pane.clientWidth
            }""")
            assert reader.locator(".pdf-sheet").evaluate("el => el.scrollWidth <= el.clientWidth")
        page.screenshot(path=SCREENSHOTS / f"upgrade-{label}.png", animations="disabled")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), label
        bad = page.locator("dialog[open] .modal-body").evaluate_all(
            "nodes => nodes.filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>n.className)"
        )
        assert not bad, (label, bad)

    def leave():
        page.keyboard.press("Escape")

    try:
        page.goto(base)
        click("高等数学")
        click("数据结构")
        click("7 天后")
        click("创建计划")
        expect(page.locator(".plan-card")).to_have_count(2)
        click("上传资料")
        upload = dialog("上传资料")
        upload.locator('input[type="file"]').set_input_files(
            [
                {"name": "数据结构讲义.pdf", "mimeType": "application/pdf", "buffer": pdf},
                {"name": "补充一.txt", "mimeType": "text/plain", "buffer": "极限与积分。".encode()},
                {
                    "name": "补充二.txt",
                    "mimeType": "text/plain",
                    "buffer": "微积分与导数。".encode(),
                },
            ]
        )
        click("查看资料库", upload)
        expect(page.locator(".file-row")).to_have_count(3)
        search = page.get_by_role("searchbox", name="搜索文件名或正文")
        search.fill("积分")
        expect(page.locator(".file-row")).to_have_count(2)
        click("批量归类")
        click("全选当前结果")
        click("调整归类")
        batch = dialog("批量归类")
        batch.get_by_label("目标计划与科目").select_option(label="高等数学 / 高等数学")
        shot("batch", 390)
        click("确认归类", batch)
        expect(batch).not_to_be_visible()
        search.fill("二叉树")
        expect(page.locator(".file-row")).to_have_count(1)
        page.locator(".file-row").click()
        file = dialog("资料详情")
        expect(file.locator("mark")).to_have_text("二叉树")
        click("下一处", file)
        expect(file.locator(".material-location")).to_contain_text("第 2 页")
        shot("source-mobile", 320)
        shot("source")
        assert not any("pdf.worker" in url for url in requests)
        click("看原件", file)
        reader = dialog("PDF 原件")
        expect(reader.get_by_label("PDF 第 2 页")).to_be_visible()
        assert any("pdf.worker" in url for url in requests)
        assert ranges and all(v and v.endswith("/" + str(len(pdf))) for v in ranges)
        shot("pdf")
        click("上一页", reader)
        expect(reader.get_by_label("PDF 第 1 页")).to_be_visible()
        click("放大", reader)
        expect(reader.get_by_label("适合宽度")).to_contain_text("125%")
        page.wait_for_function("""() => {
            const pane = document.querySelector('.pdf-sheet[aria-busy="false"]')
            return pane && pane.scrollWidth > pane.clientWidth
        }""")
        click("适合宽度", reader)
        expect(reader.get_by_label("适合宽度")).to_contain_text("100%")
        shot("pdf-mobile", 320)
        leave()
        # Store a short repeated quote, then verify the source jump after a reload.
        click("记错题", file)
        editor = dialog("添加错题")
        editor.get_by_placeholder("写下要重新解答的问题").fill("第二页讲到的树是哪一种？")
        editor.get_by_placeholder("写下正确答案或关键解题步骤").fill("二叉树")
        click("保存错题", editor)
        expect(editor).not_to_be_visible()
        click("问答与出题", file)
        tutor = dialog("资料助教")
        tutor.locator("textarea").first.fill("中序遍历")
        click("查找原文", tutor)
        expect(tutor.locator("blockquote").first).to_contain_text("先访问左子树")
        tutor.locator(".tutor-source").first.click()
        cited = page.locator("dialog[open]").last
        expect(cited.locator("mark")).to_contain_text("中序遍历")
        expect(cited.locator(".material-location")).to_contain_text("第 2 页")
        leave()
        click("讲解", tutor)
        click("查看导读", tutor)
        expect(tutor).to_contain_text("阅读提示")
        click("出题", tutor)
        click("生成自测题", tutor)
        tutor.get_by_label("第 1 题作答").fill("先访问根节点")
        first = tutor.locator(".tutor-item").first
        expect(first.locator("blockquote")).to_have_count(0)
        click("查看答案", first)
        shot("quiz", 390)
        click("加入错题本", first)
        editor = dialog("添加错题")
        expect(editor.get_by_placeholder("写下要重新解答的问题")).to_have_value(
            re.compile("补全原句")
        )
        editor.get_by_placeholder("例如，审题时漏看了定义域").fill("混淆了先序与中序")
        click("保存错题", editor)
        expect(editor).not_to_be_visible()
        # Opt in after a local preview. No real credentials or external model calls.
        click("问答", tutor)
        tutor.get_by_label("使用 AI").check()
        click("预览发送内容", tutor)
        expect(tutor).to_contain_text("确认发送内容")
        click("设置 AI 服务", tutor)
        settings = dialog("AI 设置")
        settings.get_by_role("combobox").select_option("custom")
        settings.locator("#secret-key").fill(KEY)
        click("应用设置", settings)
        assert not captured
        click("确认并发送给 AI", tutor)
        expect(tutor).to_contain_text("AI 问答")
        assert len(captured) == 1 and "sources" in captured[0]
        assert "补充" not in str(captured) and KEY not in str(captured)
        shot("tutor")
        click("完成", tutor)
        leave()
        nav("错题本")
        expect(page.locator(".review-row")).to_have_count(2)
        shot("reviews")
        shot("reviews-mobile", 320)
        # Simulate an older workspace. Its quote and original survived the upgrade,
        # but the earlier importer never recorded page numbers.
        with closing(sqlite3.connect(database)) as db, db:
            assert db.execute("DELETE FROM material_locations").rowcount == 2
        page.reload()
        page.get_by_text("第二页讲到的树是哪一种？", exact=True).click()
        test = dialog("错题自测")
        test.locator("textarea").fill("二叉树")
        click("查看答案", test)
        test.locator(".review-source").click()
        back = dialog("资料详情")
        expect(back.locator("mark")).to_have_text("二叉树")
        expect(back.locator(".material-location")).to_contain_text("正文第")
        click("补齐页码", back)
        expect(back.locator(".material-location")).to_contain_text("第 2 页")
        expect(back.get_by_role("button", name="补齐页码")).to_have_count(0)
        click("看原件", back)
        expect(dialog("PDF 原件").get_by_label("PDF 第 2 页")).to_be_visible()
        leave()
        leave()
        shot("grade", 320)
        test.get_by_role("button", name=re.compile("良好")).click()
        expect(test).to_contain_text("下次复习")
        click("结束自测", test)
        expect(page.get_by_role("heading", name="已到期 1 题")).to_be_visible()

        nav("复习计划")
        click("全科统筹")
        budget = dialog("全科统筹")
        budget.get_by_role("spinbutton").fill("60")
        shot("configure", 320)
        click("生成预览", budget)
        preview = dialog("全科统筹预览")
        expect(preview).to_contain_text("数据结构")
        expect(preview).to_contain_text("高等数学")
        bars = preview.get_by_role("progressbar")
        assert bars.count() > 0
        assert bars.evaluate_all("els=>els.every(el=>el.max===60 && +el.getAttribute('value')<=60)")
        shot("schedule-mobile", 390)
        shot("schedule")
        click("采用日程", preview)
        expect(preview).not_to_be_visible()
        nav("复习总览")
        expect(page.locator(".study-actions")).to_contain_text("/ 60 分钟")
        expect(page.locator(".toast")).not_to_be_visible()
        shot("home")
        shot("home-mobile", 390)
        click("开始复习")
        task = dialog("复习任务")
        click("开始计时", task)
        leave()
        nav("复习日历")
        expect(page.locator(".study-focus-bar")).to_contain_text("专注中")
        page.reload()
        page.locator(".study-focus-bar").click()
        task = dialog("复习任务")
        click("暂停", task)
        expect(task.get_by_role("button", name="继续")).to_be_visible()
        click("重置计时", task)
        leave()
        expect(page.locator(".study-focus-bar")).to_have_count(0)
        shot("calendar-mobile", 320)
        shot("calendar")
        page.get_by_role("button", name="调整日期").first.click()
        move = dialog("调整日期")
        tomorrow = datetime.now(timezone(timedelta(hours=8))).date() + timedelta(days=1)
        move.get_by_label("新日期").fill(tomorrow.isoformat())
        click("保存日期", move)
        expect(move).not_to_be_visible()
        with page.expect_download() as download:
            click("导出日历 .ics")
        ics = download.value.path().read_text("utf-8")
        assert "BEGIN:VEVENT" in ics and "DTSTART;VALUE=DATE:" + tomorrow.strftime("%Y%m%d") in ics
        assert "先访问左子树" not in ics and KEY not in ics
        # Shorten just the next reminder in the disposable DB, then stay on the calendar.
        with closing(sqlite3.connect(database)) as db, db:
            soon = datetime.now(UTC) + timedelta(seconds=3)
            assert (
                db.execute(
                    "UPDATE review_cards SET due_at=? WHERE version=2", (soon.isoformat(),)
                ).rowcount
                == 1
            )
        page.reload()
        count = page.locator('nav [title="到期错题"]')
        expect(count).to_have_text("1")
        expect(count).to_have_text("2", timeout=7500)
        click("提醒")
        expect(page.locator("dialog[open]")).to_contain_text("2 道错题到期")
        leave()

        damaged = b"%PDF-1.7\ntruncated document"
        click("上传资料")
        upload = dialog("上传资料")
        upload.locator('input[type="file"]').set_input_files(
            {"name": "损坏样本.pdf", "mimeType": "application/pdf", "buffer": damaged}
        )
        click("查看资料库", upload)
        page.locator(".file-row").filter(has_text="损坏样本.pdf").click()
        click("看原件", dialog("资料详情"))
        broken = dialog("PDF 原件")
        expect(broken).to_contain_text("无法在浏览器中打开")
        with page.expect_download() as download:
            broken.get_by_role("link", name="下载原件").click()
        assert download.value.path().read_bytes() == damaged
        leave()
        expect(dialog("资料详情")).to_contain_text("损坏样本.pdf")
        assert not errors, errors
        assert not [url for url in requests if url.startswith("http") and not url.startswith(base)]
        print(
            "All five upgrade journeys passed, including local citations and an opt-in mock AI call."
        )
    except Exception:
        print(page.locator("body").inner_text()[-1650:], errors)
        page.screenshot(path=SCREENSHOTS / "upgrade-failure.png", animations="disabled")
        raise
    finally:
        ctx.close()


def calendar_journey(browser, base):
    """Exercise two completely full days and a throttled timer with a virtual clock."""
    ctx = browser.new_context(
        locale="zh-CN", timezone_id="Asia/Shanghai", viewport={"width": 390, "height": 840}
    )
    page = ctx.new_page()
    page.set_default_timeout(10000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def post(route, **data):
        response = ctx.request.post(base + "/api/" + route, headers={"X-Studyroom": "1"}, data=data)
        assert response.ok, (route, response.status)
        return response.json()

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    try:
        today = post("bootstrap")["today"]
        morning = datetime.fromisoformat(today + "T09:00:00+08:00")
        tomorrow = (morning.date() + timedelta(days=1)).isoformat()
        plan = post("plans", subjects=["线性代数"], deadline=tomorrow, daily_minutes=60)
        route = "plans/" + plan["id"]
        draft = post(route + "/preview")
        post(route + "/apply", draft_id=draft["id"])
        before = {t["id"]: t["day"] for t in post("bootstrap")["tasks"]}
        assert sorted(before.values()) == [today, today, tomorrow, tomorrow]
        page.clock.install(time=morning)
        page.goto(base + "/#calendar")
        page.get_by_role("button", name="调整日期").first.click()
        move = page.get_by_role("dialog", name="调整日期")
        expect(move).to_contain_text("直接移入还差 30 分钟")
        expect(move.get_by_role("button", name="保存日期")).to_be_disabled()
        move.get_by_label("交换任务").select_option(index=1)
        page.screenshot(path=SCREENSHOTS / "upgrade-swap-mobile.png", animations="disabled")
        click("确认交换")
        expect(move).not_to_be_visible()
        after = {t["id"]: t["day"] for t in post("bootstrap")["tasks"]}
        assert before.keys() == after.keys() and sum(before[k] != after[k] for k in before) == 2
        assert sorted(after.values()) == sorted(before.values())

        click("打开菜单")
        click("复习总览")
        click("开始复习")
        page.clock.pause_at(morning + timedelta(minutes=5))
        click("开始计时")
        timer = page.get_by_role("timer")
        expect(timer).to_have_text("30:00")
        page.clock.fast_forward(90000)
        expect(timer).to_have_text("28:30")
        click("暂停")
        page.clock.fast_forward(90000)
        expect(timer).to_have_text("28:30")
        click("继续")
        page.keyboard.press("Escape")
        page.clock.fast_forward(1710000)
        bar = page.locator(".study-focus-bar")
        expect(bar).to_contain_text("本轮计时结束")
        assert not any(t["done"] for t in post("bootstrap")["tasks"])
        bar.click()
        click("标记完成")
        expect(bar).to_have_count(0)
        assert sum(t["done"] for t in post("bootstrap")["tasks"]) == 1
        assert not errors, errors
        print("Full-day swap, 90-second clock jump, pause and explicit completion passed.")
    finally:
        ctx.close()


if __name__ == "__main__":
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)
    with local_services() as (base, database), sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=os.getenv("PW_CHROMIUM"))
        journey(browser, base, database)
        calendar_journey(browser, base)
        browser.close()
