"""寄發票的信封資料:從 P 槽的信封 Word 檔讀出收件人、地址、電話,對應到公司清單。

信封上沒有統編,所以先比名稱,再用「發票紀錄上同名稱的統編」,再用公司名稱的主要部分;
電話或地址相同時,名稱也要相近才算。對不起來的不猜,列在未對應清單,讓人自己決定。
這裡只讀 P 槽,不會寫入。
"""
import datetime
import difflib
import os
import re
import unicodedata

import company_search
import doc_text
import organization as org
from company_search import fuzzy

DEFAULT_FOLDER = org.value("mailing_folder")        # 沒填就不讀信封資料夾
SENDERS = {full: short for short, full in org.sender_names().items()}
OWN_ADDRESS = org.value("own_address_hint")         # 寄給自己的信封(回郵)不當成客戶資料
PERSONAL = ("扣繳", "退休金", "身分證", "離職", "所得", "薪資", "勞保", "健保")     # 這些信封和發票無關,也可能是個人資料
NOT_INVOICE_MAIL = "扣繳、勞健保或個人文件"
ARCHIVE_FOLDER = re.compile(r"-?\d{4}")     # 年度資料夾放的是舊信封,平常不用再看
FILE_DATE = re.compile(r"(?<!\d)(20\d{6})(?!\d)")
ZIP_PART = re.compile(r"\d{2,3}")
TEL_LABEL = re.compile(r"^(TEL|電\s*話)\s*[::]?\s*", re.I)
PHONE_ONLY = re.compile(r"^[\d\-#();;,\s]+$")
PHONE_SPLIT = re.compile(r"[#;;,,、/轉]|\s+|FAX:?", re.I)
MIN_PHONE_DIGITS = 8
FILE_TAIL = re.compile(r"\d{7,}.*$|[-(].*$")
# 舊信封的門牌在另一個文字方塊,地址會空一段,或「號」前面沒有數字
BLANK_NUMBER = re.compile(r"\s{2,}\S|(?<![\d一二三四五六七八九十百])號")
NOT_A_COMPANY = "個人客戶"      # 清單裡的個人客戶共用這個字,不能只靠它對應
# 比較名稱相近時不算這些字:兩家公司都叫「某某科技」不代表相近
COMMON_WORDS = re.compile(r"股份有限公司|有限公司|有限|科技|工業|企業|實業|化工|原料|貿易|個人客戶|先生|小姐|女士")
SIMILAR_RATIO = 0.5
SAVE_EVERY = 200
RECENT_DAYS = 365


def clean(text):
    """比較用:全形半形統一、臺台不分,拿掉所有空白。信封上的名稱常常字字分開。"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or "")).replace("臺", "台").replace("巿", "市")


def _lines(text):
    return [line.strip() for line in (text or "").split("\n") if line.strip()]


def _phone(line):
    return TEL_LABEL.sub("", line).strip()


def _contents(lines):
    """內容物:從「內容物」那行開始。只有 1 到 3 位數字的短行是郵遞區號或對齊用的,不算。"""
    start = next((i for i, line in enumerate(lines) if "內容物" in line), None)
    if start is None:
        return []
    found = (re.sub(r"^內容物\s*[::]?\s*", "", line) for line in lines[start:]
             if line != "收" and not re.fullmatch(r"[\d\s]{1,3}", line))
    return [line for line in found if line]


def _zip_from_box(lines):
    """文字方塊第一行是郵遞區號前 3 碼,後面的 2 或 3 碼在「收」的前面;舊信封兩段都在第一行。"""
    head = lines[0].split() if lines else []
    if not head or not re.fullmatch(r"\d{3}", head[0]) or head[0] == "236" and len(lines) > 1 and "236" not in lines[1]:
        return ""
    if len(head) == 2 and ZIP_PART.fullmatch(head[1]):
        return head[0] + head[1]
    for line in reversed(lines[1:]):
        if ZIP_PART.fullmatch(line):
            return head[0] + line
        if line != "收":
            break
    return head[0]


def _vertical(lines, box):
    """直式:地址、電話、收件人、公司名、寄件公司…;舊的沒有收件人那一行,或地址和電話在同一行。"""
    at = next(i for i, line in enumerate(lines) if any(s in line for s in SENDERS))
    before = lines[:at]
    if len(before) == 4:
        address, tel, to, name = before
    elif len(before) == 3 and (TEL_LABEL.match(before[1]) or PHONE_ONLY.match(before[1])):
        address, tel, name = before
        to = ""
    elif len(before) == 3 and re.search(r"TEL", before[0], re.I):
        joined, name, to = before
        address, tel = re.split(r"\s*TEL", joined, maxsplit=1, flags=re.I)
    else:
        return None
    lines_in_box = _lines(box)
    return {"name": name, "to": to, "address": address, "tel": _phone(tel.lstrip(":: ")),
            "zip": _zip_from_box(lines_in_box), "contents": _contents(lines_in_box)}


def _horizontal_to(lines):
    """橫式 FROM/TO:TO 郵遞區號、縣市區、路、公司名 收件人 收、電話。公司和收件人可能分兩行。"""
    at = next((i for i, line in enumerate(lines) if clean(line).upper().startswith("TO:")), None)
    if at is None:
        return None
    rest = lines[at + 1:]
    end = next((i for i, line in enumerate(rest) if line.endswith("收")), None)
    if end is None or end < 2:
        return None
    last = rest[end][:-1].strip()
    if end == 2:
        name, _, to = last.partition(" ")
    else:
        name, to = " ".join(rest[2:end]), last
    return {"name": name, "to": to.strip(), "address": "".join(rest[:2]),
            "tel": _phone(rest[end + 1]) if len(rest) > end + 1 else "",
            "zip": clean(lines[at])[3:], "contents": _contents(lines[:at])}


def _horizontal_named(lines):
    """橫式 寄件人/收件人:收件人 公司、郵遞區號+地址、電話、部門 收。"""
    at = next((i for i, line in enumerate(lines) if clean(line).startswith("收件人:")), None)
    if at is None or len(lines) < at + 2:
        return None
    match = re.match(r"(\d{5,6})?(.*)", lines[at + 1])
    to = next((line[:-1].strip() for line in lines[at + 2:] if line.endswith("收")), "")
    tel = next((_phone(line) for line in lines[at + 2:] if PHONE_ONLY.match(_phone(line))), "")
    return {"name": re.split(r"[::]", lines[at], maxsplit=1)[1], "to": to, "address": match.group(2),
            "tel": tel, "zip": match.group(1) or "", "contents": _contents(lines[:at])}


def parse(main, box):
    """從信封文字讀出收件資料,回傳 (資料, 讀不出來的原因)。"""
    lines = _lines(main)
    if not lines:
        return None, "沒有文字"
    found = [short for full, short in SENDERS.items() for line in lines if full in line]
    if not found:
        return None, "沒有寄件公司"
    if len(found) > 1:
        return None, "一個檔案有多個信封"
    if OWN_ADDRESS and OWN_ADDRESS in clean(lines[0]) and len(lines) <= 4:
        return None, "回郵信封"
    if clean(lines[0]).upper().startswith(("FROM", "寄件人")):
        parsed = _horizontal_to(lines) or _horizontal_named(lines)
    else:
        parsed = _vertical(lines, box)
    if not parsed:
        return None, "版面讀不懂"
    name = re.sub(r"\s*收$", "", " ".join(parsed["name"].split()))
    if not re.search(r"[^\d\W]", name):     # 沒有任何文字,通常是讀到郵遞區號
        return None, "版面讀不懂"
    parsed.update(name=name, to=re.sub(r"\s*收$", "", " ".join(parsed["to"].split())), sender=found[0],
                  complete=not BLANK_NUMBER.search(parsed["address"].strip()),
                  address=re.sub(r"\s+", "", parsed["address"]))
    return parsed, ""


def _file_date(name, mtime):
    """檔名上的日期;打錯或沒寫時用檔案修改日。"""
    modified = datetime.date.fromtimestamp(mtime)
    match = FILE_DATE.search(name)
    if match:
        try:
            printed = datetime.datetime.strptime(match.group(1), "%Y%m%d").date()
        except ValueError:
            return modified.isoformat()
        if printed <= modified + datetime.timedelta(days=1):
            return printed.isoformat()
    return modified.isoformat()


def _short_name(file_name):
    """檔名開頭的簡稱:範例20261105.doc → 範例。"""
    return FILE_TAIL.sub("", os.path.splitext(file_name)[0]).strip()


def read_envelope(stories, rel, size, mtime):
    """把一個檔案的文字變成要存起來的資料。"""
    row = {"rel": rel, "size": size, "mtime": int(mtime)}
    file_name = os.path.basename(rel)
    main, box = stories.get("main", ""), stories.get("textbox", "")
    if any(word in rel + main + box for word in PERSONAL):
        return dict(row, skip=NOT_INVOICE_MAIL)
    parsed, reason = parse(main, box)
    if parsed is None:
        return dict(row, skip=reason)
    return dict(row, **parsed, date=_file_date(file_name, mtime), short=_short_name(file_name),
                registered="掛號" in file_name + box)


def read_file(path, rel, size, mtime):
    """讀一個信封檔。讀不了的也記下原因,下次才不會再讀一次。"""
    row = {"rel": rel, "size": size, "mtime": int(mtime)}
    if any(word in rel for word in PERSONAL):
        return dict(row, skip=NOT_INVOICE_MAIL)     # 不打開
    try:
        return read_envelope(doc_text.stories(path), rel, size, mtime)
    except (OSError, ValueError, IndexError, doc_text.NotDoc) as exc:
        return dict(row, skip=f"讀不了:{exc}")


def scan(folder, known, full=False, save=None):
    """讀資料夾裡新的或改過的信封,回傳全部資料;資料夾連不上時回傳 None。

    讀過的檔案大小和時間沒變就不再讀,移到別的資料夾也認得。年度資料夾平常不看,除非 full 或第一次遇到。
    資料夾是空的也算連不上。
    """
    by_file = {(os.path.basename(r["rel"]), r["size"], r["mtime"]): r for r in known}
    seen = {r["rel"].split(os.sep)[0] for r in known if os.sep in r["rel"]}
    try:
        tops = list(os.scandir(folder))
    except OSError:
        return None
    if not tops:        # 網路磁碟沒接好時可能是空的,不能當成信封都不見了
        return None
    present = {top.name for top in tops}
    rows, walked, unread = [], set(), 0

    def everything():
        kept = [r for r in known if r["rel"].split(os.sep)[0] in present - walked]
        return sorted(rows + kept, key=lambda r: r["rel"])

    for top in tops:
        if top.is_dir() and not full and ARCHIVE_FOLDER.fullmatch(top.name) and top.name in seen:
            continue
        walked.add(top.name)
        for directory, _, names in (os.walk(top.path) if top.is_dir() else [(folder, [], [top.name])]):
            for name in names:
                if name.startswith("~$") or not name.lower().endswith((".doc", ".docx")):
                    continue
                path = os.path.join(directory, name)
                try:
                    stat = os.stat(path)
                except OSError:
                    continue
                rel = os.path.relpath(path, folder)
                old = by_file.get((name, stat.st_size, int(stat.st_mtime)))
                if old:
                    rows.append(dict(old, rel=rel))
                    continue
                rows.append(read_file(path, rel, stat.st_size, stat.st_mtime))
                unread += 1
                if save and unread % SAVE_EVERY == 0:
                    save(everything())
    return everything()


def from_print_log(records):
    """本程式印過的信封,也算這家公司寄過的信封,下次才會帶入最新的。"""
    rows = []
    for record in records:
        if record.get("kind") == "envelope" and record.get("status") == "sent" and record.get("envelope"):
            saved = record["envelope"]
            rows.append({"rel": f"本程式列印 {record['time']}", "size": 0, "mtime": 0, "name": saved["name"], "to": saved["to"],
                         "address": saved["address"], "tel": saved["tel"], "zip": saved["zip"], "contents": saved["contents"],
                         "sender": saved["sender"], "complete": True, "date": record["time"][:10], "short": saved["name"],
                         "registered": False})
    return rows


# ---------------------------------------------------------------- 對應到公司
def _phones(text):
    numbers = (re.sub(r"\D", "", part) for part in PHONE_SPLIT.split(text or ""))
    return {number for number in numbers if len(number) >= MIN_PHONE_DIGITS}


def _core(name):
    """公司的主要名稱。「某某股份有限公司銅箔廠」、「某某有限公司(林口廠)」都是某某。"""
    name = fuzzy.BRACKETS.sub("", clean(name))
    for suffix in fuzzy.SUFFIXES:
        if suffix in name[1:]:
            return name[:name.index(suffix, 1)]
    return name


def _similar(left, right):
    left, right = (COMMON_WORDS.sub("", fuzzy.BRACKETS.sub("", clean(name))) for name in (left, right))
    return bool(left and right) and difflib.SequenceMatcher(None, left, right).ratio() >= SIMILAR_RATIO


def _plain_address(address):
    return re.sub(r"^\d+", "", clean(address))


def _company_key(company):
    return company["name"], company.get("taxid") or ""


class Book:
    """信封和公司的對照。links 是人工指定的 {信封上的名稱: 公司全名}。"""

    def __init__(self, rows, companies, invoices, links=None):
        self.by_company = {}        # (公司名稱, 統編) -> 信封,最新的在前
        self.unmatched = {}         # 信封上的名稱 -> 這個名稱的信封,最新的在前
        self.reasons = {}           # 信封上的名稱 -> 怎麼對應到的,或為什麼對不起來
        self.skipped = [r for r in rows if r.get("skip")]
        self.rows = [r for r in rows if not r.get("skip")]
        self.links = {clean(k): v for k, v in (links or {}).items()}
        self._index(companies, invoices)
        decided = {}
        for row in sorted(self.rows, key=lambda r: (r["date"], r["rel"]), reverse=True):
            key = clean(row["name"])
            if key not in decided:
                decided[key], self.reasons[key] = self._match(row, key)
            for company in decided[key]:
                self.by_company.setdefault(_company_key(company), []).append(row)
            if not decided[key]:
                self.unmatched.setdefault(key, []).append(row)

    def _index(self, companies, invoices):
        self.names, self.aliases, self.cores, self.taxids, self.phones, self.addresses = {}, {}, {}, {}, {}, {}
        for company in companies:
            self.names.setdefault(clean(company["name"]), []).append(company)
            self.cores.setdefault(_core(company["name"]), []).append(company)
            for alias in company_search.split_aliases(company.get("aliases")):
                self.aliases.setdefault(clean(alias), []).append(company)
            if company.get("taxid"):
                self.taxids.setdefault(company["taxid"], []).append(company)
            for number in _phones(" ".join(company.get(k) or "" for k in ("phone", "mobile", "fax"))):
                self.phones.setdefault(number, []).append(company)
            for field in ("ship_addr", "bill_addr", "reg_addr"):
                if company.get(field):
                    self.addresses.setdefault(_plain_address(company[field]), []).append(company)
        self.invoice_taxids = {}
        for record in invoices:
            if record.get("taxid"):
                self.invoice_taxids.setdefault(clean(record.get("buyer")), set()).add(record["taxid"])

    def _match(self, row, key):
        """回傳 (對應到的公司, 怎麼對應的);對不起來時公司是空的,第二項是原因。"""
        if key in self.links:
            target = self.names.get(clean(self.links[key]))
            return (target, "人工指定") if target else ([], f"人工指定的「{self.links[key]}」不在清單裡")
        by_phone = [c for number in _phones(row["tel"]) for c in self.phones.get(number, [])]
        by_address = self.addresses.get(_plain_address(row["address"]), []) if row["complete"] else []
        core = _core(row["name"])
        steps = (("名稱相同", self.names.get(key)),
                 ("發票紀錄的統編", [c for t in self.invoice_taxids.get(key, ()) for c in self.taxids.get(t, [])]),
                 ("別名相同", self.aliases.get(key)),
                 ("公司名稱相同", self.cores.get(core) if core != NOT_A_COMPANY else None),
                 ("電話相同、名稱相近", [c for c in by_phone if _similar(row["name"], c["name"])]),
                 ("地址相同、名稱相近", [c for c in by_address if _similar(row["name"], c["name"])]))
        for how, found in steps:
            unique = list({_company_key(c): c for c in found or []}.values())
            # 清單裡同一個名稱重複時是同一家,都掛上去
            if unique and len({clean(c["name"]) for c in unique}) == 1:
                return unique, how
            if unique:
                return [], f"{how},但有 {len(unique)} 家可能:" + "、".join(c["name"] for c in unique[:4])
        return [], "清單裡找不到"

    def envelopes(self, company):
        """這家公司的信封,最新的在前。"""
        return self.by_company.get(_company_key(company), []) if company else []


# ---------------------------------------------------------------- 畫面要用的
def is_invoice(row):
    return "發票" in " ".join(row["contents"]) + row["rel"]


def current(rows, seller=""):
    """該寄到哪裡:這家開立公司最新一封寄發票的信封,沒有就用其他的。回傳 (信封, 提醒)。"""
    complete = [r for r in rows if r["complete"]]
    if not rows:
        return None, ""
    if not complete:
        return rows[0], "只有舊信封,門牌不完整,請看原檔"
    invoices = [r for r in complete if is_invoice(r)]
    if not invoices:
        return complete[0], "沒有寄過發票,這是其他信封"
    seller = clean(seller)
    same = [r for r in invoices if r["sender"] in seller] if seller else invoices
    if same:
        return same[0], ""
    return invoices[0], f"{seller}沒有寄過這家,這是{invoices[0]['sender']}的信封"


def address_groups(rows):
    """把信封依收件資料分組,看得出換過地址或有幾個收件人。最近用過的在前。"""
    groups = {}
    for row in rows:
        key = (row["sender"], clean(row["name"]), clean(row["to"]), _plain_address(row["address"]), clean(row["tel"]))
        groups.setdefault(key, []).append(row)
    return sorted(groups.values(), key=lambda group: (group[0]["date"], is_invoice(group[0])), reverse=True)


def _other_recent(rows, chosen):
    """最近一年寄發票時,收件資料和這封不同的有幾組。"""
    since = (datetime.date.fromisoformat(chosen["date"]) - datetime.timedelta(days=RECENT_DAYS)).isoformat()
    recent = [r for r in rows if r["date"] >= since and r["complete"] and is_invoice(r)]
    return sum(1 for group in address_groups(recent) if chosen not in group)


def contents_text(row):
    return ";".join(" ".join(line.split()) for line in row["contents"])


def recipient_text(row):
    return " ".join(filter(None, [row["name"], row["to"]]))


def summary(rows, seller="", company_name=""):
    """畫面上的幾行:寄到哪裡、給誰、上次寄了什麼。信封上的名稱和公司一樣就不重複寫。"""
    chosen, note = current(rows, seller)
    if chosen is None:
        return ""
    recipient = chosen["to"] if clean(chosen["name"]) == clean(company_name) else recipient_text(chosen)
    lines = ["寄送:" + " ".join(filter(None, [chosen["zip"], chosen["address"]])),
             "收件:" + " ".join(filter(None, [recipient, f"TEL:{chosen['tel']}" if chosen["tel"] else ""])),
             f"上次 {chosen['date']} {chosen['sender']}" + ("(掛號)" if chosen.get("registered") else "")
             + (f":{contents_text(chosen)}" if chosen["contents"] else "")]
    others = _other_recent(rows, chosen)
    notes = [note] if note else []
    if others:
        notes.append(f"最近一年還有 {others} 組不同的收件資料")
    if notes:
        lines.append(";".join(notes))
    return "\n".join(lines)


def address_text(row):
    """信封上收件人那幾行,複製用。"""
    first = " ".join(filter(None, [row["zip"], row["address"]]))
    return "\n".join(filter(None, [first, row["name"], row["to"], f"TEL:{row['tel']}" if row["tel"] else ""]))
