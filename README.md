# nix-perf

Trustworthy, reproducible benchmarks for the Nix ecosystem: binary caches, evaluators, CI systems and more.

> **Status:** early active development.

## Benchmarks

Compare all schedulers. This needs Linux, Nix and KVM.
- `nix run github:wavelens/nix-perf\#scheduler-all-dispatch-speed-chain`
- `nix run github:wavelens/nix-perf\#scheduler-all-dispatch-speed-wide`
- `nix run github:wavelens/nix-perf\#scheduler-all-dispatch-speed-many`

Build the same packages with your own Nix, to see its build or scheduling overhead.
- `nix build github:wavelens/nix-perf\#dispatch-speed-chain --offline`
- `nix build github:wavelens/nix-perf\#dispatch-speed-wide --offline`
- `nix build github:wavelens/nix-perf\#dispatch-speed-many --offline`

## Goal

The goal is a set of the most trustworthy benchmarks for Nix tools. Anyone can verify and reproduce every result.

**Disclaimer:** Wavelens and Lisanna are the maintainers of this repository and the developers of [Gradient](https://github.com/wavelens/gradient) and [grey-havens](https://discourse.nixos.org/t/grey-havens-can-do-10x-the-work-of-hydra/81221), which are some of the tools under comparison. Results are published even when Gradient or grey-havens perform badly.

## Principles

- **Own benchmarks are biased.** We publish the methods, tool versions and configurations before each run. Maintainers of the compared tools can review them.
- **Good benchmarks are hard.** The benchmarks cover edge cases and realistic scale.
- **Benchmarks cover only a part of the problem.** The inputs change for each released version. Our Benchmarks won't produce an overall score. We also note in published results what our benchmark did **not** measure.

## License

[MIT](./LICENSE), with license notices following the [REUSE guidelines](https://reuse.software/). Developed by [Wavelens GmbH](https://wavelens.io).
