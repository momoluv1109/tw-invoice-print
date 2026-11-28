"""ERPNext 的資料:客戶的別名、代號、供貨公司,以及要列印的銷售發票。客戶只讀不寫;發票只會寫回發票號碼。"""
import datetime
import http.client
import json
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal

import company_search
import invoice_core as core
from company_search import fuzzy

BACKEND = "erpnext-backend-1"
SITE = "localhost"
URL = "http://localhost:8080"
API = "tw_search.invoice_print"
API_TIMEOUT = 20
FIELDS = ["name", "customer_name", "aliases", "tw_code", "tw_supply_company", "disabled"]
UNITS = {"Kg": "kg"}            # ERP 的單位印在發票上的寫法。沒有 unit_map.json 時用這個
NO_CONSOLE = getattr(subprocess, "CREATE_NO_WINDOW", 0)      # Windows:不要閃出命令列視窗;其他系統沒有這個旗標
NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))     # 金鑰只送到 ERP,不經過 Proxy


class ErpError(Exception):
    pass


def _bench(args, timeout):
    return subprocess.run(["docker", "exec", BACKEND, "bench", "--site", SITE, "execute", *args],
                          stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
                          timeout=timeout, creationflags=NO_CONSOLE)


def fetch_customers(timeout=60):
    """向 ERP 取客戶清單;Docker 沒開或取不到時回傳 None。"""
    args = ["frappe.get_all", "--args", repr(["Customer"]), "--kwargs", repr({"fields": FIELDS, "limit_page_length": 0})]
    try:
        done = _bench(args, timeout)
        start = done.stdout.find("[")
        if done.returncode or start < 0:
            return None
        rows = json.loads(done.stdout[start:])
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return sorted(rows, key=lambda r: r["name"])


def merge(companies, customers, past_invoices):
    """把 ERP 的資料併進公司清單,ERP 才有的客戶排在最後。不動原本的名稱和統編。"""
    merged = [dict(c) for c in companies]
    by_name, by_tax, by_core = {}, {}, {}
    for c in merged:
        by_name.setdefault(c["name"], c)
        by_core.setdefault(fuzzy.core_name(c["name"]), c)
        if c.get("taxid"):
            by_tax.setdefault(c["taxid"], c)
    tax_on_invoices = {r["buyer"]: r["taxid"] for r in past_invoices if r.get("taxid")}
    extras = []
    for row in customers:
        name = row.get("customer_name") or row["name"]
        tax_id = tax_on_invoices.get(name, "")
        # 不用代號比對:ERP 和霹靂六號的代號各編各的,相同不代表同一家
        company = (by_name.get(name) or by_tax.get(tax_id) or by_core.get(fuzzy.core_name(name))
                   or _by_alias(row, by_name, by_core))
        if company is None:
            if not row.get("disabled"):
                extras.append({"code": row.get("tw_code") or "", "abbr": fuzzy.core_name(name) or name, "name": name,
                               "taxid": tax_id, "source": "ERP", "aliases": row.get("aliases") or "",
                               "supply": row.get("tw_supply_company") or ""})
            continue
        aliases = [company.get("aliases"), row.get("aliases"), name if name != company["name"] else ""]
        company["aliases"] = ", ".join(a for a in aliases if a)
        company["supply"] = row.get("tw_supply_company") or company.get("supply", "")
        if not company.get("code"):
            company["code"] = row.get("tw_code") or ""
    return merged + sorted(extras, key=lambda c: c["abbr"])


def _by_alias(row, by_name, by_core):
    for alias in company_search.split_aliases(row.get("aliases")):
        company = by_name.get(alias) or by_core.get(fuzzy.core_name(alias))
        if company:
            return company
    return None


# ---------------------------------------------------------------- 銷售發票
def create_access(timeout=120):
    """在 ERP 建立列印專用的帳號和金鑰,回傳連線設定。只有第一次需要。"""
    try:
        done = _bench([f"{API}.create_api_user"], timeout)
        keys = json.loads(done.stdout[done.stdout.find("{"):])
        return {"url": URL, "api_key": keys["api_key"], "api_secret": keys["api_secret"]}
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        raise ErpError(f"無法在 ERP 建立帳號,請確認 Docker 和 ERP 都開著。\n{exc}") from exc


def list_invoices(access):
    """最近的已提交發票,最新的在前。"""
    return _call(access, "list_invoices", {})


def get_invoice(access, invoice):
    """這張發票現在的樣子;已經不存在時回傳 None。"""
    return _call(access, "get_invoice", {"invoice": invoice})


def set_invoice_no(access, invoice, number, expected):
    """寫回發票號碼。expected 是原本看到的號碼,ERP 上已經不同時不會覆蓋。"""
    return _call(access, "set_invoice_no", {"invoice": invoice, "number": number, "expected": expected}, post=True)


def _call(access, method, params, post=False):
    query = urllib.parse.urlencode(params)
    try:
        url = f"{access['url']}/api/method/{API}.{method}"
        headers = {"Authorization": f"token {access['api_key']}:{access['api_secret']}", "Accept": "application/json"}
        request = urllib.request.Request(url if post else f"{url}?{query}", data=query.encode() if post else None, headers=headers)
        with NO_PROXY.open(request, timeout=API_TIMEOUT) as response:
            return json.load(response).get("message")
    except urllib.error.HTTPError as exc:
        raise ErpError(_refusal(exc)) from exc
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as exc:
        raise ErpError(f"連不上 ERP,請確認 Docker 和 ERP 都開著。\n{exc}") from exc


def _refusal(error):
    """ERP 拒絕時說的原因,frappe 把它包了兩層 JSON。"""
    if error.code in (401, 403):
        return f"ERP 不接受這組金鑰(HTTP {error.code})。刪除 erp_api.json 後再按一次「從 ERP 載入」,會重新建立。"
    try:
        messages = json.loads(json.load(error).get("_server_messages", "[]"))
        return json.loads(messages[0])["message"]
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return f"ERP 回應錯誤(HTTP {error.code})"


def to_record(raw, item_names, unit_map=None):
    """把 ERP 的發票換成和列印紀錄相同的格式。數字照 ERP,品名和單位用發票上的寫法。

    unit_map 是自己維護的單位對應表。沒給(None)才用內建的 UNITS;
    給空的 {} 就是刻意一筆對應都不要,不能偷偷換回內建那筆。
    """
    date = datetime.date.fromisoformat(raw["posting_date"])
    units = UNITS if unit_map is None else unit_map
    amounts = [core.round_half_up(_decimal(line["amount"])) for line in raw["lines"]]
    rows = [_row(line, amount, item_names, units) for line, amount in zip(raw["lines"], amounts)]
    exact = [_decimal(raw[field]) for field in ("net_total", "total_taxes_and_charges", "grand_total")]
    subtotal, tax, total = (core.round_half_up(value) for value in exact)
    return {
        "time": raw["posting_date"], "erp_invoice": raw["name"], "invoice_no": raw["tw_invoice_no"] or "", "seller": raw["company"],
        "buyer": raw["customer_name"], "taxid": raw["tax_id"], "month": date.month, "day": date.day, "rows": rows,
        "subtotal": core.format_int(subtotal), "tax": core.format_int(tax), "total": core.format_int(total),
        "totals": {"subtotal": subtotal, "tax": tax, "total": total},
        "amounts": amounts + [None] * (core.ROWS - len(amounts)),
        "problem": _problem(rows, amounts, exact, subtotal, tax, total), "raw": raw}


def _decimal(value):
    return Decimal(str(value or 0))


def _row(line, amount, item_names, units=None):
    known = item_names.get(line["item_code"]) or {}
    units = UNITS if units is None else units
    return {"item_code": line["item_code"], "name": known.get("name") or line["item_name"],
            "qty": core.format_number(_decimal(line["qty"])), "unit": known.get("unit") or units.get(line["uom"], line["uom"]),
            "price": core.format_number(_decimal(line["rate"])), "amount": core.format_int(amount)}


def _problem(rows, amounts, exact, subtotal, tax, total):
    """這張不能印的原因。含稅的二聯式發票品項加起來是含稅金額,和銷售額對不上。"""
    if len(rows) > core.ROWS:
        return f"有 {len(rows)} 列,發票只能印 {core.ROWS} 列"
    if any(value % 1 for value in exact) or sum(amounts) != subtotal or subtotal + tax != total:
        return "品項合計和銷售額對不上,可能是含稅的二聯式發票,這個版面不能印"
    if core.compute([(r["name"], r["qty"], r["unit"], r["price"]) for r in rows])["amounts"] != amounts:
        return "數量乘單價和 ERP 的金額對不上"
    return ""
