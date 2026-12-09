"""install.sh's join_group touches /etc/passwd only when the user lacks the group."""
import pathlib
import re
import subprocess
import tempfile
import unittest

INSTALL = pathlib.Path(__file__).resolve().parent.parent / "install.sh"


class JoinGroupTest(unittest.TestCase):
    def run_join_group(self, member_of, group):
        """Runs install.sh's join_group with stub id/usermod; returns the usermod calls."""
        func = re.search(r"^join_group\(\) \{.*?^\}", INSTALL.read_text(), re.M | re.S)
        self.assertIsNotNone(func, "install.sh has no join_group function")
        with tempfile.TemporaryDirectory() as tmp:
            calls = pathlib.Path(tmp, "usermod-calls")
            script = (f'id() {{ echo "{member_of}"; }}\n'
                      f'usermod() {{ echo "$*" >> "{calls}"; }}\n'
                      f"{func.group(0)}\njoin_group {group}\n")
            subprocess.run(["bash", "-euo", "pipefail", "-c", script], check=True)
            return calls.read_text().splitlines() if calls.exists() else []

    def test_member_already_is_left_alone(self):
        self.assertEqual(self.run_join_group("pixelpane video gpio", "video"), [])

    def test_missing_group_is_added(self):
        self.assertEqual(self.run_join_group("pixelpane video", "gpio"), ["-a -G gpio pixelpane"])

    def test_group_name_must_match_whole(self):
        self.assertEqual(self.run_join_group("pixelpane videox", "video"), ["-a -G video pixelpane"])


if __name__ == "__main__":
    unittest.main()
