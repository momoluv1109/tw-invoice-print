"""印章圖檔轉成印表機的點陣資料,以及存一份到 data/。"""
import os

import pytest

import stamp


def test_bgr_rows_are_bottom_up_bgr_and_padded_to_four_bytes():
    rows = [["#ff0000", "#00ff00"],      # 上面一列:紅、綠
            ["#0000ff", "#ffffff"]]      # 下面一列:藍、白
    data = stamp.bgr_rows(rows)
    # 每列 2 個像素 = 6 bytes,補到 8
    assert data == bytes([255, 0, 0, 255, 255, 255, 0, 0,
                          0, 0, 255, 0, 255, 0, 0, 0])


def test_bgr_rows_accepts_sixteen_bit_colours():
    assert stamp.bgr_rows([["#ffff00000000"]]) == bytes([0, 0, 255, 0])


def test_save_copy_replaces_the_old_stamp(tmp_path):
    source = tmp_path / "我的章.PNG"
    source.write_bytes(b"png")
    data = tmp_path / "data"
    data.mkdir()
    (data / "stamp.gif").write_bytes(b"old")
    target = stamp.save_copy(str(source), str(data))
    assert os.path.basename(target) == "stamp.png"
    assert stamp.find(str(data)) == target
    assert not (data / "stamp.gif").exists()


def test_save_copy_refuses_other_formats(tmp_path):
    source = tmp_path / "章.jpg"
    source.write_bytes(b"jpg")
    with pytest.raises(ValueError):
        stamp.save_copy(str(source), str(tmp_path))
    assert stamp.find(str(tmp_path)) == ""
