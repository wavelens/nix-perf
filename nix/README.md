# Nix

- `lib/`: `lib-perf` is the Nix function library. All benchmark tests accept this library as an argument. The flake output named `lib` is this library.
- `machines/`: NixOS configurations of the machines that run the benchmarks, for local virtual machines and AWS EC2
- `packages/`: packages of this repository, such as the agent
- `tests/`: checks for `nix flake check`

Only `tests/` has content so far.
