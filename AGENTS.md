# Agent instructions for llmctl

This directory is the standalone Windows CLI project. Work from its root. Use English for code, help, documentation and tests.

## Where changes belong

- `src/llmctl/cli.py` owns argument parsing, deployment selection and the interactive menu. CLI commands and menu actions share the lifecycle in `manager.py`.
- `setup.py` handles first-run setup, deployment selection and diagnostics. `downloads.py` resolves model URLs and installs Windows runtimes. Respect the selected mirror. Use fixtures for release metadata, archives and downloads in tests.
- `catalog.py` resolves service definitions, profiles and overrides. Keep deployment-specific host names, private paths, runtime arguments and task commands in deployment files. Use [the example](examples/example.toml) for portable configuration.
- `processes.py` identifies managed processes and checks API health. Keep process identity separate from port availability. Preserve detached user processes and their ability to survive terminal exit.
- `service_log.py` timestamps output. `tunnel.py` manages SSH forwarding. `lan.ps1` handles Windows firewall and port proxy changes.

## Working with deployments

Use an explicit `-c` path for tests. The default configuration can refer to live services. Use temporary directories for tests that write settings or logs. Keep fixtures synthetic and free of credentials, private network details and user conversations.

Follow [the contribution guide](CONTRIBUTING.md) for setup, tests and packaging. Keep the [quick start](README.md) runnable from a fresh installation. Update the relevant help, [download guide](docs/downloads.md), [configuration reference](docs/configuration.md) and example when behavior changes. Report which checks ran and any live behavior that remains untested.
