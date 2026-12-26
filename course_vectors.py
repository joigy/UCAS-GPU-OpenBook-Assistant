"""用本机 Ollama 生成课程向量。短页整页处理，长页按重叠窗口处理。"""
from contextlib import closing
from hashlib import sha256
import sqlite3, struct
from lookup import DB, MODEL, model_digest, embed


def build(db):
    digest = model_digest()
    db.execute("""CREATE TABLE IF NOT EXISTS course_vectors(
        page_id INTEGER, pos INTEGER, sha TEXT, digest TEXT, vector BLOB, PRIMARY KEY(page_id,pos))""")
    cache = {(i,j):h for i,j,h in db.execute("SELECT page_id,pos,sha FROM course_vectors WHERE digest=?", (digest,))}
    need, valid = [], set()
    for page, text in db.execute("SELECT id,text FROM course_pages WHERE length(text)>18 ORDER BY id"):
        offset=0
        while True:
            part = "search_document: " + text[offset:offset+1050]
            sig = sha256(part.encode()).hexdigest()
            valid.add((page,offset))
            if cache.get((page,offset)) != sig:
                need.append((page,offset,sig,part))
            if offset+1050 >= len(text): break
            offset+=910
    need.sort(key=lambda r:len(r[3]))
    for i in range(0,len(need),12):
        batch = need[i:i+12]
        vectors = embed([v[3] for v in batch])
        with db:
            db.executemany("INSERT OR REPLACE INTO course_vectors VALUES(?,?,?,?,?)",
                [(r[0],r[1],r[2],digest,struct.pack('<768f',*v)) for r,v in zip(batch,vectors)])
        if i%240==0: print(i+len(batch), '/', len(need), flush=True)
    with db:
        db.executemany("DELETE FROM course_vectors WHERE page_id=? AND pos=?",
            [r for r in db.execute("SELECT page_id,pos FROM course_vectors") if r not in valid])
    print("course vectors:",len(valid), MODEL, digest[:12])

if __name__ == "__main__":
    with closing(sqlite3.connect(DB,timeout=45)) as con:
        build(con)
