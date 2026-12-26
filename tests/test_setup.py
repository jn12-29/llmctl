import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from llmctl import cli, downloads, setup
from llmctl.catalog import Catalog


class SetupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root / "deployment" / "llm.toml"
        self.engine = self.root / "installed runtime"
        self.engine.mkdir()
        (self.engine / "llama-server.exe").touch()
        self.model = self.root / "small.gguf"
        self.model.write_bytes(b"GGUFtest")
        self.enterContext(patch.dict("os.environ", {"APPDATA": str(self.root)}))
        self.enterContext(redirect_stdout(StringIO()))

    def configure(self, *args):
        setup.configure(cli.parse(["-c", str(self.path), *args]))

    def test_init_existing_files_and_append(self):
        flags = ["--runtime", str(self.engine), "--model", str(self.model)]
        self.configure("init", *flags, "--mirror", "modelscope")
        self.assertFalse(setup.saved_path().exists())
        self.assertEqual(Catalog(self.path).default("chat").files[0], self.model)
        self.assertFalse((self.path.parent / "models").exists())
        with self.path.open("a") as f:
            f.write("\n# Keep custom notes\n")
        self.configure("service", "add", "another", *flags, "--port", "9922")
        self.assertIn("# Keep custom notes", self.path.read_text())
        self.assertEqual(Catalog(self.path).default("another").port, 9922)
        with self.assertRaises(ValueError):
            self.configure("service", "add", "another", *flags)
        with self.assertRaises(FileExistsError):
            self.configure("init", *flags)

    def test_interactive_defaults(self):
        with patch(
            "builtins.input", side_effect=["", "", str(self.model), str(self.engine), "", ""]
        ):
            setup.configure(cli.parse(["init", str(self.path.parent)]))
        self.assertEqual(setup.selected_path(None), self.path)
        self.assertEqual(Catalog(self.path).default("chat").context, 8192)

    def test_basalt_installation(self):
        (self.engine / "bin").mkdir()
        (self.engine / "bin/basalt.exe").touch()
        settings = self.root / "native.json"
        settings.write_text(
            '{"server":{"host":"127.0.0.1","port":8999},'
            '"models":[{"alias":"a","model":"a.basalt","max-context":1024}]}'
        )
        (self.root / "a.basalt").touch()
        self.configure("init", "--basalt-config", str(settings), "--runtime", str(self.engine))
        self.assertEqual(Catalog(self.path).default("chat").port, 8999)

    def test_bad_download_does_not_create_config_or_model(self):
        def html(url, path, **options):
            path.write_bytes(b"<html>error</html>")

        with patch.object(downloads, "fetch", side_effect=html) as fetch:
            with self.assertRaisesRegex(ValueError, "GGUF"):
                self.configure(
                    "init",
                    "--runtime",
                    str(self.engine),
                    "--model",
                    "org/test/file.gguf",
                    "--mirror",
                    "hf-mirror",
                )
            self.assertEqual(fetch.call_count, 1)
        self.assertFalse(self.path.exists())
        self.assertFalse((self.path.parent / "models/file.gguf").exists())

    def test_mirror_routes(self):
        for mirror, prefix in [
            ("hf", "https://huggingface.co/org/test/resolve/main/"),
            ("hf-mirror", "https://hf-mirror.com/org/test/resolve/main/"),
            ("modelscope", "https://modelscope.cn/models/org/test/resolve/master/"),
            ("https://example.org/hub/", "https://example.org/hub/org/test/resolve/main/"),
        ]:
            self.assertEqual(
                downloads.model_url("org/test/a b.gguf", mirror), prefix + "a%20b.gguf"
            )
        self.assertIn("/resolve/v2/", downloads.model_url("org/test/x.gguf", "hf", "v2"))

    def test_mirror_override_is_temporary(self):
        self.path.parent.mkdir()
        self.path.write_text('[downloads]\nmirror="modelscope"\n')
        args = cli.parse(["model", "add", "org/test/a.gguf", "--mirror", "hf"])
        self.assertEqual(setup.download_options(args, self.path)["mirror"], "hf")
        args = cli.parse(["model", "add", "org/test/a.gguf"])
        self.assertEqual(setup.download_options(args, self.path)["mirror"], "modelscope")

    def test_cuda_pair_and_cpu_detection(self):
        names = [
            "llama-b1-bin-win-cpu-x64.zip",
            "llama-b1-bin-win-cuda-12.4-x64.zip",
            "cudart-llama-bin-win-cuda-12.4-x64.zip",
            "llama-b1-bin-win-cuda-13.5-x64.zip",
        ]
        releases = [
            dict(tag_name="b1", assets=[dict(name=n, browser_download_url=n) for n in names])
        ]
        cuda = downloads.cuda_version("CUDA UMD Version: 13.3")
        self.assertEqual(downloads.select_release(releases, "auto", cuda, "x64")[2], names[1:3])
        self.assertEqual(downloads.select_release(releases, "auto", None, "x64")[1], "cpu")
        with self.assertRaises(ValueError):
            downloads.select_release(releases, "cuda", None, "x64")

    def test_install_nested_zip(self):
        def archive(url, path):
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("pkg/llama-server.exe", b"exe")
                z.writestr("pkg/lib.dll", b"dll")

        release = (
            '{"tag_name":"b1","assets":[{"name":"llama-b1-bin-win-cpu-x64.zip",'
            '"browser_download_url":"https://example.org/archive.zip"}]}'
        )
        with (
            patch.object(downloads, "urlopen", return_value=StringIO(release)),
            patch("platform.machine", return_value="AMD64"),
            patch.object(downloads, "fetch", side_effect=archive),
        ):
            path = downloads.install_runtime(self.root, "cpu", "b1")
        self.assertTrue((path / "llama-server.exe").is_file())
        self.assertTrue((path / "lib.dll").is_file())

    def test_doctor_missing_runtime(self):
        self.configure("init", "--runtime", str(self.engine), "--model", str(self.model))
        self.model.unlink()
        with (
            patch.object(downloads, "nvidia", return_value=None),
            self.assertRaises(SystemExit) as result,
        ):
            setup.doctor(self.path, True)
        self.assertEqual(result.exception.code, 1)
