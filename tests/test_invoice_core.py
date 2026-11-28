"""發票的計算:金額、營業稅、大寫、統一編號檢查碼。算錯會印錯發票,所以這裡測得細一點。"""
from decimal import Decimal

import pytest

import invoice_core as core


def test_round_half_up_rounds_half_away_from_zero():
    assert core.round_half_up(Decimal("0.5")) == 1
    assert core.round_half_up(Decimal("1.5")) == 2
    assert core.round_half_up(Decimal("2.5")) == 3        # 不是銀行家捨入的 2
    assert core.round_half_up(Decimal("2.4")) == 2


def test_parse_number():
    assert core.parse_number("1,234") == Decimal("1234")
    assert core.parse_number(" 12.5 ") == Decimal("12.5")
    assert core.parse_number("") is None
    assert core.parse_number("abc") is None
    assert core.parse_number(None) is None
    assert core.parse_number("Infinity") is None          # Decimal 吃得下,但不是金額


def test_format_number_drops_trailing_zeros_but_keeps_commas():
    assert core.format_number(Decimal("3000")) == "3,000"
    assert core.format_number(Decimal("12.50")) == "12.5"
    assert core.format_number(Decimal("12.00")) == "12"


def test_chinese_amount_fills_all_cells():
    assert core.chinese_amount(10500) == "零零零零壹零伍零零"
    assert len(core.chinese_amount(0)) == core.CHINESE_CELLS
    assert core.chinese_amount(123456789) == "壹貳叁肆伍陸柒捌玖"


def test_chinese_amount_rejects_out_of_range():
    with pytest.raises(ValueError):
        core.chinese_amount(10 ** core.CHINESE_CELLS)
    with pytest.raises(ValueError):
        core.chinese_amount(-1)


@pytest.mark.parametrize("tax_id", ["53212539", "04595257", "12345675"])
def test_valid_tax_id_accepts_real_numbers(tax_id):
    assert core.valid_tax_id(tax_id)


@pytest.mark.parametrize("tax_id", ["12345678", "1234567", "123456789", "abcdefgh", "", None])
def test_valid_tax_id_rejects_bad_numbers(tax_id):
    assert not core.valid_tax_id(tax_id)


def test_valid_tax_id_handles_the_seventh_digit_seven_rule():
    """第 7 碼是 7 時,7×4=28 可以算成 10 或 1,只要一種成立就算合法。
    00000074 的加總是 14(28 算 10),一般規則不過,改算 1 之後是 5,才過。"""
    assert core.valid_tax_id("00000074")
    assert core.valid_tax_id("00000079")
    assert core.valid_tax_id("10458575")                    # 第 7 碼是 7,一般規則本來就過
    assert not core.valid_tax_id("00000071")


@pytest.mark.parametrize("number,ok", [("AB12345678", True), ("ab12345678", False),
                                       ("A123456789", False), ("AB1234567", False), ("", False)])
def test_valid_invoice_no(number, ok):
    assert core.valid_invoice_no(number) is ok


def test_compute_rounds_each_row_then_adds_tax():
    rows = [("甲", "3", "kg", "33.33"), ("乙", "1", "kg", "100"), ("", "", "", "")]
    result = core.compute(rows)
    assert result["amounts"][:2] == [100, 100]              # 3 × 33.33 = 99.99 -> 100
    assert result["subtotal"] == 200
    assert result["tax"] == 10
    assert result["total"] == 210


def test_compute_uses_given_totals_without_recomputing():
    rows = [("甲", "1", "kg", "100")]
    result = core.compute(rows, {"subtotal": 1, "tax": 2, "total": 3})
    assert (result["subtotal"], result["tax"], result["total"]) == (1, 2, 3)


def test_build_values_leaves_empty_cells_out():
    values, result = core.build_values("某某公司", "53212539", 10, 5,
                                       [("甲", "2", "kg", "50")] + [("", "", "", "")] * 4)
    assert values["buyer"] == "某某公司"
    assert values["month"] == "10" and values["day"] == "05"
    assert values["qty1"] == "2kg" and values["amt1"] == "100"
    assert "name2" not in values and "qty2" not in values
    assert values["total"] == "105" and values["vmark"] == "V"
    assert result["tax"] == 5


def test_invoice_problems_flags_missing_and_bad_input():
    errors, warnings = core.invoice_problems("", "", 13, 5, [("", "", "", "")] * core.ROWS)
    assert "請選擇公司或輸入買受人" in errors
    assert "日期不正確" in errors
    assert "請至少輸入一個品項" in errors
    assert "這家公司沒有統一編號" in warnings


def test_invoice_problems_warns_on_bad_checksum_but_allows_printing():
    rows = [("甲", "1", "kg", "100")] + [("", "", "", "")] * 4
    errors, warnings = core.invoice_problems("某某", "12345678", 1, 1, rows)
    assert errors == []
    assert any("檢查碼" in w for w in warnings)


def test_merge_layout_keeps_defaults_for_missing_fields():
    layout = core.merge_layout({"fields": {"buyer": {"x": 123.0}}})
    assert layout["fields"]["buyer"]["x"] == 123.0
    assert layout["fields"]["taxid"] == core.default_layout()["fields"]["taxid"]


def test_merge_layout_replaces_outdated_defaults():
    """舊存檔裡算錯的字距要換成現在的預設,不能原樣留著。"""
    outdated = core.OUTDATED_DEFAULTS["taxid"]
    layout = core.merge_layout({"fields": {"taxid": dict(outdated)}})
    assert layout["fields"]["taxid"]["pitch"] == core.default_layout()["fields"]["taxid"]["pitch"]
    assert layout["fields"]["taxid"]["x"] == core.default_layout()["fields"]["taxid"]["x"]


def test_merge_layout_survives_rubbish():
    assert core.merge_layout(None) == core.default_layout()
    assert core.merge_layout({"page_w_mm": -5}) == core.default_layout()


def test_default_layout_without_a_form_is_still_handwritten():
    """舊的呼叫方式(不給表單)不能變成別種紙。"""
    assert core.default_layout()["form"] == core.HANDWRITTEN
    assert core.default_layout() == core.default_layout(core.HANDWRITTEN)


def test_register_form_is_the_cash_register_paper_size():
    layout = core.default_layout(core.REGISTER)
    assert (layout["page_w_mm"], layout["page_h_mm"]) == (76.0, 140.0)


def test_both_forms_have_exactly_the_same_cells():
    """少一格就是那一格永遠不會印出來,而且不會有人發現。"""
    handwritten = set(core.default_layout(core.HANDWRITTEN)["fields"])
    register = set(core.default_layout(core.REGISTER)["fields"])
    assert handwritten == register


def test_every_cell_fits_on_its_own_paper():
    """座標掉到紙外面,印出來就是被裁掉,不會報錯。"""
    for form in core.FORMS:
        layout = core.default_layout(form)
        page_w = layout["page_w_mm"] * core.MM
        page_h = layout["page_h_mm"] * core.MM
        for fid, field in layout["fields"].items():
            # 有字距的欄位要算到最後一格,靠右的 x 本身就是結束位置。
            end = field["x"] + (len(field["sample"]) - 1) * field["pitch"] + field["size"]
            assert 0 <= field["x"] <= page_w, f"{form} {fid} 的 x 在紙外面"
            assert end <= page_w, f"{form} {fid} 最後一格超出紙寬"
            assert 0 <= field["y"] <= page_h, f"{form} {fid} 的 y 在紙外面"


def test_unknown_form_falls_back_to_handwritten():
    assert core.default_layout("沒這種紙")["form"] == core.HANDWRITTEN


def test_saved_layout_without_a_form_is_read_as_handwritten():
    """舊版面檔沒有 form,不能被當成收銀機紙,否則調好的位置全毀。"""
    saved = {"page_w_mm": 210.0, "page_h_mm": 120.0, "fields": {}}
    assert core.merge_layout(saved)["form"] == core.HANDWRITTEN


def test_form_survives_a_save_and_load_round_trip():
    layout = core.default_layout(core.REGISTER)
    layout["fields"]["buyer"]["x"] = 33.0
    reloaded = core.merge_layout(core.layout_to_save(layout))
    assert reloaded["form"] == core.REGISTER
    assert reloaded["fields"]["buyer"]["x"] == 33.0
    assert (reloaded["page_w_mm"], reloaded["page_h_mm"]) == (76.0, 140.0)


def test_print_items_only_includes_filled_cells():
    layout = core.default_layout()
    items = core.print_items(layout, {"buyer": "某某公司", "taxid": ""})
    assert [i["text"] for i in items] == ["某某公司"]
