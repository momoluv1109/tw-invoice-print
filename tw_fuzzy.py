"""Fuzzy pinyin keys so that same sounding names find each other.

王大明, 汪達名, wangdaming, wang da ming and wandamin all become "wandamin".
Sounds Taiwanese speakers often blur are merged: zh/z, ch/c, sh/s and
ang/an, eng/en, ing/in. Optional merges (n/l, f/h) are switched with flags.
"""

import re

from pypinyin import lazy_pinyin

MERGE_NL = True
MERGE_FH = True

SYLLABLES = frozenset(
	"""
a ai an ang ao ba bai ban bang bao bei ben beng bi bian biang biao bie bin bing bo bong bu ca cai can cang cao ce
cei cen ceng cha chai chan chang chao che chen cheng chi chong chou chu chua chuai chuan chuang chui chun chuo ci
cong cou cu cuan cui cun cuo da dai dan dang dao de den deng di dian diao die din ding diu dong dou du duan dui dun
duo e ei en eng er fa fan fang fei fen feng fiao fo fou fu ga gai gan gang gao ge gei gen geng gong gou gu gua guai
guan guang gui gun guo ha hai han hang hao he hei hen heng hong hou hu hua huai huan huang hui hun huo ji jia jian
jiang jiao jie jin jing jiong jiu ju juan jue jun ka kai kan kang kao ke ken keng kong kou ku kua kuai kuan kuang kui
kun kuo la lai lan lang lao le lei leng li lia lian liang liao lie lin ling liu lo long lou lu luan lun luo lv lve ma
mai man mang mao me mei men meng mi mian miao mie min ming miu mo mou mu na nai nan nang nao ne nei nen neng ni nian
niang niao nie nin ning niu nong nou nu nuan nun nuo nv nve o ou pa pai pan pang pao pei pen peng pi pian piao pie
pin ping po pou pu qi qia qian qiang qiao qie qin qing qiong qiu qu quan que qun ran rang rao re ren reng ri rong rou
ru rua ruan rui run ruo sa sai san sang sao se sen seng sha shai shan shang shao she shen sheng shi shou shu shua
shuai shuan shuang shui shun shuo si song sou su suan sui sun suo ta tai tan tang tao te teng ti tian tiao tie ting
tong tou tu tuan tui tun tuo wa wai wan wang wei wen weng wo wong wu xi xia xian xiang xiao xie xin xing xiong xiu xu
xuan xue xun ya yan yang yao ye yi yin ying yo yong you yu yuan yue yun za zai zan zang zao ze zei zen zeng zha zhai
zhan zhang zhao zhe zhen zheng zhi zhong zhou zhu zhua zhuai zhuan zhuang zhui zhun zhuo zi zong zou zu zuan zui zun
zuo
""".split()
)
PREFIXES = frozenset(s[:i] for s in SYLLABLES for i in range(1, len(s) + 1))

# Company suffixes and bracket text are dropped so the key is the name people say
SUFFIXES = ("股份有限公司", "有限公司", "企業社", "實業社")
BRACKETS = re.compile(r"[\(（【\[].*?[\)）】\]]")
HAN = re.compile(r"[㐀-鿿豈-﫿]+")


def fuzzy_syllable(s):
	s = s.lower().replace("ü", "v")
	if s[:2] in ("zh", "ch", "sh"):
		s = s[0] + s[2:]
	if s.endswith("ng") and not s.endswith("ong"):
		s = s[:-1]
	if MERGE_NL and s.startswith("l"):
		s = "n" + s[1:]
	if MERGE_FH:
		if s.startswith("hu") and len(s) > 2:
			s = "f" + s[2:]
		elif s.startswith("h"):
			s = "f" + s[1:]
	return s


def segment(text):
	"""Split run together pinyin into syllables. The last one may be half typed."""
	n = len(text)
	best = [None] * (n + 1)
	best[0] = []
	for i in range(n):
		if best[i] is None:
			continue
		for j in range(i + 1, min(n, i + 6) + 1):
			piece = text[i:j]
			ok = piece in SYLLABLES or (j == n and piece in PREFIXES)
			if ok and (best[j] is None or len(best[i]) + 1 < len(best[j])):
				best[j] = best[i] + [piece]
	return best[n]


def to_syllables(text):
	"""Chinese, pinyin or a mix of both into a list of plain pinyin syllables.

	Returns None when a latin part is not pinyin (for example initials like wdm).
	"""
	out = []
	pos = 0
	for m in HAN.finditer(text):
		latin = text[pos : m.start()]
		pos = m.end()
		part = _latin_syllables(latin)
		if part is None:
			return None
		out += part + lazy_pinyin(m.group())
	part = _latin_syllables(text[pos:])
	if part is None:
		return None
	return out + part


def _latin_syllables(text):
	out = []
	for chunk in re.findall(r"[a-zA-Zü]+", text):
		seg = segment(chunk.lower().replace("ü", "v"))
		if seg is None:
			return None
		out += seg
	return out


def core_name(name):
	name = BRACKETS.sub("", name or "").strip()
	for suf in SUFFIXES:
		if name.endswith(suf) and len(name) > len(suf):
			return name[: -len(suf)]
	return name


def fuzzy_full(text):
	syl = to_syllables(text)
	return "".join(fuzzy_syllable(s) for s in syl) if syl else ""


def fuzzy_initials(text):
	syl = to_syllables(text)
	return "".join(fuzzy_syllable(s)[0] for s in syl if s) if syl else ""


def customer_keys(customer_name, aliases=""):
	"""The two stored keys for a customer, each a space separated list."""
	names = [core_name(customer_name)]
	names += [core_name(a) for a in re.split(r"[,，、;；\s]+", aliases or "") if a.strip()]
	full, initials = [], []
	for n in names:
		f, i = fuzzy_full(n), fuzzy_initials(n)
		if f and f not in full:
			full.append(f)
		if i and i not in initials:
			initials.append(i)
	return " ".join(full), " ".join(initials)


def query_keys(txt):
	"""What to look for in the stored keys for what the user typed."""
	txt = (txt or "").strip()
	full = fuzzy_full(txt)
	initials = ""
	if re.fullmatch(r"[a-zA-Z]{2,8}", txt):
		initials = re.sub(r"([zcs])h", r"\1", txt.lower())
		if MERGE_NL:
			initials = initials.replace("l", "n")
		if MERGE_FH:
			initials = initials.replace("h", "f")
	return full, initials
