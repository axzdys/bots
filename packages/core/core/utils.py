"""通用文本解析工具：中文日期、金额、优先级、关键词、水贴识别、FTS5 中文检索辅助。

中文 FTS5 方案：默认分词器把整串 CJK 当一个 token，因此索引时把 CJK 文本
切分为重叠双字（"全文检索" -> "全文 文检 检索"），查询时构造等价的
FTS5 短语表达式以保持相邻语义；单字/无结果时回退 LIKE。
"""
import re
from collections import Counter
from datetime import date, timedelta

CJK_RE = re.compile(r"[\u4e00-\u9fff·]+")
ASCII_RE = re.compile(r"[A-Za-z0-9_@.\-]+")

WEEK_CN = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}

# 无意义水贴模式（群聊摘要用）
_WATER_PATTERNS = [
    re.compile(r"^[\s。.,，。!！?？~～·…]+$"),
    re.compile(r"^(哈){2,}[。.!！~～]*$"),
    re.compile(r"^[嘿哦嗯噢喔呀哎噢呃]{1,3}[。.!！~～]*$"),
    re.compile(
        r"^(好的?|好嘞|好滴|好耶|收到|了解|明白|没问题|嗯嗯|哦哦|嗯呐|行吧|可以|ok|okay|sure|yes|no|thanks?|thx|哦|嗯|哦哦哦)[\s!！.。~～]*$",
        re.IGNORECASE,
    ),
    re.compile(r"^(6{2,}|2{3,}|1{3,}|h{3,}|lol|草|卧槽|牛逼|nb|赞|强|真实|确实|\+1|\-1)[\s!！.。~～]*$", re.IGNORECASE),
    re.compile(r"^[\U0001F300-\U0001FAFF\u2600-\u27BF\s]+$"),  # 纯 emoji
]


# ---------------------------------------------------------------- FTS 中文检索
def seg_for_index(text: str) -> str:
    """把任意文本切分为 FTS5 可索引 token 流（英文单词小写 + CJK 重叠双字）。"""
    tokens: list[str] = []
    for part in re.findall(r"[A-Za-z0-9_@.\-]+|[\u4e00-\u9fff]+|[^\sA-Za-z0-9_\-\u4e00-\u9fff]+", text or ""):
        if CJK_RE.fullmatch(part):
            part = part.replace("·", "")
            if len(part) == 1:
                tokens.append(part)
            else:
                tokens.extend(part[i : i + 2] for i in range(len(part) - 1))
        elif part.strip():
            tokens.append(part.lower())
    return " ".join(tokens)


def fts_match_query(q: str) -> tuple[str | None, bool]:
    """构造 FTS5 MATCH 表达式。返回 (表达式, 是否需要 LIKE 兜底)。

    CJK 词 >=2 字 -> 短语（保持相邻语义）；单字 CJK 无法用双字索引命中，
    需要调用方做 LIKE 兜底。
    """
    exprs: list[str] = []
    needs_like = False
    for part in re.findall(r"[A-Za-z0-9_@.\-]+|[\u4e00-\u9fff·]+", q or ""):
        if CJK_RE.fullmatch(part):
            clean = part.replace("·", "")
            if len(clean) >= 2:
                grams = [clean[i : i + 2] for i in range(len(clean) - 1)]
                exprs.append('"' + " ".join(grams) + '"')
            else:
                needs_like = True
        else:
            exprs.append('"' + part.lower() + '"')
    if not exprs:
        return None, True
    return " ".join(exprs), needs_like


def highlight(text: str, q: str, width: int = 56, mark: tuple[str, str] = ("『", "』")) -> str:
    """在原文中定位关键词并高亮（返回带省略号的片段）。"""
    text = (text or "").strip()
    if not text:
        return ""
    pos = -1
    best = ""
    for token in sorted(re.findall(r"[A-Za-z0-9_@.\-]+|[\u4e00-\u9fff·]+", q or ""), key=len, reverse=True):
        if not token:
            continue
        idx = text.lower().find(token.lower())
        if idx >= 0 and len(token) > len(best):
            best, pos = token, idx
    if pos < 0:
        return truncate(text, width)
    start = max(0, pos - width // 3)
    end = min(len(text), pos + len(best) + width)
    frag = ("…" if start > 0 else "") + text[start:end] + ("…" if end < len(text) else "")
    return frag.replace(best, mark[0] + best + mark[1], 1)


# ---------------------------------------------------------------- 日期
def parse_cn_date(text: str, today: date | None = None) -> date | None:
    """从中文/数字混合文本解析日期（面向聊天场景的启发式规则）。"""
    today = today or date.today()
    t = text or ""

    m = re.search(r"(\d{4})[-/年.](\d{1,2})[-/月.](\d{1,2})日?", t)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None

    m = re.search(r"(\d+)\s*天[后後]", t)
    if m:
        return today + timedelta(days=int(m.group(1)))

    m = re.search(r"(\d{1,2})月(\d{1,2})[日号]?", t)
    if not m:
        m = re.search(r"(?<!\d)(\d{1,2})[-/](\d{1,2})(?!\d)", t)
    if m:
        try:
            d = date(today.year, int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None
        if d < today:
            try:
                d = date(today.year + 1, int(m.group(1)), int(m.group(2)))
            except ValueError:
                return None
        return d

    m = re.search(r"(\d+)个?月[后後]", t)
    if m:
        months = int(m.group(1))
        y, mo = today.year, today.month + months
        while mo > 12:
            mo -= 12
            y += 1
        try:
            return date(y, mo, today.day)
        except ValueError:
            return date(y, mo, 28)

    if re.search(r"今天|今日|当晚", t):
        return today
    if re.search(r"明天|明日", t):
        return today + timedelta(days=1)
    if "后天" in t:
        return today + timedelta(days=2)

    m = re.search(r"下(?:一)?个?(?:周|星期)([一二三四五六日天])", t)
    if m:
        wd = WEEK_CN[m.group(1)]
        next_monday = today + timedelta(days=7 - today.weekday())
        return next_monday + timedelta(days=wd)
    m = re.search(r"(?:本|这)?(?:周|星期)([一二三四五六日天])", t)
    if m:
        wd = WEEK_CN[m.group(1)]
        delta = (wd - today.weekday()) % 7 or 7
        return today + timedelta(days=delta)
    if re.search(r"周末", t):
        delta = (5 - today.weekday()) % 7 or 7
        return today + timedelta(days=delta)
    if re.search(r"月底", t):
        nxt = date(today.year + (today.month == 12), today.month % 12 + 1, 1)
        return nxt - timedelta(days=1)
    return None


def days_until(d: str | date, today: date | None = None) -> int:
    """目标日期距今天的天数（负数=已过期）。"""
    today = today or date.today()
    if isinstance(d, str):
        d = date.fromisoformat(d.strip()[:10])
    return (d - today).days


def add_months(d: date, months: int) -> date:
    y, mo = d.year, d.month + months
    while mo > 12:
        mo -= 12
        y += 1
    while mo < 1:
        mo += 12
        y -= 1
    try:
        return d.replace(year=y, month=mo)
    except ValueError:
        return d.replace(year=y, month=mo, day=28)


def fmt_date(d: date | None) -> str | None:
    return d.isoformat() if d else None


# ---------------------------------------------------------------- 数值
def parse_amount(text: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:元|块|¥|￥)?", (text or "").replace(",", ""))
    return float(m.group(1)) if m else None


def fmt_money(v: float | int | None) -> str:
    if v is None:
        return "-"
    return f"{float(v):,.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


# ---------------------------------------------------------------- 优先级 / 关键词 / 水贴
def extract_priority(text: str) -> str:
    t = text or ""
    if re.search(r"P0|紧急|立即|马上|最高优", t, re.IGNORECASE):
        return "P0"
    if re.search(r"P1|重要|尽快|优先", t, re.IGNORECASE):
        return "P1"
    if re.search(r"P2|不急|有空再|低优|随意", t, re.IGNORECASE):
        return "P2"
    return ""


_STOPWORDS = set(
    "的 了 是 在 有 和 我 你 他 她 它 们 这 那 也 都 很 就 要 不 到 一 个 什么 这个 那个 还是 但是 因为 所以 如果 那么 以及 或者 可以 我们 你们 自己 没有 就是 关于 进行 一下 我们 你们 还有 时候 已经 现在 之前 之后 直接 通过 可能 需要 应该 觉得 感觉 问题 处理 工作 内容".split()
)


def extract_keywords(text: str, topn: int = 8) -> list[str]:
    """中英混排关键词提取（ASCII 词 + CJK 双字词频）。"""
    words: list[str] = []
    for part in ASCII_RE.findall(text or ""):
        words.append(part.lower())
    for part in CJK_RE.findall(text or ""):
        part = part.replace("·", "")
        words.extend(part[i : i + 2] for i in range(len(part) - 1))
    freq = Counter(w for w in words if w not in _STOPWORDS and len(w) >= 1 and w not in "的了是在有和")
    return [w for w, _ in freq.most_common(topn)]


def is_water_post(line: str) -> bool:
    """判定一行群聊是否为无意义水贴（含问号/@/链接的一律不算）。"""
    s = (line or "").strip()
    if not s:
        return True
    if re.search(r"[?？]|http|@|【|\d{3,}", s):
        return False
    s2 = s.lower()
    for pat in _WATER_PATTERNS:
        if pat.match(s2):
            return True
    if len(s) <= 2 and not re.search(r"[?？]", s):
        return True
    return False


def truncate(s: str, n: int = 60) -> str:
    s = (s or "").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


# ---------------------------------------------------------------- @ 提及
_MENTION_USER_RE = re.compile(r"@_user_\d+")      # 飞书：@ 某人后文本里的占位符
_MENTION_HEAD_RE = re.compile(r"^@[^\s@]+\s+")    # Telegram / 企微：开头的 @名字


def strip_mention(text: str) -> str:
    """去掉消息中的 @ 提及标记，再交给指令解析。

    飞书群聊里 @ 机器人后，事件文本是 `@_user_1 帮助`；Telegram 是
    `@my_bot /status`；企业微信是 `@机器人名 帮助`。真实通道接入时应先调用本函数，
    否则所有指令匹配都会因为前缀而失败。
    """
    s = (text or "").strip()
    s = _MENTION_USER_RE.sub("", s)
    s = _MENTION_HEAD_RE.sub("", s)
    return s.strip()


def now_iso() -> str:
    from datetime import datetime

    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def today_str() -> str:
    from datetime import date as _d

    return _d.today().isoformat()
