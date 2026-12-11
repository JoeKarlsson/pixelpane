"""install.sh helpers, run with stubbed system commands."""
import os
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


class FixVcioGroupTest(unittest.TestCase):
    def run_fix_vcio_group(self, groups, trigger_ok=True):
        """Runs fix_vcio_group with stub stat/udevadm; `groups` are what stat reports, in order."""
        func = re.search(r"^fix_vcio_group\(\) \{.*?^\}", INSTALL.read_text(), re.M | re.S)
        self.assertIsNotNone(func, "install.sh has no fix_vcio_group function")
        with tempfile.TemporaryDirectory() as tmp:
            calls = pathlib.Path(tmp, "udevadm-calls")
            answers = pathlib.Path(tmp, "stat-answers")
            answers.write_text("\n".join(groups) + "\n")
            script = (f'stat() {{ head -1 "{answers}"; sed -i.bak 1d "{answers}"; }}\n'
                      f'udevadm() {{ echo "$1" >> "{calls}"; {"true" if trigger_ok else "false"}; }}\n'
                      f"{func.group(0).replace('/dev/vcio ]', '/dev/null ]')}\nfix_vcio_group\n")
            out = subprocess.run(["bash", "-euo", "pipefail", "-c", script], check=True,
                                 capture_output=True, text=True).stdout
            return (calls.read_text().split() if calls.exists() else []), out

    def test_right_group_is_left_alone(self):
        self.assertEqual(self.run_fix_vcio_group(["video"]), ([], ""))

    def test_wrong_group_is_retriggered_quietly_when_it_takes(self):
        self.assertEqual(self.run_fix_vcio_group(["root", "video"]), (["trigger", "settle"], ""))

    def test_failed_trigger_is_reported(self):
        calls, out = self.run_fix_vcio_group(["root", "root"], trigger_ok=False)
        self.assertEqual(calls, ["trigger"])
        self.assertIn("NOT in the video group", out)


class RemoveGraffitiUserTest(unittest.TestCase):
    def run_remove_graffiti_user(self, user_exists, userdel_ok):
        """Runs remove_graffiti_user with stub id/userdel; returns (userdel calls, stdout)."""
        func = re.search(r"^remove_graffiti_user\(\) \{.*?^\}", INSTALL.read_text(), re.M | re.S)
        self.assertIsNotNone(func, "install.sh has no remove_graffiti_user function")
        with tempfile.TemporaryDirectory() as tmp:
            calls = pathlib.Path(tmp, "userdel-calls")
            script = (f'id() {{ {"true" if user_exists else "false"}; }}\n'
                      f'userdel() {{ echo "$*" >> "{calls}"; {"true" if userdel_ok else "false"}; }}\n'
                      f"{func.group(0)}\nremove_graffiti_user\n")
            out = subprocess.run(["bash", "-euo", "pipefail", "-c", script], check=True,
                                 capture_output=True, text=True).stdout
            return (calls.read_text().splitlines() if calls.exists() else []), out

    def test_missing_user_is_left_alone(self):
        self.assertEqual(self.run_remove_graffiti_user(False, True), ([], ""))

    def test_user_is_removed_quietly(self):
        self.assertEqual(self.run_remove_graffiti_user(True, True), (["graffiti"], ""))

    def test_failed_userdel_is_reported(self):
        calls, out = self.run_remove_graffiti_user(True, False)
        self.assertEqual(calls, ["graffiti"])
        self.assertIn("old graffiti user NOT removed", out)


class TrustGitDirTest(unittest.TestCase):
    def run_trust_git_dir(self, global_config, runs=1):
        """Runs trust_git_dir `runs` times against `global_config` as git's global config."""
        func = re.search(r"^trust_git_dir\(\) \{.*?^\}", INSTALL.read_text(), re.M | re.S)
        self.assertIsNotNone(func, "install.sh has no trust_git_dir function")
        script = f"{func.group(0)}\n" + "trust_git_dir /opt/pixelpane/lib\n" * runs
        return subprocess.run(["bash", "-euo", "pipefail", "-c", script], capture_output=True,
                              env={"PATH": os.environ["PATH"], "GIT_CONFIG_GLOBAL": str(global_config),
                                   "GIT_CONFIG_NOSYSTEM": "1"})

    def test_entry_is_added_once_across_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = pathlib.Path(tmp, "gitconfig")
            self.assertEqual(self.run_trust_git_dir(config, runs=3).returncode, 0)
            entries = subprocess.run(["git", "config", "--file", str(config), "--get-all",
                                      "safe.directory"], capture_output=True, text=True, check=True)
            self.assertEqual(entries.stdout.splitlines(), ["/opt/pixelpane/lib"])

    def test_failed_add_stops_the_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            unwritable = pathlib.Path(tmp, "no-such-dir", "gitconfig")
            self.assertNotEqual(self.run_trust_git_dir(unwritable).returncode, 0)


if __name__ == "__main__":
    unittest.main()
