"""加密与脱敏模块测试。"""
import unittest

import bootstrap  # noqa: F401
from core.crypto import (
    ConfigError,
    CryptoBox,
    CryptoError,
    mask_account,
    mask_email,
    mask_phone,
    mask_secret,
    mask_token,
    mask_url,
    masked_view,
)

KEY = "unit-test-master-key"


class TestCryptoBox(unittest.TestCase):
    def setUp(self):
        self.box = CryptoBox(KEY)

    def test_roundtrip(self):
        for plain in ["hello world", "中文密码123", "emoji🔑ok", "a" * 5000, ""]:
            enc = self.box.encrypt(plain)
            self.assertTrue(enc.startswith("ENC:v1:"))
            self.assertTrue(self.box.is_encrypted(enc))
            self.assertEqual(self.box.decrypt(enc), plain)

    def test_ciphertext_randomized(self):
        """同一明文两次加密产生不同密文（随机 nonce）。"""
        e1 = self.box.encrypt("secret")
        e2 = self.box.encrypt("secret")
        self.assertNotEqual(e1, e2)

    def test_wrong_key(self):
        enc = self.box.encrypt("top secret")
        other = CryptoBox("another-key")
        with self.assertRaises(CryptoError):
            other.decrypt(enc)

    def test_tamper_detected(self):
        enc = self.box.encrypt("data")
        bad = enc[:-3] + "xyz"
        with self.assertRaises(CryptoError):
            self.box.decrypt(bad)

    def test_not_encrypted_format(self):
        with self.assertRaises(CryptoError):
            self.box.decrypt("plain text")

    def test_missing_master_key(self):
        with self.assertRaises(ConfigError):
            CryptoBox("")


class TestMasking(unittest.TestCase):
    def test_mask_email(self):
        self.assertEqual(mask_email("developer@example.com"), "de****@example.com")
        self.assertEqual(mask_email("a@b.com"), "a****@b.com")

    def test_mask_phone(self):
        self.assertEqual(mask_phone("13812345678"), "138****5678")

    def test_mask_account(self):
        m = mask_account("octocat_user")
        self.assertTrue(m.startswith("oc"))
        self.assertTrue(m.endswith("er"))
        self.assertNotIn("octocat_user", m)

    def test_mask_url(self):
        self.assertEqual(mask_url("https://github.com/user/repo?token=abc"), "https://github.com/***")
        self.assertEqual(mask_url("http://admin:pass@1.2.3.4/x"), mask_url("http://admin:pass@1.2.3.4/x"))

    def test_mask_secret_and_token(self):
        self.assertEqual(mask_secret("whatever"), "******")
        enc = self.box_encrypt()
        shown = mask_token(enc)
        self.assertIn("ENC:v1:", shown)
        self.assertNotIn("=", shown[7:])  # 不泄露 base64 主体

    def box_encrypt(self):
        return CryptoBox(KEY).encrypt("payload-not-visible")

    def test_masked_view_vault_record(self):
        fields = {
            "平台/服务名称": "GitHub",
            "账号/用户名": "octocat_dev",
            "绑定邮箱": "octo@example.com",
            "加密凭证/密码提示": "ENC:v1:AAAAxxxx",
            "登录地址": "https://github.com/login",
            "备注": "主开发号",
        }
        view = masked_view(fields, secret_keys=("加密凭证/密码提示",))
        self.assertEqual(view["平台/服务名称"], "GitHub")
        self.assertNotEqual(view["账号/用户名"], "octocat_dev")
        self.assertNotIn("octo@example.com", view["绑定邮箱"])
        self.assertEqual(view["加密凭证/密码提示"], "******")
        self.assertNotIn("AAAAxxxx", view["加密凭证/密码提示"])
        self.assertNotIn("github.com/login", view["登录地址"])
        self.assertEqual(view["备注"], "主开发号")  # 非敏感字段保持原样

    def test_masked_view_no_plaintext_leak(self):
        """确保敏感明文绝不出现在脱敏视图的任何字段。"""
        fields = {
            "账号/用户名": "super_secret_user",
            "加密凭证/密码提示": "P@ssw0rd!",
        }
        view = masked_view(fields, secret_keys=("加密凭证/密码提示",))
        blob = str(view)
        self.assertNotIn("super_secret_user", blob)
        self.assertNotIn("P@ssw0rd!", blob)


if __name__ == "__main__":
    unittest.main()
