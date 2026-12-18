"""The guard against dropping a released App option without a migration."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

path = Path(__file__).resolve().parents[1] / "scripts" / "check_released_options.py"
spec = importlib.util.spec_from_file_location("check_released_options", path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

RELEASED = {"remote_access": {"external_url": "str?", "native_oauth": "bool?"}}
CURRENT = {"remote_access": {"external_url": "str?", "gateway_access": "str?"}}


class UnmigratedTests(unittest.TestCase):
    def app(self, files):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name, text in files.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(text, encoding="utf-8")
        return folder

    def test_removed_option_without_migration_fails(self):
        app = self.app({"run.sh": "echo start"})
        self.assertEqual(mod.unmigrated(app, RELEASED, CURRENT), ["remote_access.native_oauth"])

    def test_removed_option_read_by_a_start_script_passes(self):
        app = self.app({"prepare_config.py": 'remote_access.pop("native_oauth")'})
        self.assertEqual(mod.unmigrated(app, RELEASED, CURRENT), [])

    def test_a_mention_in_tests_or_docs_is_no_migration(self):
        app = self.app({"tests/test_x.py": "native_oauth", "DOCS.md": "native_oauth"})
        self.assertEqual(mod.unmigrated(app, RELEASED, CURRENT), ["remote_access.native_oauth"])

    def test_an_unquoted_mention_is_no_migration(self):
        app = self.app({"run.sh": "# native_oauth used to exist"})
        self.assertEqual(mod.unmigrated(app, RELEASED, CURRENT), ["remote_access.native_oauth"])

    def test_options_inside_lists_are_checked(self):
        released = {"servers": [{"name": "str", "port": "port"}]}
        app = self.app({"run.sh": "jq '.servers[].name'"})
        self.assertEqual(mod.unmigrated(app, released, {"servers": [{"name": "str"}]}),
                         ["servers.port"])

    def test_added_options_need_nothing(self):
        app = self.app({})
        self.assertEqual(mod.unmigrated(app, {}, CURRENT), [])


if __name__ == "__main__":
    unittest.main()
