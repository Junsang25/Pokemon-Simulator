"""한국어 조사 처리."""


def _has_batchim(word: str):
    for ch in reversed(word):
        if '가' <= ch <= '힣':
            return (ord(ch) - 0xAC00) % 28 != 0
        if ch.isdigit():
            return ch in '013678'
        if ch.isalpha():
            return None
    return None


def josa(word: str, pair: str) -> str:
    """josa('팽도리', '이/가') -> '팽도리가'"""
    a, b = pair.split('/')
    bt = _has_batchim(word)
    if bt is None:
        return f'{word}{a}({b})'
    if pair == '으로/로':
        last = word[-1]
        if '가' <= last <= '힣' and (ord(last) - 0xAC00) % 28 == 8:  # ㄹ 받침
            return word + '로'
    return word + (a if bt else b)
