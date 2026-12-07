"""微信机器人基类：口语化输入识别与排版约束。

微信与 Telegram 的适配方向完全不同：

- Telegram 靠 **命令**（/status、/help）+ 内联键盘，用户知道要敲什么
- 微信靠 **自然语言**，用户不会为机器人背命令，实际会说：
    「午饭28」「打车花了35」「提醒我明天下午三点交房租」「帮我查一下域名」

所以微信侧的适配集中在两件事：

1. **口语化识别**（parse_spoken / match_intent）
   把「帮我查一下域名」这类礼貌壳 + 口语动词还原成规范指令，
   让现有的 startswith 匹配能命中。

2. **排版约束**（reply_lines / fold）
   微信气泡在手机上超一屏就要滚动，长列表必须折叠；
   且微信（个人号）不支持 markdown，所有输出保持纯文本 + emoji。

企业微信虽然支持 markdown 消息，但个人微信（wechaty）不支持，
这里统一用纯文本，保证两端显示一致。
"""
from core.bus import BaseBot

from .wx_ui import Segmenter, normalize_query


class WxBot(BaseBot):
    """微信机器人基类。"""

    platform = "wechat"

    # 长列表折��器（按需覆盖）
    segmenter = Segmenter()

    # ---------------------------------------------------------------- 口语化
    def parse_spoken(self, text: str) -> str:
        """把口语输入归一化成规范指令形式。

        处理三类噪声：
        1. 礼貌壳：「帮我」「请问」「麻烦」——剥离
        2. 尾缀：「一下」「看看」「查查」——剥离
        3. 前缀语气词：「那个」「嗯」——剥离

        例：
            「帮我查一下域名列表」 -> 「域名列表」
            「请问看看好友列表」   -> 「好友列表」
        """
        return normalize_query(text or "")

    def match_intent(self, text: str, *keywords: str) -> tuple[str | None, str]:
        """在口语输入里匹配意图关键词。

        返回 (命中的关键词, 剩余参数)。都没命中返回 (None, 原文)。

        匹配时会先归一化，所以「帮我查一下域名」也能命中「域名」。
        """
        norm = self.parse_spoken(text)
        for kw in keywords:
            if norm.startswith(kw):
                return kw, norm[len(kw):].strip()
        # 归一化后不匹配，再试原文（有些说法带前缀，如「那个域名列表」）
        raw = (text or "").strip()
        for kw in keywords:
            if raw.startswith(kw):
                return kw, raw[len(kw):].strip()
        return None, norm

    def match_contains(self, text: str, *keywords: str) -> tuple[str | None, str]:
        """按「包含」匹配意图关键词。

        适用「本月账单」「上周报表」这类时间词在前、指令词在后的说法——
        startswith 匹配不到，但包含可以。
        """
        norm = self.parse_spoken(text)
        for kw in keywords:
            if kw in norm:
                return kw, norm.replace(kw, "", 1).strip()
        raw = (text or "").strip()
        for kw in keywords:
            if kw in raw:
                return kw, raw.replace(kw, "", 1).strip()
        return None, norm

    # ---------------------------------------------------------------- 排版
    def reply_lines(self, lines: list[str], more_cmd: str = "全部") -> str:
        """把多行内容按微信可读性折叠后输出。"""
        return "\n".join(self.segmenter.fold(lines, more_cmd=more_cmd))

    def reply_fold(self, lines: list[str], header: str = "", more_cmd: str = "全部") -> str:
        """折叠列表并加上头部。"""
        folded = self.segmenter.fold(lines, more_cmd=more_cmd)
        return "\n".join([header] + folded) if header else "\n".join(folded)
