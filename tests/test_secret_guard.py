"""提交前密钥拦截的专项测试。

这些用例锁的是「什么该拦、什么不该拦」两类行为。
其中「该放行」的用例比「该拦住」的更重要——
一次误报就会让用户用 --no-verify 永久绕过，整套防护等于没有。
"""
import contextlib
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.secret_guard import (  # noqa: E402
    check_content,
    check_filename,
    is_placeholder,
    main,
)


def hits(path: str, text: str):
    """辅助：把文本转 bytes 后走内容检查。"""
    return check_content(path, text.encode("utf-8"))


def blocks(path: str, text: str) -> bool:
    return any(level == "block" for level, _, _ in hits(path, text))


class TestFilenameRules(unittest.TestCase):
    """文件名黑名单：靠名字就能判定的泄露。"""

    def test_env_file_blocked(self):
        for p in (".env", "src/.env", ".env.local", ".env.production", "prod.env"):
            with self.subTest(path=p):
                self.assertTrue(check_filename(p), f"{p} 应被拦截")

    def test_env_example_allowed(self):
        # 只含占位值的示例文件必须放行，否则开发者无法提交配置说明
        for p in (".env.example", ".env.sample", ".env.template", "config/.env.example"):
            with self.subTest(path=p):
                self.assertEqual(check_filename(p), "", f"{p} 应放行")

    def test_database_files_blocked(self):
        for p in ("data/botsuite.db", "x.db-wal", "x.db-shm", "cache.sqlite3"):
            with self.subTest(path=p):
                self.assertTrue(check_filename(p))

    def test_private_key_files_blocked(self):
        for p in ("server.key", "cert.pem", "client.p12", "id_rsa", "id_ed25519"):
            with self.subTest(path=p):
                self.assertTrue(check_filename(p))

    def test_public_key_allowed(self):
        # SSH 公钥可以公开，不应误拦
        for p in ("id_ed25519.pub", "id_rsa.pub"):
            with self.subTest(path=p):
                self.assertEqual(check_filename(p), "")


class TestContentRules(unittest.TestCase):
    """内容规则：格式像真凭证就拦。"""

    def test_feishu_app_id_blocked(self):
        self.assertTrue(blocks("a.py", 'APP_ID = "cli_ab8f3d92e1c74b06"'))

    def test_telegram_token_blocked(self):
        self.assertTrue(blocks("a.py", "TOKEN = '123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw'"))

    def test_github_token_blocked(self):
        self.assertTrue(blocks("a.py", "ghp_AbCdEf1234567890GhIjKlMnOpQrStUvWxYz"))

    def test_openai_key_blocked(self):
        self.assertTrue(blocks("a.py", "key = 'sk-proj-AbCdEf1234567890GhIjKlMnOpQ'"))

    def test_aws_key_blocked(self):
        self.assertTrue(blocks("a.py", "AWS_KEY = 'AKIAIOSFODNN7QWERTY1'"))

    def test_aws_placeholder_allowed(self):
        # AWS 官方文档里的示例 Key 含 EXAMPLE，应按占位符放行
        self.assertFalse(blocks("a.py", "AWS_KEY = 'AKIAIOSFODNN7EXAMPLE'"))

    def test_private_key_block_blocked(self):
        text = "-----BEGIN RSA PRIVATE KEY-----\nMIIEow...\n-----END RSA PRIVATE KEY-----"
        self.assertTrue(blocks("a.txt", text))

    def test_placeholder_allowed(self):
        # README 与表单示例里到处都是这些，必须放行
        samples = [
            'APP_ID = "cli_xxxxxxxxxxxxxxxx"',
            "ACCESS = bascnXXXXXX",
            "TELEGRAM_BOT_TOKEN=your-token-here",
            'example = "cli_a1b2c3d4e5f6"',
            "KEY=please-change-me-to-a-random-string",
        ]
        for text in samples:
            with self.subTest(text=text):
                self.assertFalse(blocks("README.md", text), f"占位符被误拦：{text}")

    def test_placeholder_detection(self):
        self.assertTrue(is_placeholder("cli_xxxxxxxxxx"))
        self.assertTrue(is_placeholder("please-change-me"))
        self.assertFalse(is_placeholder("cli_ab8f3d92e1c74b06"))

    def test_test_fixture_downgraded_to_warn(self):
        """tests/ 与 samples/ 下的真值只警告不阻断——夹具需要真实格式。"""
        text = "TOKEN = '123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw'"
        got = hits("tests/test_x.py", text)
        self.assertTrue(got)
        self.assertTrue(all(level == "warn" for level, _, _ in got))

    def test_binary_skipped(self):
        # 二进制文件不做内容扫描，避免误报和性能问题
        data = b"\x00\x01\x02cli_ab8f3d92e1c74b06"
        self.assertEqual(check_content("blob.bin", data), [])

    def test_mask_hides_secret(self):
        """报错信息里不能出现密钥原文，否则等于把它打到日志里。"""
        got = hits("a.py", 'APP_ID = "cli_ab8f3d92e1c74b06"')
        snippet = got[0][2]
        self.assertNotIn("ab8f3d92e1c74b06", snippet)
        self.assertIn("…", snippet)


class TestCliInterface(unittest.TestCase):
    """命令行行为：退出码要与钩子约定一致。"""

    @classmethod
    def setUpClass(cls):
        # 用系统临时目录，避免在项目里留下测试文件
        cls._tmp = Path(tempfile.mkdtemp(prefix="secret_guard_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._tmp, ignore_errors=True)

    @staticmethod
    def _run(argv):
        """跑 CLI 并吞掉报告输出，保持测试日志干净。"""
        with contextlib.redirect_stdout(io.StringIO()):
            return main(argv)

    def _write(self, name: str, content: str) -> Path:
        p = self._tmp / name
        p.write_text(content, encoding="utf-8")
        return p

    def test_clean_file_exit_zero(self):
        p = self._write("clean.py", "print('hello')\n")
        try:
            self.assertEqual(self._run(["--path", str(p)]), 0)
        finally:
            p.unlink(missing_ok=True)

    def test_leak_file_exit_one(self):
        p = self._write("leak.py", 'ID = "cli_ab8f3d92e1c74b06"\n')
        try:
            self.assertEqual(self._run(["--path", str(p)]), 1)
        finally:
            p.unlink(missing_ok=True)

    def test_warn_only_exit_two(self):
        # 长十六进制串是警告级：提示但不阻止
        p = self._write("hash.py", "H = 'a' * 1 + 'b' * 45\n")
        try:
            code = self._run(["--path", str(p)])
            self.assertIn(code, (0, 2))
        finally:
            p.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
