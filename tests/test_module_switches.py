"""模块开关（数据库存储）专项测试。

重点验证三件事：
1. 即时生效   —— 改开关后路由立即变化，不需要重启
2. 密文存储   —— 独立 token 不以明文落库
3. 归属互斥   —— 配了独立 token 自动脱离 allbot；reset 可恢复默认
"""
import os
import sqlite3
import tempfile
import unittest

import bootstrap  # noqa: F401
from core.crypto import CryptoBox
from core.identity import ModuleRegistry
from runtime_context import build_runtime


class SwitchBase(unittest.TestCase):
    def setUp(self):
        # 隔离可能影响默认值的环境变量
        self._saved = {}
        for k in list(os.environ):
            if k.startswith("BOT_ENABLED_") or k.startswith("BOT_TOKEN_"):
                self._saved[k] = os.environ.pop(k)
        self.rt = build_runtime(db_path=":memory:")

    def tearDown(self):
        for k, v in self._saved.items():
            os.environ[k] = v
        self.rt.db.close()


class TestModuleSwitch(SwitchBase):
    def test_default_all_enabled(self):
        """默认状态下所有模块都接入 allbot。"""
        reg = self.rt.registry
        self.assertTrue(reg.is_enabled("wx-quick-ledger"))
        self.assertTrue(reg.in_allbot("wx-quick-ledger"))
        self.assertEqual(len(reg.allbot_members("wechat")), 12)

    def test_switch_takes_effect_immediately(self):
        """关掉模块后，路由立即不再命中它——不需要重启。"""
        reg = self.rt.registry
        d = self.rt.dispatcher
        self.assertIn("wx-quick-ledger", d.route("wechat", "午饭28").bot_ids)

        reg.save("wx-quick-ledger", False)
        self.assertNotIn("wx-quick-ledger", d.route("wechat", "午饭28").bot_ids)
        self.assertEqual(len(reg.allbot_members("wechat")), 11)

        # 再打开应立即恢复
        reg.save("wx-quick-ledger", True)
        self.assertIn("wx-quick-ledger", d.route("wechat", "午饭28").bot_ids)

    def test_switch_persists_to_db(self):
        """开关写入数据库表。"""
        reg = self.rt.registry
        reg.save("tg-omni-collector", False)
        rows = self.rt.db.get_module_switches()
        self.assertIn("tg-omni-collector", rows)
        self.assertFalse(rows["tg-omni-collector"]["enabled"])

    def test_switch_survives_restart(self):
        """重启后开关仍在（数据库持久化）。"""
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "sw.db")
            rt1 = build_runtime(db_path=path)
            rt1.registry.save("tg-omni-collector", False)
            rt1.db.close()

            rt2 = build_runtime(db_path=path)
            try:
                self.assertFalse(rt2.registry.is_enabled("tg-omni-collector"))
                self.assertNotIn("tg-omni-collector",
                                 rt2.dispatcher.route("telegram", "收藏 https://x.com/a").bot_ids)
            finally:
                rt2.db.close()

    def test_disabled_module_still_testable_directly(self):
        """关闭的模块不参与路由，但控制台仍能单独测。"""
        reg = self.rt.registry
        reg.save("wx-quick-ledger", False)
        rep = self.rt.bus.send_simulated("wx-quick-ledger", "午饭28")
        self.assertIn("已记账", rep[0].text)


class TestOwnToken(SwitchBase):
    def test_standalone_token_detaches_from_allbot(self):
        """配了独立 token 的模块自动脱离 allbot。"""
        reg = self.rt.registry
        reg.save("feishu-vault-sync", True, "cli_独立token")
        self.assertTrue(reg.is_standalone("feishu-vault-sync"))
        self.assertFalse(reg.in_allbot("feishu-vault-sync"))
        self.assertEqual(reg.standalone_members("feishu"), ["feishu-vault-sync"])
        self.assertNotIn("feishu-vault-sync", reg.allbot_members("feishu"))

    def test_standalone_module_not_routed(self):
        """脱离 allbot 后不再参与路由。"""
        reg = self.rt.registry
        reg.save("feishu-vault-sync", True, "cli_独立token")
        r = self.rt.dispatcher.route("feishu", "账号列表")
        self.assertNotIn("feishu-vault-sync", r.bot_ids)

    def test_token_not_stored_in_plaintext(self):
        """独立 token 必须加密存储，数据库被拖库也拿不到可用凭证。"""
        reg = self.rt.registry
        secret = "cli_这是明文密钥_12345"
        reg.save("feishu-vault-sync", True, secret)
        rows = self.rt.db.get_module_switches()
        stored = rows["feishu-vault-sync"]["own_token"]
        self.assertTrue(stored.startswith("ENC:v1:"), "应存为密文")
        self.assertNotIn(secret, stored)

    def test_token_decrypts_back(self):
        """加密后仍能正确解密还原。"""
        reg = self.rt.registry
        secret = "cli_往返验证_abc"
        reg.save("feishu-vault-sync", True, secret)
        rows = self.rt.db.get_module_switches()
        box = CryptoBox(os.environ.get("ENCRYPTION_MASTER_KEY", "dev-default-key-please-change"))
        self.assertEqual(box.decrypt(rows["feishu-vault-sync"]["own_token"]), secret)

    def test_token_readable_after_reload(self):
        """重新加载后能读回明文（供真实通道使用）。"""
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "sw.db")
            rt1 = build_runtime(db_path=path)
            rt1.registry.save("feishu-vault-sync", True, "cli_重新加载验证")
            rt1.db.close()

            rt2 = build_runtime(db_path=path)
            try:
                self.assertEqual(rt2.registry.own_token("feishu-vault-sync"), "cli_重新加载验证")
                self.assertTrue(rt2.registry.is_standalone("feishu-vault-sync"))
            finally:
                rt2.db.close()

    def test_clearing_token_rejoins_allbot(self):
        """清掉 token 后重新并入 allbot。"""
        reg = self.rt.registry
        reg.save("feishu-vault-sync", True, "cli_temp")
        self.assertFalse(reg.in_allbot("feishu-vault-sync"))
        reg.save("feishu-vault-sync", True, "")
        self.assertTrue(reg.in_allbot("feishu-vault-sync"))

    def test_save_without_token_keeps_existing(self):
        """不传 own_token 时不应清掉已有的 token。"""
        reg = self.rt.registry
        reg.save("feishu-vault-sync", True, "cli_keep")
        reg.save("feishu-vault-sync", False)   # 只改开关
        self.assertEqual(reg.own_token("feishu-vault-sync"), "cli_keep")


class TestReset(SwitchBase):
    def test_reset_restores_default(self):
        """reset 恢复为 .env 默认值并删除数据库记录。"""
        reg = self.rt.registry
        reg.save("tg-omni-collector", False)
        self.assertFalse(reg.is_enabled("tg-omni-collector"))
        reg.reset("tg-omni-collector")
        self.assertTrue(reg.is_enabled("tg-omni-collector"))
        self.assertNotIn("tg-omni-collector", self.rt.db.get_module_switches())

    def test_env_used_as_default_when_no_db_record(self):
        """没有数据库记录时，用 .env 的默认值。"""
        os.environ["BOT_ENABLED_TG_OMNI_COLLECTOR"] = "0"
        try:
            reg = ModuleRegistry(["tg-omni-collector"], db=None)
            self.assertFalse(reg.is_enabled("tg-omni-collector"))
        finally:
            os.environ.pop("BOT_ENABLED_TG_OMNI_COLLECTOR", None)

    def test_db_overrides_env(self):
        """数据库记录优先于 .env（控制台改过就不该被 env 覆盖）。"""
        os.environ["BOT_ENABLED_TG_OMNI_COLLECTOR"] = "0"
        try:
            reg = self.rt.registry
            reg.save("tg-omni-collector", True)
            # 重新加载（模拟重启），数据库里的值应胜出
            reg2 = ModuleRegistry(["tg-omni-collector"], db=self.rt.db)
            self.assertTrue(reg2.is_enabled("tg-omni-collector"))
        finally:
            os.environ.pop("BOT_ENABLED_TG_OMNI_COLLECTOR", None)


class TestFallbackSafety(SwitchBase):
    def test_fallback_module_disabled_gives_guidance(self):
        """兜底模块本身被关掉时，应给引导而不是报错。"""
        self.rt.registry.save("tg-omni-collector", False)
        replies = self.rt.dispatcher.dispatch("telegram", "咕噜咕噜")
        self.assertTrue(replies)
        self.assertIn("没听懂", replies[0].text)


class TestApiSurface(unittest.TestCase):
    """接口契约：控制台前端依赖这些字段。"""

    def setUp(self):
        self._saved = {}
        for k in list(os.environ):
            if k.startswith("BOT_ENABLED_") or k.startswith("BOT_TOKEN_"):
                self._saved[k] = os.environ.pop(k)
        self.rt = build_runtime(db_path=":memory:")

    def tearDown(self):
        for k, v in self._saved.items():
            os.environ[k] = v
        self.rt.db.close()

    def test_registry_list_modules_shape(self):
        items = self.rt.registry.list_modules()
        self.assertEqual(len(items), 30)
        for it in items:
            for key in ("bot_id", "enabled", "standalone", "in_allbot", "has_own_token"):
                self.assertIn(key, it)

    def test_registry_status_shape(self):
        for s in self.rt.registry.status():
            for key in ("platform", "token_set", "member_count", "standalone_count"):
                self.assertIn(key, s)

    def test_save_returns_state(self):
        r = self.rt.registry.save("tg-omni-collector", False)
        for key in ("bot_id", "enabled", "standalone", "in_allbot", "has_own_token"):
            self.assertIn(key, r)


if __name__ == "__main__":
    unittest.main()
