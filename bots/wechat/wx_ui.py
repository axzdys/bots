"""微信平台适配层（企业微信 / wechaty 本地仿真）。

微信与 Telegram 的根本差异不在渲染，而在**输入习惯**：

- Telegram 用户习惯 `/命令`，命令菜单 + 内联键盘是好搭档
- 微信用户几乎不打规范指令，实际会说「午饭 28」「打车 35」「明天提醒我交房租」
  「域名快到期了吗」，而且往往连主关键词都省略

所以微信侧的适配重点是**口语化意图识别**与**排版约束**：

- IntentMatcher  把口语短语映射到 (意图, 参数)，供各微信机器人复用
- Segmenter     微信气泡里的长列表很难读，超过阈值折叠为「前 N 条 + 查看全部」
- 微信单条消息虽然能长，但超过 ~800 字在手机端就是一屏滚动，故默认截断并给出口令

企业微信本身支持 markdown 消息，但个人微信（wechaty）不支持，因此这里的文本
输出保持纯文本 + emoji，不使用任何标记语法，保证两端都能正常显示。
"""
import re
from datetime import date, timedelta

# ---------------------------------------------------------------- 口语化意图

# 金额表达：三十五 / 三十五块 / 35 / 35.5 / 一百二
_CN_NUM = {"零": 0, "一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5,
           "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "百": 100, "千": 1000}

# 口语里常见的「花费」动词，用于判定这是不是一笔消费
SPEND_VERBS = ["花了", "花掉", "花费", "付了", "付掉", "支付", "买了", "买", "充了",
               "订了", "订", "消费", "用了", "支出", "报销", "吃了", "吃", "喝了", "喝",
               "搞了", "弄了", "点了", "点", "来了一份"]

# 「买菜」「买书」这类：动词与名词构成的完整词，不能拆开
COMPOUND_SPEND_WORDS = ["买菜", "买书", "买药", "买米", "买菜", "买票", "买油", "买盐",
                        "吃饭", "喝奶茶", "吃外卖", "买水果", "买衣服", "买鞋"]

# 查询类动词：这些不是消费（「帮我看一下账单」不是花了 1 块）
QUERY_VERBS = ["看", "查", "找", "问", "搜", "统计", "算", "列", "显示", "翻"]

# 口语里常见的收入表达（出现这些词就不是「支出」）
INCOME_VERBS = ["收入", "工资", "薪水", "发了", "到账", "奖金", "红包", "收款",
                "报销了", "收到", "赚了", "进账", "返现", "退款"]

# 提醒类口语：把「提醒我」当动词用
REMIND_VERBS = ["提醒我", "提醒", "别忘了", "记得", "要记得", "别忘"]

# 时间词（用于把口语提醒拆成「时间 + 事项」）
# 组合顺序很重要：先匹配更长的组合（「明天下午三点」），
# 否则正则会在「明天」处停下，把「下午三点」误当成事项内容。
_DAY_WORDS = r"(今天|明天|后天|大后天|昨天|前天|本周|这周|下周|下下周|周末|月底|月初)"
_TIME_PART = r"(上午|下午|中午|晚上|早上|凌晨|\d{1,2}[:：]\d{2}|\d{1,2}点(?:半|\d{1,2}分?)?)"
_WEEK_WORDS = r"(周[一二三四五六日天])"
_TIME_WORDS = rf"({_DAY_WORDS}(?:{_TIME_PART})?|{_TIME_PART}|{_WEEK_WORDS})"


def cn_number(text: str) -> float | None:
    """解析中文数字（三十五 / 一百二 / 十五 / 两千）。无法解析返回 None。

    解析方向是「从左往右」：读到单位（十/百/千）时，把前面累积的数字乘以单位。
        二十八 = 2×10 + 8 = 28
        三十五 = 3×10 + 5 = 35
        一百二十 = 1×100 + 2×10 = 120

    「一百二」按口语习惯读作 120（末位补十位）；这条规则只适用于「百/千」，
    不能套到「二十八」上——那里的「八」就是个位，否则会算成 100。
    """
    s = (text or "").strip()
    if not s:
        return None
    if s.isdigit():
        return float(s)
    if not all(ch in _CN_NUM or ch in "十百千" for ch in s):
        return None

    # 口语规则：「一百二」= 120（末位数字表示十位），仅限百/千级，显式「零」时不用
    if ("零" not in s and len(s) >= 3 and s[-1] in _CN_NUM
            and s[-1] not in "十百千" and s[-2] in "百千"):
        base = cn_number(s[:-1])
        if base is not None:
            return base + _CN_NUM[s[-1]] * 10

    total = 0
    digit = 0
    for ch in s:
        if ch in "十百千":
            total += (digit or 1) * _CN_NUM[ch]
            digit = 0
        else:
            digit = _CN_NUM[ch]
    return float(total + digit)


def parse_money(text: str) -> tuple[str, float | None]:
    """从口语里抽出金额。返回 (剩余文本, 金额)。

    支持：35 / 35.5 / 35块 / 35元 / 三十五块 / 一百二
    """
    s = (text or "").strip()
    if not s:
        return "", None

    # 带单位的数字优先
    m_num = re.search(r"(\d+(?:\.\d+)?)\s*(块钱|块|元|毛|角|rmb|RMB|￥|¥)?", s)
    if m_num:
        amount = float(m_num.group(1))
        rest = (s[:m_num.start()] + " " + s[m_num.end():]).strip()
        # 数字与项目名之间可能没有空格（「买菜12.5」「打车35」）：
        # 去掉数字后留下的残字要并回项目名，不能当成独立片段丢掉。
        rest = re.sub(r"\s{2,}", " ", rest)
        return rest, amount

    # 中文数字（可带可不带单位：「二十八」「三十五块」）
    m_cn = re.search(r"([零一二两三四五六七八九十百千]{1,6})\s*(块钱|块|元)?", s)
    if m_cn:
        val = cn_number(m_cn.group(1))
        if val is not None and val > 0:
            rest = (s[:m_cn.start()] + " " + s[m_cn.end():]).strip()
            return re.sub(r"\s{2,}", " ", rest), val
    return s, None


def strip_spend_verb(text: str) -> str:
    """剥掉口语里的花费动词，留下项目名。

    动词可能出现在开头（「打车35」）、中间（「打车花了35」「晚上吃了火锅200」）
    或结尾（「中午饭30」）。但不能无脑删所有动词——「买菜」「买咖啡」里的
    「买」是项目名的一部分，删掉会留下「菜」「咖啡」这种残词，分类也随之出错。

    词内结构的判据：动词是单字，且剥完只剩 1 个汉字时，说明它是词的一部分
    （「买菜」→「菜12.5」），此时保留原词。多字动词（「花了」「买了」「消费」）
    则是独立的动词用法，一律剥掉。
    """
    s = (text or "").strip()
    # 完整词优先保护：「买菜」「买书」不会被拆成「菜」「书」
    for w in COMPOUND_SPEND_WORDS:
        if s.startswith(w):
            return s
    for _ in range(3):
        changed = False
        for v in SPEND_VERBS:
            # 开头
            if s.startswith(v):
                rest = s[len(v):].strip("的 　 ")
                if rest and not (len(v) == 1 and len(rest) == 1 and re.fullmatch(r"[一-鿿]", rest)):
                    s = rest
                    changed = True
                    break
            # 结尾（「中午饭30」里的动词在数字前，剥完尾巴的情况较少，
            # 主要处理「买了」「花了」这种粘在数字前的情况）
            if s.endswith(v) and len(v) >= 2:
                s = s[: -len(v)].strip("的 　 ")
                changed = True
                break
        if not changed:
            break

    # 剥完可能又露出一个动词（「打车花了35」→「打车35」）
    return s.strip("的 　 ")


def strip_inner_verbs(text: str) -> str:
    """剥掉夹在项目名中间的花费动词（「晚上吃了火锅200」→「晚上火锅200」）。

    只处理「动词 + 后续仍有实义内容」的情况，避免误伤「买菜」这类词。
    """
    s = (text or "").strip()
    for _ in range(3):
        changed = False
        for v in SPEND_VERBS:
            idx = s.find(v)
            if idx <= 0:
                continue
            head = s[:idx]
            tail = s[idx + len(v):].strip("的 　 ")
            if not head or not tail:
                continue
            # 单字动词 + 单字残留，且都在词中间 -> 可能是词内（「热买」），跳过
            if len(v) == 1 and len(tail) == 1 and re.fullmatch(r"[一-鿿]", tail):
                continue
            s = head + tail
            changed = True
            break
        if not changed:
            break
    return s


def looks_like_expense(text: str) -> bool:
    """判断一句话是否像一笔消费（收入类与查询类要排除）。"""
    s = (text or "").strip()
    if not s:
        return False
    if any(v in s for v in INCOME_VERBS):
        return False
    # 查询类：不是花钱。先剥掉礼貌壳再看开头是不是查询动词
    bare = re.sub(r"^(请问|请|麻烦|帮我|帮忙|给我|我要|我想|能不能|可以|稍微|那个|这个)\s*", "", s)
    if any(bare.startswith(v) for v in QUERY_VERBS):
        return False
    if any(v in s for v in SPEND_VERBS):
        return True
    # 「午饭 28」这种：短句 + 金额
    if len(s) <= 12:
        _, amt = parse_money(s)
        if amt is not None and amt > 0:
            # 去掉金额部分后还得有中文项目名
            rest, _ = parse_money(s)
            return bool(re.search(r"[一-鿿]", rest))
    return False


def extract_expense(text: str) -> tuple[str, float | None] | None:
    """从一句口语里解析出 (项目, 金额)。不像消费则返回 None。

    例：
        「午饭28」      -> ("午饭", 28.0)
        「打车花了35」  -> ("打车", 35.0)
        「买咖啡 18块」 -> ("咖啡", 18.0)
        「午饭 二十八」 -> ("午饭", 28.0)
    """
    s = (text or "").strip()
    if not s:
        return None
    if not looks_like_expense(s):
        return None
    # 顺序很重要：先剥动词再取金额。反过来的话，「打车花了35」切掉数字后
    # 变成「打车花了」，动词就黏在了项目名尾部，剥不干净。
    item = strip_spend_verb(s)
    item = strip_inner_verbs(item)
    rest, amount = parse_money(item)
    if amount is None or amount <= 0:
        return None
    # 剥动词后可能又露出一个动词（「打车花了35」→「打车35」→ 剥「打车」不成）
    item = strip_inner_verbs(strip_spend_verb(rest)).strip()
    item = re.sub(r"^[的了给在]\s*", "", item).strip()
    if not item or not re.search(r"[一-鿿]", item):
        return None
    return item, amount

def extract_reminder(text: str) -> tuple[str, str] | None:
    """解析口语提醒：抽出 (时间表达, 事项)。

    中文里时间与动词有两种语序，都要认：
        「提醒我明天下午三点交房租」-> ("明天下午三点", "交房租")
        「明天下午三点提醒我交房租」-> ("明天下午三点", "交房租")
        「别忘了周五还信用卡」      -> ("周五", "还信用卡")
    """
    s = (text or "").strip()
    if not s:
        return None

    # 情况一：时间在动词之前
    for verb in REMIND_VERBS:
        m = re.search(_TIME_WORDS + r".{0,6}?" + re.escape(verb), s)
        if m:
            time_part = m.group(0)[:m.group(0).rfind(verb)].strip()
            # 时间词前面可能带主语「我」（「我明天下午三点交房租」）
            time_part = re.sub(r"^我\s*", "", time_part).strip()
            body = s[m.end():].strip()
            body = re.sub(r"^(了|要|去|帮我|给我|我)\s*", "", body).strip()
            if body:
                return time_part, body

    # 情况二：时间在动词之后
    for verb in REMIND_VERBS:
        idx = s.find(verb)
        if idx >= 0:
            body = s[idx + len(verb):].strip()
            body = re.sub(r"^(了|要|去|帮我|给我|我)\s*", "", body).strip()
            if not body:
                continue
            # 从 body 开头抓时间词
            tm = re.match(_TIME_WORDS, body)
            if tm:
                time_part = tm.group(0)
                body = body[tm.end():].strip()
            else:
                time_part = ""
            if body:
                return time_part, body
    return None


def normalize_query(text: str) -> str:
    """把口语查询归一化：去掉「一下」「看看」「查查」「请问」等礼貌壳。

    微信里常见「帮我查一下域名」「请问帮我看看域名列表」，礼貌壳可以叠加多次，
    所以要循环剥离。

    关键：尾缀要连着前面的动词一起剥（剥「查一下」而不是只剥「一下」），
    否则「查一下域名列表」会变成「查域名列表」，前面的「查」还在，匹配不上。
    """
    s = (text or "").strip()
    for _ in range(4):
        before = s
        # 前缀：礼貌壳
        s = re.sub(r"^(请问|请|麻烦|帮我|帮忙|给我|我要|我想|能不能|可以|稍微|那个|这个)\s*", "", s)
        # 前缀：查询动词 + 一下（「查一下好友列表」-> 「好友列表」）
        s = re.sub(r"^(查一下|查下|查询一下|查询下|看一下|看下|看看|找一下|搜一下)\s*", "", s)
        # 前缀：查询动词 + 时间限定（「查询账号列表」-> 「账号列表」）
        s = re.sub(r"^(查询|查|查看|看|搜索|搜)\s*", "", s)
        # 尾缀：动词+一下 一起剥
        s = re.sub(r"(查一下|查下|查查|查询一下|查询下|看一下|看下|看看|瞧一下|瞧|一下)$", "", s)
        # 纯语气词
        s = re.sub(r"(呢|呀|啊|哦|哈)$", "", s)
        if s == before:
            break
    return s.strip()


# ---------------------------------------------------------------- 排版

class Segmenter:
    """微信长列表分段器。

    微信气泡在手机上超过一屏就要滚动，长列表体验很差。这里按行数与字符数
    双阈值分段：超出部分折叠为「… 还有 N 条，回复『全部』查看」。
    """

    def __init__(self, max_lines: int = 12, max_chars: int = 800):
        self.max_lines = max_lines
        self.max_chars = max_chars

    def fold(self, lines: list[str], more_cmd: str = "全部") -> list[str]:
        """返回可安全发送的文本行。超限时截断并追加折叠提示。"""
        if not lines:
            return []
        if len(lines) <= self.max_lines and sum(len(x) for x in lines) <= self.max_chars:
            return lines
        kept: list[str] = []
        size = 0
        for ln in lines:
            if len(kept) >= self.max_lines or size + len(ln) > self.max_chars:
                break
            kept.append(ln)
            size += len(ln)
        remaining = len(lines) - len(kept)
        if remaining > 0:
            kept.append(f"… 还有 {remaining} 条，回复「{more_cmd}」查看全部")
        return kept


def today_cn() -> str:
    d = date.today()
    return f"{d.month}月{d.day}日"


def relative_day(offset: int) -> str:
    """相对日期的中文说法（今天/明天/后天/周几）。"""
    d = date.today() + timedelta(days=offset)
    if offset == 0:
        return "今天"
    if offset == 1:
        return "明天"
    if offset == 2:
        return "后天"
    if offset == -1:
        return "昨天"
    return ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][d.weekday()]
