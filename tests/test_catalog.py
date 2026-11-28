"""公司與品項的新增、修改、刪除,以及蓋過匯入資料的那一層。"""
import catalog


def companies():
    return [{"name": "甲有限公司", "abbr": "甲", "taxid": "53212539", "code": "", "source": "自建"},
            {"name": "乙股份有限公司", "abbr": "乙", "taxid": "04595257", "code": "B1", "source": "霹靂六號"}]


# ---------------------------------------------------------------- 公司
def test_normalise_fills_abbr_and_marks_source():
    record = catalog.normalise_company({"name": " 丙公司 ", "taxid": " 12345675 "})
    assert record["name"] == "丙公司"
    assert record["abbr"] == "丙公司"          # 沒填簡稱就用全名
    assert record["taxid"] == "12345675"
    assert record["source"] == catalog.MINE


def test_normalise_drops_blank_optional_fields_but_keeps_the_core_ones():
    record = catalog.normalise_company({"name": "丁公司"})
    assert record["taxid"] == "" and record["code"] == ""
    assert "phone" not in record and "note" not in record


def test_problems_rejects_a_blank_name_and_an_exact_duplicate():
    errors, _ = catalog.company_problems({"name": ""}, companies())
    assert "請輸入公司全名" in errors
    errors, _ = catalog.company_problems({"name": "甲有限公司", "taxid": "53212539"}, companies())
    assert "清單裡已經有這家公司" in errors


def test_problems_warns_about_a_bad_checksum_and_similar_companies():
    _, notes = catalog.company_problems({"name": "新公司", "taxid": "12345678"}, companies())
    assert any("檢查碼" in n for n in notes)
    _, notes = catalog.company_problems({"name": "甲有限公司", "taxid": "99999999"}, companies())
    assert any("相近" in n for n in notes)


def test_editing_a_company_does_not_report_itself_as_a_duplicate():
    existing = companies()[0]
    errors, _ = catalog.company_problems(dict(existing, abbr="甲改"), companies(), existing)
    assert errors == []


def test_save_adds_a_new_company_at_the_front():
    mine = catalog.save_company([], {"name": "丙公司"})
    mine = catalog.save_company(mine, {"name": "丁公司"})
    assert [c["name"] for c in mine] == ["丁公司", "丙公司"]


def test_save_replaces_in_place_when_editing():
    mine = [{"name": "丙公司", "abbr": "丙", "taxid": "", "source": "自建"},
            {"name": "丁公司", "abbr": "丁", "taxid": "", "source": "自建"}]
    updated = catalog.save_company(mine, {"name": "丙公司", "abbr": "丙改"}, mine[0])
    assert [c["name"] for c in updated] == ["丙公司", "丁公司"]      # 順序不變
    assert updated[0]["abbr"] == "丙改"


def test_remove_company_matches_on_name_and_tax_id():
    mine = companies()
    assert catalog.remove_company(mine, mine[0]) == [mine[1]]
    assert catalog.remove_company(mine, {"name": "甲有限公司", "taxid": "別的"}) == mine


def test_only_self_made_companies_are_editable():
    assert catalog.editable({"source": catalog.MINE})
    assert not catalog.editable({"source": "霹靂六號"})
    assert not catalog.editable(None)


def test_override_hides_the_imported_row_and_restores_it_when_deleted():
    imported = companies()[1]
    entry = catalog.start_override(imported)
    assert entry["replaces"] == "乙股份有限公司"
    mine = catalog.save_company([], dict(entry, abbr="乙改"), imported)
    listed = catalog.apply_overrides(mine, companies())
    names = [c["name"] for c in listed]
    assert names.count("乙股份有限公司") == 1                        # 沒有變成兩筆
    assert next(c for c in listed if c["name"] == "乙股份有限公司")["abbr"] == "乙改"
    restored = catalog.apply_overrides(catalog.remove_company(mine, mine[0]), companies())
    assert next(c for c in restored if c["name"] == "乙股份有限公司")["abbr"] == "乙"


def test_apply_overrides_also_drops_an_imported_row_with_the_same_name():
    mine = [{"name": "甲有限公司", "abbr": "我的甲", "taxid": "", "source": "自建"}]
    listed = catalog.apply_overrides(mine, companies())
    assert [c["name"] for c in listed].count("甲有限公司") == 1


# ---------------------------------------------------------------- 品項
def test_normalise_product_splits_prices_and_drops_non_numbers():
    """視窗上打的逗號、空白、頓號都是分隔符號。"""
    product = catalog.normalise_product({"name": " 甲料 ", "prices": "100, 90 abc、300"})
    assert product["name"] == "甲料"
    assert product["unit"] == catalog.DEFAULT_UNIT
    assert product["prices"] == ["100", "90", "300"]


def test_normalise_product_strips_thousands_commas_from_stored_prices():
    """存檔裡的單價是一個一個的,"1,200" 是千分位,不是兩個價格。"""
    product = catalog.normalise_product({"name": "甲料", "prices": ["1,200", "85"]})
    assert product["prices"] == ["1200", "85"]


def test_normalise_product_removes_duplicate_prices_and_caps_the_list():
    product = catalog.normalise_product({"name": "甲", "prices": "10 10 " + " ".join(str(i) for i in range(20))})
    assert len(product["prices"]) == catalog.MAX_PRICES
    assert product["prices"].count("10") == 1


def test_product_problems_rejects_blank_and_duplicate_names():
    products = [{"name": "甲料", "unit": "kg", "prices": []}]
    assert "請輸入品名" in catalog.product_problems({"name": " "}, products)[0]
    assert any("已經有" in e for e in catalog.product_problems({"name": "甲料"}, products)[0])
    assert catalog.product_problems({"name": "甲料"}, products, products[0])[0] == []


def test_product_problems_notes_prices_that_will_be_dropped():
    _, notes = catalog.product_problems({"name": "乙料", "prices": "100, abc"}, [])
    assert any("abc" in n for n in notes)


def test_save_and_remove_product_keep_the_list_sorted_by_pronunciation():
    """照拼音排:甲(jia)在乙(yi)前面,照字碼排就會相反。"""
    products = catalog.save_product([], {"name": "乙料"})
    products = catalog.save_product(products, {"name": "甲料"})
    assert [p["name"] for p in products] == ["甲料", "乙料"]
    renamed = catalog.save_product(products, {"name": "丙料"}, products[0])
    assert sorted(p["name"] for p in renamed) == sorted(["丙料", "乙料"])
    assert catalog.remove_product(renamed, {"name": "乙料"}) == [p for p in renamed if p["name"] == "丙料"]


def test_from_invoices_builds_products_and_collects_prices():
    invoices = [{"time": "2026-01-02", "rows": [{"name": "甲料", "unit": "kg", "price": "85"},
                                                {"name": "乙料", "unit": "桶", "price": "1,200"}]},
                {"time": "2026-01-01", "rows": [{"name": "甲料", "unit": "kg", "price": "90"}]}]
    products, added, priced = catalog.from_invoices(invoices, [])
    assert added == 2 and priced == 3
    by_name = {p["name"]: p for p in products}
    assert by_name["甲料"]["prices"] == ["85", "90"]
    assert by_name["乙料"]["unit"] == "桶"
    assert by_name["乙料"]["prices"] == ["1200"]


def test_from_invoices_leaves_existing_products_alone_when_nothing_is_new():
    products = [{"name": "甲料", "unit": "kg", "prices": ["85"]}]
    invoices = [{"time": "2026-01-01", "rows": [{"name": "甲料", "unit": "kg", "price": "85"}]}]
    again, added, priced = catalog.from_invoices(invoices, products)
    assert (added, priced) == (0, 0)
    assert again == products


def test_from_invoices_ignores_rows_without_a_name():
    products, added, _ = catalog.from_invoices([{"time": "x", "rows": [{"name": " ", "price": "5"}]}], [])
    assert products == [] and added == 0


# ---------------------------------------------------------------- 單位
def test_normalise_units_trims_drops_blanks_and_keeps_order():
    assert catalog.normalise_units([" kg ", "", "箱", "kg", None, "式"]) == ["kg", "箱", "式"]


def test_normalise_units_survives_rubbish():
    assert catalog.normalise_units(None) == []
    assert catalog.normalise_units("kg") == []


def test_normalise_units_caps_the_list():
    assert len(catalog.normalise_units([str(i) for i in range(catalog.MAX_UNITS + 10)])) == catalog.MAX_UNITS


def test_default_unit_is_the_first_one_and_falls_back_to_kg():
    assert catalog.default_unit(["箱", "kg"]) == "箱"
    assert catalog.default_unit([]) == catalog.DEFAULT_UNIT


def test_unit_choices_adds_units_only_products_use():
    """品項在用的單位沒出現在下拉選單裡,那一列就選不到,使用者只會覺得單位不見了。"""
    choices = catalog.unit_choices(["kg"], [{"unit": "式"}, {"unit": "kg"}, {"unit": ""}])
    assert choices == ["kg", "式"]


def test_unit_choices_without_a_saved_list_still_offers_something():
    assert catalog.unit_choices([], []) == [catalog.DEFAULT_UNIT]
    assert catalog.unit_choices([], [{"unit": "箱"}]) == ["箱"]


def test_save_unit_adds_without_duplicating():
    assert catalog.save_unit(["kg"], " 箱 ") == ["kg", "箱"]
    assert catalog.save_unit(["kg", "箱"], "箱") == ["kg", "箱"]
    assert catalog.save_unit(["kg"], "   ") == ["kg"]


def test_save_unit_edits_in_place_without_moving_it():
    assert catalog.save_unit(["kg", "箱", "式"], "盒", "箱") == ["kg", "盒", "式"]


def test_save_unit_merges_when_renamed_onto_an_existing_one():
    """改成清單裡已經有的名稱,不能變成兩筆一樣的。"""
    assert catalog.save_unit(["kg", "箱"], "kg", "箱") == ["kg"]


def test_remove_unit():
    assert catalog.remove_unit(["kg", "箱"], "kg") == ["箱"]
    assert catalog.remove_unit(["kg"], "沒這個") == ["kg"]


def test_set_default_unit_moves_it_to_the_front():
    assert catalog.set_default_unit(["kg", "箱", "式"], "式") == ["式", "kg", "箱"]
    assert catalog.set_default_unit(["kg"], "沒這個") == ["kg"]
# ---------------------------------------------------------------- ERP 單位對應
def test_normalise_unit_map_trims_and_drops_half_filled_rows():
    assert catalog.normalise_unit_map({" Kg ": " kg ", "Box": "", "": "箱", "Nos": "式"}) == {"Kg": "kg", "Nos": "式"}


def test_normalise_unit_map_survives_rubbish():
    assert catalog.normalise_unit_map(None) == {}
    assert catalog.normalise_unit_map([("Kg", "kg")]) == {}
    assert catalog.normalise_unit_map({"Kg": None, 1: "kg"}) == {}


def test_save_unit_map_adds_and_overwrites():
    assert catalog.save_unit_map({}, "Kg", "kg") == {"Kg": "kg"}
    assert catalog.save_unit_map({"Kg": "kg"}, "Kg", "公斤") == {"Kg": "公斤"}


def test_save_unit_map_renaming_the_erp_side_drops_the_old_key():
    """改了 ERP 那一邊,舊的鍵要跟著消失,不然會留一筆對不到的對應。"""
    assert catalog.save_unit_map({"Kg": "kg"}, "KG", "kg", "Kg") == {"KG": "kg"}


def test_save_unit_map_ignores_half_filled_input():
    assert catalog.save_unit_map({"Kg": "kg"}, "Box", "") == {"Kg": "kg"}


def test_remove_unit_map():
    assert catalog.remove_unit_map({"Kg": "kg", "Nos": "式"}, "Kg") == {"Nos": "式"}
    assert catalog.remove_unit_map({"Kg": "kg"}, "沒這個") == {"Kg": "kg"}
