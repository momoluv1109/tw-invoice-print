"""公司搜尋:打字、同音字、拼音、字首都找得到。

同音規則沿用 ERP 的 tw_search(見 tw_fuzzy.py),王大明、汪達名、wangdaming、wang da ming
都會變成 wandamin。這裡多一個限制:要從某個字的開頭對起,「安」才不會找到「光」(guan)。
"""
import os
import re
import sys
from collections import namedtuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import tw_fuzzy as fuzzy  # noqa: E402  需要先把 vendor 加進路徑

ALIAS_SPLIT = re.compile(r"[,,、;;\s]+")
HAS_DIGIT = re.compile(r"\d")
LETTERS_ONLY = re.compile(r"[A-Za-z\s]+")
# 排名,越小越前面:完全相同、開頭相同、包含這段文字、同音且從名稱開頭對起、其他同音
EXACT, STARTS, CONTAINS, SOUND_START, SOUND = range(5)

Key = namedtuple("Key", "sound starts initials")
Entry = namedtuple("Entry", "names text keys")


def make_keys(names):
    """每個名稱的同音資料:合併後的拼音、每個字從第幾碼開始、字首。"""
    keys = {}
    for name in names:
        core = fuzzy.core_name(name)
        parts = [fuzzy.fuzzy_syllable(s) for run in fuzzy.HAN.findall(core) for s in fuzzy.lazy_pinyin(run)]
        sound, starts = "", set()
        for part in parts:
            starts.add(len(sound))
            sound += part
        if sound:
            keys[sound] = Key(sound, starts, "".join(p[0] for p in parts if p))
    return list(keys.values())


def split_aliases(text):
    return [a for a in ALIAS_SPLIT.split(text or "") if a]


def company_names(company):
    return [company["name"], company.get("abbr", "")] + split_aliases(company.get("aliases"))


def build_index(companies):
    index = []
    for c in companies:
        names = [n.lower() for n in (c["name"], c.get("abbr"), c.get("code")) if n]
        text = " ".join(str(c.get(k) or "") for k in ("code", "abbr", "name", "taxid", "aliases")).lower()
        index.append(Entry(names, text, make_keys(company_names(c))))
    return index


class Matcher:
    """一個搜尋字詞。"""

    def __init__(self, term):
        self.text = term.strip().lower()
        # 有數字的是檔名、日期或統編,只比對文字:「範例20261022」不該找出這家公司的每一張
        self.sound, self.initials = ("", "") if HAS_DIGIT.search(term) else fuzzy.query_keys(term)

    def sound_hit(self, keys):
        for key in keys:
            if self.initials and self.initials in key.initials:
                return True
            if self.sound and _at_syllable_start(key, self.sound):
                return True
        return False

    def rank(self, entry):
        """這家公司排第幾級;不符合回傳 None。"""
        if self.text in entry.names:
            return EXACT
        if any(name.startswith(self.text) for name in entry.names):
            return STARTS
        if self.text in entry.text:
            return CONTAINS
        if self.sound and any(key.sound.startswith(self.sound) for key in entry.keys):
            return SOUND_START
        return SOUND if self.sound_hit(entry.keys) else None


def _at_syllable_start(key, sound):
    at = key.sound.find(sound)
    while at >= 0:
        if at in key.starts:
            return True
        at = key.sound.find(sound, at + 1)
    return False


def matchers_for(text):
    """空白分開的每一段都要符合;全是英文字母時當成一整串拼音,sheng tai 等於 shengtai。"""
    text = text.strip()
    if not text:
        return []
    return [Matcher(text)] if LETTERS_ONLY.fullmatch(text) else [Matcher(term) for term in text.split()]


def search(index, text):
    """回傳符合的公司位置,最符合的在前。"""
    matchers = matchers_for(text)
    if not matchers:
        return list(range(len(index)))
    found = []
    for position, entry in enumerate(index):
        ranks = [m.rank(entry) for m in matchers]
        if None not in ranks:
            found.append((max(ranks), position))
    return [position for _, position in sorted(found)]
