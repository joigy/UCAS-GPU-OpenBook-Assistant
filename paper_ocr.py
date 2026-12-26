"""试卷照片只在内存中传递。OCR 独立于 Ollama、课件和真题索引。"""
from pathlib import Path
from difflib import SequenceMatcher
from collections import Counter
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from time import monotonic, sleep
import json
import math
import os
import re
import statistics
import sys
import subprocess
from ocr import symbols, contrast

ROOT = Path(__file__).resolve().parent / "ocr"
SOURCE, BINARY = ROOT / "scan.m", ROOT / "paper_vision"
MAX_BYTES = 32 * 1024**2
ACCEPTED = {"image/png", "image/jpeg", "image/jpg", "image/heic", "image/heif",
            "image/webp", "image/tiff", "image/avif", "application/octet-stream"}
SLOTS = BoundedSemaphore(1)
PNG = b"\x89PNG\r\n\x1a\n"
JPEG = b"\xff\xd8\xff"


class ScanError(Exception):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status


def _executable():
    if sys.platform!="darwin":
        raise ScanError("图片识别需要 macOS Vision。可以先粘贴文字作答。",503)
    if os.access(BINARY, os.X_OK) and BINARY.stat().st_mtime_ns >= SOURCE.stat().st_mtime_ns:
        return BINARY
    # 只在缺失或源码更新时重编译。临时目录中只有程序，没有图片。
    with TemporaryDirectory(dir=ROOT) as folder:
        dest = Path(folder) / BINARY.name
        proc = subprocess.run(["/usr/bin/clang", "-O2", "-fobjc-arc", "-framework", "Foundation",
                               "-framework", "Vision", "-framework", "ImageIO", "-framework",
                               "CoreGraphics", str(SOURCE), "-o", str(dest)],
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=35)
        if proc.returncode:
            raise ScanError("无法编译识别工具，请检查本机 Xcode 命令行工具。仍可手动输入。", 503)
        os.replace(dest, BINARY)
    return BINARY


def _valid_header(data):
    return (data.startswith((PNG, JPEG, b"II*\x00", b"MM\x00*"))
            or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")
            or (data[4:8] == b"ftyp" and data[8:12] in {
                b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"avif", b"avis"}))


def _native(data, mode):
    if mode not in ("preview", "zh,en", "zh,en,enplus"):
        raise ScanError("无效的识别方式。", 400)
    if not 0 < len(data) <= MAX_BYTES:
        raise ScanError("请使用 32 MB 以内的图片。", 413)
    if not _valid_header(data):
        raise ScanError("无法读取图片，请改用 JPEG、PNG、HEIC 或 WebP。", 415)
    try:
        command = [_executable(), mode]
        deadline = monotonic() + 50
        proc = subprocess.run(command, input=data, capture_output=True, timeout=50)
        # scan.m 返回 4 代表系统 Vision 请求未完成。短暂中断只重试一次，
        # 沿用同一份内存图片与原来的时间预算。无效图片和预览不重试。
        interrupted = proc.returncode in (4, -9) or (proc.returncode == 0 and not proc.stdout)
        if mode != 'preview' and interrupted and deadline - monotonic() > 2:
            sleep(.35)
            remaining = deadline - monotonic()
            if remaining > 0:
                proc = subprocess.run(command, input=data, capture_output=True, timeout=remaining)
    except subprocess.TimeoutExpired:
        raise ScanError("本机识别超时，请裁小题目范围后重试。", 504) from None
    except OSError:
        raise ScanError("本机识别工具无法运行，请检查 ocr/paper_vision 的执行权限。", 503) from None
    if proc.returncode == 2:
        raise ScanError("图片无效、损坏或尺寸超限。请截取题目后再试。")
    if proc.returncode or not proc.stdout:
        raise ScanError("macOS 识别服务暂不可用。请稍后点「重新识别」，或裁小题目后重试。", 503)
    return proc.stdout


def preview(data):
    result = _native(data, "preview")
    if result.startswith(PNG):
        return result, "image/png"
    if result.startswith(JPEG):
        return result, "image/jpeg"
    raise ScanError("未能生成图片预览。")


def observe(data, mode="auto"):
    if mode not in ("auto", "code"):
        raise ScanError("无效的识别方式。", 400)
    result = _native(data, "zh,en,enplus" if mode == "code" else "zh,en")
    try:
        return json.loads(result)
    except ValueError:
        raise ScanError("识别结果无法解析，请重试。", 503) from None


# 只转换全角 ASCII。NFKC 会把 2³ 变成 23，计算题不能这样处理。
NARROW = str.maketrans({i: i - 0xfee0 for i in range(0xff01, 0xff5f)})
CJK = re.compile(r"[\u3400-\u9fff]")
CODE = re.compile(r"\b(?:if|while|for|sizeof)\s*\(|(?:int|float|void|double|auto|char)\s+\*?[a-zA-Z_]"
                  r"|;\s*$|(?:[=!<>]=|&&|\|\||<<|>>)|^\s*[{}]|(?:\w|\])\s*=[^=]|tl\.\w+\(")
MARK = re.compile(r"(?<![a-zA-Z0-9_])(?:\(([A-H])\)|([A-H])\s*[.)、．:。])")
QUESTION = re.compile(r"^\s*(?:第\s*\d{1,3}\s*题\s*[.:、]?|\d{1,3}\s*[.、)](?!\d))\s*(?=\S)")
TYPE = re.compile(r"^\s*(?:【|\[|\()?(?:单选|多选|单项选择|多项选择)")
CRITICAL = re.compile(r"(?:0[xX][a-fA-F\d]+|\d+(?:\.\d+)?%?|[<>≠≤≥!=&|%+*/^~\-]+)")
OPTS = re.compile(r"^([A-H])\. ")
ZERO_LIKE = re.compile(r"(?<![A-Za-z_])[Oo](?![A-Za-z_])|◎|(?:lane|warp|线程|块)\s*[Oo](?![A-Za-z_])")
COORDS = re.compile(r"\d+\.\d+[,)\]]|[([]\s*\d+[.,]\d+")
IDENT = re.compile(r"(?:thread|block)[l1]dx|(?:cuda\w+|_+\w{4,})[0O](?![a-zA-Z0-9_])|syncthr\w*|MPL_?(?:Send|Recv|FLOAT)|\bLl\s+cache",re.I)


def _penalty(s):
    return (sum(abs(s.count(a)-s.count(b)) for a,b in ("()", "[]"))
            + 2*len(re.findall(r"[‹›]|[^\x00-\x7f→←×≤≥≠−πσμγβεα±∞…]", s)))


def _select(obs, mode):
    """同一行两种语言的检测框相同，选择整行，不拼接数字、运算符或答案。"""
    zh = obs.get("zh", "")
    en = obs.get("en", "")
    corrected = obs.get("enplus", "")
    narrow = zh.translate(NARROW)
    # 英文题目前可能有中文题型标记，保留标记，只对齐其后的英文部分。
    tag = re.match(r"^【(?:单选|多选)(?:题)?】\s*", zh)
    if tag and not CJK.search(zh[tag.end():]):
        anchor = re.match(r"[A-Za-z][a-zA-Z ]{6,}",zh[tag.end():])
        if anchor:
            prefix = anchor[0][:9]
            start = en.find(prefix)
            if 0 <= start < 12:
                tagged = dict(obs,zh=zh[tag.end():],en=en[start:],enplus="")
                content,is_code,alts = _select(tagged,mode)
                return tag[0]+content,is_code,[tag[0]+s for s in alts]
    latin = not CJK.search(zh)
    as_code = latin and bool(CODE.search(narrow) or CODE.search(en))
    english = en
    if corrected and (not en or (as_code and _penalty(corrected) < _penalty(en))):
        english = corrected
    chosen = zh or english
    if latin and english and re.fullmatch(r"[\x20-\x7e→←×≤≥≠−πσμγβεα±∞…]+",english):
        if ((as_code or mode == "code" or obs.get("en_conf", 0) >= 0.8)
                and len(english) >= len(zh)*.65 and _penalty(english) <= _penalty(narrow) + 1):
            chosen = english
    if "×" in narrow and re.sub(r"\s","",narrow).replace("×","x")==re.sub(r"\s","",chosen):
        chosen = narrow
    if "0" in narrow and re.sub(r"\s","",chosen).replace("O","0")==re.sub(r"\s","",narrow):
        chosen = narrow
    if as_code:
        chosen = chosen.translate(NARROW)
    options = []
    for alt in (zh, en, corrected):
        if not alt or not latin or not alt.translate(NARROW).isascii():
            continue
        key = re.sub(r"\s", "", alt.translate(NARROW))
        if key == re.sub(r"\s", "", chosen.translate(NARROW)):
            continue
        if (as_code or CRITICAL.findall(alt.translate(NARROW)) != CRITICAL.findall(chosen.translate(NARROW))) and alt not in options:
            options.append(alt)
    return chosen, as_code, options


def _overlap(a,b):
    x,y,w,h = a
    u,v,r,s = b
    return (max(0,min(x+w,u+r)-max(x,u))/min(w,r),
            max(0,min(y+h,v+s)-max(y,v))/min(h,s))


def _upright(result):
    """若多行方向一致，旋转阅读坐标，浏览器同步旋转原图。"""
    observations=result.get('zh') or result.get('en',[])
    votes=Counter()
    for row in observations:
        tilt=row.get("tilt",0)
        angle=math.degrees(math.atan2(math.sin(tilt)*result["height"],math.cos(tilt)*result["width"]))
        turn=round(angle/90)
        if abs(angle-turn*90)<20:
            votes[(-turn)%4]+=1
    turns=next((n for n,count in votes.items() if n and count>=max(2,.75*len(observations))),0)
    if not turns:
        return result,0
    w,h=result["width"],result["height"]
    if turns%2:
        w,h=h,w
    doc=dict(width=w,height=h)
    for lang in ("zh","en","enplus"):
        doc[lang]=[]
        for item in result.get(lang,[]):
            x,y,dx,dy=item["box"]
            for _ in range(turns):
                x,y,dx,dy=1-y-dy,x,dy,dx
            tilt=math.remainder(item.get("tilt",0)+turns*math.pi/2,2*math.pi)
            doc[lang].append(dict(item,box=[x,y,dx,dy],tilt=tilt))
    return doc,turns


def _rows(result, mode):
    # Vision 返回左上原点的相对坐标。以较宽文本行的倾角中位数校正横排选项的阅读顺序。
    frames = {}
    for lang in ("zh","en","enplus"):
        for item in result.get(lang, []):
            box = tuple(round(n, 4) for n in item["box"])
            text = item["text"].strip()
            if not text or min(box[2:]) <= 0:
                continue
            if lang != "zh" and box not in frames:
                # 英文检测偶尔只覆盖中文行中的一个短片段；不能把它再当成一行。
                full = None
                for prior in frames:
                    dx,dy = _overlap(box,prior)
                    if dx>.65 and dy>.64:
                        full = prior
                        break
                if full:
                    if not .8 < box[2]/full[2] < 1.25 or lang in frames[full]:
                        continue
                    box = full
                elif not text.isascii() or item.get("confidence",0)<.5:
                    continue
            obj = frames.setdefault(box, {"box":box, "tilt":item.get("tilt",0)})
            obj[lang] = text
            obj[lang+"_conf"] = item.get("confidence",0)
    slopes = [math.tan(o["tilt"]) for o in frames.values() if o["box"][2] > .28 and abs(o["tilt"]) < .65]
    slope = statistics.median(slopes) if slopes else 0
    pieces = []
    for obj in frames.values():
        x,y,w,h = obj["box"]
        text, code, alternatives = _select(obj,mode)
        if not text:
            continue
        pieces.append(dict(text=text, raw=obj.get("zh") or text, code=code, alt=alternatives,
                           x=x, right=x+w, y=y, bottom=y+h, mid=y+h/2-slope*(x+w/2),
                           size=max(h*.32,h-abs(slope*w))))
    lines = []
    for p in sorted(pieces,key=lambda item:item["mid"]):
        if lines and abs(p["mid"]-lines[-1][0]["mid"]) < .53*min(p["size"],lines[-1][0]["size"]):
            lines[-1].append(p)
        else:
            lines.append([p])
    rows = []
    for group in lines:
        group.sort(key=lambda p:p["x"])
        x,y = group[0]["x"],min(p["y"] for p in group)
        box = [x,y,max(p["right"] for p in group)-x,max(p["bottom"] for p in group)-y]
        variants=[" ".join(a if piece is p else piece["text"] for piece in group)
                  for p in group for a in p["alt"]]
        rows.append(dict(text=" ".join(p["text"] for p in group),raw=" ".join(p["raw"] for p in group),
                         code=any(p["code"] for p in group), box=box, mid=group[0]["mid"],
                         alt=variants))
    return rows


def _label(s):
    m=MARK.match(s.translate(NARROW))
    return (m[1] or m[2]) if m else ""


def _irregular(rows):
    labels="".join(_label(r["text"]) for r in rows)
    return bool(labels and labels!="ABCDEFGH"[:len(labels)] and labels.count("A")<2)


def _needs_review(rows,mode):
    if not rows or len(rows)>50:
        return False
    if mode=="code" or _irregular(rows):
        return True
    return any(ZERO_LIKE.search(r["text"]) or COORDS.search(r["text"].translate(NARROW))
               or IDENT.search(r["text"]) for r in rows)


def _compare(rows, other):
    """只在两次结果可对齐时比较。整行采用实读候选，分歧显式保留供校对。"""
    if len(rows)!=len(other):
        return
    def key(s):
        return re.sub(r"\s","",s.translate(NARROW))
    for i,(r,b) in enumerate(zip(rows,other)):
        original,second=r["text"],b["text"]
        a,c=key(original),key(second)
        if a==c or max(len(a),len(c))>420 or r.get("visual"):
            continue
        if SequenceMatcher(None,a,c,autojunk=False).ratio()<.62:
            continue
        label=_label(c)
        prior=_label(rows[i-1]["text"]) if i else ""
        after=_label(rows[i+1]["text"]) if i+1<len(rows) else ""
        left=bool(label and prior and ord(label)==ord(prior)+1)
        right=bool(label and after and ord(after)==ord(label)+1)
        # 只在字符其余部分一致时取数值读法，不将实际的数值换成另一个数。
        number=ZERO_LIKE.search(a) and re.sub("[Oo◎]","0",a)==c and "0" in c
        if left and right and _label(a) and _label(a)!=label and a[1]==c[1]=="." and original[1:2] in (".","．"):
            # 两侧标号及第二遍均支持同一个字母。保留原选项内容及另一读法。
            r["alt"].insert(0,original)
            r["text"]=label+original[1:]
        elif ((left or right) and _label(a)!=label and a[2:]==c[2:]) or number:
            r["alt"].insert(0,original)
            r["text"]=second
        elif second not in r["alt"]:
            r["alt"].append(second)


def _choices(text):
    """仅改变明确的选项标记与空白。缺失的选项、字母和数值一律不补。"""
    marks = list(MARK.finditer(text.translate(NARROW)))
    if not marks:
        return [text]
    if marks[0].start() and not (len(marks) > 1 and (marks[0][1] or marks[0][2])=="A"
                                 and re.search(r"[?？:：]\s*$", text[:marks[0].start()])):
        return [text]
    # 不把「输入矩阵 A、B，输出 C。」或英文句尾的单字母当成选项。
    marks = [m for i,m in enumerate(marks) if not i or
             (text[m.end():].strip() and (m[1] or m[2])!=(marks[0][1] or marks[0][2])
              and (text[m.start()-1].isspace() or m[1]))]
    out = [text[:marks[0].start()].strip()] if marks[0].start() else []
    for i,m in enumerate(marks):
        body = text[m.end():marks[i+1].start() if i+1<len(marks) else None].strip()
        out.append((m[1] or m[2])+". "+body)
    return out


def _indent(rows):
    # 按等宽代码的实际左边距估计缩进，绝不根据语法补括号或整行。
    codes = [r for r in rows if r["code"] and not MARK.match(r["text"].translate(NARROW))]
    if len(codes) < 2:
        return
    widths = [r["box"][2]/len(r["text"]) for r in codes if len(r["text"]) > 12]
    if not widths:
        return
    unit = statistics.median(widths)
    left = min(r["box"][0] for r in codes)
    for r in codes:
        n = min(24,round((r["box"][0]-left)/unit))
        if n >= 2:
            r["text"] = " "*n+r["text"]


def _blocks(rows):
    """分组仅作为可点选的候选，每组至少包含 A、B 且能定位一道新题的开始。"""
    starts = [i for i,r in enumerate(rows) if "A" in r["labels"]]
    if len(starts) < 2:
        return []
    boundaries = [0]
    for prev, curr in zip(starts, starts[1:]):
        last = max(i for i in range(prev, curr) if rows[i]["labels"])
        if curr <= last+1:
            return []
        found = [i for i in range(last+1, curr) if rows[i]["heading"]]
        index = found[-1] if found else max(range(last+1,curr+1), key=lambda i:rows[i]["mid"]-rows[i-1]["mid"])
        if index == curr:
            index = last+1
        boundaries.append(index)
    blocks = []
    for i,j in zip(boundaries,boundaries[1:]+[len(rows)]):
        group = rows[i:j]
        if not "AB" in "".join(r["labels"] for r in group):
            return []
        blocks.append("\n".join(r["answer_text"] for r in group))
    return blocks


def format_result(result, mode="auto", data=None, *, second=None, auto_rotate=True):
    result,turns=_upright(result) if auto_rotate else (result,0)
    rows = _rows(result, mode)
    if not rows:
        raise ScanError("没有识别到文字。请确认方向，靠近题目拍清楚，或拖框后重试。")
    raw = "\n".join(r["raw"] for r in rows)
    if data is not None and not turns:
        symbols.inspect(data,rows,result["width"],result["height"])
    if second and not turns:
        _compare(rows,_rows(second,mode))
    _indent(rows)
    review, warnings = [], []
    for i, r in enumerate(rows):
        value = r["text"]
        narrow = value.translate(NARROW)
        # 仅在三个对齐的选项中间恢复缺失的分隔点，必须实际看见该字母。
        if 0<i<len(rows)-1 and re.match(r"^[B-G](?:\d|\s+[\d\u3400-\u9fff])",narrow):
            prev,nxt=rows[i-1],rows[i+1]
            x=r["box"][0]
            if (_label(prev["text"])==chr(ord(narrow[0])-1)
                    and _label(nxt["text"])==chr(ord(narrow[0])+1)
                    and all(abs(o["box"][0]-x)<.025 for o in (prev,nxt))):
                r["alt"].insert(0,value)
                value=narrow[0]+". "+value[1:].strip()
                narrow=value.translate(NARROW)
        match = QUESTION.match(narrow)
        r["heading"] = bool(match or TYPE.match(narrow))
        if match and (TYPE.match(narrow[match.end():]) or
                      (i == 0 and len(rows)>1 and re.search(r"[?？]",value) and not r["code"])):
            value = value[match.end():]
        parts = _choices(value) if not (r["code"] and not MARK.match(narrow)) else [value]
        r["labels"] = "".join(m[1] for part in parts if (m:=OPTS.match(part)))
        r["answer_text"] = "\n".join(parts)
        flags = []
        if r.get("visual"):
            flags.append("图中符号")
        if r["alt"]:
            flags.append("读法有分歧")
        if IDENT.search(narrow) or re.search(r"_[A-Za-z]+_", value):
            flags.append("标识符")
        if ZERO_LIKE.search(narrow):
            flags.append("O / 0")
        if COORDS.search(narrow):
            flags.append("小数点与逗号")
        if r["code"] and re.search(r"[<>=!%&|+\-*/\[\]]",narrow):
            flags.append("运算符与下标")
        if not flags and not r["labels"] and re.search(r"\d",narrow):
            flags.append("数字与单位")
        if flags:
            alternatives=list(dict.fromkeys("\n".join(_choices(t)) if r["labels"] else t
                                           for t in r["alt"] if t.strip()!=r["answer_text"].strip()))
            review.append(dict(text=r["answer_text"], box=r["box"], alternatives=alternatives, flags=flags))
    value = "\n".join(r["answer_text"] for r in rows).strip()
    labels = "".join(r["labels"] for r in rows)
    multi = labels.count("A") > 1 or sum(bool(TYPE.match(r["answer_text"])) for r in rows)>1
    if multi:
        warnings.append("可能有多道题，请选一道或在图上拖框。")
    elif (labels and (labels != "ABCDEFGH"[:len(labels)] or len(labels)<2)) or (not labels and TYPE.match(value)):
        warnings.append("选项可能缺失或顺序异常，请对照图片。")
    narrow=value.translate(NARROW)
    if any(narrow.count(a)!=narrow.count(b) for a,b in ("{}", "[]", "()")):
        warnings.append("括号未配对，检查是否漏行或缺少下标。")
    if ZERO_LIKE.search(narrow):
        warnings.append("发现疑似字母 O 或数字 0，请对照原图。")
    if any(r["code"] for r in rows):
        warnings.append("代码请核对下标、双下划线和运算符。")
    if len(value)>6000:
        warnings.append("题目超过 6000 字，请框选单题。")
    if not value:
        raise ScanError("未识别到完整题目，请重新框选。")
    return dict(text=value, raw=raw, labels=labels, multi=multi, warnings=warnings, turns=turns,
                review=review, blocks=_blocks(rows) if multi else [])


def observations(data, mode="auto"):
    first=observe(data,mode)
    second=None
    rows=_rows(first,mode)
    if not _upright(first)[1] and _needs_review(rows,mode):
        extra=contrast.enhance(data,first["width"],first["height"],scale_only=_irregular(rows))
        if extra:
            try:
                second=observe(extra)
            except ScanError:
                pass  # 第二遍不可用时仍交付原图的结果。
    return first,second


def recognize(data, mode="auto", *, auto_rotate=True):
    start = monotonic()
    first,second=observations(data,mode)
    result = format_result(first,mode,data,second=second,auto_rotate=auto_rotate)
    result["enhanced"] = bool(second)
    result["elapsed_ms"] = round((monotonic() - start)*1000)
    return result
