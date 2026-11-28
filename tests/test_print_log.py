"""列印紀錄:一行一筆 JSON。壞掉的行不能把整份紀錄弄丟。"""
import json

import print_log


def log_path(tmp_path):
    return str(tmp_path / "logs" / "print_log.jsonl")


def test_append_and_read_round_trip(tmp_path):
    path = log_path(tmp_path)
    print_log.append(path, {"time": "2026-01-01T09:00:00", "buyer": "甲公司"})
    print_log.append(path, {"time": "2026-01-02T09:00:00", "buyer": "乙公司"})
    records = print_log.read_all(path)
    assert [r["buyer"] for r in records] == ["甲公司", "乙公司"]       # 由舊到新


def test_read_all_skips_broken_lines(tmp_path):
    path = log_path(tmp_path)
    print_log.append(path, {"buyer": "甲公司"})
    with open(path, "a", encoding="utf-8") as f:
        f.write("這行壞掉了\n")
        f.write(json.dumps(["不是字典"]) + "\n")
    print_log.append(path, {"buyer": "乙公司"})
    assert [r["buyer"] for r in print_log.read_all(path)] == ["甲公司", "乙公司"]


def test_read_all_returns_nothing_when_there_is_no_file(tmp_path):
    assert print_log.read_all(str(tmp_path / "沒有這個檔.jsonl")) == []


def test_remove_deletes_one_line_per_record_only(tmp_path):
    path = log_path(tmp_path)
    same = {"buyer": "甲公司", "total": "100"}
    for _ in range(3):
        print_log.append(path, same)
    print_log.append(path, {"buyer": "乙公司"})
    print_log.remove(path, [same])
    remaining = print_log.read_all(path)
    assert len(remaining) == 3
    assert sum(1 for r in remaining if r["buyer"] == "甲公司") == 2


def test_keep_deleted_stores_a_copy_with_a_timestamp(tmp_path):
    path = str(tmp_path / "logs" / "deleted.jsonl")
    print_log.keep_deleted(path, [{"buyer": "甲公司"}])
    saved = print_log.read_all(path)
    assert saved[0]["buyer"] == "甲公司"
    assert saved[0]["deleted_at"]
