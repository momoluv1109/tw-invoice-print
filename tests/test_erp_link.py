"""ERP 發票換成列印紀錄時,單位要照對應表換。網路那一段不在這裡測。"""
import erp_link


def raw_invoice(uom="Kg"):
    """一張算得剛好的 ERP 發票:10 × 85 = 850,稅 43,合計 893。"""
    return {
        "posting_date": "2026-11-28", "name": "SINV-0001", "tw_invoice_no": "", "company": "甲公司",
        "customer_name": "乙股份有限公司", "tax_id": "53212539",
        "net_total": 850, "total_taxes_and_charges": 43, "grand_total": 893,
        "lines": [{"item_code": "A1", "item_name": "品項甲", "qty": 10, "uom": uom, "rate": 85, "amount": 850}],
    }


def unit_of(record):
    return record["rows"][0]["unit"]


def test_without_a_map_the_builtin_one_is_used():
    """沒給對應表就照舊:ERP 的 Kg 印成 kg。"""
    assert unit_of(erp_link.to_record(raw_invoice(), {})) == "kg"


def test_an_empty_map_means_no_mapping_at_all():
    """刻意清空對應表,不能偷偷換回內建的 Kg→kg,否則使用者刪不掉那一筆。"""
    assert unit_of(erp_link.to_record(raw_invoice(), {}, {})) == "Kg"


def test_the_map_decides_what_gets_printed():
    assert unit_of(erp_link.to_record(raw_invoice(), {}, {"Kg": "公斤"})) == "公斤"


def test_an_unmapped_unit_prints_as_erp_sent_it():
    assert unit_of(erp_link.to_record(raw_invoice("Nos"), {}, {"Kg": "kg"})) == "Nos"


def test_the_products_own_unit_wins_over_the_map():
    """品項自己填了單位就以品項為準,對應表只管品項沒填的時候。"""
    item_names = {"A1": {"name": "品項甲", "unit": "箱"}}
    assert unit_of(erp_link.to_record(raw_invoice(), item_names, {"Kg": "公斤"})) == "箱"


def test_the_record_still_adds_up_whatever_the_unit_says():
    """換單位不能影響金額,不然會印錯錢。"""
    record = erp_link.to_record(raw_invoice(), {}, {"Kg": "公斤"})
    assert record["total"] == "893" and record["problem"] == ""
