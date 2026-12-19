"""Preview and atomically apply a shared daily budget for personal study plans."""

import hashlib
import json
from collections import Counter, defaultdict, deque
from datetime import date, timedelta
from threading import Lock
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from . import library, planner
from .accounts import current_user
from .db import connect, daily_limit, rows, today, uid

router = APIRouter(prefix="/api")
User = Annotated[str, Depends(current_user)]
Minutes = Annotated[int, Field(strict=True, ge=15, le=480)]
_preview_lock = Lock()
STALE = "计划、资料、日期或进度已变化，请重新预览全科日程"


class Preview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    daily_minutes: Minutes
    plan_ids: list[str] | None = Field(default=None, min_length=1)


class Apply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    draft_id: str = Field(min_length=1, max_length=64)


class Release(BaseModel):
    model_config = ConfigDict(extra="forbid")
    daily_minutes: Minutes
    confirm: Literal["解除上限"]


def _snapshot(db, user):
    # Include unselected plans too. Their sessions consume the same budget.
    return {
        "today": today().isoformat(),
        "limit": daily_limit(db, user),
        "plans": rows(
            db,
            """SELECT id,title,deadline,daily_minutes,source,changed FROM workspace_plans
               WHERE user_id=? AND sample=0 ORDER BY deadline,seq""",
            user,
        ),
        "subjects": rows(
            db,
            """SELECT s.id,s.name,s.plan_id FROM subjects s JOIN workspace_plans p ON p.id=s.plan_id
               WHERE p.user_id=? AND p.sample=0 ORDER BY s.rowid""",
            user,
        ),
        "files": rows(
            db,
            """SELECT m.id,m.name,m.digest,m.subject_id,s.plan_id,s.name AS course
               FROM workspace_materials m JOIN subjects s ON s.id=m.subject_id
               JOIN workspace_plans p ON p.id=s.plan_id
               WHERE m.user_id=? AND p.user_id=? AND p.sample=0 AND m.sample=0 ORDER BY m.seq""",
            user,
            user,
        ),
        "tasks": rows(
            db,
            """SELECT t.id,t.plan_id,t.subject_id,t.material_id,t.day,t.title,t.minutes,t.done
               FROM workspace_tasks t JOIN workspace_plans p ON p.id=t.plan_id
               WHERE t.user_id=? AND p.sample=0 ORDER BY t.day,t.seq""",
            user,
        ),
    }


def _fingerprint(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def _selection(data, requested):
    personal = {p["id"] for p in data["plans"]}
    plans = {p["id"]: p for p in data["plans"] if p["deadline"] >= data["today"]}
    if requested is not None:
        ids = set(requested)
        if len(ids) != len(requested):
            raise HTTPException(422, "请勿重复选择计划")
        if ids - personal:
            raise HTTPException(404, "找不到所选个人计划")
        if ids - plans.keys():
            raise HTTPException(422, "所选计划已截止，请先调整截止日期")
        plans = {pid: p for pid, p in plans.items() if pid in ids}
    if not plans:
        raise HTTPException(422, "请先创建或选择尚未截止的个人计划")
    return plans


def _uncovered(db, user, data, plans):
    """Extract one file at a time. Existing activities and completed topics stay intact."""
    known = defaultdict(set)
    covered_subjects = set()
    for t in data["tasks"]:
        known[t["subject_id"], t["material_id"]].add(t["title"].partition(" · ")[-1])
        covered_subjects.add(t["subject_id"])
    units = defaultdict(list)
    generic = []
    for f in data["files"]:
        pid = f["plan_id"]
        if pid not in plans:
            continue
        covered_subjects.add(f["subject_id"])
        body = db.execute(
            "SELECT body FROM workspace_materials WHERE id=? AND user_id=? AND sample=0",
            (f["id"], user),
        ).fetchone()[0]
        topics = known[f["subject_id"], f["id"]]
        chapters = list(planner._local_units({**f, "body": body}))
        # AI topics can use entirely different names. Don't duplicate such a file,
        # but keep filling partially scheduled local chapters on a mixed plan.
        if plans[pid]["source"] == "ai" and topics and topics.isdisjoint(u.topic for u in chapters):
            continue
        units[pid].extend(u for u in chapters if u.topic not in topics)
    for sub in data["subjects"]:
        if sub["plan_id"] in plans and sub["id"] not in covered_subjects:
            generic.append(sub["name"])
            units[sub["plan_id"]].append(
                planner.Unit(
                    sub["id"],
                    None,
                    sub["name"],
                    "对照课程大纲，整理三个重点并标出一个疑问。",
                    "选两道典型题闭卷作答，核对答案并记录易错点。",
                )
            )
    for pid, group in units.items():
        units[pid] = planner._interleave(planner._interleave(group, "material_id"))
    return units, generic


def _slots(minutes, minimum):
    # A day with just 10–14 minutes left can still hold one short session.
    return max(minutes // minimum, int(minutes >= 10))


class Calendar:
    """Reserve short sessions first. Leave enough room to cover the other subjects."""

    def __init__(self, data, plans, limit):
        self.plans = plans
        self.limit = limit
        self.done = Counter()
        self.fixed = Counter()
        self.spent = Counter()
        for task in data["tasks"]:
            day, pid = task["day"], task["plan_id"]
            if day < data["today"]:
                continue
            if task["done"]:
                self.done[day] += task["minutes"]
                self.spent[pid, day] += task["minutes"]
            elif pid not in plans:
                self.fixed[day] += task["minutes"]
        for day, used in sorted((self.done + self.fixed).items()):
            if used > limit:
                raise HTTPException(
                    422,
                    f"{day} 已完成 {self.done[day]} 分钟、未选计划占用 {self.fixed[day]} 分钟，"
                    f"超出总上限 {used - limit} 分钟。请提高上限或将占用时间的计划纳入统筹。",
                )
        for (pid, day), spent in self.spent.items():
            if pid in plans and spent > plans[pid]["daily_minutes"]:
                raise HTTPException(
                    422,
                    f"「{plans[pid]['title']}」在 {day} 已完成 {spent} 分钟，"
                    f"超过该计划当前的每日上限 {plans[pid]['daily_minutes']} 分钟。"
                    "请取消选择该计划或调整单科上限，打卡记录会保留。",
                )
        start = date.fromisoformat(data["today"])
        self.days = {}
        for pid, plan in plans.items():
            n = (date.fromisoformat(plan["deadline"]) - start).days + 1
            self.days[pid] = [(start + timedelta(days=i)).isoformat() for i in range(n)]
        self.booked = defaultdict(Counter)
        self.total = Counter()
        self.full = set()

    def free(self, day):
        return self.limit - self.done[day] - self.fixed[day]

    def room(self, pid, day):
        return self.plans[pid]["daily_minutes"] - self.spent[pid, day]

    def reserve(self, pid, preferred, minimum=15):
        # In the usual case, keep the requested day. When it is full, try to move
        # a more flexible plan to another day before declaring a shortfall.
        if (pid, minimum) in self.full:
            return False
        queue = deque([pid])
        previous = {pid: None}
        visited = set()
        while queue:
            current = queue.popleft()
            days = self.days[current]
            if current == pid and preferred in days:
                days = [preferred, *days]
            for day in days:
                if day in visited or self.booked[day][current] >= _slots(
                    self.room(current, day), minimum
                ):
                    continue
                visited.add(day)
                if self.total[day] < _slots(self.free(day), minimum):
                    self.total[day] += 1
                    while True:
                        self.booked[day][current] += 1
                        if current == pid:
                            return True
                        replaced = current
                        current, day = previous[current]
                        self.booked[day][replaced] -= 1
                for other, count in self.booked[day].items():
                    if count and other not in previous:
                        previous[other] = current, day
                        queue.append(other)
        self.full.add((pid, minimum))
        return False

    def keep(self, pid, preferred):
        # Existing tasks can be shorter than a normal 15-minute chapter. Try the
        # local planner's absolute minimum only if no ordinary placement worked.
        return self.reserve(pid, preferred) or self.reserve(pid, preferred, minimum=10)


def _new_task(pid, unit, review=False, final=False):
    verb, detail = planner._activity(unit, int(review), 0, final)
    return {
        "id": uid(),
        "plan_id": pid,
        "subject_id": unit.subject_id,
        "material_id": unit.material_id,
        "title": f"{verb} · {unit.topic}",
        "detail": detail,
        "done": 0,
        "review": review,
    }


def _spread(calendar, tasks, today):
    """Try to keep the original durations by moving flexible work off crowded days."""
    load, by_plan = Counter(), Counter()

    def target(task):
        # Reserve a minimum for a new topic before expanding its estimate.
        cap = calendar.plans[task["plan_id"]]["daily_minutes"]
        return min(task.get("previous_minutes", 15), cap, calendar.limit)

    def allocate(task, sign):
        amount = sign * target(task)
        load[task["day"]] += amount
        by_plan[task["plan_id"], task["day"]] += amount

    def spare(pid, day):
        return min(calendar.free(day) - load[day], calendar.room(pid, day) - by_plan[pid, day])

    for task in tasks:
        allocate(task, 1)

    def flexibility(t):
        return (
            "previous_day" not in t,
            t.get("previous_day", today) >= today,
            calendar.plans[t["plan_id"]]["deadline"],
        )

    for task in sorted(reversed(tasks), key=flexibility, reverse=True):
        pid, day = task["plan_id"], task["day"]
        if spare(pid, day) >= 0:
            continue
        wanted = target(task)
        for other in calendar.days[pid]:
            if spare(pid, other) >= wanted:
                allocate(task, -1)
                task["day"] = other
                allocate(task, 1)
                break


def _allocate(calendar, data, units):
    start = data["today"]
    jobs = defaultdict(list)
    overdue = defaultdict(list)
    for task in data["tasks"]:
        pid = task["plan_id"]
        if task["done"] or pid not in calendar.plans:
            continue
        old = {**task, "previous_day": task["day"], "previous_minutes": task["minutes"]}
        if task["day"] < start:
            overdue[pid].append(old)
        elif calendar.keep(pid, task["day"]):
            jobs[pid].append((task["day"], old))
        else:
            raise HTTPException(
                422,
                f"即使缩短时长，也排不下「{calendar.plans[pid]['title']}」等计划的已有任务。"
                "原日程未变，请提高每日总上限或调整计划。",
            )

    # Old future sessions are now protected. Give each plan one turn per round at
    # equal deadlines, first for missed sessions, then for previously unseen units.
    requests = []
    for pid, plan in calendar.plans.items():
        for rank, group in enumerate((overdue[pid], units[pid])):
            for i, item in enumerate(group):
                requests.append((plan["deadline"], rank, i, pid, item))
    omitted, fresh = [], []
    for _, rank, i, pid, item in sorted(requests, key=lambda request: request[:3]):
        days = calendar.days[pid]
        preferred = days[i * len(days) // len(units[pid])] if rank else start
        reserve = calendar.reserve if rank else calendar.keep
        if not reserve(pid, preferred):
            omitted.append(
                {
                    "plan_id": pid,
                    "subject_id": item.subject_id if rank else item["subject_id"],
                    "title": item.topic if rank else item["title"],
                    "day": None if rank else item["day"],
                    "minutes": 15 if rank else item["minutes"],
                }
            )
            continue
        if rank:
            task = _new_task(pid, item)
            fresh.append((task, item))
        else:
            task = item
        jobs[pid].append((task.get("previous_day", preferred), task))

    tasks = []
    for pid, entries in jobs.items():
        days = [d for d in calendar.days[pid] for _ in range(calendar.booked[d][pid])]
        for day, (_, job) in zip(days, sorted(entries, key=lambda x: x[0]), strict=True):
            job["day"] = day
            tasks.append(job)
    _spread(calendar, tasks, start)
    _distribute_minutes(calendar, tasks, fresh)
    return sorted(tasks, key=lambda t: t["day"]), omitted


def _distribute_minutes(calendar, tasks, fresh):
    used, per_plan = Counter(), Counter()
    daily_count = Counter(t["day"] for t in tasks)
    plan_count = Counter((t["plan_id"], t["day"]) for t in tasks)
    for job in tasks:
        pid, day = job["plan_id"], job["day"]
        minutes = min(
            15,
            job.get("previous_minutes", 45),
            calendar.free(day) // daily_count[day],
            calendar.room(pid, day) // plan_count[pid, day],
        )
        job["minutes"] = minutes
        used[day] += minutes
        per_plan[pid, day] += minutes

    def spare(pid, day):
        return min(calendar.free(day) - used[day], calendar.room(pid, day) - per_plan[pid, day])

    # Restore prior estimates first, then share any spare minutes among new topics.
    ordered = sorted(tasks, key=lambda t: calendar.plans[t["plan_id"]]["deadline"])
    for existing in (True, False):
        expanding = [t for t in ordered if ("previous_day" in t) == existing]
        while expanding:
            again = []
            for task in expanding:
                pid, day = task["plan_id"], task["day"]
                delta = task.get("previous_minutes", 45) - task["minutes"]
                amount = min(5, spare(pid, day), delta)
                if amount > 0:
                    task["minutes"] += amount
                    used[day] += amount
                    per_plan[pid, day] += amount
                    if amount < delta:
                        again.append(task)
            expanding = again

    # One optional later exercise per new topic, only after the required work.
    for task, unit in fresh:
        pid = task["plan_id"]
        for day in reversed(calendar.days[pid]):
            if day <= task["day"]:
                break
            minutes = min(30, spare(pid, day))
            if minutes >= 15:
                final = day == calendar.plans[pid]["deadline"]
                review = _new_task(pid, unit, review=True, final=final)
                tasks.append({**review, "day": day, "minutes": minutes})
                used[day] += minutes
                per_plan[pid, day] += minutes
                break


def _preview(data, plans, units, generic, limit):
    calendar = Calendar(data, plans, limit)
    tasks, omitted = _allocate(calendar, data, units)
    days = defaultdict(int)
    summaries = {
        pid: {
            "id": pid,
            "title": p["title"],
            "deadline": p["deadline"],
            "daily_minutes": p["daily_minutes"],
            "minutes": 0,
            "moved": 0,
            "recovered": 0,
            "shortened_minutes": 0,
            "covered": 0,
            "required": 0,
            "reviews": 0,
        }
        for pid, p in plans.items()
    }
    for task in tasks:
        info = summaries[task["plan_id"]]
        info["minutes"] += task["minutes"]
        days[task["day"]] += task["minutes"]
        if task.get("review"):
            info["reviews"] += 1
        else:
            info["required"] += 1
            info["covered"] += 1
        if "previous_day" in task:
            info["moved"] += task["day"] != task["previous_day"]
            info["recovered"] += task["previous_day"] < data["today"]
            info["shortened_minutes"] += task["previous_minutes"] - task["minutes"]
    for item in omitted:
        summaries[item["plan_id"]]["required"] += 1

    warnings = []
    shortened = sum(p["shortened_minutes"] for p in summaries.values())
    if shortened:
        warnings.append(
            f"为保留原任务，未完成任务合计缩短 {shortened} 分钟。可展开日期查看改动，"
            "或返回提高总上限。"
        )
    if generic:
        warnings.append("、".join(generic) + " 暂无对应资料，使用通用复习任务。")
    if any(plan["source"] == "ai" for plan in plans.values()):
        warnings.append(
            "保留已有 AI 任务。若某份资料的任务标题与章节都对不上，"
            "本次不会重复生成该资料的章节任务。"
        )
    if omitted:
        warnings.append(
            f"时间不足，{len(omitted)} 项未排入。漏学任务保留在原日期，未排入的新章节不会创建任务。"
            "可提高总上限，或调整单科时长与截止日期后再排。"
        )
    if not tasks:
        warnings.append("本次没有可安排的任务。采用后仅保存每日总上限。")
    return {
        "today": data["today"],
        "daily_minutes": limit,
        "plans": list(summaries.values()),
        "tasks": tasks,
        "omitted": omitted,
        "warnings": warnings,
        "days": [
            {
                "day": day,
                "done": calendar.done[day],
                "reserved": calendar.fixed[day],
                "minutes": days[day],
                "total": days[day] + calendar.done[day] + calendar.fixed[day],
            }
            for day in sorted(days.keys() | calendar.fixed.keys() | calendar.done.keys())
        ],
    }


def _payload(draft):
    # Only changes and newly generated tasks are needed when applying a draft.
    updates = []
    additions = []
    for task in draft["tasks"]:
        if "previous_day" not in task:
            additions.append(task)
        elif task["day"] != task["previous_day"] or task["minutes"] != task["previous_minutes"]:
            updates.append((task["day"], task["minutes"], task["id"], task["plan_id"]))
    return json.dumps(
        {"daily_minutes": draft["daily_minutes"], "updates": updates, "additions": additions},
        ensure_ascii=False,
    )


@router.post("/balance/preview")
def preview(request: Request, user: User, form: Preview):
    path = request.app.state.db
    hosted = request.app.state.hosted
    if hosted and not _preview_lock.acquire(blocking=False):
        raise HTTPException(429, "正在生成其他统筹预览，请稍后重试")
    try:
        with connect(path) as db:
            data = _snapshot(db, user)
            fingerprint = _fingerprint(data)
            plans = _selection(data, form.plan_ids)
            units, generic = _uncovered(db, user, data, plans)
        draft = _preview(data, plans, units, generic, form.daily_minutes)
        draft_id = uid()
        payload = _payload(draft)
        # The day view needs titles and durations only. Exercise instructions
        # remain on the server until the user adopts the schedule.
        for task in draft["tasks"]:
            task.pop("detail", None)
        with connect(path, write=True) as db:
            if _fingerprint(_snapshot(db, user)) != fingerprint:
                raise HTTPException(409, STALE)
            db.execute(
                """INSERT OR REPLACE INTO balance_drafts(id,user_id,fingerprint,payload)
                   VALUES (?,?,?,?)""",
                (draft_id, user, fingerprint, payload),
            )
        return {"id": draft_id, **draft}
    finally:
        if hosted:
            _preview_lock.release()


@router.post("/balance/apply")
def apply(request: Request, user: User, form: Apply):
    with connect(request.app.state.db, write=True) as db:
        row = db.execute(
            "SELECT fingerprint,payload FROM balance_drafts WHERE id=? AND user_id=?",
            (form.draft_id, user),
        ).fetchone()
        if not row or row["fingerprint"] != _fingerprint(_snapshot(db, user)):
            raise HTTPException(409, STALE)
        payload = json.loads(row["payload"])
        updated = db.executemany(
            """UPDATE tasks SET day=?,minutes=? WHERE id=? AND plan_id=? AND done=0
               AND plan_id IN (SELECT id FROM workspace_plans WHERE user_id=? AND sample=0)""",
            ((*update, user) for update in payload["updates"]),
        )
        if updated.rowcount != len(payload["updates"]):
            raise HTTPException(409, STALE)
        fresh = payload["additions"]
        library.add_tasks(db, fresh)
        db.executemany(
            """UPDATE plans SET source=COALESCE(source,'local'),changed=0
               WHERE id=? AND user_id=? AND sample=0""",
            [(pid, user) for pid in {t["plan_id"] for t in fresh}],
        )
        db.execute(
            """INSERT INTO study_limits(user_id,daily_minutes) VALUES(?,?)
               ON CONFLICT(user_id) DO UPDATE SET daily_minutes=excluded.daily_minutes""",
            (user, payload["daily_minutes"]),
        )
        db.execute("DELETE FROM balance_drafts WHERE user_id=?", (user,))
    return {"ok": True, "daily_limit": payload["daily_minutes"]}


@router.post("/balance/clear")
def clear(request: Request, user: User, form: Release):
    with connect(request.app.state.db, write=True) as db:
        result = db.execute(
            "DELETE FROM study_limits WHERE user_id=? AND daily_minutes=?",
            (user, form.daily_minutes),
        )
        if not result.rowcount:
            raise HTTPException(409, "每日总上限已改变，请刷新后重试")
        db.execute("DELETE FROM balance_drafts WHERE user_id=?", (user,))
    return {"ok": True, "daily_limit": None}
