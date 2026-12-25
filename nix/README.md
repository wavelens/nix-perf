# Nix

- `lib/`: functions that build the `nix run` commands from the folders in `benchmark/`
- `machines/`: NixOS configurations of the machines that run the benchmarks, for local virtual machines and AWS EC2
- `packages/`: packages of this repository, such as the agent
- `tests/`: checks for `nix flake check`

Only `tests/` has content so far.
