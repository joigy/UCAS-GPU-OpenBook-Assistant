"""核对等宽代码的下划线、方括号与独占一行的花括号。只凭本图字形，不补语法。"""
import re
import statistics
from .contrast import gray_image

TOKENS = re.compile(r"(?<!\w)_(global|device|host|shared|constant|forceinline|restrict|align)_(?!\w)")
SUBSCRIPT = re.compile(r"(?<=[a-zA-Z_])([lI\[])([ijkxyz]|\d)([lI\]])(?=[\s;,.)+\-/*=]|$)")
NEEDS = re.compile(r"_[a-z]+_|[lI][ijkxyz0-9][lI\]]|\[[ijkxyz0-9][lI]|[{}]")


def inspect(data, rows, width, height):
    if (width*height > 5_000_000 or len(rows)>90 or
            not any(r['code'] and NEEDS.search(r['text']) for r in rows)):
        return
    try:
        import cv2 as cv
        import numpy as np
    except ImportError:
        return
    # 输入为已通过 ImageIO 校验的、正向显示的预览或浏览器裁剪图。
    img=gray_image(data,width,height)
    if img is None:
        return
    mask=cv.adaptiveThreshold(img,255,cv.ADAPTIVE_THRESH_GAUSSIAN_C,cv.THRESH_BINARY_INV,39,20)
    n,labels,stats,_=cv.connectedComponentsWithStats(mask)
    if n>20000:
        return
    glyphs=[]
    for i in range(1,n):
        x,y,w,h,count=map(int,stats[i])
        if count>=10:
            glyphs.append((x+w*.5,y+h*.5,w,h,i))

    def patch(i):
        x,y,w,h=stats[i,:4]
        shape=(labels[y:y+h,x:x+w]==i).astype('float32')
        return cv.resize(shape,(12,20),interpolation=cv.INTER_AREA)

    def bracket(shape):
        # 方括号有贯穿的边和上下横笔。区别 l、I、1 及圆括号。
        middle=shape[4:-4]
        return (shape[:2].mean()>.64 and shape[-2:].mean()>.64 and
                middle[:,:5].mean()>.52 and middle[:,7:].mean()<.18)

    slopes=[(y+h/2-r['mid'])/(x+w/2) for r in rows
            for x,y,w,h in [r["box"]] if w>.2 and x+w/2>0]
    slope=statistics.median(slopes) if slopes else 0
    refs=[]
    for r in rows:
        s=r['text']
        if not r['code'] or not NEEDS.search(s):
            continue
        x,y,w,h=r['box']
        left,cy,span,high=width*x,height*(y+h/2),width*w,height*h
        near=[g for g in glyphs if left-4<=g[0]<=left+span+4 and abs(g[1]-cy)<=high*.55]
        if s=='}' and len(near)==1:
            refs.extend(near)
        if len(s)<8 or not near:
            continue
        pitch=span/len(s)
        if pitch<8:
            continue
        text=s
        match=TOKENS.search(text)
        if match:
            # 两侧都出现约两个字宽的连续横线才恢复双下划线。
            unit=span/(len(s)+2)
            starts=[left+(match.start()+1)*unit,left+(match.end()+1)*unit]
            if all(any(abs(px-center)<unit*.58 and 1.7*unit<w<2.3*unit and h<unit*.35
                       and py>cy+(px-left-span/2)*slope*height/width
                       for px,py,w,h,_ in near) for center in starts):
                text=s[:match.start()]+'_'+match[0]+'_'+s[match.end():]
        if len(s)==len(text):
            letters=list(text)
            for m in SUBSCRIPT.finditer(s):
                if m[1]=='[' and m[3]==']':
                    continue
                left_edge=left+(m.start()+.5)*pitch
                right_edge=left_edge+2*pitch
                candidates=[]
                for cx in (left_edge,right_edge):
                    found=[g for g in near if abs(g[0]-cx)<.43*pitch and
                           .15*pitch<=g[2]<.58*pitch and 1.17*pitch<g[3]<1.93*pitch]
                    if len(found)==1:
                        candidates.append(found[0])
                if len(candidates)==2:
                    a,b=candidates
                    if abs(a[1]-b[1])<pitch*.3 and bracket(patch(a[4])) and bracket(patch(b[4])[:,::-1]):
                        letters[m.start()],letters[m.end()-1]='[',']'
            text=''.join(letters)
        if text!=s:
            r['alt'].insert(0,s)
            r['text']=text
            r['visual']=True
    if not refs or len(rows)<3:
        return
    chars=''.join(r['text'] for r in rows if r['code'])
    missing=chars.count('{')-chars.count('}')
    if missing<=0:
        return
    gap=statistics.median(b['mid']-a['mid'] for a,b in zip(rows,rows[1:]))
    # 存在独占一行、与本图已识别花括号高度相似的墨迹才收录该行。
    for rx,ry,rw,rh,k in refs:
        template=patch(k)
        for x,y,w,h,i in glyphs:
            if missing<=0:
                break
            if i==k or x>width*.45 or not (.79<w/rw<1.26 and .83<h/rh<1.20):
                continue
            mid=y/height-slope*x/width
            if not .67*gap<abs(mid-(ry/height-slope*rx/width))<1.36*gap:
                continue
            if any(abs(mid-r['mid'])<.63*gap for r in rows):
                continue
            if cv.matchTemplate(patch(i),template,cv.TM_CCOEFF_NORMED)[0,0]<.88:
                continue
            if any(j!=i and abs(py/height-slope*px/width-mid)<.43*gap for px,py,_,_,j in glyphs):
                continue
            box=[(x-w*.5)/width,(y-h*.5)/height,w/width,h/height]
            rows.append(dict(text='}',raw='',alt=[],code=True,visual=True,box=box,mid=mid))
            missing-=1
    rows.sort(key=lambda r:r['mid'])
