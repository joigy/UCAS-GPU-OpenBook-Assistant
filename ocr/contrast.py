"""对字小、光照不均的试题做第二次独立识别。保留原图和第一遍文字。"""
from io import BytesIO
import math


def watch_angle(gray,cv,np):
    """使文本行在水平方向上的墨迹投影更集中，只有改善明显才旋转。"""
    h,w=gray.shape
    if max(h,w)>980:
        scale=980./max(h,w)
        gray=cv.resize(gray,None,fx=scale,fy=scale,interpolation=cv.INTER_AREA)
    h,w=gray.shape
    ink=cv.adaptiveThreshold(gray,255,cv.ADAPTIVE_THRESH_GAUSSIAN_C,cv.THRESH_BINARY_INV,31,30)
    y,x=np.nonzero(ink)
    if len(y)<280 or len(y)>h*w*.36:
        return 0
    step=max(1,len(y)//36000)
    x=x[::step].astype('float32')-w*.5
    y=y[::step].astype('float32')+w*.2
    def score(a):
        counts=np.bincount((y-math.tan(math.radians(a))*x).astype(np.int32))
        return np.sum(counts**2)
    angle=max(range(-12,13),key=score)
    a=max((angle+j/10 for j in range(-7,8)),key=score)
    return a if abs(a)>=.32 and score(a)>score(0)*1.04 else 0


def gray_image(data,width,height):
    if width*height>5_000_000 or not data.startswith((b'\x89PNG',b'\xff\xd8\xff')):
        return
    try:
        import numpy as np
        from PIL import Image
        with Image.open(BytesIO(data),formats=("JPEG","PNG")) as im:
            if im.size!=(width,height):
                return
            return np.array(im.convert("L"))
    except (ImportError, OSError, ValueError):
        return


def enhance(data,width,height,scale_only=False):
    try:
        import cv2 as cv
        import numpy as np
    except ImportError:
        return
    gray=gray_image(data,width,height)
    if gray is None:
        return
    h,w=gray.shape
    # 字母疑似缺失时，保留较淡的笔画，避免锐化把 G 和 C 的区别抹掉。
    angle=0 if scale_only else watch_angle(gray,cv,np)
    if not scale_only:
        white=cv.GaussianBlur(gray,(0,0),max(6,min(24,max(h,w)/66)))
        gray=cv.divide(gray,white,scale=229)
        gray=cv.addWeighted(gray,1.7,cv.GaussianBlur(gray,(0,0),1.25),-.7,0)
    scale=max(1,min(2.2,2048/max(h,w)))
    if angle!=0 or scale!=1:
        a=math.radians(angle)
        out_w=math.ceil(scale*(w*abs(math.cos(a))+h*abs(math.sin(a))))
        out_h=math.ceil(scale*(w*abs(math.sin(a))+h*abs(math.cos(a))))
        m=cv.getRotationMatrix2D((w/2,h/2),angle,scale)
        m[0,2]+=(out_w-w)/2
        m[1,2]+=(out_h-h)/2
        gray=cv.warpAffine(gray,m,(out_w,out_h),flags=cv.INTER_CUBIC,borderValue=255)
    ok,buf=cv.imencode('.png',gray,[cv.IMWRITE_PNG_COMPRESSION,1])
    if ok:
        return buf.tobytes()
