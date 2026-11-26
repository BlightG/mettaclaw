from pathlib import Path
import types
import unittest


ROOT = Path(__file__).resolve().parents[1]


class CommandValidationTests(unittest.TestCase):
    def helpers(self):
        for relative in ("src/helper.py", "repos/mettaclaw/src/helper.py"):
            path = ROOT / relative
            module = types.ModuleType("helper_test")
            exec(compile(path.read_text(), str(path), "exec"), module.__dict__)
            yield relative, module

    def test_placeholder_and_invalid_replies_are_rejected(self):
        for path, helper in self.helpers():
            for args in (["()"], [" ( ) "], [""], ["  "], [], [1], ["hi", "extra"]):
                with self.subTest(path=path, args=args):
                    self.assertIn("Invalid reply", helper.command_error("send", args))

    def test_real_replies_and_tools_remain_valid(self):
        for path, helper in self.helpers():
            with self.subTest(path=path):
                self.assertEqual(helper.command_error("send", ["(+ 1 2) evaluates to 3."]), 0)
                self.assertEqual(helper.command_error("query", ["robot name"]), 0)
                self.assertIn("query memories stored", helper.command_error("_send", ["query memories"]))
                reminder = helper.pending_turn_input("What do you remember?", "Use query")
                self.assertIn("What do you remember?", reminder)
                self.assertIn("Correction: Use query", reminder)
                helper.test_balance_parenthesis()


if __name__ == "__main__":
    unittest.main()
