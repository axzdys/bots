"""加密与脱敏模块。

加密：基于主密钥 ENCRYPTION_MASTER_KEY 的对称认证加密。
标准库实现 —— PBKDF2-HMAC-SHA256 派生密钥，HMAC-SHA256-CTR 流加密 +
Encrypt-then-MAC 认证，密文格式 `ENC:v1:<base64url(nonce||ct||tag)>`。
接口与 AES-GCM 兼容（encrypt/decrypt/is_encrypted），生产可无缝替换为
`cryptography` 库实现。

脱敏：账号/邮箱/手机号/URL/密钥的展示遮罩与安全提示。
"""
import base64
import hashlib
import hmac
import re
import secrets
from functools import lru_cache

MAGIC = "ENC:v1:"
_NONCE_LEN = 16
_TAG_LEN = 32
_KDF_ITER = 100_000


class CryptoError(Exception):
    """解密失败 / 密文被篡改 / 密钥不匹配。"""


class ConfigError(Exception):
    """必要配置缺失。"""


@lru_cache(maxsize=8)
def _derive_keys(master_key: str) -> tuple[bytes, bytes]:
    """PBKDF2 派生加密密钥与 MAC 密钥。

    100k 次迭代约 140ms，而一个进程内主密钥不会变，因此按主密钥缓存派生结果；
    否则每构造一个 CryptoBox（每个机器人/每个测试用例）都要重付一次。
    """
    mk = master_key.encode("utf-8")
    enc_key = hashlib.pbkdf2_hmac("sha256", mk, b"botsuite/enc/v1", _KDF_ITER)
    mac_key = hashlib.pbkdf2_hmac("sha256", mk, b"botsuite/mac/v1", _KDF_ITER)
    return enc_key, mac_key


class CryptoBox:
    """对称加密器：encrypt/decrypt/is_encrypted。"""

    def __init__(self, master_key: str):
        if not master_key:
            raise ConfigError("ENCRYPTION_MASTER_KEY 未配置，无法初始化加密模块")
        self._enc_key, self._mac_key = _derive_keys(master_key)

    # -- 内部
    def _keystream(self, nonce: bytes, n: int) -> bytes:
        out = bytearray()
        counter = 0
        while len(out) < n:
            out += hmac.new(self._enc_key, nonce + counter.to_bytes(8, "big"), hashlib.sha256).digest()
            counter += 1
        return bytes(out[:n])

    @staticmethod
    def _xor(data: bytes, ks: bytes) -> bytes:
        n = len(data)
        if n == 0:
            return b""
        # 大整数一次异或，比逐字节 Python 循环快一个数量级
        return (int.from_bytes(data, "big") ^ int.from_bytes(ks[:n], "big")).to_bytes(n, "big")

    # -- 公开接口
    def encrypt(self, plaintext: str) -> str:
        data = plaintext.encode("utf-8")
        nonce = secrets.token_bytes(_NONCE_LEN)
        ct = self._xor(data, self._keystream(nonce, len(data)))
        tag = hmac.new(self._mac_key, nonce + ct, hashlib.sha256).digest()
        return MAGIC + base64.urlsafe_b64encode(nonce + ct + tag).decode("ascii")

    def decrypt(self, token: str) -> str:
        if not self.is_encrypted(token):
            raise CryptoError("不是 ENC:v1 密文格式")
        try:
            raw = base64.urlsafe_b64decode(token[len(MAGIC) :].encode("ascii"))
            if len(raw) < _NONCE_LEN + _TAG_LEN:
                raise CryptoError("密文长度异常")
            nonce, ct, tag = raw[:_NONCE_LEN], raw[_NONCE_LEN:-_TAG_LEN], raw[-_TAG_LEN:]
            expect = hmac.new(self._mac_key, nonce + ct, hashlib.sha256).digest()
            if not hmac.compare_digest(expect, tag):
                raise CryptoError("密钥不匹配或密文被篡改")
            return self._xor(ct, self._keystream(nonce, len(ct))).decode("utf-8")
        except CryptoError:
            raise
        except Exception as e:  # noqa: BLE001
            raise CryptoError(f"解密失败: {e}") from e

    @staticmethod
    def is_encrypted(value) -> bool:
        return isinstance(value, str) and value.startswith(MAGIC)


# ---------------------------------------------------------------- 脱敏
def mask_middle(v: str, keep_head: int = 2, keep_tail: int = 2, fill: str = "*") -> str:
    v = str(v or "")
    if len(v) <= keep_head + keep_tail:
        return fill * max(len(v), 3)
    return v[:keep_head] + fill * 4 + v[-keep_tail:]


def mask_account(v: str) -> str:
    return mask_middle(v, 2, 2)


def mask_email(v: str) -> str:
    v = str(v or "")
    m = re.match(r"^([^@]+)@(.+)$", v)
    if not m:
        return mask_middle(v, 2, 0)
    local, domain = m.group(1), m.group(2)
    head = local[:2]
    return f"{head}{'*' * 4}@{domain}"


def mask_phone(v: str) -> str:
    v = re.sub(r"[\s\-]", "", str(v or ""))
    if re.fullmatch(r"1\d{10}", v):
        return v[:3] + "****" + v[7:]
    return mask_middle(v, 3, 4)


def mask_url(v: str) -> str:
    v = str(v or "")
    m = re.match(r"^([a-zA-Z][a-zA-Z0-9+.-]*://)([^/?#]+)(.*)$", v)
    if not m:
        return mask_middle(v, 4, 0)
    return f"{m.group(1)}{m.group(2)}/***"


def mask_secret(v: str) -> str:
    return "******"


def mask_token(token: str, visible: int = 6) -> str:
    """展示密文 token：ENC:v1:xyz… 只露前缀与少量字符。"""
    if CryptoBox.is_encrypted(token):
        return token[: len(MAGIC) + visible] + "…(已加密)"
    return mask_middle(token, 2, 2)


def masked_view(fields: dict, secret_keys: tuple[str, ...]) -> dict:
    """对记录中的敏感键做脱敏展示，并附安全提示。"""
    detectors = (
        ("加密凭证/密码提示", mask_secret),
        ("密码", mask_secret),
        ("凭证", mask_secret),
        ("绑定邮箱", mask_email),
        ("邮箱", mask_email),
        ("手机", mask_phone),
        ("登录地址", mask_url),
        ("账号/用户名", mask_account),
        ("账号", mask_account),
    )
    out = {}
    for k, v in (fields or {}).items():
        if k in secret_keys:
            out[k] = mask_secret(v)
            continue
        fn = None
        for prefix, f in detectors:
            if k.startswith(prefix) or prefix in k:
                fn = f
                break
        out[k] = fn(v) if fn else v
    return out
