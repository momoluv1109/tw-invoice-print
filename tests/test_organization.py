"""自己公司的設定檔:沒有、壞掉、沒填滿的時候都不能讓程式開不起來。"""
import json

import pytest

import organization


@pytest.fixture
def config_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(organization, "APP_DIR", str(tmp_path))
    monkeypatch.setattr(organization, "_loaded", None)
    return tmp_path


def write(folder, name, data):
    (folder / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_missing_config_falls_back_to_the_sample_and_writes_one(config_dir):
    write(config_dir, organization.SAMPLE_FILE, {"senders": [{"short": "範例", "name": "範例公司"}],
                                                 "address": "某地"})
    assert organization.value("address") == "某地"
    assert (config_dir / organization.CONFIG_FILE).exists()         # 下次就改自己那一份


def test_no_config_and_no_sample_still_loads(config_dir):
    assert organization.senders() == []
    assert organization.value("address") == ""
    assert not organization.configured()


def test_broken_json_does_not_raise(config_dir):
    (config_dir / organization.CONFIG_FILE).write_text("{ 這不是 json", encoding="utf-8")
    assert organization.senders() == []
    assert not organization.configured()


def test_unknown_keys_are_ignored(config_dir):
    write(config_dir, organization.CONFIG_FILE, {"_說明": "註解", "address": "某地", "亂填": 1})
    loaded = organization.load()
    assert "_說明" not in loaded and "亂填" not in loaded
    assert loaded["address"] == "某地"


def test_senders_skip_rows_without_a_name(config_dir):
    write(config_dir, organization.CONFIG_FILE, {"senders": [
        {"short": "甲", "name": "甲公司", "tel": "02-1"}, {"short": "乙"}, "不是字典"]})
    assert organization.sender_names() == {"甲": "甲公司"}
    assert organization.sender_tels() == {"甲": "02-1"}


def test_short_name_defaults_to_the_full_name(config_dir):
    write(config_dir, organization.CONFIG_FILE, {"senders": [{"name": "甲公司"}]})
    assert organization.sender_names() == {"甲公司": "甲公司"}
    assert organization.sender_tels() == {}                         # 沒電話就不列


def test_address_lines_always_has_two_entries(config_dir):
    write(config_dir, organization.CONFIG_FILE, {"address": "整串地址"})
    assert organization.address_lines() == ("整串地址", "")

    organization._loaded = None
    write(config_dir, organization.CONFIG_FILE, {"address_lines": ["第一行", "第二行"]})
    assert organization.address_lines() == ("第一行", "第二行")

    organization._loaded = None
    write(config_dir, organization.CONFIG_FILE, {})
    assert organization.address_lines() == ("", "")


def test_configured_needs_both_a_sender_and_an_address(config_dir):
    write(config_dir, organization.CONFIG_FILE, {"senders": [{"name": "甲公司"}]})
    assert not organization.configured()
    organization._loaded = None
    write(config_dir, organization.CONFIG_FILE, {"senders": [{"name": "甲公司"}], "address": "某地"})
    assert organization.configured()
