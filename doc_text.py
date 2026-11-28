"""讀 Word 97-2003 的 .doc 文字,不開 Word:不會跑巨集,也不會在檔案旁邊留下暫存檔。

.doc 是一個 OLE 複合檔,裡面的 WordDocument 串流放文字,0Table 或 1Table 串流記錄文字分成哪幾段。
"""
import struct

SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
FREE, END = 0xFFFFFFFF, 0xFFFFFFFE
HEADER_DIFAT_OFFSET, HEADER_DIFAT_COUNT = 76, 109
DIRECTORY_ENTRY = 128
STREAM, ROOT = 2, 5
USES_TABLE_1 = 0x0200           # FIB 旗標:表格串流是 1Table
CCP_OFFSET, CLX_OFFSET = 76, 418    # FIB 裡各段字數與段落表的位置
PIECE_STRUCT_SIZE, COMPRESSED = 8, 0x40000000
STORIES = ("main", "footnote", "header", "macro", "comment", "endnote", "textbox", "header_textbox")
CONTROL_CHARS = {7: "\t", 11: "\n", 12: "\n", 13: "\n", 1: "", 8: "", 19: "", 20: "", 21: ""}


class NotDoc(Exception):
    pass


def _chain(table, start, sector):
    """照配置表串起一個串流的所有磁區。表壞掉時也會停下來。"""
    parts, at, steps = [], start, 0
    while at not in (END, FREE) and at < len(table) and steps <= len(table):
        parts.append(sector(at))
        at = table[at]
        steps += 1
    return b"".join(parts)


def _read_streams(data):
    """回傳 {串流名稱: 內容} 中用得到的串流。"""
    if data[:8] != SIGNATURE:
        raise NotDoc("不是 Word 97-2003 格式")
    size = 1 << struct.unpack_from("<H", data, 30)[0]
    mini_size = 1 << struct.unpack_from("<H", data, 32)[0]
    dir_start, _, cutoff, mini_start, mini_count, difat_next, difat_count = struct.unpack_from("<7I", data, 48)

    def sector(i):
        return data[(i + 1) * size:(i + 2) * size]

    fat_sectors = list(struct.unpack_from(f"<{HEADER_DIFAT_COUNT}I", data, HEADER_DIFAT_OFFSET))
    for _ in range(difat_count):
        if difat_next in (END, FREE):
            break
        chunk = struct.unpack(f"<{size // 4}I", sector(difat_next))
        fat_sectors.extend(chunk[:-1])
        difat_next = chunk[-1]
    fat = []
    for at in fat_sectors:
        if at != FREE:
            fat.extend(struct.unpack(f"<{size // 4}I", sector(at)))

    directory = _chain(fat, dir_start, sector)
    entries, mini_stream = {}, b""
    for offset in range(0, len(directory) - DIRECTORY_ENTRY + 1, DIRECTORY_ENTRY):
        entry = directory[offset:offset + DIRECTORY_ENTRY]
        name_size = struct.unpack_from("<H", entry, 64)[0]
        if name_size < 2:
            continue
        start, length = struct.unpack_from("<II", entry, 116)
        if entry[66] == ROOT:
            mini_stream = _chain(fat, start, sector)[:length]
        elif entry[66] == STREAM:
            entries[entry[:name_size - 2].decode("utf-16le", "replace")] = (start, length)

    raw = _chain(fat, mini_start, sector) if mini_count else b""
    mini_fat = struct.unpack(f"<{len(raw) // 4}I", raw[:len(raw) // 4 * 4])

    def read(name):
        if name not in entries:
            raise NotDoc(f"缺少 {name}")
        start, length = entries[name]
        if length >= cutoff:
            return _chain(fat, start, sector)[:length]
        return _chain(mini_fat, start, lambda i: mini_stream[i * mini_size:(i + 1) * mini_size])[:length]

    return read


def _full_text(word, table):
    """依段落表把全部文字接起來:壓縮的段是單位元組,其他是 UTF-16。"""
    fc_clx, lcb_clx = struct.unpack_from("<II", word, CLX_OFFSET)
    clx = table[fc_clx:fc_clx + lcb_clx]
    at = 0
    while at < len(clx) and clx[at] == 1:
        at += 3 + struct.unpack_from("<H", clx, at + 1)[0]
    if at >= len(clx) or clx[at] != 2:
        raise NotDoc("找不到文字段落表")
    size = struct.unpack_from("<I", clx, at + 1)[0]
    plc = clx[at + 5:at + 5 + size]
    count = (size - 4) // (4 + PIECE_STRUCT_SIZE)
    positions = struct.unpack_from(f"<{count + 1}I", plc, 0)
    pieces = []
    for i in range(count):
        chars = positions[i + 1] - positions[i]
        fc = struct.unpack_from("<I", plc, (count + 1) * 4 + i * PIECE_STRUCT_SIZE + 2)[0]
        if fc & COMPRESSED:
            start = (fc & ~COMPRESSED) // 2
            pieces.append(word[start:start + chars].decode("cp1252", "replace"))
        else:
            pieces.append(word[fc:fc + chars * 2].decode("utf-16le", "replace"))
    return "".join(pieces)


def stories(path):
    """回傳 {內文、文字方塊…: 文字};換行一律是 \\n。讀不了時丟 NotDoc。"""
    with open(path, "rb") as f:
        data = f.read()
    try:
        read = _read_streams(data)
        word = read("WordDocument")
        table = read("1Table" if struct.unpack_from("<H", word, 10)[0] & USES_TABLE_1 else "0Table")
        text = _full_text(word, table)
        lengths = struct.unpack_from(f"<{len(STORIES)}i", word, CCP_OFFSET)
    except (struct.error, IndexError, ValueError) as exc:
        raise NotDoc(f"檔案內容讀不懂:{exc}") from exc
    result, at = {}, 0
    for name, length in zip(STORIES, lengths):
        piece = text[at:at + length]
        result[name] = "".join(CONTROL_CHARS.get(ord(ch), ch) for ch in piece)
        at += length
    return result
