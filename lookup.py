"""离线检索。普通全文检索只依赖标准库。--hybrid 和 --embed 使用本机 Ollama。"""
import argparse
import hashlib
import http.client
import json
from contextlib import closing
import sqlite3
import struct
from ingest_exams import DB
from tokens import tokenize

MODEL = "nomic-embed-text:latest"


def ollama(path, data=None):
    # 只访问本机，禁用重定向和代理，不会请求下载缺失的模型。
    with closing(http.client.HTTPConnection("127.0.0.1", 11434, timeout=90)) as c:
        c.request("GET" if data is None else "POST", path,
                  json.dumps(data).encode() if data else None, {"Content-Type":"application/json"})
        resp = c.getresponse()
        if resp.status != 200:
            raise RuntimeError(f"Ollama {resp.status}: {resp.read(250)!r}")
        return json.loads(resp.read())


def model_digest():
    for m in ollama("/api/tags")["models"]:
        if m["name"] == MODEL:
            return m["digest"]
    raise RuntimeError(f"本机未找到 {MODEL}")


def embed(texts):
    data = ollama("/api/embed", {"model": MODEL, "input": texts, "truncate": False,
                                 "keep_alive": "2m"})
    vec = data["embeddings"]
    if len(vec) != len(texts) or any(len(x) != 768 for x in vec):
        raise ValueError("向量数或维度异常")
    return vec


def documents(db):
    for row in db.execute("SELECT id,topic,question,context FROM exam_questions ORDER BY line"):
        # 题干、选项和主题负责语义召回，共用长代码走全文索引，答案不写入向量。
        text = "search_document: " + row["topic"] + "\n" + row["question"]
        yield row["id"], text, hashlib.sha256(text.encode()).hexdigest()


def build(db):
    digest = model_digest()
    rows = list(documents(db))
    results = []
    for i in range(0, len(rows), 16):
        batch = rows[i:i+16]
        for (key, _, sha), vec in zip(batch, embed([t for _, t, _ in batch])):
            results.append((key, sha, MODEL, digest, struct.pack("<768f", *vec)))
    if not rows or digest != model_digest():
        raise RuntimeError("检查题库或模型版本")
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS exam_vectors(
            id TEXT PRIMARY KEY, content_sha TEXT, model TEXT, digest TEXT, vector BLOB NOT NULL)""")
        db.execute("DELETE FROM exam_vectors")
        db.executemany("INSERT INTO exam_vectors VALUES(?,?,?,?,?)", results)
    print("本机题干向量", len(rows), "× 768", MODEL, digest[:12])


def semantic(db, query):
    import numpy as np
    import faiss
    digest = model_digest()
    sig = {k:sha for k, _, sha in documents(db)}
    rows = db.execute("SELECT * FROM exam_vectors WHERE model=? AND digest=? ORDER BY id",
                      (MODEL, digest)).fetchall()
    if not rows or {r["id"]: r["content_sha"] for r in rows} != sig:
        raise RuntimeError("题库或模型已改变，请重新运行 --embed")
    x = np.array([np.frombuffer(r["vector"], dtype="<f4") for r in rows], dtype="float32")
    q = np.array(embed(["search_query: "+query]), dtype="float32")
    faiss.normalize_L2(x)
    faiss.normalize_L2(q)
    idx = faiss.IndexFlatIP(x.shape[1])
    idx.add(x)
    _, ids = idx.search(q, min(30, len(rows)))
    return [rows[i]["id"] for i in ids[0]]


def search(db, query, hybrid=False, n=5, course=False):
    terms = list(dict.fromkeys(tokenize(query).split()))[:60]
    if not terms:
        return []
    expr = " OR ".join('"' + term + '"' for term in terms)
    if course:
        return list(db.execute("""SELECT p.* FROM course_fts JOIN course_pages p ON course_fts.rowid=p.id
                WHERE course_fts MATCH ? ORDER BY rank LIMIT ?""", (expr, n)))
    exact = db.execute("SELECT * FROM exam_items WHERE id=? COLLATE NOCASE", (query,)).fetchone()
    if exact:
        return [exact]
    hits = [r[0] for r in db.execute("""SELECT id FROM exam_fts WHERE exam_fts MATCH ?
                ORDER BY bm25(exam_fts,0,1,3,5,1,0.6) LIMIT 40""", (expr,))]
    lists = [hits]
    if hybrid:
        lists.append(semantic(db, query))
    scores = {}
    for items in lists:
        for rank, key in enumerate(items, 1):
            scores[key] = scores.get(key, 0) + 1/(60+rank)
    seen, result = set(), []
    for key in sorted(scores, key=scores.get, reverse=True):
        r = db.execute("SELECT * FROM exam_items WHERE id=?", (key,)).fetchone()
        if r["canonical_id"] not in seen:
            seen.add(r["canonical_id"])
            result.append(r)
        if len(result) == n:
            break
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("query", nargs="?")
    p.add_argument("--embed", action="store_true", help="重建题干向量")
    p.add_argument("--hybrid", action="store_true", help="题库全文和向量联合检索")
    p.add_argument("--course", action="store_true", help="只查课件和教材原生文字")
    p.add_argument("--answers", action="store_true", help="同时展示题组材料、题干和参考答案")
    p.add_argument("-n", type=int, default=5)
    args = p.parse_args()
    if not args.embed and not args.query:
        p.error("请输入关键词或题号")
    with closing(sqlite3.connect(DB.as_uri()+("?mode=rw" if args.embed else "?mode=ro"), uri=True)) as con:
        con.row_factory = sqlite3.Row
        if args.embed:
            build(con)
        if args.query:
            for r in search(con, args.query, args.hybrid, args.n, args.course):
                if args.course:
                    ref = f"汇总第{r['merged_page']}页{r['half']}" if r["merged_page"] else ""
                    print(r["filename"], r["page"], ref, r["text"][:180])
                else:
                    print(r["id"], r["paper"], r["number"], r["topic"], "需辨析" if r["needs_review"] else "")
                    if args.answers:
                        print(r["context"], r["question"], r["answer"], r["basis"], r["explanation"], sep="\n")
                    else:
                        print(r["question"][:120])
