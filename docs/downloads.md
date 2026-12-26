# Models, mirrors and runtimes

[First run](../README.md) · [Configuration](configuration.md)

## Pick the right command

| Command | Effect |
| --- | --- |
| `llmctl init DIR` | Creates a deployment, configures the first service and selects that deployment |
| `llmctl model add SOURCE` | Copies a local GGUF or downloads one into `models/` |
| `llmctl runtime install llama.cpp` | Installs a versioned runtime under `runtimes/llama.cpp/` |
| `llmctl service add NAME` | Appends a service to the active TOML. The wizard lists local models and installed llama.cpp folders |

`model add` and `runtime install` leave service definitions unchanged. They use the directory containing the selected configuration. Before a configuration exists, use `-c C:\path\to\llm.toml` to specify where files should go. A path supplied directly to `init --model` or `service add --model` is used in place, without copying a large model.

## Download from a mirror

Use a repository path in the form `OWNER/REPO/PATH.gguf`. The following example sets up a new deployment without prompts.

```powershell
$model = 'Qwen/Qwen2.5-0.5B-Instruct-GGUF/qwen2.5-0.5b-instruct-q4_k_m.gguf'
llmctl init "$HOME\llm-demo" --model $model --mirror modelscope --backend cpu --context 2048
```

For a deployment you already have, download a new model with `llmctl model add $model --mirror modelscope`. Then run `llmctl service add small` and pick the downloaded file. If the filename already exists, select that file directly or move it before downloading a different one.

| `--mirror` | Base URL | Default revision |
| --- | --- | --- |
| `modelscope` | `https://modelscope.cn/models` | `master` |
| `hf` | `https://huggingface.co` | `main` |
| `hf-mirror` | `https://hf-mirror.com` | `main` |
| A custom HTTPS base | `https://my-mirror.example` | `main` |

The custom endpoint must serve `BASE/OWNER/REPO/resolve/REVISION/PATH.gguf`. Use `--revision` for a branch, tag or commit. Check the repository and filename on the selected site. Two sites may have different repositories or files. A failed download does not switch providers.

To save a preference, edit the existing `[downloads]` section in `llm.toml` or add it once:

```toml
[downloads]
mirror = "modelscope"
```

The interactive wizard proposes ModelScope. An explicit `--mirror` takes priority over the saved setting. An unattended repository download without either uses Hugging Face. `init` saves the selected mirror. Overrides passed to `model add` and `service add` apply only to that invocation.

Use a full HTTPS URL ending in `.gguf` for a direct download. It bypasses repository URL construction. Omit `--mirror` and `--revision` for direct URLs. Only single-file, publicly accessible GGUF downloads are supported. For gated models, obtain the file separately and use its local path.

## Routing and interrupted downloads

A mirror selects the source. Your operating system, DNS, proxies and VPN determine the network path. After a successful transfer, the CLI prints the byte count and the local and remote IP addresses observed by curl. A CDN redirect can change the final address.

To bind a model transfer to an adapter, identify its IPv4 address with `Get-NetIPConfiguration`. Supply that local address to `--interface`. This also bypasses explicit curl proxies. If your network uses synthetic DNS addresses, you can specify a trusted DNS-over-HTTPS endpoint with `--doh-url`.

```powershell
llmctl model add $model --mirror modelscope --interface 192.0.2.10 --doh-url https://dns.example/dns-query
```

Replace both example values. These options require curl support. Binding an interface alone does not establish that a VPN was bypassed. The settings `interface` and `doh_url` under `[downloads]` apply to model downloads only. `init` persists them when supplied, so update them if the adapter address changes. Runtime downloads use the system route to GitHub.

A download is staged before it is placed under `models/`. If the site returns a login page instead of a GGUF, the CLI reports an invalid model. Check the URL, revision and access rights before retrying. Downloads restart from the beginning.

## Runtime selection

The installer reads the [llama.cpp release list](https://github.com/ggml-org/llama.cpp/releases) and selects a Windows package for x64 or ARM64. Build tags can be prereleases. Use `--version bNNNN` with a real build tag for repeatable installs.

| Backend | Selection |
| --- | --- |
| `auto` | Uses the CUDA version reported by `nvidia-smi` to select a compatible Windows build with matching CUDA libraries. Uses CPU if no match is available in the selected release. |
| `cpu` | CPU build, useful for an initial test or when VRAM is in use |
| `cuda` | Requires a matching CUDA build and library archive |
| `vulkan` | Requires a Windows Vulkan build for the machine architecture |

```powershell
llmctl runtime install llama.cpp --backend cpu
llmctl runtime install llama.cpp --backend cuda --version b13721
```

The printed folder contains `llama-server.exe` and its DLLs. Point a service at that folder with `--runtime`. Installing a new version does not change running services. A pinned tag still requires GitHub access to resolve the release.

## Use files you already have

Once the CLI is installed, you can create a deployment without contacting a model hub or GitHub. Supply both a local GGUF and the folder containing `llama-server.exe`.

```powershell
llmctl init C:\Inference --runtime C:\Apps\llama.cpp --model C:\Models\chat.gguf
llmctl service add second --runtime C:\Apps\llama.cpp --model C:\Models\second.gguf --port 9001
```

For Basalt, prepare its native environment and JSON file first. Automatic runtime installation currently covers llama.cpp.

```powershell
llmctl service add moe --runtime C:\Apps\Basalt --basalt-config C:\Inference\basalt_config.json
```
