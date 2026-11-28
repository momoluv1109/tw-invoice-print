# Contributing

Thanks for taking a look. A few things that are specific to this project.

## Never commit real data

Customer names, tax IDs, invoices, addresses and print logs live in `data/`, `logs/`
and `organization.json`, and all of those are in `.gitignore`. **Check `git status`
before you commit** — a stray `.doc` export or a copied JSON file is the one mistake
that actually hurts here.

If you need example data for a bug report, use `samples/`, or make something up.

## Running it

```bash
pip install -r requirements.txt
python invoice_app.py
```

The app is run from source; it is not packaged. `run_invoice_app.bat` just starts
`pythonw invoice_app.py` so no console window appears.

## Tests

```bash
pip install "pytest<9"
python -m pytest
```

The ceiling on pytest is deliberate: 9.2.0 crashes on startup with an `INTERNALERROR`
of its own before collecting anything. Drop it once a 9.x release works.

Tests must pass on Linux as well as Windows. That is why `win_print.py` loads the
Windows DLLs lazily instead of at import: everything imports anywhere, and only an
actual print call raises on another platform. Please keep it that way — it is what
makes the suite runnable in CI.

What is worth a test: anything that could print a wrong number or a wrong file name
without anybody noticing. Tax rounding, checksums, Chinese numerals, barcodes, file
naming, the data layer in `catalog.py`. GUI wiring in `invoice_app.py` is not unit
tested; exercise that by running the app.

## Style

The existing code is deliberately plain: standard library only (plus `pypinyin`), no
framework, no class hierarchy deeper than `tk.Toplevel`. Comments and docstrings are in
Traditional Chinese and explain *why*, not what — please match that. Lines run to about
120 characters.

Keep the modules split the way they are: the pure logic (`invoice_core.py`,
`catalog.py`, `envelope.py`, `reply_envelope.py`, `code128.py`, `word_export.py`,
`doc_text.py`) must not import `tkinter`, so it stays testable.

## Platform

Windows is the supported platform; printing uses the Windows GDI API directly. Patches
that add other platforms are welcome, but they should not make the Windows path more
complicated — put a new backend behind the same functions `win_print.py` exposes.

## Language

The UI is in Traditional Chinese because the invoice form is Taiwanese. Documentation
is bilingual: `README.md` in English, `README.zh-TW.md` in Chinese. Either language is
fine for issues and pull requests.
