"""Small, scale-normalized text descriptors for the Chinese Garden UI."""
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np


# Reference rectangles in a 2560x1440 client. Only button lettering is learned.
REGIONS = {
    'skip': (1460,1124,1552,1180),
    'refresh': (576,1124,668,1180),
    'next': (2176,1240,2452,1304),
    'week': (92,60,260,108),
    'details': (92,296,260,344),
    'stage': (148,132,244,176),
}
BOARD_TEXT = (.049,.084,.145,.18)
NEXT = (.903,.882)
CONFIRM = (.770,.8)


@lru_cache(maxsize=1)
def _templates():
    try:
        with np.load(Path(__file__).parent/'assets'/'garden-text.npz', allow_pickle=False) as data:
            return dict(data)
    except (OSError,ValueError):
        return {}


def descriptor(image, name, pad=0):
    """Downsample only the search area, keeping a small margin for UI shifts."""
    x,y,r,b = REGIONS[name]
    w,h = image.size
    left,top = round((x-pad)*w/2560),round((y-pad)*h/1440)
    roi = image.crop((left,top,left+int((r-x+2*pad)*w/2560),top+int((b-y+2*pad)*h/1440)))
    return cv2.resize(np.asarray(roi.convert('L')), ((r-x)//2+pad,(b-y)//2+pad),
                      interpolation=cv2.INTER_AREA)


def _matches(image, name):
    template = _templates().get(name)
    if template is None:
        return False
    area = descriptor(image,name,12)
    score = cv2.matchTemplate(area,template,cv2.TM_CCOEFF_NORMED)
    return score.max() >= .84


def fast_page(image):
    w,h = image.size
    if w < 960 or abs(w/h-16/9) > .015:
        return None
    if _matches(image,'skip') and _matches(image,'refresh'):
        return 'reward'
    if _matches(image,'next') and _matches(image,'week') and _matches(image,'details'):
        return 'board'
    return None


def board_rows(image, rows):
    """At lower resolutions the OCR engine separates '阶段：' from '4/7'."""
    import re
    w,h = image.size
    if not _matches(image,'stage'):
        return rows
    return [('阶段：'+text if .097 < x/w < .134 and .09 < y/h < .13
             and re.fullmatch(r'[1-7]/7',text) else text,score,(x,y))
            for text,score,(x,y) in rows]


def reward_button(image, point=CONFIRM):
    """Classify the button background separately from its text and animations."""
    x,y = point
    w,h = image.size
    if not (.69 < x < .85 and .72 < y < .88):
        return None
    patch = image.crop((int((x-.07)*w),int((y-.018)*h),int((x+.07)*w),int((y+.018)*h)))
    rgb = np.asarray(patch.convert('RGB'),dtype=np.int16)
    for state,color in [('active',(169,204,120)),('active',(210,237,161)),('inactive',(115,139,81))]:
        if (np.abs(rgb-color).max(axis=2) < 23).mean() > .55:
            return state
    return None
