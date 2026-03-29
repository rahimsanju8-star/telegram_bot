import re
import os


def extract_chapter_from_filename(filename: str) -> float | None:
    """Try to extract chapter number from filename."""
    name = os.path.splitext(filename)[0]
    # Patterns: ch12, chapter12, bob12, ep12, episode12, c12
    patterns = [
        r'(?:chapter|ch|bob|episode|ep|c)[_\s\-]*(\d+(?:\.\d+)?)',
        r'(\d+(?:\.\d+)?)[_\s\-]*(?:chapter|bob)',
        r'(?:^|[_\s\-])(\d+(?:\.\d+)?)(?:[_\s\-]|$)',
    ]
    for p in patterns:
        m = re.search(p, name, re.IGNORECASE)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                pass
    return None


def format_chapter_num(num: float) -> str:
    return str(int(num)) if num == int(num) else str(num)


def split_long_text(text: str, max_len: int = 4096) -> list[str]:
    parts = []
    while len(text) > max_len:
        cut = text.rfind('\n', 0, max_len)
        if cut == -1:
            cut = max_len
        parts.append(text[:cut])
        text = text[cut:]
    parts.append(text)
    return parts
