# Benchmarks

Each folder is one benchmark type.

- `scheduler/`: schedulers of CI systems
- `cache/`: binary caches
- `evaluator/`: Nix evaluators

## Folders of a Type

- `tools/<tool>/default.nix`: pinned version and NixOS configuration of a compared tool
- `tools/<tool>/results/<run>/`: published results of this tool, one folder per benchmark run
- `tests/<test>/default.nix`: definition of a test, the same for all tools of the type

The folder names form the planned command `nix run .#<type>-<tool>-<test>`, for example `nix run .#scheduler-gradient-speed-chain`.
