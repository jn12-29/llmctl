# llmctl for Windows

Run a local, OpenAI-compatible chat API from PowerShell. `llmctl` installs llama.cpp, imports a GGUF or downloads one from a mirror, and starts the server in the background. It can also manage an existing Basalt installation.

[Downloads and mirrors](docs/downloads.md) · [Configuration and operations](docs/configuration.md) · [Sample TOML](examples/example.toml) · [Contributing](CONTRIBUTING.md)

## Get your first reply

Use Windows x64 or ARM64 with `curl.exe`. The steps below use a CPU build and a 491 MB Qwen2.5 0.5B Instruct model. No GPU, administrator shell or hand-written configuration is needed for this example.

### 1. Install the command

If you need [uv](https://docs.astral.sh/uv/getting-started/installation/), run `winget install --id astral-sh.uv -e` and reopen PowerShell.

From the source checkout, open PowerShell in the directory containing `pyproject.toml` and run:

```powershell
uv tool install --python 3.13 .
llmctl --version
llmctl doctor
```

If you have a wheel, install it with `uv tool install --python 3.13 .\llmctl_win-0.2.0-py3-none-any.whl` instead. If PowerShell cannot find `llmctl`, run `uv tool update-shell` and reopen the terminal.

On a new device, `doctor` should report `No deployment yet`. If it prints an existing configuration, use [a separate deployment](docs/configuration.md#separate-deployments) to try the example without changing your default.

### 2. Create a service

```powershell
llmctl init "$HOME\llm" --backend cpu
```

Press Enter at each prompt to use the following choices. Type `q` at a prompt to cancel.

| Prompt | Default | What it controls |
| --- | --- | --- |
| Service ID | `chat` | The name used in CLI commands and API requests |
| Engine | `llama.cpp` | The runtime installed for this service |
| Model | Qwen2.5 0.5B Instruct | Press Enter to download it, or paste an existing GGUF path |
| Mirror | `modelscope` | Shown for repository downloads |
| Loopback port | `9000` | The local API address |
| Context tokens | `8192` | Shared input and output budget |

The wizard downloads the GGUF from the selected source and the runtime from [official llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases). It writes `$HOME\llm\llm.toml` and remembers the path for future terminals. An existing file is never overwritten by `init`.

For NVIDIA acceleration, omit `--backend cpu` and choose `auto` at the backend prompt. CUDA packages are larger. See [runtime selection](docs/downloads.md#runtime-selection) for driver matching and offline setup.

### 3. Start the server and send a request

```powershell
llmctl start chat
llmctl status
```

Wait for `Ready`. For the default choices, the base URL is `http://127.0.0.1:9000/v1` and the model ID is `chat`. The example listens on loopback with no API key.

```powershell
$body = @{
    model = 'chat'
    messages = @(@{ role = 'user'; content = 'What is 2 + 2? Reply with one digit.' })
    max_tokens = 16
    temperature = 0
} | ConvertTo-Json -Depth 5

$reply = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:9000/v1/chat/completions -ContentType 'application/json' -Body $body
$reply.choices[0].message.content
```

Expect a short reply such as `4`. The server stays up when you close PowerShell. It stops on Windows sign-out or reboot.

## After the first run

| Goal | Command |
| --- | --- |
| Open the interactive dashboard | `llmctl` |
| Inspect configured services and profiles | `llmctl list` |
| Find the active configuration | `llmctl config` |
| Follow this run's log | `llmctl logs chat -f` |
| Add another service | `llmctl service add second` |
| Replace the running model | `llmctl switch second` |
| Stop the example server | `llmctl stop chat` |

`start` refuses to replace another running configuration. Use `switch` when you intend to stop it. If startup fails, run `llmctl doctor` and `llmctl logs chat -n 30`. See [diagnostics](docs/configuration.md#diagnostics) for common failures.

For code changes, see [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md).

## License

llmctl is available under the [MIT License](LICENSE). Downloaded model weights and inference runtimes have their own licenses.
