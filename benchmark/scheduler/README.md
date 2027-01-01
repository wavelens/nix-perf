# Schedulers

A comparison of how fast CI systems for Nix schedule builds.

## Tools

- `nix`: No CI system. Builds from `nix build` go from the server to the builders over SSH.
- `hydra` and `gradient`: CI systems with a web server, a database and builders. The Hydra builders get all dependencies from the server and don't ask the remote binary cache (`useSubstitutes = false`, the default is `true`).
- `grey-havens`: Slurm with the `nsh` store plugin of grey-havens ([nix-scheduler-hook](https://codeberg.org/lisanna/nix-scheduler-hook), branch `dev-saronic`, with the Nix fork it is built against). The server runs `slurmctld` and `slurmrestd`, every builder runs `slurmd` and its own Nix daemon. One `nix build --store nsh://` per flake submits one Slurm job that reserves a builder; a flake with several jobs gets one derivation that depends on all of them, so there is still one job. Packages that the evaluation reads are an exception, because each of them gets a Slurm job of its own. The plugin then walks the graph on the server and builds it on that builder over `ssh-ng`, up to 32 packages at a time like the other tools, or one per CPU core if that is more. In `dispatch-mirror`, the other tools build one package at a time per builder. grey-havens can build up to 12 at a time. The builder also asks the remote binary cache. The build commands use `--log-format raw`. An internal error in the progress display of this Nix fork stopped 1 of 32 parallel builds in 1 of 2 trial runs. Slurm pauses the builders before the evaluation and resumes them when the time starts. Packages in the tests `large-update-prs-small-commits-build-time` and `auto-rebalancing` each get one Slurm job instead. Jobs reserve one CPU core each, so the packages of one commit use every builder. Packages without KVM land on the builder with the most CPU cores first and on the KVM builder last. The benchmark left the plugin setting `candidate-nodes` unused, because using it made the plugin select a builder without checking KVM or free CPU cores.
- `nix-grpc-store`: a build farm for the `nix build` command ([nix-grpc-store](https://github.com/Mic92/nix-grpc-store)). The server runs its scheduler, the Envoy load balancer and a niks3 binary cache with Garage storage. Every builder uploads each result to niks3 before the build counts as finished. The other builders and the clients download it from there, through the read proxy of niks3. The build commands use `--no-print-missing`. Without this option, Nix sorts the list of planned builds before the start, and a builder asks the binary caches for every .drv file one by one. This delayed the start of 5,000 packages by 15 minutes in one trial. A build command requests up to twice as many builds as there are build slots, so the scheduler always has the next one ready. The connections use no TLS, because all machines share one private network.
- `tribuchet`: a build farm for the `nix build` command ([tribuchet](https://github.com/Mic92/tribuchet)). It uses the experimental Nix feature `external-builders`. For every build, Nix on the server starts a small program that passes the build to the tribuchet hub on the server. A tribuchet worker on a builder builds the package and the result comes back into the Nix store of the server. The connections use TLS certificates. `max-jobs` on the server is twice the number of packages that all builders can build at the same time, as tribuchet recommends, so the next build is always ready. The benchmark doesn't use its default upper limit of 256, because some builders would get no work. By default, the server builds a package itself if no builder is connected. The benchmark turns this off. The server uses Nix 2.35 with the tribuchet patch for `recursive-nix`, because the patch doesn't fit Nix 2.36.

Gradient comes from its `main` branch. `flake.lock` pins the commit and the report shows it. `nix flake update gradient` switches to the newest commit.

## Tests

- `dispatch-speed-chain`: 10,000 packages that complete instantly, each depending on the previous one
- `dispatch-speed-chain-300`: the same chain with 300 packages, for a quick comparison in about 15 minutes with `--size single`
- `dispatch-speed-wide`: 500,000 packages that complete instantly, with 5000 layers of 100 packages each
- `dispatch-speed-many`: 32 flakes at the same time, each with 10,000 packages that complete instantly. Every flake shares half of its packages with the others. Hydra gets one jobset per flake, Gradient one evaluation per flake and Nix one `nix build` for all flakes.
- `dispatch-mirror`: the real dependency graph of 32 large packages (the Linux kernel, Firefox, GHC, LLVM, GCC, Rust and more, see `nix/lib/mirror_packages.nix`) from the bootstrap tools up, about 4,100 packages on aarch64-linux. Every package of the graph finishes immediately
- `dispatch-mirror-8` and `dispatch-mirror-1`: the same for the first 8 packages of that list (about 2,800 packages), and for the Linux kernel alone (about 800)
- `dispatch-speed-many-quick`: the same 32 flakes with 600 packages each, for a quick comparison with `--size single`
- `many-log-lines-build-benchmark`: 8 packages that print 400,000 log lines each, compared to the same packages without output. It uses a server with 4 CPU cores and 8 builders.
- `build-result-transfer-speed`: one package with 1 GiB of random text, as one file and as 8,192 files, compared to builds that delete the files. It shows how fast a result gets from the builder to the server.
- `dispatch-speed-many-dependencies`: packages with 0, 1,000 or 5,000 dependencies that the builder already has. It shows the time per build for each group.
- `dispatch-speed-large-text`: packages with 1 MiB or 1 KiB of text in their .drv file. It shows the time per build for both sizes.
- `unchanged-package-check-speed`: a commit that changes 1 of 5,001 packages. It shows the time per unchanged package, compared to a flake with 501 packages.
- `remote-build-memory-benchmark`: 640 packages that wait for 20 seconds each, 32 at the same time. It shows how much additional memory the server needs during these builds.
- `remote-binary-cache-speed`: a package with 200 or 2,200 dependencies that a remote binary cache offers. It shows the additional time and the number of requests per dependency.
- `binary-cache-miss-cost`: a package with 1,000 dependencies that a remote binary cache offers, built with only this cache and with 4 more caches that don't have the dependencies. It shows both build times and the number of requests per dependency.
- `large-update-prs-small-commits-build-time`: a package update with 300 packages, three pull requests and five small commits arrive one after another, on three builders with 4, 8 and 16 CPU cores. Eight packages are 512 MiB each. Machines send at most 1 Gbit/s, so copies between machines take time. It shows the total time compared to the best possible time, how long a small commit waits, how much data the machines send to each other and how often a package is built.
- `first-build-during-evaluation`: a commit with 128 packages that Nix needs about 2 seconds each to evaluate. It shows when the first build starts and when all packages are built, compared to a commit with one package.
- `shared-large-dependency`: eight commits arrive at the same time and need the same dependency with 512 MiB, which was built before. It shows the time until all eight packages are built while eight builders are free, compared to a dependency with 1 KiB.
- `shared-small-dependencies`: eight commits arrive at the same time and need the same 1,000 small packages, which were built before. It shows the time until all eight packages are built while eight builders are free, compared to a single dependency that contains the text of all small packages.
- `eight-builders-transfer-speed`: eight commits with eight packages each arrive at the same time. It shows the time until eight builders have built all packages and sent them to the server, with and without 64 MiB of random text per package.
- `far-builder-network-delay-benchmark`: a commit with 16 tiny packages that depend on each other and a commit with 64 tiny independent packages. It shows the time until each commit is built if the network between builder and server has no delay and if every answer takes 100 ms longer.
- `auto-rebalancing`: four builders with 8, 4, 2 and 8 CPU cores get four commits. Two have the same 44 packages and need 512 MiB dependencies that only one builder already has. One ends like the build of a system, with a package that takes 120 seconds, three short packages and a final package that needs all of them. One with 44 other packages arrives 20 seconds later. Build times and output sizes differ and one builder has a network with 50 Mbit/s. It shows the total time compared to the best possible time, how long the builders without the dependencies stay unused, how often a package is built, how much data moves over the slow network and what the final package costs.
- `waiting-packages-memory`: 20,000 packages wait for one running build. It shows how much memory the server uses during this time and with only 20 waiting packages.
- `tool-feature-support`: a table that shows which tool builds packages with which Nix feature

## Topics

The overview page shows one number per topic and tool: how many times worse the tool is than the baseline tool of `topics.nix`, as the geometric mean over the tests of the topic. [How nix-perf Measures](../../docs/how-it-measures.md#summary-by-topic) describes the method. `topics.nix` names the baseline tool and lists the topics, and each test names its topic and the one metric that counts in its `default.nix`.

| Topic | Tests | Metric of each test |
| --- | --- | --- |
| Overhead per build | `dispatch-speed-chain`, `dispatch-speed-chain-300`, `dispatch-speed-wide`, `dispatch-speed-many`, `dispatch-speed-many-quick`, `dispatch-mirror`, `dispatch-mirror-8`, `dispatch-mirror-1` | `milliseconds_per_build` |
| | `dispatch-speed-many-dependencies` | `milliseconds_per_build_1000_dependencies` |
| | `dispatch-speed-large-text` | `milliseconds_per_build_large_text` |
| Result transfer speed | `build-result-transfer-speed` | `build_result_transfer_mebibytes_per_second` |
| Moving build results | `eight-builders-transfer-speed` | `eight_commits_with_files_seconds` |
| | `shared-large-dependency` | `eight_packages_large_dependency_seconds` |
| | `shared-small-dependencies` | `eight_packages_many_dependencies_seconds` |
| | `far-builder-network-delay-benchmark` | `dependent_packages_100ms_delay_seconds` |
| Using the cache | `remote-binary-cache-speed` | `additional_ms_per_remote_cache_dependency` |
| | `binary-cache-miss-cost` | `five_caches_requests_per_dependency` |
| Memory of the server | `remote-build-memory-benchmark` | `peak_remote_build_memory_increase_mib` |
| | `waiting-packages-memory` | `server_memory_mib_with_20000_waiting_packages` |
| Scheduling quality | `large-update-prs-small-commits-build-time` | `commit_build_span_over_best_time` |

- "Overhead per build" uses the time without the evaluation. The quick variants of a test count like the test itself, so the chain, the 32 flakes and the mirrored graphs each count more than once.
- "Result transfer speed" stands alone. Its value comes from the difference to a build that deletes its files, which leaves the evaluation out. The times of "Moving build results" start with the commit and include the evaluation.
- "Using the cache" counts the requests in `binary-cache-miss-cost`. The times of that test include the whole evaluation, while `remote-binary-cache-speed` reports only the additional time per dependency.
- `many-log-lines-build-benchmark`, `unchanged-package-check-speed`, `first-build-during-evaluation` and `tool-feature-support` have no topic.

The `dispatch-speed` tests evaluate every flake first. All 16 builders are connected by then, but can't start builds. The time starts with their release and ends with the completion of the last package. For grey-havens it includes the start of the Slurm job on the resumed builder, the walk of the graph over `ssh-ng` and the copy of the finished closure back to the server. For Nix it includes the loading of the dependency graph.

One result is this time divided by the number of packages, in milliseconds per build. The other one also includes the evaluation. Packages shared across multiple flakes count once.

`dispatch-speed-many-dependencies` and `dispatch-speed-large-text` are different: they use one builder and measure the time between the starts of two builds with `build_start_interval_steps.py`.

The server never builds packages itself, so the builders also build the packages that an evaluation needs. Only `tool-feature-support` allows builds on the server, for features that don't work without them. The table shows these with a yellow check mark.

Every builder can build 32 packages at the same time with 2 CPU cores, which makes 512 on all builders. Gradient uses its scheduling policy `round-robin` for this, because its default policy also limits the builds to the free CPU cores. Its worker opens at most 64 connections to Nix on a builder. The default of 304 for 32 packages can need more memory than a builder has. `large-update-prs-small-commits-build-time`, `auto-rebalancing`, `shared-large-dependency`, `shared-small-dependencies`, `eight-builders-transfer-speed` and `first-build-during-evaluation` are exceptions: each of their builders can build one package per CPU core at the same time and Gradient uses its default policy.

Every tool asks a remote binary cache for each package before it builds it. `simulated_remote_cache.nix` runs this cache with nginx on the client. It only has packages in the tests `remote-binary-cache-speed` and `binary-cache-miss-cost` and answers 404 for all others. `binary-cache-miss-cost` adds 4 caches without packages. An answer comes after 60 milliseconds on average and after 1 second for 1% of the packages. It uses HTTPS and HTTP/2, like cache.nixos.org. The tools send different numbers of requests at the same time and the benchmark keeps their defaults.

The `dispatch-speed` tests use a server with 4 CPU cores and 16 builders with 2 CPU cores each. The `dispatch-mirror` tests use the same machines and also report the total time in seconds. The tests assume 2 hours per measurement for `dispatch-speed-chain`, 8 hours for `dispatch-speed-wide` and 3 hours for `dispatch-speed-many`. These figures are estimates. Only `dispatch-speed-chain-300` has been measured: `--size single` with all tools took 12 minutes. Hydra needs at least 1.4 hours for the chain. It waits at least 0.5 seconds between two rounds of starting builds and each round can start only one package of the chain.

The `dispatch-speed` tests use `test_steps.py` and set the graph size. The packages come from `nix/lib/dependency_graph.nix`. The `dispatch-mirror` tests use `mirror_steps.py`. Their graphs are the files in `nix/lib/mirror_graphs`, which `write_mirror_graph.py` in that folder writes from the packages of `nix/lib/mirror_packages.nix`. Write them again after an update of nixpkgs.
