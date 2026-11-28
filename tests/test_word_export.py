"""匯出 Word:RTF 跳脫與檔名規則。檔名要和現有的 Word 發票一致,否則舊檔會對不起來。"""
import datetime

import word_export


def test_escape_turns_non_ascii_into_rtf_unicode():
    assert word_export._escape("AB") == "AB"
    assert word_export._escape("中") == "\\u20013?"
    assert word_export._escape("a\\b{c}") == "a\\\\b\\{c\\}"
    assert word_export._escape("a\nb") == "a\\line b"


def test_clean_file_name_drops_characters_windows_rejects():
    assert word_export.clean_file_name('德澤/全泰:1*2?"<>|') == "德澤全泰12"
    assert word_export.clean_file_name("  德澤  ") == "德澤"


def test_invoice_date_picks_the_year_closest_to_the_print_time():
    """12/31 的發票隔年 1 月才匯出,年份要算前一年。"""
    record = {"time": "2027-01-03T10:00:00", "month": 12, "day": 31}
    assert word_export.invoice_date(record) == datetime.date(2026, 12, 31)
    record = {"time": "2026-10-05T10:00:00", "month": 10, "day": 5}
    assert word_export.invoice_date(record) == datetime.date(2026, 10, 5)


def test_name_stem_follows_the_existing_word_file_habit():
    one_row = {"time": "2026-10-05T09:00:00", "month": 10, "day": 5, "abbr": "德澤", "rows": [{}]}
    assert word_export.name_stem(one_row) == "德澤20261005"
    three_rows = {"time": "2026-10-21T09:00:00", "month": 10, "day": 21, "abbr": "全泰", "rows": [{}, {}, {}]}
    assert word_export.name_stem(three_rows) == "全泰20261021(3行)"


def test_name_stem_falls_back_to_the_buyer_then_to_a_default():
    record = {"time": "2026-10-05T09:00:00", "month": 10, "day": 5, "buyer": "某某公司", "rows": [{}]}
    assert word_export.name_stem(record).startswith("某某公司")
    assert word_export.name_stem({"time": "2026-10-05T09:00:00", "month": 10, "day": 5}).startswith("發票")


def test_unique_stem_adds_a_suffix_after_the_date():
    taken = {"福成20260804.doc"}.__contains__
    assert word_export.unique_stem("福成20260804", ".doc", taken) == "福成20260804-2"
    taken = {"福成20260804.doc", "福成20260804-2.doc"}.__contains__
    assert word_export.unique_stem("福成20260804", ".doc", taken) == "福成20260804-3"


def test_unique_stem_keeps_the_row_count_after_the_suffix():
    taken = {"全泰20261021(3行).doc"}.__contains__
    assert word_export.unique_stem("全泰20261021(3行)", ".doc", taken) == "全泰20261021-2(3行)"


def test_unique_names_avoids_clashes_inside_one_export():
    files = [("德澤20261005", ".doc"), ("德澤20261005", ".doc"), ("德澤20261005", ".doc")]
    assert word_export.unique_names("", files) == [("德澤20261005", ".doc"), ("德澤20261005-2", ".doc"),
                                                   ("德澤20261005-3", ".doc")]
