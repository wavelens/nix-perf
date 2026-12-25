# Schedulers

A comparison of how fast CI systems for Nix schedule builds.

## Tools

- `nix`: No CI system. Builds from `nix build` go from the server to the builders over SSH.
- `hydra` and `gradient`: CI systems with a web server, a database and builders.
- `grey-havens`: Nothing configured yet.

Gradient comes from its `main` branch. `flake.lock` pins the commit and the report shows it. `nix flake update gradient` switches to the newest commit.

## Tests

- `dispatch-speed-chain`: 10,000 packages that complete instantly, each depending on the previous one
- `dispatch-speed-chain-300`: the same chain with 300 packages, for a quick comparison in about 15 minutes with `--size single`
- `dispatch-speed-wide`: 500,000 packages that complete instantly, with 5000 layers of 100 packages each
- `dispatch-speed-many`: 32 flakes at the same time, each with 10,000 packages that complete instantly. Every flake shares half of its packages with the others. Hydra gets one jobset per flake, Gradient one evaluation per flake and Nix one `nix build` for all flakes.

All tests evaluate every flake first. The time starts with the release of the 16 builders and ends with the completion of the last package. For Hydra it includes the start of the builder service, for Nix the loading of the dependency graph.

The result is the total time divided by the number of packages, in milliseconds per build. Packages shared across multiple flakes count once.

All tests use a server and 16 builders with 2 CPU cores each. One measurement needs about 100 GiB of memory. The tests assume 2 hours per measurement for `dispatch-speed-chain`, 8 hours for `dispatch-speed-wide` and 3 hours for `dispatch-speed-many`. These figures are estimates. Only `dispatch-speed-chain-300` has been measured: `--size single` with all tools took 12 minutes. Hydra needs at least 1.4 hours for the chain. It waits at least 0.5 seconds between two rounds of starting builds and each round can start only one package of the chain.

All tests use `test_steps.py` and set the graph size. The packages come from `nix/lib/dependency_graph.nix`.
