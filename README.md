# invoice-print-app

English | [繁體中文](#繁體中文)

Desktop app for printing Taiwanese unified invoices (統一發票) onto the pre-printed
government forms, plus the envelopes that go with them.

You pick a customer, type the line items, and the app works out the amounts, the 5%
business tax and the Chinese-numeral total. The right-hand pane is a drag-and-drop
layout editor, so you can line every field up with the boxes already printed on the
form, then print straight onto it.

It stores everything in plain JSON files next to the program. No server, no account,
no cloud. Written in Python with Tkinter and nothing else except `pypinyin` for the
search. **Windows only** — printing goes through the Windows GDI print API directly.

> The user interface is in Traditional Chinese, because the invoice form, the tax
> rules and the envelope conventions are specific to Taiwan. This README is in
> English so you can tell whether the project is useful to you; the Chinese
> documentation is in [README.zh-TW.md](README.zh-TW.md) and is the more detailed of
> the two.

## Requirements

- Windows (the printing code calls `winspool.drv` and `gdi32` directly)
- Python 3.10 or newer
- A printer loaded with the pre-printed invoice forms

## Getting started

```bash
git clone https://github.com/momoluv1109/tw-invoice-print.git
cd tw-invoice-print
pip install -r requirements.txt
```

Then double-click `run_invoice_app.bat`, or run `pythonw invoice_app.py`.

The first run copies the example customers and items from `samples/` into `data/`, so
you get a working list straight away. Edit or delete them with the **新增公司 /
修改公司 / 刪除公司** buttons and the **品項管理** window.

Also open `organization.json` (created on first run from
`organization.sample.json`) and put your own company name, address, phone and postcode
in it. Those are only needed for printing envelopes; invoices work without them.

## What it does

**Invoices.** Pick a customer, fill in up to five line items, and the amounts, tax and
Chinese-numeral total are calculated as you type. It checks the 統一編號 checksum and
warns rather than blocks when something looks off. Print lands on the pre-printed form.

**Layout editor.** Every field on the form can be dragged into place, nudged with the
arrow keys (0.5 mm, or 0.1 mm with Shift), resized and realigned. Layouts are saved per
profile, so you can keep one per form type. There is an alignment test page that prints
the field outlines on blank paper to check registration.

**Stamp, quantity/price and decimals.** Three settings under the line items: print
the seller's invoice stamp (統一發票專用章) from a PNG or GIF you choose, which then
appears as a draggable, resizable box in the layout editor; leave the quantity and
unit-price columns off the printout; and print unit prices with a fixed 0 to 4 decimal
places, with the amount worked out from the rounded price so the printed figures add up.

**Customers.** Add, edit and delete customers in the app. Search matches on characters,
homophones, pinyin and initials — 王大明, 汪達名 and `wangdaming` all find the same
company. Customers imported from a list, or from ERPNext, can be edited too: the app
saves your version as an override and leaves the imported row alone, and deleting the
override restores the original.

**Items.** 品項管理 keeps your own item list: name, unit, the prices you commonly
charge and a note. Item names appear in the line-item dropdown and fill in the unit
automatically; the price dropdown offers what you charged this customer before. There
is also a **從發票紀錄匯入** button that builds the item list out of invoices you have
already printed, so you do not have to type it in.

**Envelopes.** A vertical Chinese envelope and a horizontal reply envelope (with a
Code 128 barcode of the batch number), both with their own drag-and-drop layouts.
Before printing, the app asks the driver what paper it will actually use and refuses
to print if it differs from what was requested by more than 2 mm — which stops a driver
that silently substitutes A4 from shifting the whole thing down the page.

**Records and export.** Every print is logged with its time and contents. Any invoice
can be exported to Word (written as RTF, no Word installation needed), one at a time or
as a list.

**ERPNext (optional, off by default).** If you happen to run ERPNext, the app can read
customers from it and print sales invoices directly, writing the invoice number back.
It is off unless you turn it on, and the app is fully usable without it.

**Envelope archive (optional).** If you have a folder of old envelope Word files, the
app can read addresses out of them. Off unless you set `mailing_folder`.

## Configuration

| File | What it holds | In git? |
| --- | --- | --- |
| `organization.json` | Your own company: senders, address, phone, postcode, envelope printer | No |
| `settings.json` | Printer, layout profile, export folder, `erpnext` on/off, `mailing_folder` | No |
| `data/` | Customers, items, invoice history, envelope data | No |
| `logs/` | Print log | No |
| `layouts/` | Invoice layout profiles | No |
| `envelope_layout.json`, `reply_layout.json` | Envelope field positions | No |
| `erp_api.json` | ERPNext API key, if used | No |
| `samples/` | Example customers and items copied in on first run | Yes |

Nothing with customer or invoice data is ever committed — see `.gitignore`.

## Development

```bash
pip install -r requirements.txt "pytest<9"
python -m pytest
```

The test suite covers the parts that would quietly print something wrong: tax rounding,
the 統一編號 checksum (including the special case for a `7` in the seventh digit),
Chinese numerals, barcode encoding, file naming, the customer/item data layer and the
config loader. It runs on Linux as well as Windows — the Windows print DLLs are loaded
lazily, so every module imports anywhere even though printing itself does not.

CI runs the tests on Windows and Linux, on Python 3.10 and 3.13.

## License

MIT — see [LICENSE](LICENSE).


---

<a id="繁體中文"></a>

# 繁體中文

台灣統一發票的桌面套印程式,把發票印到預先印好的政府發票上,也能印隨發票寄出的信封。

選好客戶、輸入品項,程式會算出金額、5% 營業稅和大寫金額。右邊是可以拖曳的版面編輯器,
讓每一格對準發票上已經印好的框,然後直接印在上面。

所有資料都以 JSON 檔存在程式旁邊,不需要伺服器、不用註冊帳號、不上雲端。使用 Python 與 Tkinter 寫成,
除了搜尋用的 `pypinyin` 之外沒有其他套件。**只支援 Windows**,因為列印是直接呼叫 Windows 的 GDI 列印 API。

> 程式畫面是繁體中文,因為發票格式、稅務規定和信封習慣都是台灣專用。上面的英文說明是讓不讀中文的人判斷
> 這個專案有沒有用;更詳細的中文說明在 [README.zh-TW.md](README.zh-TW.md)。

## 需求

- Windows(列印程式直接呼叫 `winspool.drv` 和 `gdi32`)
- Python 3.10 以上
- 一台裝好預印發票的印表機

## 開始使用

```bash
git clone https://github.com/momoluv1109/tw-invoice-print.git
cd tw-invoice-print
pip install -r requirements.txt
```

然後雙擊 `run_invoice_app.bat`,或執行 `pythonw invoice_app.py`。

第一次開啟時,會把 `samples/` 裡的範例客戶和品項複製到 `data/`,清單一開始就能用。
可以用 **新增公司 / 修改公司 / 刪除公司** 按鈕和 **品項管理** 視窗修改或刪除。

另外打開 `organization.json`(第一次開啟時由 `organization.sample.json` 複製出來),
填上自己公司的名稱、地址、電話和郵遞區號。這些只有印信封才會用到,只印發票可以先不填。

## 功能

**發票。** 選客戶、最多填五個品項,金額、營業稅和大寫金額會邊打邊算。會檢查統一編號的檢查碼,
有問題時只提醒、不擋下來。列印時直接印到預印的發票上。

**版面編輯器。** 發票上每一格都可以拖曳到定位,用方向鍵微調(0.5 公厘,按住 Shift 為 0.1 公厘),
也能調整大小和對齊。版面依「版面名稱」各自儲存,每種發票可以存一個。另有對位測試頁,
在白紙上印出每一格的外框,用來檢查位置準不準。

**客戶。** 在程式裡新增、修改、刪除客戶。搜尋時打字、同音字、拼音、字首都找得到,
例如 王大明、汪達名、`wangdaming` 會找到同一家公司。從清單或 ERPNext 匯入的客戶也能改:
程式把你改的版本另外存成一筆覆蓋資料,匯入的原始資料不動;刪掉這筆覆蓋資料就恢復原狀。

**品項。** 「品項管理」維護自己的品項清單:品名、單位、常用單價和備註。品名會出現在品項下拉選單,
選了就自動帶入單位;單價下拉選單會列出這家客戶以前的價格。也有 **從發票紀錄匯入** 按鈕,
把已經印過的發票整理成品項清單,不用一個一個打。

**信封。** 直式中式信封和橫式回郵信封(含批號的 Code 128 條碼),兩種都有各自可拖曳的版面。
列印前程式會先問驅動程式實際會用多大的紙,和要求的大小相差超過 2 公厘就不印,避免驅動程式
不出聲地換成 A4,讓整張往下跑位。

**紀錄與匯出。** 每次列印都會記下時間和內容。任何一張發票都能匯出成 Word(寫成 RTF,
不需要安裝 Word),可以一張一張匯出,也可以整份清單匯出。

**ERPNext(選用,預設關閉)。** 如果你有在用 ERPNext,程式可以從裡面讀客戶、直接印銷售發票,
並把發票號碼寫回去。沒有打開就不會用到,沒有 ERPNext 也能完整使用。

**信封舊檔(選用)。** 如果有一個放舊信封 Word 檔的資料夾,程式可以從裡面讀出地址。
設定 `mailing_folder` 才會啟用。

## 設定檔

| 檔案 | 內容 | 會上傳 git 嗎 |
| --- | --- | --- |
| `organization.json` | 自己公司的寄件人、地址、電話、郵遞區號、信封印表機 | 不會 |
| `settings.json` | 印表機、版面、匯出資料夾、`erpnext` 開關、`mailing_folder` | 不會 |
| `data/` | 客戶、品項、發票紀錄、信封資料 | 不會 |
| `logs/` | 列印紀錄 | 不會 |
| `layouts/` | 發票版面 | 不會 |
| `envelope_layout.json`、`reply_layout.json` | 信封各欄位的位置 | 不會 |
| `erp_api.json` | ERPNext 的 API 金鑰(有用的話) | 不會 |
| `samples/` | 第一次開啟時複製進去的範例客戶和品項 | 會 |

客戶和發票資料絕對不會被 commit,詳見 `.gitignore`。

## 開發

```bash
pip install -r requirements.txt "pytest<9"
python -m pytest
```

測試涵蓋「出錯了不容易發現」的部分:營業稅進位、統一編號檢查碼(包含第七碼是 `7` 的特例)、
大寫金額、條碼編碼、檔名產生、客戶/品項資料層和設定檔讀取。測試在 Linux 和 Windows 都能跑,
因為 Windows 的列印 DLL 是用到才載入,所以每個模組在任何系統都能 import,只是不能真的列印。

CI 在 Windows 和 Linux、Python 3.10 和 3.13 上執行測試。

## 授權

MIT,見 [LICENSE](LICENSE)。
