# invoice-print-app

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
git clone https://github.com/momoluv1109/invoice-print-app.git
cd invoice-print-app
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
