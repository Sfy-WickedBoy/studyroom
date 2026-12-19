"""Explainable local matching. Never compare files belonging to different accounts."""

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import PurePath

from .db import owned_subjects, today
from .subjects import COURSES


def normalize(value: str):
    return unicodedata.normalize("NFKC", value).casefold()


def compact(value: str):
    return re.sub(r"[^\w+#]+|_", "", normalize(value))


def _glossary():
    result = []
    for line in COURSES.splitlines():
        names, terms = line.split("|")
        result.append((tuple(names.split()), tuple(terms.split())))
    return result


GLOSSARY = _glossary()
SIMILARITY_CHARS = 20_000

# Avoid treating a single word like "翻译" or "接口" as sufficient evidence.
STRONG_CONCEPTS = set(
    [
        "洛必达",
        "不定积分",
        "定积分",
        "微分方程",
        "偏导数",
        "二重积分",
        "泰勒公式",
        "行列式",
        "特征值",
        "特征向量",
        "线性方程组",
        "随机变量",
        "概率密度",
        "条件概率",
        "正态分布",
        "全概率公式",
        "贝叶斯",
        "二叉树",
        "链表",
        "哈希表",
        "快速排序",
        "归并排序",
        "堆排序",
        "冒泡排序",
        "数据链路层",
        "三次握手",
        "进程调度",
        "页面置换",
        "关系代数",
        "SQL",
        "词法分析",
        "完形填空",
        "大学英语听力",
        "电磁感应",
        "基尔霍夫",
        "唯物辩证法",
        "剩余价值",
        "辛亥革命",
        "鸦片战争",
        "会计分录",
        "资产负债表",
        "需求弹性",
        "置信区间",
        "传递函数",
        "静息电位",
    ]
)
CODE_EXTENSIONS = {
    ".py": "python",
    ".ipynb": "python",
    ".c": "c语言",
    ".cpp": "c++",
    ".hpp": "c++",
    ".java": "java",
    ".sql": "数据库",
}


@lru_cache(maxsize=512)
def course_aliases(name: str):
    key = compact(name)
    base = re.sub(r"(?:上册?|下册?|第?[一二三四]册?|[abi12])+$", "", key)
    for aliases, terms in GLOSSARY:
        if key in map(compact, aliases):
            return [name] + [a for a in aliases if compact(a) != key], terms
    for aliases, terms in GLOSSARY:
        if base and base in map(compact, aliases):
            return [name, *aliases], terms
    return [name], ()


def has(phrase: str, text: str, words: set[str]) -> bool:
    phrase = compact(phrase)
    if not phrase:
        return False
    if re.fullmatch("[a-z0-9+#]+", phrase) and len(phrase) <= 4:
        return phrase in words
    if len(phrase) == 1:
        return False
    return phrase in text


@dataclass(frozen=True)
class Match:
    subject: str | None
    reason: str


class _Example:
    """Keep only the text sample used by similarity across a batch."""

    def __init__(self, name: str, body: str):
        self.name = name
        self.sample = body[:SIMILARITY_CHARS]
        self._tokens = None

    @property
    def tokens(self):
        if self._tokens is None:
            tokens = Counter()
            # Multi-character runs avoid learning from punctuation and generic page numbers.
            for chunk in re.findall(r"[\u3400-\u9fff]{2,}|[a-z]{3,}", normalize(self.sample)):
                if chunk.isascii():
                    if chunk not in {"and", "with", "for", "are", "from", "that", "this", "the"}:
                        tokens[chunk] += 1
                else:
                    for i in range(len(chunk) - 1):
                        part = chunk[i : i + 2]
                        if part not in {
                            "复习",
                            "期末",
                            "考试",
                            "重点",
                            "知识",
                            "资料",
                            "笔记",
                            "讲义",
                            "答案",
                            "练习",
                            "习题",
                            "题目",
                            "选择",
                            "下列",
                            "正确",
                            "什么",
                            "问题",
                            "第一",
                        }:
                            tokens[part] += 1
            self._tokens = {t: 1 + math.log(count) for t, count in tokens.most_common(800)}
            self.sample = ""
        return self._tokens

    def similarity(self, other):
        a, b = self.tokens, other.tokens
        shared = a.keys() & b.keys()
        if len(shared) < 5:
            return 0
        return sum(a[t] * b[t] for t in shared) / math.sqrt(
            sum(v * v for v in a.values()) * sum(v * v for v in b.values())
        )


class Document(_Example):
    def __init__(self, name: str, body: str):
        super().__init__(name, body)
        self.language = CODE_EXTENSIONS.get(PurePath(name).suffix.lower())
        self.title = compact(PurePath(name).stem)
        self.text = compact(body)
        self.title_words = set(re.findall(r"[a-z0-9+#]+", normalize(PurePath(name).stem)))
        self.words = set(re.findall(r"[a-z0-9+#]+", normalize(body)))
        self.content = body

    def score(self, subject: dict):
        aliases, terms = course_aliases(subject["name"])
        score = 0
        reasons = []
        if self.language and self.language in map(compact, aliases):
            score += 6
            reasons.append(f"文件类型为 {PurePath(self.name).suffix} 源文件")
        for index, alias in enumerate(aliases):
            if has(alias, self.title, self.title_words):
                score += 14 if index == 0 else 11
                reasons.append(f"文件名含「{alias}」")
                break
        for index, alias in enumerate(aliases):
            if has(alias, self.text, self.words):
                score += (9 if index == 0 else 7) + min(3, self.text.count(compact(alias)) - 1)
                reasons.append(f"正文含「{alias}」")
                break
        matches = [t for t in terms if has(t, self.title, self.title_words)]
        if matches:
            score += 6 + min(len(matches) - 1, 2) * 2
            reasons.append(f"标题命中「{matches[0]}」")
        hits = [t for t in terms if has(t, self.text, self.words)]
        if hits:
            score += min(len(hits), 5) * 3
            if len(hits) == 1 and (
                hits[0] in STRONG_CONCEPTS or self.text.count(compact(hits[0])) >= 3
            ):
                score += 2
            reasons.append("正文关键词 " + "、".join(hits[:4]))
        if compact(subject["name"]) in ("大学英语", "英语", "英语综合", "english"):
            english = re.findall(r"\b[a-z]{2,}\b", self.content.casefold())
            if (
                len(english) > 45
                and len(set(english)) > 20
                and not re.search(r"[{};=]", self.content)
            ):
                score += 5
                reasons.append("英文长篇阅读")
        # User-defined courses can still match a significant partial name.
        key = compact(subject["name"])
        if not reasons and len(key) >= 4:
            for i in range(len(key) - 2):
                part = key[i : i + 3]
                if part in {
                    "计算机",
                    "大学生",
                    "与应用",
                    "程序设",
                    "序设计",
                    "理论与",
                    "和应用",
                    "与实践",
                }:
                    continue
                if not part.isascii() and (part in self.title or self.text.count(part) >= 2):
                    score += 5
                    reasons.append(f"与科目名称相符「{part}」")
                    break
        return score, reasons


def decide(doc: Document, subjects: list[dict], anchors=()) -> Match:
    if not subjects:
        return Match(None, "创建复习计划后会自动重新分析")
    ranked = []
    similar = {}
    for anchor_id, anchor in anchors:
        similarity = doc.similarity(anchor)
        if similarity >= 0.32 and similarity > similar.get(anchor_id, (0, ""))[0]:
            similar[anchor_id] = (similarity, anchor.name)
    for subject in subjects:
        score, reasons = doc.score(subject)
        if subject["id"] in similar:
            similarity, name = similar[subject["id"]]
            score += min(10, round(similarity * 16))
            reasons.append(f"与同科资料「{name}」相似")
        if (
            score
            and len(compact(subject["plan_title"])) >= 3
            and compact(subject["plan_title"]) in doc.title
            and compact(subject["name"]) != compact(subject["plan_title"])
        ):
            score += 5
            reasons.append("文件名对应计划名称")
        ranked.append((score, subject, "，".join(reasons)))

    ranked.sort(key=lambda v: v[0], reverse=True)
    score, best, reason = ranked[0]
    if score < 5:
        return Match(None, "科目线索不足，补充相关资料或新增科目后会再次分析")
    if len(ranked) > 1 and ranked[1][0] >= 5 and score - ranked[1][0] < 3:
        other = ranked[1][1]
        if other["name"] == best["name"]:
            return Match(None, f"多个计划都包含「{best['name']}」，暂时无法区分")
        return Match(None, f"同时涉及「{best['name']}」和「{other['name']}」，暂时无法区分")
    return Match(best["id"], reason)


def reclassify(db, user_id: str) -> int:
    # Existing matches in expired plans are archived. Newly uploaded files only go
    # to active plans. Corrections are stable unless the subject itself is removed.
    all_subjects = owned_subjects(db, user_id)
    active = [s for s in all_subjects if not s["sample"] and s["deadline"] >= today().isoformat()]
    if not active:
        db.execute(
            """UPDATE materials SET reason=? WHERE user_id=? AND subject_id IS NULL
               AND manual=0 AND sample=0""",
            ("创建复习计划后会自动重新分析", user_id),
        )
        return 0
    active_ids = {s["id"] for s in active}
    # A full workspace can contain 500 bodies of 120,000 code points each.
    # Stream them, retaining neither the full text nor its normalized copies.
    files = db.execute(
        """SELECT id, name, CASE WHEN manual=1 THEN substr(body,1,?) ELSE body END AS body,
                  manual, subject_id, reason FROM workspace_materials
           WHERE user_id=? AND sample=0 AND manual<>2 ORDER BY seq""",
        (SIMILARITY_CHARS, user_id),
    )
    anchors, pending = [], []
    for row in files:
        f = dict(row)
        if f["subject_id"] and f["subject_id"] not in active_ids:
            continue
        body = f.pop("body")
        if f["manual"]:
            if f["subject_id"] and body:
                anchors.append((f["subject_id"], _Example(f["name"], body)))
            continue
        match = decide(Document(f["name"], body), active)
        if match.subject and body:
            anchors.append((match.subject, _Example(f["name"], body)))
        pending.append((f, bool(body), match))
    changed = 0
    for f, has_body, match in pending:
        # Only use independently labelled documents as examples. A weak prediction
        # cannot recursively turn into a new training example.
        if not match.subject and has_body and anchors:
            body = db.execute(
                "SELECT body FROM workspace_materials WHERE id=? AND user_id=? AND sample=0",
                (f["id"], user_id),
            ).fetchone()[0]
            match = decide(Document(f["name"], body), active, anchors)
        if f["subject_id"] != match.subject or f["reason"] != match.reason:
            db.execute(
                "UPDATE materials SET subject_id=?, reason=? WHERE id=? AND user_id=?",
                (match.subject, match.reason, f["id"], user_id),
            )
            changed += int(f["subject_id"] != match.subject)
    return changed
