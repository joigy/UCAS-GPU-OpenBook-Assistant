"""从分周 PDF 重建课程页与 FTS5 索引。只读取原生文字，保留无文字页的页码。"""

import sqlite3
from contextlib import closing
from pathlib import Path


if __package__:
    from .tokens import tokenize
else:
    from tokens import tokenize


HERE = Path(__file__).resolve().parent
DB_PATH = HERE / "knowledge" / "documents.db"

# 按汇总讲义中的先后顺序排列。核对分周版页数，防止换版后引用整体错位。
WEEKLY = (
    ("02周-2026秋.pdf", 72),
    ("03周.pdf", 104),
    ("04周.pdf", 134),
    ("周05.pdf", 89),
    ("周06.pdf", 154),
    ("周07.pdf", 155),
    ("周08.pdf", 117),
    ("9-10周.pdf", 191),
    ("11周2.pdf", 347),
    ("13、14周.pdf", 99),
)
EXTRAS = (
    ("01-背景介绍.pdf", "background"),
    ("General-Purpose Graphics Processor Architecture.pdf", "textbook"),
)


def _extract(sheet):
    # 部分 PDF 字体映射返回 UTF-16 代理码。合并合法代理对，残缺项以 � 标明。
    text = (sheet.extract_text() or "").strip()
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def _read_pages():
    from pypdf import PdfReader
    slides, extras = [], []
    for name, expected in WEEKLY:
        pdf = PdfReader(HERE / "materials" / name)
        if len(pdf.pages) != expected:
            raise ValueError(f"{name} 应为 {expected} 页，实为 {len(pdf.pages)} 页，请核对映射")
        for page, sheet in enumerate(pdf.pages, 1):
            text = _extract(sheet)
            if name == WEEKLY[0][0] and 2 <= page <= 41:
                extras.append((name, page, None, None, text, "supplement"))
                continue
            # 每两个相邻幻灯片拼成一页，跨文件时也不重置上下半页。
            index, side = divmod(len(slides), 2)
            slides.append((name, page, index + 1, "上下"[side], text, "lecture"))
    if len(slides) != 1422:
        raise ValueError(f"应映射 1422 张幻灯片，实际 {len(slides)} 张")
    for name, kind in EXTRAS:
        for page, sheet in enumerate(PdfReader(HERE / "materials" / name).pages, 1):
            extras.append((name, page, None, None, _extract(sheet), kind))
    return slides + extras


def ingest(db_path=DB_PATH):
    """原子替换课程的两张表，返回各类页数。FTS 的 rowid 对应 course_pages.id。"""
    return insert_pages(db_path, _read_pages())


def insert_pages(db_path,rows):
    indexed = [(i, tokenize(row[4])) for i, row in enumerate(rows, 1)]
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path, timeout=30)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DROP TABLE IF EXISTS course_fts")
        db.execute("DROP TABLE IF EXISTS course_pages")
        db.execute("""
            CREATE TABLE course_pages (
                id INTEGER PRIMARY KEY,
                filename TEXT NOT NULL,
                page INTEGER NOT NULL,
                merged_page INTEGER,
                half TEXT CHECK (half IN ('上', '下')),
                text TEXT NOT NULL,
                kind TEXT NOT NULL,
                UNIQUE (filename, page),
                UNIQUE (merged_page, half)
            )
        """)
        db.execute("CREATE VIRTUAL TABLE course_fts USING fts5(tokens)")
        db.executemany("INSERT INTO course_pages VALUES (?, ?, ?, ?, ?, ?, ?)",
                       ((i, *row) for i, row in enumerate(rows, 1)))
        db.executemany("INSERT INTO course_fts(rowid, tokens) VALUES (?, ?)", indexed)
        return dict(db.execute("SELECT kind, count(*) FROM course_pages GROUP BY kind"))


if __name__ == "__main__":
    print(ingest())
