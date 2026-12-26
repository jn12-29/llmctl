# Contributing to llmctl

Use Windows, Python 3.11 or newer and uv. Run the following from the directory containing this file.

## Development

```powershell
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run llmctl --help
uv run llmctl -c examples/example.toml list
uv run python -m unittest discover -s tests -v
```

These checks use the bundled example and temporary fixtures. They need no model weights, GPU, SSH host or administrator privileges. The `-c` option leaves the user's saved deployment unchanged. Run `uv run ruff format .` to format Python files. When changing dependencies, update `uv.lock` with `uv lock`.

For a behavior change, add a test in `tests/` that exercises the affected command, profile or lifecycle decision. Use the standard library's `unittest` and mock process or network operations where needed.

## Live checks

For changes to Windows process handling, use a dedicated deployment with a real runtime and model. Start it, close the terminal, then check `status --json` and `logs` in another terminal. Verify a second start reuses the PID and stopping the service releases its listener. Use the same explicit configuration for every command.

SSH and LAN checks are separate. Report whether a test verified reachability or completed an authenticated request. LAN changes persist after model shutdown. Record and restore the original rules when testing them.

## Packaging

```powershell
uv build
```

The wheel installs the CLI and its PowerShell helper. The source archive also includes the example, tests and contributor documentation. Check that both artifacts contain only project files. Test the wheel in an isolated environment with the example configuration before distribution.

## Reporting a problem

Include the Windows and Python versions, the command, expected behavior, actual result and a minimal configuration using invented paths. Remove keys, prompts, generated text, host names and network addresses from shared output. Keep sensitive findings out of public issues.
