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


# ---------------------------------------------------------------- 單價位數、數量單價、印章

ROW = [("鋼筋", "3", "kg", "12.345")]


def test_format_price_pads_to_the_chosen_places():
    assert core.format_price(Decimal("85"), 0) == "85"
    assert core.format_price(Decimal("85"), 2) == "85.00"
    assert core.format_price(Decimal("1234.5"), 1) == "1,234.5"
    assert core.format_price(Decimal("12.345"), 2) == "12.35"       # 四捨五入,不是銀行家捨入
    assert core.format_price(Decimal("12.5"), 0) == "13"
    assert core.format_price(Decimal("12.50"), None) == "12.5"      # 沒選位數:和以前一樣


def test_amount_uses_the_rounded_price_so_the_printout_adds_up():
    values, result = core.build_values("甲公司", "", 1, 2, ROW, price_places=0)
    assert values["price1"] == "12"
    assert result["amounts"] == [36]                            # 3 × 12,不是 3 × 12.345
    values, result = core.build_values("甲公司", "", 1, 2, ROW, price_places=2)
    assert values["price1"] == "12.35"
    assert result["amounts"] == [37]                            # 3 × 12.35 = 37.05


def test_without_places_the_price_prints_as_typed():
    values, result = core.build_values("甲公司", "", 1, 2, ROW)
    assert values["price1"] == "12.345"
    assert result["amounts"] == [37]


def test_hiding_qty_and_price_keeps_name_and_amount():
    values, _ = core.build_values("甲公司", "", 1, 2, ROW, show_qty_price=False)
    assert "qty1" not in values and "price1" not in values
    assert values["name1"] == "鋼筋" and values["amt1"] == "37" and values["total"] == "39"


def test_rounding_the_price_is_a_warning_and_rounding_to_zero_is_an_error():
    _, warnings = core.invoice_problems("甲公司", "", 1, 2, ROW, price_places=1)
    assert any("12.3" in w for w in warnings)
    errors, _ = core.invoice_problems("甲公司", "", 1, 2, [("鋼筋", "3", "kg", "0.4")], price_places=0)
    assert "第 1 列單價不正確" in errors
    _, warnings = core.invoice_problems("甲公司", "", 1, 2, [("鋼筋", "3", "kg", "85")], price_places=2)
    assert warnings == ["這家公司沒有統一編號"]                   # 85 -> 85.00 沒有變,不必提醒


def test_every_form_has_a_stamp_that_is_not_printed_as_text():
    for form in core.FORMS:
        layout = core.default_layout(form)
        stamp = layout["fields"][core.STAMP]
        assert stamp["kind"] == "image"
        assert stamp["x"] + stamp["w"] * core.MM <= layout["page_w_mm"] * core.MM
        items = core.print_items(layout, {core.STAMP: "x", **core.sample_values(layout)})
        assert all(item.get("kind") != "image" for item in items)


def test_stamp_width_is_saved_and_clamped():
    layout = core.default_layout()
    layout["fields"][core.STAMP]["w"] = 33.0
    saved = core.layout_to_save(layout)
    assert saved["fields"][core.STAMP]["w"] == 33.0
    assert "w" not in saved["fields"]["buyer"]
    assert core.merge_layout(saved)["fields"][core.STAMP]["w"] == 33.0
    saved["fields"][core.STAMP]["w"] = 999
    assert core.merge_layout(saved)["fields"][core.STAMP]["w"] == core.STAMP_WIDTH_RANGE[1]


def test_old_layouts_without_a_stamp_get_the_default_one():
    saved = core.layout_to_save(core.default_layout())
    del saved["fields"][core.STAMP]
    assert core.merge_layout(saved)["fields"][core.STAMP] == core.default_layout()["fields"][core.STAMP]


def test_stamp_keeps_the_image_aspect_ratio():
    layout = core.default_layout()
    layout["fields"][core.STAMP]["w"] = 40.0
    item = core.stamp_item(layout, {"width": 200, "height": 100, "bgr": b""})
    assert item["kind"] == "image"
    assert item["w"] == pytest.approx(40 * core.MM)
    assert item["h"] == pytest.approx(20 * core.MM)
    assert core.stamp_size(layout, None) == (pytest.approx(40 * core.MM),) * 2
