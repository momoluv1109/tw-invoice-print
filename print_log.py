"""列印紀錄:每次列印自動寫入一筆,一行一筆 JSON。"""
import csv
import datetime
import json
import os
import re

import invoice_core as core


def append(path, record):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(line)
        f.flush()
        os.fsync(f.fileno())


def read_all(path):
    """由舊到新讀出全部紀錄;略過無法解讀的行。"""
    records = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record, dict):
                    records.append(record)
    except OSError:
        pass
    return records


def remove(path, records):
    """刪除相符的紀錄,每筆只刪一行,其他行原封不動。"""
    if not records:
        return
    remaining = list(records)
    kept = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                record = json.loads(line)
            except ValueError:
                record = None
            if record in remaining:
                remaining.remove(record)
            else:
                kept.append(line)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.writelines(kept)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def keep_deleted(path, records):
    """被刪除的紀錄另存一份,需要時還能救回。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        for record in records:
            f.write(json.dumps(dict(record, deleted_at=stamp), ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def import_old_csv(csv_path, log_path):
    """舊版把紀錄寫在 CSV:併入現在的紀錄,原檔改名留存。回傳匯入筆數。"""
    if not os.path.exists(csv_path):
        return 0
    stem, ext = os.path.splitext(csv_path)
    kept = f"{stem}_舊版{datetime.datetime.now():%Y%m%d%H%M%S}{ext}"
    os.replace(csv_path, kept)      # 先改名,就算中途出錯也不會重複匯入
    with open(kept, encoding="utf-16", newline="") as f:
        rows = list(csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    for row in rows[1:]:
        if len(row) < 8:
            continue
        time, buyer, tax_id, items, subtotal, tax, total, printer = row[:8]
        append(log_path, {
            "time": time if len(time) > 16 else f"{time}:00", "kind": "invoice", "status": "sent", "error": "",
            "printer": printer, "buyer": buyer, "taxid": tax_id, "code": "", "abbr": "", "month": "", "day": "",
            "rows": _old_rows(items), "subtotal": _commas(subtotal), "tax": _commas(tax), "total": _commas(total),
            "imported_from": os.path.basename(kept)})
    return len(rows) - 1


def _commas(number):
    return f"{int(number):,}" if number.isdigit() else number


def _old_rows(items):
    """「品名 100kg x 85; ...」拆成各列,金額由數量與單價算回。"""
    rows = []
    for item in filter(None, (part.strip() for part in items.split(";"))):
        m = re.fullmatch(r"(\S+) ([\d,\.]+)(\S*) x ([\d,\.]+)", item)
        if not m:
            rows.append({"name": item, "qty": "", "unit": "", "price": "", "amount": ""})
            continue
        name, qty, unit, price = m.groups()
        q, p = core.parse_number(qty), core.parse_number(price)
        rows.append({"name": name, "qty": core.format_number(q), "unit": unit, "price": core.format_number(p),
                     "amount": core.format_int(core.round_half_up(q * p))})
    return rows


def is_sent_invoice(record):
    return record.get("kind") == "invoice" and record.get("status") == "sent"


def can_export(record):
    return record.get("status") == "sent" and record.get("kind") in ("invoice", "export")


def can_copy(record):
    return record.get("kind") in ("invoice", "export") and bool(record.get("rows"))


def kind_text(record):
    return {"invoice": "發票", "export": "匯出 Word", "envelope": "信封", "reply": "回郵信封"}.get(record.get("kind"), "對位測試")


def source_text(record):
    return "Word 存檔" if record.get("source") == "word" else "本程式"


def status_text(record):
    if record.get("source") == "word":
        return ""
    if record.get("status") == "sent":
        return "已匯出" if record.get("kind") == "export" else "已送出"
    return f"失敗:{record.get('error', '')}"


def month_day(record):
    """發票上的月、日;舊版紀錄沒有存,就用列印當天。"""
    if record.get("month") and record.get("day"):
        return int(record["month"]), int(record["day"])
    date = datetime.date.fromisoformat(record["time"][:10])
    return date.month, date.day


def date_text(record):
    if record.get("kind") in ("test", "envelope", "reply"):
        return ""
    month, day = month_day(record)
    return f"{month}/{day}"


def search_text(record):
    keys = ("time", "buyer", "taxid", "abbr", "code", "file", "invoice_no", "erp_invoice", "seller", "reply_batch")
    return " ".join(str(record.get(key, "")) for key in keys).lower() + " " + rows_text(record).lower()


def values_from_record(record):
    """照紀錄的內容還原每一格的文字,不重新計算。"""
    month, day = month_day(record)
    total = core.parse_number(record.get("total"))
    chinese = record.get("chinese") or (core.chinese_amount(int(total)) if total is not None else "")
    values = {"buyer": record.get("buyer", ""), "taxid": record.get("taxid", ""), "month": f"{month:02d}", "day": f"{day:02d}",
              "subtotal": record.get("subtotal", ""), "tax": record.get("tax", ""), "total": record.get("total", ""),
              "vmark": "V", "chinese": chinese}
    for i, row in enumerate(record.get("rows", [])[:core.ROWS], 1):
        values.update({f"name{i}": row["name"], f"qty{i}": f"{row['qty']}{row['unit']}",
                       f"price{i}": row["price"], f"amt{i}": row["amount"]})
    return {key: value for key, value in values.items() if value}


def rows_text(record, separator="、"):
    if record.get("reply_batch"):
        return f"回郵批號 {record['reply_batch']}(收件 {record.get('recipient', '')})"
    return separator.join(f"{row['name']} {row['qty']}{row['unit']} × {row['price']} = {row['amount']}"
                          for row in record.get("rows", []))
