# Schedulers

A comparison of how fast CI systems for Nix schedule builds.

## Tools

- `nix`: No CI system. Builds from `nix build` go from the server to the builders over SSH.
- `hydra` and `gradient`: CI systems with a web server, a database and builders.
- `grey-havens`: Nothing configured yet.

## Tests

- `dispatch-speed-chain`: 100,000 packages that complete instantly, each depending on the previous one
- `dispatch-speed-wide`: 500,000 packages that complete instantly, with 5000 layers of 100 packages each
- `dispatch-speed-many`: 32 flakes at the same time, each with 10,000 packages that complete instantly. Hydra gets one jobset per flake, Gradient one evaluation and Nix one `nix build`.

All tests use a server and 16 builders with 2 CPU cores each. One measurement needs about 100 GiB of memory. The tests assume 24 hours per measurement. That figure is an estimate. Nobody has measured it yet.

All tests use `test_steps.py` and set the graph size. The packages come from `nix/lib/dependency_graph.nix`.
