# nix-perf

Trustworthy, reproducible benchmarks for the Nix ecosystem: binary caches, evaluators, CI systems and more.

Results appear at https://wavelens.github.io/nix-perf/. The charts below are the current summaries by topic from there and lead to the results of each benchmark type.

<a href="https://wavelens.github.io/nix-perf/scheduler/index.html"><picture><source media="(prefers-color-scheme: dark)" srcset="https://wavelens.github.io/nix-perf/scheduler/summary-by-topic-dark.svg"><img alt="Scheduler Benchmark: summary by topic" src="https://wavelens.github.io/nix-perf/scheduler/summary-by-topic-light.svg"></picture></a>

<a href="https://wavelens.github.io/nix-perf/cache/index.html"><picture><source media="(prefers-color-scheme: dark)" srcset="https://wavelens.github.io/nix-perf/cache/summary-by-topic-dark.svg"><img alt="Binary Cache Benchmark: summary by topic" src="https://wavelens.github.io/nix-perf/cache/summary-by-topic-light.svg"></picture></a>

<a href="https://wavelens.github.io/nix-perf/evaluator/index.html"><picture><source media="(prefers-color-scheme: dark)" srcset="https://wavelens.github.io/nix-perf/evaluator/summary-by-topic-dark.svg"><img alt="Evaluator Benchmark: summary by topic" src="https://wavelens.github.io/nix-perf/evaluator/summary-by-topic-light.svg"></picture></a>

> **Status:** early active development.

## Usage

Run these commands in a clone of this repository, or replace `.#` with `github:wavelens/nix-perf\#`.

### Run a benchmark

Measure one tool or all tools in virtual machines. This needs Linux, Nix, KVM and a system that lets normal users create user namespaces. Names have the type, the tool (or `all`) and the test.

```sh
nix run .#scheduler-all-dispatch-speed-chain
nix run .#scheduler-hydra-dispatch-speed-wide
nix run .#scheduler-gradient-dispatch-speed-many
```

- `-- --size single`: one measurement per tool. The default is `small`. Official results need `full`.
- `-- --without-tool gradient`: leave this tool out of a run of all tools. The results state it. See [Run Without a Tool](docs/how-it-measures.md#run-without-a-tool).
- `-- --test-mode`: check in minutes that a whole run works, before a long run. The values are not benchmark results. See [Test Mode](docs/how-it-measures.md#test-mode).
- `-- --interactive hydra`: start the machines of this tool and control them from a Python shell.
- `-- --help`: show all options.
- `-- --aws`: rent one machine per machine set on AWS, measure there and terminate the machines.
- `-- --gradient --gradient-project <name> --gradient-token-file <file>`: run each machine set as an exec job on the exec workers of a [Gradient](https://github.com/wavelens/gradient) instance. The server is `GRADIENT_SERVER` or `--gradient-server`. Each job gets KVM and the CPUs, memory and disk of the test's virtual machines, runs the benchmark program of the published commit and uploads its results as an archive. `--gradient-cache <name>` builds the program here and uploads its closure to that cache of the project first, so the workers build nothing. Needs the `gradient` command line tool.
- `-- --official-results`: follow all rules for results on the website, with `--aws` or `--gradient`.

The report and all measurements are in a new folder in `local-results`.

### Test the packages of a test

Build the packages directly with your own Nix, without virtual machines. This shows whether they evaluate and build and the build overhead of your Nix. It doesn't write benchmark results.

```sh
nix build .#dispatch-speed-chain --offline
nix build .#dispatch-speed-wide --offline
nix build .#dispatch-speed-many --offline
```

### Build a dependency graph

Build a graph of packages that complete instantly, 100 packages wide, to measure build or scheduling overhead. Only the depth differs.

```sh
nix build .#graph-1k --offline
nix build .#graph-10k --offline
nix build .#graph-100k --offline
```

## Goal

The goal is a set of the most trustworthy benchmarks for Nix tools. Anyone can verify and reproduce every result.

**Disclaimer:** Wavelens and Lisanna are the maintainers of this repository and the developers of [Gradient](https://github.com/wavelens/gradient) and [grey-havens](https://discourse.nixos.org/t/grey-havens-can-do-10x-the-work-of-hydra/81221), which are some of the tools under comparison. Results are published even when Gradient or grey-havens perform badly.

## Principles

- **Own benchmarks are biased.** We publish the methods, tool versions and configurations before each run. Maintainers of the compared tools can review them.
- **Good benchmarks are hard.** The benchmarks cover edge cases and realistic scale.
- **Benchmarks cover only a part of the problem.** The inputs change for each released version. Our Benchmarks won't produce an overall score. We also note in published results what our benchmark did **not** measure.

## License

[MIT](./LICENSE), with license notices following the [REUSE guidelines](https://reuse.software/). Developed by [Wavelens GmbH](https://wavelens.io).
