"""全量测试运行器：发现并运行 tests/ 下全部用例，输出汇总。

用法：python run_all_tests.py [-v]
"""
import argparse
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import bootstrap  # noqa: E402,F401


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    loader = unittest.TestLoader()
    suite = loader.discover(str(ROOT / "tests"), pattern="test_*.py", top_level_dir=str(ROOT))
    runner = unittest.TextTestRunner(verbosity=2 if args.verbose else 1)
    result = runner.run(suite)

    passed = result.testsRun - len(result.failures) - len(result.errors)
    print()
    print("=" * 52)
    print(f"  用例总数 {result.testsRun} ｜ 通过 {passed} ｜ 失败 {len(result.failures)} ｜ 错误 {len(result.errors)}")
    if result.skipped:
        print(f"  跳过 {len(result.skipped)}")
    print("=" * 52)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
