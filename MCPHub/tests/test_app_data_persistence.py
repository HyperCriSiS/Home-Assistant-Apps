"""MCPHub's data/ directory (Skills, MCPB servers) must live in persistent App storage."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import unittest
from pathlib import Path

import yaml

ADDON = Path(__file__).resolve().parents[1]

spec = importlib.util.spec_from_file_location("prepare_config", ADDON / "prepare_config.py")
prepare_config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare_config)


class AppDataPersistenceTest(unittest.TestCase):
    def test_run_sh_links_app_data_into_persistent_storage(self):
        run = (ADDON / "run.sh").read_text(encoding="utf-8")
        self.assertIn('readonly MCPHUB_APP_DATA_DIR="${MCPHUB_DATA_DIR}/app-data"', run)
        self.assertIn('ln -s "${MCPHUB_APP_DATA_DIR}" /app/data', run)
        # The link must exist before MCPHub starts and before the config check runs.
        self.assertLess(run.index("ln -s"), run.index("prepare_mcphub_config.py"))
        self.assertLess(run.index("ln -s"), run.index("node dist/index.js"))

    def test_staging_uploads_stay_out_of_backups(self):
        config = yaml.safe_load((ADDON / "config.yaml").read_text(encoding="utf-8"))
        self.assertIn("mcphub/app-data/uploads/staging/*", config["backup_exclude"])
        self.assertNotIn("mcphub/app-data/*", config["backup_exclude"])

    def test_servers_with_lost_mcpb_files_are_named(self):
        servers = {
            "lost": {"command": "node", "args": ["/app/data/uploads/mcpb/lost/server/index.js"]},
            "lost-cwd": {"command": "node", "cwd": "/app/data/uploads/mcpb/lost-cwd"},
            "lost-env": {"command": "python", "env": {"PYTHONPATH": "/app/data/uploads/mcpb/py/lib:/usr/lib"}},
            "lost-flag": {"command": "node", "args": ["--root=/app/data/uploads/mcpb/flag"]},
            "fine": {"command": "npx", "args": ["-y", "some-server"], "env": {"A": "b"}},
            "remote": {"type": "streamable-http", "url": "http://example.com/mcp"},
            "odd": "not a server",
        }
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            prepare_config.warn_missing_app_data(servers)
        lines = stderr.getvalue().splitlines()
        self.assertEqual(len(lines), 4, lines)
        self.assertIn("'lost'", lines[0])
        self.assertIn("/app/data/uploads/mcpb/lost/server/index.js", lines[0])
        self.assertIn("upload its MCPB package again", lines[0])
        self.assertIn("'lost-cwd'", lines[1])
        self.assertIn("'lost-env'", lines[2])
        self.assertIn("/app/data/uploads/mcpb/py/lib)", lines[2])
        self.assertIn("'lost-flag'", lines[3])
        self.assertIn("(/app/data/uploads/mcpb/flag)", lines[3])


if __name__ == "__main__":
    unittest.main()
