"""Resolve public model repositories and install official Windows llama.cpp archives."""

import json
import platform
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from urllib.request import urlopen

MIRRORS = {
    "modelscope": "https://modelscope.cn",
    "hf": "https://huggingface.co",
    "hf-mirror": "https://hf-mirror.com",
}
RELEASES = "https://api.github.com/repos/ggml-org/llama.cpp/releases"


def model_url(source, mirror, revision=None):
    if source.startswith("https://"):
        if revision:
            raise ValueError("Use --revision with a repository path, not a full URL.")
        return source
    parts = source.split("/")
    if (
        len(parts) < 3
        or any(p in ("", ".", "..") for p in parts)
        or ":" in source
        or "\\" in source
    ):
        raise ValueError("Expected an existing file, HTTPS URL, or OWNER/REPO/FILE.gguf.")
    base = MIRRORS.get(mirror, mirror).rstrip("/")
    if not base.startswith("https://") or not urlsplit(base).hostname:
        raise ValueError("Choose modelscope, hf, hf-mirror or an HTTPS mirror base URL.")
    owner, repo, *files = parts
    if mirror == "modelscope":
        base += "/models"
    ref = revision or ("master" if mirror == "modelscope" else "main")
    return f"{base}/{quote(owner)}/{quote(repo)}/resolve/{quote(ref, safe='')}/{quote('/'.join(files))}"


def fetch(url, path, *, interface=None, doh_url=None):
    # Only print the origin and destination. A signed URL may contain private query fields.
    print(f"Downloading {path.name} from {urlsplit(url).hostname}", flush=True)
    command = [
        "curl.exe",
        "--disable",
        "--proto",
        "=https",
        "--fail",
        "--location",
        "--show-error",
        "--progress-bar",
        "--connect-timeout",
        "20",
        "--write-out",
        "Received %{size_download} bytes (%{local_ip} -> %{remote_ip})\\n",
    ]
    if interface:
        command += ["--interface", interface, "--noproxy", "*"]
    if doh_url:
        command += ["--doh-url", doh_url]
    subprocess.run([*command, "--output", str(path), "--url", url], check=True)


def check_model(path):
    with path.open("rb") as stream:
        if stream.read(4) != b"GGUF":
            raise ValueError(f"{path.name} is not a GGUF model. Check the download URL.")


def add_model(root, source, options, *, copy=True):
    local = Path(source).expanduser() if "://" not in source else None
    if local and local.is_file():
        check_model(local)
        if not copy:
            return local.resolve()
        name = local.name
    else:
        local = None
        url = model_url(source, options.get("mirror", "hf"), options.get("revision"))
        name = unquote(urlsplit(url).path.split("/")[-1])
    if Path(name).name != name or not name.lower().endswith(".gguf") or ":" in name:
        raise ValueError("Use a single GGUF file with a .gguf filename.")
    target = root / "models" / name
    if local and target == local.resolve():
        print(f"Already present: {target}")
        return target
    if target.exists():
        raise FileExistsError(f"{target} exists. Use its local path or choose another filename.")
    target.parent.mkdir(parents=True, exist_ok=True)
    print(f"Model: {target}", flush=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / name
        if local:
            shutil.copyfile(local, staged)
        else:
            fetch(url, staged, interface=options.get("interface"), doh_url=options.get("doh_url"))
            check_model(staged)
        staged.rename(target)
    return target


def nvidia():
    if not shutil.which("nvidia-smi"):
        return None
    result = subprocess.run(
        ["nvidia-smi"], capture_output=True, text=True, errors="replace", timeout=15
    )
    if result.returncode:
        return None
    return result.stdout


def cuda_version(info):
    match = re.search(r"CUDA (?:UMD )?Version:\s*(\d+)\.(\d+)", info or "")
    return tuple(map(int, match.groups())) if match else None


def select_release(releases, backend, cuda, arch):
    for release in releases:
        tag = release["tag_name"]
        assets = {a["name"]: a["browser_download_url"] for a in release["assets"]}
        prefix = f"llama-{tag}-bin-win-"
        suffix = f"-{arch}.zip"
        if backend in ("auto", "cuda") and cuda:
            versions = []
            for name in assets:
                if name.startswith(prefix + "cuda-") and name.endswith(suffix):
                    version = name[len(prefix + "cuda-") : -len(suffix)]
                    if re.fullmatch(r"\d+\.\d+", version):
                        pair = tuple(map(int, version.split(".")))
                        if (
                            pair <= cuda
                            and f"cudart-llama-bin-win-cuda-{version}{suffix}" in assets
                        ):
                            versions.append((pair, version))
            if versions:
                label = "cuda-" + max(versions)[1]
                return (
                    tag,
                    label,
                    [
                        assets[prefix + label + suffix],
                        assets[f"cudart-llama-bin-win-{label}{suffix}"],
                    ],
                )
        label = "cpu" if backend == "auto" else backend
        if prefix + label + suffix in assets:
            return tag, label, [assets[prefix + label + suffix]]
    raise ValueError(
        f"No compatible {backend} package for Windows {arch}. Try --backend cpu or --version bNNNN."
    )


def install_runtime(root, backend, version):
    if version and not re.fullmatch(r"b\d+", version):
        raise ValueError("Use a llama.cpp build tag such as b12345.")
    arch = {"AMD64": "x64", "ARM64": "arm64"}.get(platform.machine().upper())
    if not arch:
        raise ValueError("Automatic installation requires Windows x64 or ARM64.")
    info = nvidia() if backend in ("auto", "cuda") else None
    url = RELEASES + (f"/tags/{version}" if version else "?per_page=8")
    print("Looking up official llama.cpp releases...", flush=True)
    with urlopen(url, timeout=25) as response:
        data = json.load(response)
    tag, label, urls = select_release(
        [data] if version else data, backend, cuda_version(info), arch
    )
    target = root / "runtimes" / "llama.cpp" / f"{tag}-{label}-{arch}"
    print(f"Selected {tag} / {label} / {arch}")
    if (target / "llama-server.exe").is_file():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "bin"
        for index, url in enumerate(urls):
            archive = Path(tmp) / url.split("/")[-1]
            fetch(url, archive)
            unpacked = Path(tmp) / str(index)
            with zipfile.ZipFile(archive) as package:
                package.extractall(unpacked)
            marker = "llama-server.exe" if index == 0 else "cudart*.dll"
            binary = next(unpacked.rglob(marker), None)
            if not binary:
                raise ValueError(f"Missing {marker} in {archive.name}")
            shutil.copytree(binary.parent, stage, dirs_exist_ok=True)
        stage.rename(target)
    return target
