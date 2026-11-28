"""公司與品項的資料:新增、修改、刪除,以及從發票紀錄整理出品項。不含任何視窗程式碼。

公司來自三個地方:自己建的(my_companies.json)、匯入的清單(companies.json)、ERP。
只有自己建的可以改;改匯入或 ERP 的公司時,會在 my_companies.json 存一筆蓋過原本那筆,
記在 replaces 欄,刪掉這筆就恢復原狀。品項全部存在 products.json,自己建自己改。
"""
import re

import invoice_core as core
from company_search import fuzzy

MINE = "自建"
COMPANY_FIELDS = ("name", "abbr", "taxid", "code", "form", "contact", "phone", "ship_addr", "note")
FORMS = ("", "三聯式", "二聯式")
PRODUCT_FIELDS = ("name", "unit", "prices", "note")
DEFAULT_UNIT = "kg"             # 單位清單空的時候用這個,不是寫死的預設
MAX_PRICES = 8                  # 一個品項記幾個常用單價
MAX_UNITS = 30                  # 單位清單最多幾個
PRICE_SPLIT = re.compile(r"[,,、\s]+")


# ---------------------------------------------------------------- 單位
# 單位清單存在 units.json,就是一串字。排在最前面的那個是新的一列預設帶的單位。
def normalise_units(raw):
    """把存檔的單位清單整理乾淨:去頭尾空白、丟掉空的、去掉重複的,順序保持原樣。"""
    found = []
    for value in raw if isinstance(raw, (list, tuple)) else ():
        # 只收字串。str(None) 是 "None",會變成一個叫 None 的單位。
        unit = value.strip() if isinstance(value, str) else ""
        if unit and unit not in found:
            found.append(unit)
    return found[:MAX_UNITS]


def default_unit(units):
    """新的一列要帶哪個單位:清單第一個;清單是空的就用 kg。"""
    clean = normalise_units(units)
    return clean[0] if clean else DEFAULT_UNIT


def unit_choices(units, products):
    """下拉選單要出現的單位:自己維護的清單,加上品項用到但清單裡沒有的,都空的才補 kg。

    舊的存檔沒有 units.json,這樣至少還看得到品項在用的單位,不會突然只剩一個。
    """
    choices = normalise_units(units)
    for product in products or ():
        unit = str((product or {}).get("unit") or "").strip()
        if unit and unit not in choices:
            choices.append(unit)
    return choices or [DEFAULT_UNIT]


def save_unit(units, unit, editing=None):
    """新增或改一個單位,回傳新的清單。editing 有給就改那一筆,位置不動。"""
    unit = str(unit or "").strip()
    clean = normalise_units(units)
    if not unit:
        return clean
    if editing in clean:
        if unit in clean and unit != editing:
            return [u for u in clean if u != editing]    # 改成清單裡已經有的,等於把這筆併掉
        clean[clean.index(editing)] = unit
        return clean
    return clean if unit in clean else (clean + [unit])[:MAX_UNITS]


def remove_unit(units, unit):
    return [u for u in normalise_units(units) if u != unit]


def set_default_unit(units, unit):
    """把一個單位移到最前面,它就成為新列的預設。不在清單裡就原樣回傳。"""
    clean = normalise_units(units)
    if unit not in clean:
        return clean
    return [unit] + [u for u in clean if u != unit]


def normalise_unit_map(raw):
    """ERP 單位對應表:{ERP 的寫法: 發票上的寫法}。兩邊都要有字才算一筆。"""
    clean = {}
    for key, value in (raw.items() if isinstance(raw, dict) else ()):
        if isinstance(key, str) and isinstance(value, str):
            erp, printed = key.strip(), value.strip()
            if erp and printed:
                clean[erp] = printed
    return clean


def save_unit_map(mapping, erp, printed, editing=None):
    """新增或改一筆對應。editing 是原本的 ERP 寫法,有給就把那一筆換掉。"""
    clean = normalise_unit_map(mapping)
    erp, printed = str(erp or "").strip(), str(printed or "").strip()
    if editing and editing != erp:
        clean.pop(editing, None)
    if erp and printed:
        clean[erp] = printed
    return clean


def remove_unit_map(mapping, erp):
    clean = normalise_unit_map(mapping)
    clean.pop(erp, None)
    return clean


# ---------------------------------------------------------------- 公司
def normalise_company(entry):
    """把視窗上填的內容整理成一筆公司資料。"""
    clean = {key: str(entry.get(key) or "").strip() for key in COMPANY_FIELDS}
    clean["abbr"] = clean["abbr"] or clean["name"]
    clean["source"] = MINE
    if entry.get("replaces"):
        clean["replaces"] = str(entry["replaces"]).strip()
    return {key: value for key, value in clean.items() if value or key in ("name", "abbr", "taxid", "code", "source")}


def company_problems(entry, companies, editing=None):
    """回傳 (不能存的原因, 只是提醒的事項)。editing 是正在修改的那一筆,比對時會略過它。"""
    name, tax_id = entry.get("name", "").strip(), entry.get("taxid", "").strip()
    errors, notes = [], []
    if not name:
        errors.append("請輸入公司全名")
    others = [c for c in companies if c is not editing and not _same_company(c, editing)]
    if any(c["name"] == name and c.get("taxid", "") == tax_id for c in others):
        errors.append("清單裡已經有這家公司")
    if tax_id and not core.valid_tax_id(tax_id):
        notes.append(f"統一編號 {tax_id} 檢查碼不正確")
    similar = [c for c in others if c["name"] == name or (tax_id and c.get("taxid") == tax_id)]
    if similar:
        notes.append("清單裡已有相近的公司:" + "、".join(f"{c['name']} {c.get('taxid', '')}".strip() for c in similar[:3]))
    return errors, notes


def _same_company(one, other):
    if one is None or other is None:
        return False
    return one.get("name") == other.get("name") and one.get("taxid", "") == other.get("taxid", "")


def save_company(mine, entry, editing=None):
    """回傳加上這筆之後的 my_companies.json 內容。editing 有給就取代那一筆,否則排在最前面。"""
    record = normalise_company(entry)
    rest = [c for c in mine if not _same_company(c, editing)]
    if editing is not None and len(rest) < len(mine):
        at = next(i for i, c in enumerate(mine) if _same_company(c, editing))
        return rest[:at] + [record] + rest[at:]
    return [record] + rest


def remove_company(mine, company):
    return [c for c in mine if not _same_company(c, company)]


def editable(company):
    """自己建的和蓋過原本那筆的才能改。"""
    return bool(company) and company.get("source") == MINE


def start_override(company):
    """以匯入或 ERP 的公司為底,開始建一筆蓋過它的資料。"""
    entry = {key: company.get(key, "") for key in COMPANY_FIELDS}
    entry["replaces"] = company["name"]
    return entry


def apply_overrides(mine, others):
    """自己建的排在最前面,被蓋過的原本那筆不列出來。"""
    replaced = {c["replaces"] for c in mine if c.get("replaces")}
    mine_names = {c["name"] for c in mine}
    return list(mine) + [c for c in others if c["name"] not in replaced and c["name"] not in mine_names]


# ---------------------------------------------------------------- 品項
def normalise_product(entry):
    """把視窗上填的內容整理成一個品項。單價可以用逗號或空白分開。"""
    prices = entry.get("prices")
    if isinstance(prices, str):
        prices = [p for p in PRICE_SPLIT.split(prices) if p]
    # 存檔裡的 "1,200" 要還原成 1200;視窗上打的逗號則是分隔符號,見 PRICE_SPLIT
    prices = [str(p).replace(",", "").strip() for p in (prices or [])]
    prices = [p for p in dict.fromkeys(prices) if core.parse_number(p) is not None][:MAX_PRICES]
    product = {"name": str(entry.get("name") or "").strip(),
               "unit": str(entry.get("unit") or "").strip() or DEFAULT_UNIT,
               "prices": prices}
    note = str(entry.get("note") or "").strip()
    if note:
        product["note"] = note
    return product


def product_problems(entry, products, editing=None):
    name = str(entry.get("name") or "").strip()
    errors, notes = [], []
    if not name:
        errors.append("請輸入品名")
    others = [p for p in products if p is not editing and p.get("name") != (editing or {}).get("name")]
    if any(p["name"] == name for p in others):
        errors.append(f"品項清單裡已經有「{name}」")
    bad = [p for p in PRICE_SPLIT.split(str(entry.get("prices") or "")) if p and core.parse_number(p) is None]
    if bad:
        notes.append("這些常用單價不是數字,不會存:" + "、".join(bad))
    return errors, notes


def save_product(products, entry, editing=None):
    record = normalise_product(entry)
    if editing is None:
        return sorted(products + [record], key=_product_key)
    return sorted([record if p.get("name") == editing.get("name") else p for p in products], key=_product_key)


def remove_product(products, product):
    return [p for p in products if p.get("name") != product.get("name")]


def _product_key(product):
    """照拼音排,中文才排得有道理(甲料在乙料前面);純英數的照字母排。"""
    name = product.get("name", "")
    return "".join(fuzzy.to_syllables(name) or []) or name.lower(), name


def prices_text(product):
    return ", ".join(product.get("prices") or [])


def from_invoices(invoices, products, limit=None):
    """從發票紀錄整理出品項:沒有的就新增,已有的補上用過的單價。回傳 (新的清單, 新增幾項, 補了幾個單價)。"""
    by_name = {p["name"]: dict(p, prices=list(p.get("prices") or [])) for p in products}
    added, priced = 0, 0
    for record in sorted(invoices, key=lambda r: r.get("time", ""), reverse=True)[:limit]:
        for row in record.get("rows") or []:
            name = str(row.get("name") or "").strip()
            price = str(row.get("price") or "").replace(",", "").strip()
            if not name:
                continue
            product = by_name.get(name)
            if product is None:
                product = by_name[name] = {"name": name, "unit": str(row.get("unit") or "").strip() or DEFAULT_UNIT,
                                           "prices": []}
                added += 1
            if price and core.parse_number(price) is not None and price not in product["prices"]:
                if len(product["prices"]) < MAX_PRICES:
                    product["prices"].append(price)
                    priced += 1
    return sorted(by_name.values(), key=_product_key), added, priced
