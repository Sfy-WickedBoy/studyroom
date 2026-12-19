"""Persistence for student workspaces. Call mutations in a single write transaction."""

import hashlib
import time
from dataclasses import dataclass
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException

from .classify import reclassify
from .db import owned_plan, owned_subjects, rows, today, uid
from .extract import Extraction, extension, extract

COLORS = ("blue", "green", "orange", "violet", "pink", "cyan")


@dataclass
class File:
    name: str
    data: bytes
    text: Extraction


def insert_file(db, user_id, item: File, *, sample=False, subject_id=None, minutes_ago=0):
    digest = hashlib.sha256(item.data).hexdigest()
    existing = db.execute(
        "SELECT id,sample FROM materials WHERE user_id=? AND digest=?", (user_id, digest)
    ).fetchone()
    if existing and existing["sample"] and not sample:
        # A deliberate upload of a demo file belongs to the student. Keep the
        # original demo intact without letting it occupy the user's dedup key.
        db.execute("UPDATE materials SET digest='example:' || id WHERE id=?", (existing["id"],))
    elif existing:
        return {"id": existing["id"], "name": item.name, "duplicate": True}
    file_id = uid()
    db.execute(
        """INSERT INTO materials
           (id,user_id,subject_id,name,size,digest,format,body,status,note,reason,sample,created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            file_id,
            user_id,
            subject_id,
            item.name,
            len(item.data),
            digest,
            extension(item.name),
            item.text.body,
            item.text.status,
            item.text.note,
            "体验空间示例资料" if sample else "",
            sample,
            int(time.time()) - minutes_ago * 60,
        ),
    )
    db.execute("INSERT INTO originals VALUES (?,?)", (file_id, item.data))
    insert_locations(db, file_id, item.text)
    return {"id": file_id, "name": item.name, "duplicate": False}


def insert_locations(db, file_id, text: Extraction):
    if text.locations:
        db.executemany(
            """INSERT INTO material_locations(material_id, start, end, label, page)
               VALUES (?,?,?,?,?)""",
            ((file_id, *span) for span in text.locations),
        )


def insert_plan(db, user_id, title, deadline, daily_minutes, names, color, *, sample=False):
    plan_id = uid()
    db.execute(
        """INSERT INTO plans(id,user_id,title,deadline,daily_minutes,color,sample)
           VALUES (?,?,?,?,?,?,?)""",
        (plan_id, user_id, title, deadline, daily_minutes, color, sample),
    )
    db.executemany(
        "INSERT INTO subjects VALUES (?,?,?)", [(uid(), plan_id, name) for name in names]
    )
    return plan_id


def plan_color(first, offset):
    return COLORS[(COLORS.index(first) + offset) % len(COLORS)]


def split_plan(db, user_id, plan_id):
    """Move subjects in place so file links, manual corrections and task IDs survive."""
    plan = owned_plan(db, user_id, plan_id)
    subjects = owned_subjects(db, user_id, plan_id)
    if plan["sample"] or len(subjects) < 2:
        raise HTTPException(409, "只能拆分包含多个科目的个人计划")
    if db.execute(
        """SELECT 1 FROM tasks t LEFT JOIN subjects s ON s.id=t.subject_id
           WHERE t.plan_id=? AND (s.id IS NULL OR s.plan_id<>?) LIMIT 1""",
        (plan_id, plan_id),
    ).fetchone():
        raise HTTPException(409, "计划含有已移除科目的历史任务，无法自动拆分，原计划已保留")
    db.execute("DELETE FROM drafts WHERE plan_id=?", (plan_id,))
    ids = []
    for i, subject in enumerate(subjects):
        pid = plan_id
        if i:
            pid = insert_plan(
                db,
                user_id,
                subject["name"],
                plan["deadline"],
                plan["daily_minutes"],
                [],
                plan_color(plan["color"], i),
            )
            db.execute("UPDATE subjects SET plan_id=? WHERE id=?", (pid, subject["id"]))
            db.execute(
                "UPDATE tasks SET plan_id=? WHERE plan_id=? AND subject_id=?",
                (pid, plan_id, subject["id"]),
            )
        db.execute(
            """UPDATE plans SET title=?, summary='', source=?, changed=? WHERE id=?""",
            (subject["name"], plan["source"], bool(plan["source"]), pid),
        )
        ids.append(pid)
    return ids


def remove_examples(db, user_id):
    db.execute("DELETE FROM materials WHERE user_id=? AND sample=1", (user_id,))
    db.execute("DELETE FROM plans WHERE user_id=? AND sample=1", (user_id,))
    return rematch(db, user_id)


def detach_legacy_uploads(db):
    """Repair only personal uploads still assigned to a now-hidden demo subject."""
    affected = db.execute(
        """UPDATE materials SET subject_id=NULL, manual=0, reason=''
           WHERE sample=0 AND subject_id IN (
               SELECT s.id FROM subjects s JOIN plans p ON p.id=s.plan_id
               JOIN users u ON u.id=p.user_id WHERE p.sample=1 AND u.password IS NOT NULL
           ) RETURNING user_id"""
    )
    for user_id in {row[0] for row in affected}:
        reclassify(db, user_id)


def rematch(db, user_id):
    # Removing a plan/subject invalidates manual assignments only for that subject.
    db.execute(
        """UPDATE materials SET manual=0 WHERE user_id=? AND subject_id IS NULL
           AND manual=1""",
        (user_id,),
    )
    return reclassify(db, user_id)


def add_tasks(db, tasks):
    db.executemany(
        """INSERT INTO tasks(id,plan_id,subject_id,material_id,day,title,detail,minutes,done)
           VALUES (:id,:plan_id,:subject_id,:material_id,:day,:title,:detail,:minutes,:done)""",
        tasks,
    )


@lru_cache(maxsize=12)
def example_file(name):
    data = (Path(__file__).parent / "examples" / name).read_bytes()
    return File(name, data, extract(name, data))


EXAMPLES = [
    (
        "高等数学",
        "blue",
        6,
        10,
        [
            (
                "高等数学期末复习重点.pdf",
                "复习定积分的计算方法",
                "对照讲义整理换元法和分部积分法，各完成两道例题。",
            ),
            (
                "积分常见题型与解题思路.docx",
                "整理换元积分法错题",
                "重新推导换元步骤，检查定积分上下限是否同步变化。",
            ),
            (
                "微积分基础练习卷.pdf",
                "完成微积分基础练习",
                "限时完成练习卷，标记需要回看教材的题目。",
            ),
        ],
    ),
    (
        "数据结构",
        "green",
        10,
        7,
        [
            (
                "第六章 树与二叉树.pptx",
                "梳理二叉树的三种遍历",
                "画出课件中的二叉树，写下前序、中序和后序遍历的结果。",
            ),
            (
                "排序算法与复杂度.pptx",
                "比较快排和归并排序",
                "手推一轮排序，记录时间复杂度、空间复杂度和稳定性。",
            ),
            (
                "线性表与链表课后习题.docx",
                "练习链表插入与删除",
                "画图说明指针更新顺序，解释为什么要先保存后继。",
            ),
        ],
    ),
    (
        "大学英语",
        "orange",
        14,
        5,
        [
            (
                "大学英语作文模板与范文.docx",
                "练习英语作文段落写作",
                "围绕小组学习的利弊写一段 120 词短文，核对范文的论证结构。",
            ),
            (
                "四级核心词汇表.xlsx",
                "背诵四级核心词汇",
                "遮住中文释义，逐一回忆单词和常见搭配，再核对答案。",
            ),
            (
                "大学英语阅读理解专项.pdf",
                "完成一篇阅读理解",
                "限时阅读文章，完成问题后标出每道题的原文依据。",
            ),
        ],
    ),
]


def seed(db, user_id):
    """Sample plans are fully interactive and private to this guest."""
    now = today()
    refs = {}
    for name, color, days, _past, _ in reversed(EXAMPLES):
        pid = insert_plan(
            db,
            user_id,
            name,
            (now + timedelta(days=days)).isoformat(),
            60 if color == "blue" else 40,
            [name],
            color,
            sample=True,
        )
        sub = rows(db, "SELECT id FROM subjects WHERE plan_id=?", pid)[0]["id"]
        refs[name] = (pid, sub)
        db.execute(
            "UPDATE plans SET source='local', summary=? WHERE id=?",
            ("每天复习一个重点，交替安排知识梳理、专项练习与考前自测。", pid),
        )

    ids = {}
    for i in reversed(range(3)):
        for j in reversed(range(3)):
            name, _, _, _, lessons = EXAMPLES[j]
            filename = lessons[i][0]
            ids[filename] = insert_file(
                db,
                user_id,
                example_file(filename),
                sample=True,
                subject_id=refs[name][1],
                minutes_ago=[12, 45, 125, 240, 360, 550, 1520, 1780, 3000][3 * i + j],
            )["id"]

    tasks = []
    for name, color, days, past, lessons in EXAMPLES:
        pid, sub = refs[name]
        for offset in range(-past, days + 1):
            file, title, detail = lessons[offset % 3]
            tasks.append(
                dict(
                    id=uid(),
                    plan_id=pid,
                    subject_id=sub,
                    material_id=ids[file],
                    title=title,
                    detail=detail,
                    minutes=45 if color == "blue" else 30,
                    day=(now + timedelta(days=offset)).isoformat(),
                    done=int(offset < 0),
                )
            )
    file, title, detail = EXAMPLES[2][-1][1]
    tasks.append(
        dict(
            id=uid(),
            plan_id=refs["大学英语"][0],
            subject_id=refs["大学英语"][1],
            material_id=ids[file],
            title=title,
            detail=detail,
            minutes=10,
            day=now.isoformat(),
            done=1,
        )
    )
    add_tasks(db, tasks)
