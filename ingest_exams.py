"""将本地选择题存入 SQLite，可选导入相同格式的历史 Markdown。"""
from pathlib import Path
from collections import Counter
from contextlib import closing
import hashlib
import json
import re
import sqlite3

if __package__:
    from .tokens import tokenize
else:
    from tokens import tokenize

ROOT = Path(__file__).resolve().parent
DB = ROOT / "knowledge/documents.db"
SOURCE = ROOT / "sources/GPU架构与编程_2023-2025历年真题与讲评答案.md"
ANCHOR = re.compile(r'^<a id="((?:m23|f23|f24|f25|extra)-[^"]+)"></a>$', re.M)
ANSWER = re.compile(r'^\*\*答案　(.+?)\*\*　(\*\*需辨析\*\*　)?（(.+?)）$', re.M)
BLOCK = re.compile(r'^```text\n(.+?)\n```$', re.M | re.S)


def parse(text):
    """用原文明确给出的同题链接去重。共用材料的有效范围截止到下一份材料或章节。"""
    rows = {}
    sections = list(re.finditer(r'^## (.+)$', text, re.M))
    for section, stop in zip(sections, sections[1:]):
        paper = section[1]
        part = text[section.end():stop.start()]
        flagged = set(re.findall(r'\]\(#([^)]+)\)', next(
            line for line in part.splitlines() if line.startswith("**需辨析题号**"))))
        # 复习补题没有三级小节，单独作为一组。
        groups = list(re.finditer(r'^### (.+)$', part, re.M)) or [None]
        for i, group in enumerate(groups):
            start = group.end() if group else 0
            end = groups[i+1].start() if i+1 < len(groups) else len(part)
            topic = group[1].split('　', 1)[-1] if group else paper
            segment = part[start:end]
            clip = re.search(r'^录屏 (.+)$', segment, re.M)
            shared = owner = ""
            anchors = list(ANCHOR.finditer(segment))
            for j, anchor in enumerate(anchors):
                key = anchor[1]
                block = segment[anchor.end():anchors[j+1].start() if j+1 < len(anchors) else None]
                before, content = block.split("#### ", 1)
                if "**题组材料**" in before:
                    shared, owner = BLOCK.search(before)[1], key
                elif key in ("f25-42", "extra-R4"):
                    # R4 的共用材料指针在 R3 解析后、R4 锚点前。
                    owner = re.findall(r'\]\(#([^)]+)\)', segment[:anchor.end()]+before)[-1]
                    shared = rows[owner]["context"]
                header, body = content.split("\n", 1)
                number = header.split()[0]
                answer = ANSWER.search(body)
                if not answer:
                    raise ValueError(f"{key} 缺少答案或格式改变")
                raw = body[:answer.start()].strip()
                explanation = body[answer.end():].split("\n---")[0].split("\n**共用材料**")[0].strip()
                canonical = key
                context, source = shared, owner
                if "同题" in header:
                    ref = re.search(r'\]\(#([^)]+)\)', raw)[1]
                    orig = rows[ref]
                    canonical, question = orig["canonical_id"], orig["question"]
                    if not shared:
                        context, source = orig["context"], orig["context_id"]
                else:
                    question = BLOCK.fullmatch(raw)[1]
                if key == "extra-R3":
                    source = "extra-R2"
                    context = rows[source]["question"].split("\n\nA.")[0]
                if key in rows or bool(answer[2]) != (key in flagged) or not explanation:
                    raise ValueError(f"{key} 题号、辨析清单或简析异常")
                code = key.split("-")[0]
                line = 1 + text.count("\n", 0, section.end()+start+anchor.start())
                rows[key] = dict(
                    id=key, paper=paper, number=number, topic=topic, canonical_id=canonical,
                    context_id=source, context=context, question=question, heading=header,
                    kind=next((t for t in ("单选", "多选") if t in header), ""),
                    bonus=int(code == "f25" and int(number)>50), supplement=int(code=="extra"),
                    line=line, recording=clip[1] if clip else "",
                    answer=answer[1], basis=answer[3], needs_review=int(bool(answer[2])),
                    explanation=explanation.replace(r"\_", "_"))
    counts = Counter(k.split("-")[0] for k in rows)
    if counts != dict(m23=99, f23=50, f24=50, f25=60, extra=4):
        raise ValueError(f"试卷题量有变化，请核对 {counts}")
    if len({r["canonical_id"] for r in rows.values()}) != 244 or sum(r["needs_review"] for r in rows.values()) != 65:
        raise ValueError("同题或辨析标注有变化，请核对来源")
    return list(rows.values())


def ingest(path=DB):
    data = SOURCE.read_bytes()
    rows = parse(data.decode("utf-8-sig").replace("\r\n", "\n"))
    insert_rows(path, rows, str(SOURCE.relative_to(ROOT)), data)


def insert_rows(path,rows,filename="local",data=b""):
    path.parent.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        db.execute("DROP VIEW IF EXISTS exam_items")
        for name in ("exam_fts", "exam_answers", "exam_questions", "exam_source"):
            db.execute("DROP TABLE IF EXISTS " + name)
        db.execute("CREATE TABLE exam_source(filename TEXT PRIMARY KEY, sha256 TEXT NOT NULL)")
        db.execute("INSERT INTO exam_source VALUES(?,?)",
                   (filename, hashlib.sha256(data).hexdigest()))
        db.execute("""CREATE TABLE exam_questions(
            id TEXT PRIMARY KEY, paper TEXT NOT NULL, number TEXT NOT NULL, topic TEXT,
            canonical_id TEXT REFERENCES exam_questions(id), context_id TEXT, context TEXT,
            question TEXT NOT NULL, heading TEXT, kind TEXT, bonus INTEGER, supplement INTEGER,
            line INTEGER UNIQUE, recording TEXT, UNIQUE(paper,number))""")
        db.execute("""CREATE TABLE exam_answers(
            id TEXT PRIMARY KEY REFERENCES exam_questions(id), answer TEXT NOT NULL,
            basis TEXT, needs_review INTEGER, explanation TEXT NOT NULL)""")
        db.execute("""CREATE VIEW exam_items AS SELECT q.*, a.answer, a.basis,
            a.needs_review, a.explanation FROM exam_questions q JOIN exam_answers a USING(id)""")
        db.execute("""CREATE VIRTUAL TABLE exam_fts USING fts5(
            id UNINDEXED, paper, topic, question, context, explanation)""")
        db.executemany("""INSERT INTO exam_questions VALUES(:id,:paper,:number,:topic,:canonical_id,
            :context_id,:context,:question,:heading,:kind,:bonus,:supplement,:line,:recording)""", rows)
        db.executemany("INSERT INTO exam_answers VALUES(:id,:answer,:basis,:needs_review,:explanation)", rows)
        for q in rows:
            fields = [q["paper"]+" "+q["number"], q["topic"], q["question"], q["context"],
                      q["answer"]+" "+q["basis"]+" "+q["explanation"]]
            db.execute("INSERT INTO exam_fts VALUES(?,?,?,?,?,?)", [q["id"], *map(tokenize, fields)])
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("存在无效题号引用")
        print("题号、去重题数、补题、需辨析", db.execute("""SELECT count(*),
            count(DISTINCT canonical_id), sum(supplement), sum(needs_review) FROM exam_items""").fetchone())


def export(path=DB, out=ROOT/"历年真题检索.html"):
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(r) for r in db.execute("SELECT * FROM exam_items ORDER BY line")]
    template = (ROOT / "exams.html.in").read_text(encoding="utf-8")
    if template.count("__EXAMS_JSON__") != 1:
        raise ValueError("请检查离线题库模板")
    payload = json.dumps(rows, ensure_ascii=False).replace("<", r"\u003c")
    out.write_text(template.replace("__EXAMS_JSON__", payload), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    ingest()
    export()
