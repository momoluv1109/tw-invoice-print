"""回郵批號:民國年 3 碼 + 流水號 4 碼。號碼重複或跳號,支票寄回來就對不到人。"""
import datetime

import pytest

import reply_envelope as reply


def test_roc_year():
    assert reply.roc_year(datetime.date(2026, 5, 1)) == 115


@pytest.mark.parametrize("text,ok", [("1150237", True), ("115023", False), ("11502370", False),
                                     ("abcdefg", False), ("", False), (None, False)])
def test_valid_batch(text, ok):
    assert reply.valid_batch(text) is ok


def test_batch_run_is_consecutive():
    assert reply.batch_run("1150237", 3) == ["1150237", "1150238", "1150239"]


def test_batch_run_refuses_to_pass_the_last_number_of_the_year():
    with pytest.raises(ValueError):
        reply.batch_run("1159999", 2)


def test_next_batch_continues_this_year_only():
    assert reply.next_batch(["1150237", "1140999"], 115) == "1150238"
    assert reply.next_batch(["1140999"], 115) == ""             # 今年還沒印過,要自己輸入
    assert reply.next_batch([], 115) == ""


@pytest.fixture
def recipient(monkeypatch):
    """收件公司來自 organization.json,每台電腦不一樣,測試裡固定一個。"""
    monkeypatch.setattr(reply, "RECIPIENTS", ("測試公司",))
    return "測試公司"


def test_problems_reports_a_bad_number_and_a_bad_count():
    errors, _ = reply.problems("12", 0, "沒有這家", [], 115)
    assert any("回郵批號" in e for e in errors)
    assert any("張數" in e for e in errors)
    assert "請選擇收件公司" in errors


def test_problems_accepts_a_good_run(recipient):
    assert reply.problems("1150237", 3, recipient, [], 115) == ([], [])


def test_problems_warns_about_a_reused_number_and_a_past_year(recipient):
    errors, warnings = reply.problems("1140237", 1, recipient, ["1140237"], 115)
    assert errors == []
    assert any("印過了" in w for w in warnings)
    assert any("年份" in w for w in warnings)


def test_problems_stops_when_the_run_would_pass_the_end_of_the_year(recipient):
    errors, _ = reply.problems("1159999", 2, recipient, [], 115)
    assert any("流水號" in e for e in errors)
