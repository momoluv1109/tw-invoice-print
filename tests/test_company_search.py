"""公司搜尋:同音字、拼音、字首。打錯字也要找得到,不然得翻整份清單。"""
import company_search


COMPANIES = [
    {"code": "A01", "abbr": "德澤", "name": "德澤企業有限公司", "taxid": "53212539", "source": "自建"},
    {"code": "A02", "abbr": "全泰", "name": "全泰工業股份有限公司", "taxid": "04595257", "source": "自建"},
    {"code": "A03", "abbr": "王大明", "name": "王大明有限公司", "taxid": "", "source": "自建",
     "aliases": "汪達名"},
]


def find(text):
    index = company_search.build_index(COMPANIES)
    return [COMPANIES[i]["abbr"] for i in company_search.search(index, text)]


def test_empty_search_returns_everything():
    assert len(find("")) == len(COMPANIES)


def test_exact_and_partial_names_match():
    assert find("德澤") == ["德澤"]
    assert find("全泰工業") == ["全泰"]


def test_homophones_and_pinyin_match():
    assert "王大明" in find("汪達名")
    assert "王大明" in find("wangdaming")
    assert "王大明" in find("wang da ming")


def test_aliases_match():
    assert "王大明" in find("汪達名")


def test_nonsense_finds_nothing():
    assert find("完全沒有這家") == []


def test_split_aliases_handles_several_separators():
    assert company_search.split_aliases("甲, 乙、丙 丁") == ["甲", "乙", "丙", "丁"]
    assert company_search.split_aliases("") == []
