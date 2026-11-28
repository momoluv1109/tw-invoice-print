"""Code 128 條碼。回郵批號印錯掃不出來,所以這裡把條碼解回來驗一次。"""
import pytest

import code128
import win_print


def decode(modules):
    """把黑白模組解回碼值,當作獨立的對照:只看寬度,不看 code128.py 怎麼產生的。"""
    bits = modules.strip("0")
    widths, run, last = [], 0, bits[0]
    for bit in bits + "x":
        if bit == last:
            run += 1
            continue
        widths.append(run)
        run, last = 1, bit
    unit = min(widths)
    widths = [w // unit for w in widths]
    patterns, at = [], 0
    while at < len(widths):
        size = 7 if len(widths) - at == 7 else 6
        patterns.append("".join(str(w) for w in widths[at:at + size]))
        at += size
    return [code128.PATTERNS.index(p) for p in patterns]


def test_values_start_with_code_b_and_end_with_a_checksum():
    values = code128.values("AB")
    assert values[0] == code128.START_B
    assert values[1:3] == [33, 34]                      # 'A' 是 33、'B' 是 34
    assert values[3] == (code128.START_B + 33 * 1 + 34 * 2) % 103


def test_long_digit_runs_switch_to_code_c():
    values = code128.values("1150237")
    assert code128.CODE_C in values or values[0] == code128.START_C


def test_decoding_the_modules_gives_back_the_same_codes():
    for text in ("AB", "1150237", "INV-2026", "0000000000"):
        assert decode(code128.modules(text, quiet=0)) == code128.values(text) + [code128.STOP]


def test_modules_keep_a_quiet_zone_on_both_sides():
    modules = code128.modules("1150237", quiet=10)
    assert modules.startswith("0" * 10) and modules.endswith("0" * 10)


def test_checksum_is_the_weighted_sum_modulo_103():
    values = code128.values("1150237")
    total = values[0] + sum(v * i for i, v in enumerate(values[1:-1], 1))
    assert values[-1] == total % 103


@pytest.mark.parametrize("text", ["", "中文", "\x01"])
def test_only_plain_ascii_is_accepted(text):
    with pytest.raises(ValueError):
        code128.values(text)


def test_bar_runs_finds_each_black_bar():
    assert win_print.bar_runs("1011") == [(0, 1), (2, 2)]
    assert win_print.bar_runs("0000") == []
    assert win_print.bar_runs("1111") == [(0, 4)]


def test_bar_runs_covers_every_black_module_of_a_real_barcode():
    modules = code128.modules("1150237", quiet=0)
    covered = sum(width for _, width in win_print.bar_runs(modules))
    assert covered == modules.count("1")
