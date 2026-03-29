"""
chapter_detection.py
====================
OCR matnidan bob raqamini aniqlash.

Qo'llab-quvvatlanadigan tillar:
  O'zbek:  bob / bop / bab / bap / qism + raqam
  Ingliz:  chapter / ch / episode / ep / vol / part + raqam
  Rus:     глава / гл / часть / ч + raqam
  Koreys:  9화 / 제9화
  Xitoy:   第9话 / 第9章
  Yapon:   第9話 / 第9章
  Nom+raqam: "Solo Leveling 9" → 9
"""

import re

# ── BARCHA TILLAR KALIT SO'ZLARI ─────────────────────────────────────────────

CHAPTER_KEYWORDS = [
    # O'zbek
    r'bob', r'bob\.?',
    r'bop', r'bop\.?',
    r'bab', r'bab\.?',
    r'bap', r'bap\.?',
    r'qism',
    # Ingliz
    r'chapter', r'ch\.?',
    r'episode', r'ep\.?',
    r'vol\.?', r'volume',
    r'part',
    # Rus
    r'глава', r'гл\.?',
    r'часть', r'ч\.?',
    # Koreys
    r'화', r'제',
    # Xitoy/Yapon
    r'第', r'话', r'章', r'話',
]

# ── YOLG'ON MUSBAT FILTRLAR ───────────────────────────────────────────────────

DIALOGUE_FILTERS = [
    r'\d+\s*yosh',
    r'\d+\s*kun',
    r'\d+\s*yil',
    r'\d+\s*metr',
    r'\d+\s*km',
    r'\d+\s*%',
    r'\d+\s*won',
    r'\d+\s*yen',
    r'\d+\s*лет',
    r'\d+\s*год',
    r'\$\d+',
    r'©\s*\d+',
    r'\d{4}',          # 4 xonali raqam (yillar)
]

# ── COMPILED PATTERNLAR ───────────────────────────────────────────────────────

_KW_BEFORE = re.compile(
    r'(?:' + '|'.join(CHAPTER_KEYWORDS) + r')\s*[.\-:_\s]?\s*(\d{1,4}(?:\.\d{1,2})?)',
    re.IGNORECASE | re.UNICODE,
)

_KW_AFTER = re.compile(
    r'(\d{1,4})\s*(?:화|話|章|话)',
    re.UNICODE,
)

_FALSE_POS = re.compile('|'.join(DIALOGUE_FILTERS), re.IGNORECASE | re.UNICODE)
_HTML = re.compile(r'<[^>]+>')
_ISOLATED = re.compile(r'(?<!\d)(\d{1,4})(?!\d)')

_TITLE_END_NUM = re.compile(
    r'^[A-Za-z\u0400-\u04FF\uAC00-\uD7AF\u4E00-\u9FFF\u0400-\u04FF]'
    r'[^\n]{0,60}\s(\d{1,4})\s*$',
    re.MULTILINE | re.UNICODE,
)

CHAPTER_MIN = 0      # 0 ham bob raqami bo'lishi mumkin
CHAPTER_MAX = 2000


def _valid(val: float) -> bool:
    return CHAPTER_MIN <= val <= CHAPTER_MAX


def detect_chapter_number(ocr_text: str) -> float | None:
    """
    OCR matnidan bob raqamini aniqlaydi.

    Prioritet:
      1. Kalit so'z + raqam  (chapter 9, bob 9, bop 9, 9화, 第9話, глава 9)
      2. Raqam + kalit so'z  (9화, 9話)
      3. Sarlavha satri: nom + raqam  (Solo 9, Solo Leveling 9)
      4. Birinchi 2 satrdagi yolg'iz raqam
      5. Birinchi 6 satrdagi yolg'iz raqam
    """
    if not ocr_text or not ocr_text.strip():
        return None

    clean = _HTML.sub(' ', ocr_text)
    clean = _FALSE_POS.sub(' ', clean)
    lines = [ln.strip() for ln in clean.splitlines() if ln.strip()]
    full = '\n'.join(lines)

    # 1. Kalit so'z oldin
    m = _KW_BEFORE.search(full)
    if m:
        try:
            val = float(m.group(1))
            if _valid(val):
                return val
        except ValueError:
            pass

    # 2. Raqam keyin (9화, 9話)
    m = _KW_AFTER.search(full)
    if m:
        try:
            val = float(m.group(1))
            if _valid(val):
                return val
        except ValueError:
            pass

    # 3. Sarlavha satri oxiridagi raqam (birinchi 3 satr)
    first_lines = '\n'.join(lines[:3])
    m = _TITLE_END_NUM.search(first_lines)
    if m:
        try:
            val = float(m.group(1))
            if _valid(val):
                return val
        except ValueError:
            pass

    # 4. Birinchi 2 satr
    for line in lines[:2]:
        for n in _ISOLATED.findall(line):
            try:
                val = float(n)
                if _valid(val):
                    return val
            except ValueError:
                pass

    # 5. Birinchi 6 satr
    for line in lines[:6]:
        for n in _ISOLATED.findall(line):
            try:
                val = float(n)
                if _valid(val):
                    return val
            except ValueError:
                pass

    return None
