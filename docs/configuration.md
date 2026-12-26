# Configuration and operations

[First run](../README.md) · [Downloads and mirrors](downloads.md)

## Configuration selection

`llmctl config` shows the active path. The CLI checks these locations in order.

1. An explicit `-c PATH` or `--config PATH` applies to one command, such as `llmctl -c C:\demo\llm.toml status`.
2. `llmctl config PATH` loads the configuration and saves its absolute path in `%APPDATA%\llmctl\default-path`. The CLI checks runtime and model files when launching.
3. Without a saved default, the CLI uses `llm.toml` in the current directory.

Use trusted deployment files. They can select executables, pass launch arguments and define local commands. Keep private configuration, keys, models, logs and datasets outside the package.

## Separate deployments

When you already have a server, use an explicit path for an independent deployment. The following commands leave the saved default unchanged.

```powershell
$config = "$HOME\llm-test\llm.toml"
llmctl -c $config init --backend cpu --port 9100
llmctl -c $config doctor
llmctl -c $config start chat
llmctl -c $config stop chat
```

Use the default service ID `chat` in the wizard for this example. Each deployment manages its configured services. Separate deployments still share host memory, GPUs and ports. Choose a free port and check available resources before starting a second model.

## Daily use

To define a larger context for the first-run service, add this table to the active file:

```toml
[services.chat.profiles.long]
context = 32768
```

Choose a size supported by the model and available memory. Press Ctrl+C to exit the log viewer before running the final command.

```powershell
llmctl start chat
llmctl status --json
llmctl switch chat --profile long
llmctl logs chat --tail 20 --follow
llmctl stop chat
```

- `llmctl` opens the menu in a terminal and prints status when input or output is redirected. `start` without a service opens a one-shot profile picker. Press `q` to leave the menu while keeping services active.
- `start` reuses a matching launch command. It refuses to replace a different active command. `switch` stops conflicting services and their SSH workers before loading the selected profile. A failed load after stopping the old model leaves it stopped.
- `status` reports `Ready` after a successful health check, `NotReady` while the process is loading or unhealthy, `Stopped` when absent, and `PortBusy` for an unrecognized loopback listener. `stop` targets a matching executable and launch arguments. Stop a service before editing its executable, model or config path.
- Each run has a separate UTF-8 file in `logs/<service>/` with local timestamps. SSH logs are under `ssh/`. Follow reads the selected run until Ctrl+C. The tool does not rotate or delete older files.
- Closing the terminal leaves services running. Windows logoff or reboot stops them. An enclosing Windows job must permit child processes to break away. No system service or automatic startup is installed.

## Profiles and engines

See [the example](../examples/example.toml). Run `llmctl service add NAME` or add a `[services.NAME]` table. Service IDs use letters, digits, underscores and dashes. Each table has an implicit `default` profile. `[services.NAME.profiles.NAME]` overrides individual fields. An overridden array replaces the complete array.

| Engine | Required fields | Optional fields |
| --- | --- | --- |
| `llama.cpp` | `runtime`, `model`, `port`, `context` | `alias`, `key` (file path), `draft`, `draft_tokens`, `args` (string array) |
| `basalt` | `runtime`, `config` | Select another native JSON file in a profile. |

The Basalt runtime must contain `bin/basalt.exe` and its installed server environment. Use a single-model JSON config with `server.host` set to `127.0.0.1`, `server.port` and a model entry with `alias`, `model` and `max-context`. The model path resolves relative to the JSON file.

For one run of llama.cpp, `--context-length`, `--draft-tokens` and `--port` override the chosen profile. Use the native engine configuration for other settings. The manager expects one active model per deployment.

## Diagnostics

Run `llmctl doctor` before configuring a new computer or when a service fails. It reports available RAM, NVIDIA details when available, tool paths and deployment checks. SSH and PowerShell 7 are optional for local inference. The download commands use `curl.exe`.

| Symptom | Next step |
| --- | --- |
| `llmctl` is not recognized | Run `uv tool update-shell` and reopen PowerShell. |
| Missing deployment | Run `llmctl init` for a new setup or `llmctl config PATH` for an existing TOML. |
| Missing service file | Check paths relative to the TOML directory. For a new runtime, use the folder printed by `llmctl runtime install llama.cpp`. |
| `PortBusy` | Choose a free port. The CLI does not stop an unrelated listener. |
| `NotReady` | Inspect `llmctl logs SERVICE -f` for load progress, missing DLLs or allocation errors. |
| Download fails or returns HTML | Verify the file on the [selected source](downloads.md#download-from-a-mirror). |
| Ready but client cannot connect | Check the URL and model ID shown by `llmctl status`. For remote clients, check forwarding and credentials separately. |

## Connections

For SSH, set `ssh_host` to an OpenSSH host alias. The Windows client needs `ssh.exe`, a trusted host key and noninteractive login. The remote host needs curl. Set `tunnel = true` in a profile to start forwarding with the model. The worker forwards the service's default loopback port to the same port on the remote host and reconnects after interruptions. It waits while the model is down.

```powershell
llmctl tunnel chat start
llmctl tunnel chat status
llmctl logs chat --ssh
llmctl tunnel chat stop
```

The status probe uses an unauthenticated request to `/v1/models` and expects HTTP 401 with a configured key file or 200 otherwise. It tests reachability. A client must supply its own credentials for inference. To disable forwarding while retaining the model, use `tunnel SERVICE stop`.

For optional Windows IPv4 forwarding, configure `lan.interface` and `lan.rule`. Use `llmctl lan chat status` in PowerShell 7. The `on`, `update` and `off` actions require an administrator shell. The rule allows connections to the selected interface and port from any remote address, across firewall profiles. Use authentication and review exposure before enabling it. Forwarding rules persist after stopping inference.

## Local tasks

`llmctl run NAME [arguments...]` starts the task in the deployment directory, appending arguments without a command shell. A task may reference a `service`, select a `profile` and request `start = true`. Use `{root}` and `{python}` in the command array. Service tasks also provide `{runtime}`, `{alias}`, `{port}`, `{config}` for Basalt and `{pid}` after startup.

```toml
[tasks.client]
description = "Run a local client"
service = "chat"
start = true
command = ["{python}", "client.py", "--model", "{alias}", "--port", "{port}"]
```
