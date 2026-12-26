import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

from llmctl import cli, manager, processes, service_log
from llmctl.catalog import Catalog

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/example.toml"


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.path = self.root / "llm.toml"
        self.path.write_bytes(EXAMPLE.read_bytes())
        self.catalog = Catalog(self.path)
        self.plan = self.catalog.default("chat")

    def test_profile_and_override_precedence(self):
        plan = self.catalog.resolve("chat", "long", port=9123)
        self.assertEqual(plan.context, 32768)
        self.assertEqual(plan.port, 9123)
        self.assertEqual(self.plan.port, 9000)
        self.assertEqual(plan.files[0], self.root / "models/chat.gguf")
        self.assertNotIn("--model-draft", plan.command)

    def test_user_default_and_one_time_override(self):
        with patch.dict("os.environ", {"APPDATA": str(self.root)}):
            cli.deployment(cli.parse(["config", str(self.path)]))
            once = cli.deployment(cli.parse(["-c", str(EXAMPLE), "list"]))
            self.assertEqual(once.path, EXAMPLE.resolve())
            with self.assertRaises(FileNotFoundError):
                cli.deployment(cli.parse(["config", str(self.root / "absent.toml")]))
            self.assertEqual(cli.deployment(cli.parse(["status"])).path, self.path)

    def test_basalt_reads_native_config(self):
        config = {
            "server": {"host": "127.0.0.1", "port": 8877},
            "models": [{"model": "a.basalt", "alias": "demo", "max-context": 4096}],
        }
        (self.root / "b.json").write_text(json.dumps(config))
        self.path.write_text('[services.demo]\nengine="basalt"\nruntime="bin"\nconfig="b.json"\n')
        catalog = Catalog(self.path)
        plan = catalog.default("demo")
        self.assertEqual(plan.port, 8877)
        self.assertEqual(plan.context, 4096)
        with self.assertRaises(ValueError):
            catalog.resolve("demo", port=1)

    def test_missing_model_does_not_stop_current_server(self):
        with patch.object(manager, "stop") as stop:
            with self.assertRaises(FileNotFoundError):
                manager.start(self.catalog, self.plan, switch=True)
            stop.assert_not_called()

    def test_conflict_and_switch(self):
        server = Mock()
        server.cmdline.return_value = self.plan.command
        other = self.catalog.resolve("chat", "long")
        with (
            patch.object(other, "check_files"),
            patch.object(manager, "active", return_value={"chat": (self.plan, server)}),
            patch.object(manager, "stop") as stop,
            patch.object(processes, "start") as start,
            patch.object(processes, "listening", return_value=False),
        ):
            with self.assertRaises(RuntimeError):
                manager.start(self.catalog, other)
            stop.assert_not_called()
            manager.start(self.catalog, other, switch=True)
            stop.assert_called_once_with(self.plan, server)
            start.assert_called_once_with(other, None)

    def test_unmanaged_listener(self):
        with (
            patch.object(manager, "active", return_value={}),
            patch.object(processes, "listening", return_value=True),
        ):
            out = StringIO()
            with redirect_stdout(out):
                cli.dispatch(self.catalog, cli.parse(["status", "--json"]))
            (row,) = json.loads(out.getvalue())
            self.assertEqual(row["state"], "PortBusy")
            self.assertIsNone(row["pid"])

    def test_menu_select_profile_and_cancel(self):
        with (
            patch.object(manager, "start") as start,
            patch("builtins.input", side_effect=["x", "2", "q"]),
            redirect_stdout(StringIO()),
        ):
            cli.dispatch(self.catalog, cli.parse(["start"]))
            self.assertEqual(start.call_args.args[1].profile, "long")
            cli.dispatch(self.catalog, cli.parse(["start"]))
            self.assertEqual(start.call_count, 1)

    def test_task_args_are_separate(self):
        with patch("llmctl.manager.subprocess.run") as run:
            manager.run_task(self.catalog, "gpu", ["item with spaces"])
            run.assert_called_once_with(
                ["nvidia-smi", "item with spaces"], cwd=self.root, check=True
            )

    def test_log_tail(self):
        (self.root / "01.log").write_text("old\n")
        (self.root / "02.log").write_text("first\nlast\n")
        out = StringIO()
        with redirect_stdout(out):
            service_log.show(self.root, 1, False)
        self.assertEqual(out.getvalue(), "last\n")


if __name__ == "__main__":
    unittest.main()
