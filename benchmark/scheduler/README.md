# Schedulers

A comparison of how fast CI systems for Nix schedule builds.

## Tools

- `nix`: No CI system. Builds from `nix build` go from the server to the builders over SSH.
- `hydra` and `gradient`: CI systems with a web server, a database and builders. The Hydra builders get all dependencies from the server and don't ask the remote binary cache (`useSubstitutes = false`, the default is `true`).
- `grey-havens`: Slurm with the `nsh` store plugin of grey-havens ([nix-scheduler-hook](https://codeberg.org/lisanna/nix-scheduler-hook), branch `dev-saronic`, with the Nix fork it is built against). The server runs `slurmctld` and `slurmrestd`, every builder runs `slurmd` and its own Nix daemon. One `nix build --store nsh://` per flake submits one Slurm job that reserves a builder; a flake with several jobs gets one derivation that depends on all of them, so there is still one job. The plugin then walks the graph on the server and builds it on that builder over `ssh-ng`, up to 32 packages at a time like the other tools, or one per CPU core if that is more. In `dispatch-mirror`, the other tools build one package at a time per builder. grey-havens can build up to 12 at a time. The builder also asks the remote binary cache. The build commands use `--log-format raw`. An internal error in the progress display of this Nix fork stopped 1 of 32 parallel builds in 1 of 2 trial runs. Slurm pauses the builders before the evaluation and resumes them when the time starts.
- `nix-grpc-store`: a build farm for the `nix build` command ([nix-grpc-store](https://github.com/Mic92/nix-grpc-store)). The server runs its scheduler, the Envoy load balancer and a niks3 binary cache with Garage storage. Every builder uploads each result to niks3 before the build counts as finished. The other builders and the clients download it from there, through the read proxy of niks3. The build commands use `--no-print-missing`. Without this option, Nix sorts the list of planned builds before the start, and a builder asks the binary caches for every .drv file one by one. This delayed the start of 5,000 packages by 15 minutes in one trial. A build command requests up to twice as many builds as there are build slots, so the scheduler always has the next one ready. The connections use no TLS, because all machines share one private network.
- `tribuchet`: a build farm for the `nix build` command ([tribuchet](https://github.com/Mic92/tribuchet)). It uses the experimental Nix feature `external-builders`. For every build, Nix on the server starts a small program that passes the build to the tribuchet hub on the server. A tribuchet worker on a builder builds the package and the result comes back into the Nix store of the server. The connections use TLS certificates. `max-jobs` on the server is twice the number of packages that all builders can build at the same time, as tribuchet recommends, so the next build is always ready. The benchmark doesn't use its default upper limit of 256, because some builders would get no work. By default, the server builds a package itself if no builder is connected. The benchmark turns this off. The server uses Nix 2.35 with the tribuchet patch for `recursive-nix`, because the patch doesn't fit Nix 2.36.

Gradient comes from its `main` branch. `flake.lock` pins the commit and the report shows it. `nix flake update gradient` switches to the newest commit.

## Tests

- `dispatch-speed-chain`: 10,000 packages that complete instantly, each depending on the previous one
- `dispatch-speed-chain-300`: the same chain with 300 packages, for a quick comparison in about 15 minutes with `--size single`
- `dispatch-speed-wide`: 500,000 packages that complete instantly, with 5000 layers of 100 packages each
- `dispatch-speed-many`: 32 flakes at the same time, each with 10,000 packages that complete instantly. Every flake shares half of its packages with the others. Hydra gets one jobset per flake, Gradient one evaluation per flake and Nix one `nix build` for all flakes.
- `dispatch-mirror`: 32 large real packages (the Linux kernel, Firefox, GHC, LLVM, GCC, Rust and more, see `nix/lib/mirror_packages.nix`) with a fresh salt, so every one of them compiles for real. The build inputs are in the store of the virtual machines before the start.
- `dispatch-mirror-8` and `dispatch-mirror-1`: the first 8 packages of that list, and the Linux kernel alone
- `dispatch-speed-many-quick`: the same 32 flakes with 600 packages each, for a quick comparison with `--size single`
- `many-log-lines-build-benchmark`: 8 packages that print 400,000 log lines each, compared to the same packages without output. It uses a server with 4 CPU cores and 8 builders.
- `build-result-transfer-speed`: one package with 1 GiB of random text, as one file and as 8,192 files, compared to builds that delete the files. It shows how fast a result gets from the builder to the server.
- `dispatch-speed-many-dependencies`: packages with 1,000 or 5,000 dependencies that the builder already has. It shows the additional time per build compared to packages without dependencies.
- `unchanged-package-check-speed`: a commit that changes 1 of 5,001 packages. It shows the time per unchanged package, compared to a flake with 501 packages.
- `remote-build-memory-benchmark`: 640 packages that wait for 20 seconds each, 32 at the same time. It shows how much additional memory the server needs during these builds.
- `remote-binary-cache-speed`: a package with 200 or 2,200 dependencies that a remote binary cache offers. It shows the additional time and the number of requests per dependency.
- `failed-commit-report-speed`: one package fails while 5,000 packages that depend on it wait in the queue. It shows the time until the scheduler reports the commit as failed.
- `small-commit-queue-wait`: a commit with one small package arrives while two commits with 480 packages each fill the queue. It shows the time until the small package is built, compared to the same commit without a queue.
- `cancelled-build-stop-speed`: two commits with 2,000 packages each are in the queue and use all build slots. Then both are cancelled at the same time. It shows the time until their last build has stopped on the builders and how long cancelled builds still ran in total.
- `server-restart-build-loss`: the server restarts while 16 packages build on two builders that keep running. It shows the time until all packages are finished and the used builder time as a share of the time that the packages need.
- `same-package-builds`: four commits that need the same 32 packages at the same time. It shows how often each package is built and the time until all commits are built.
- `builder-memory-core-fit`: packages that need a lot of memory or CPU time, on three builders with different numbers of CPU cores and different amounts of memory. A table shows which builder each scheduler chooses and what it does after a build ran out of memory.
- `tool-feature-support`: a table that shows which tool builds packages with which Nix feature

The `dispatch-speed` tests evaluate every flake first. All 16 builders are connected by then, but can't start builds. The time starts with their release and ends with the completion of the last package. For grey-havens it includes the start of the Slurm job on the resumed builder, the walk of the graph over `ssh-ng` and the copy of the finished closure back to the server. For Nix it includes the loading of the dependency graph.

One result is this time divided by the number of packages, in milliseconds per build. The other one also includes the evaluation. Packages shared across multiple flakes count once.

The server never builds packages itself, so the builders also build the packages that an evaluation needs. Only `tool-feature-support` allows builds on the server, for features that don't work without them. The table shows these with a yellow check mark.

Every builder can build 32 packages at the same time with 2 CPU cores, which makes 512 on all builders. Gradient uses its scheduling policy `round-robin` for this, because its default policy also limits the builds to the free CPU cores. Its worker opens at most 64 connections to Nix on a builder. The default of 304 for 32 packages can need more memory than a builder has. `builder-memory-core-fit`, `small-commit-queue-wait`, `cancelled-build-stop-speed`, `server-restart-build-loss` and `same-package-builds` are exceptions: each of their builders can build one package per CPU core at the same time and Gradient uses its default policy.

Every tool asks a remote binary cache for each package before it builds it. `simulated_remote_cache.nix` runs this cache with nginx on the client. It only has packages in the test `remote-binary-cache-speed` and answers 404 for all others. An answer comes after 60 milliseconds on average and after 1 second for 1% of the packages. It uses HTTPS and HTTP/2, like cache.nixos.org. The tools send different numbers of requests at the same time and the benchmark keeps their defaults.

The `dispatch-speed` tests use a server with 4 CPU cores and 16 builders with 2 CPU cores each. The `dispatch-mirror` tests use a server and 4 builders with 12 CPU cores and 24 GiB of memory each and report the total time in seconds. One measurement needs about 115 GiB of memory. The tests assume 2 hours per measurement for `dispatch-speed-chain`, 8 hours for `dispatch-speed-wide` and 3 hours for `dispatch-speed-many`. These figures are estimates. Only `dispatch-speed-chain-300` has been measured: `--size single` with all tools took 12 minutes. Hydra needs at least 1.4 hours for the chain. It waits at least 0.5 seconds between two rounds of starting builds and each round can start only one package of the chain.

The `dispatch-speed` tests use `test_steps.py` and set the graph size. The packages come from `nix/lib/dependency_graph.nix`. The `dispatch-mirror` tests use `mirror_steps.py`. Their packages come from `nix/lib/mirror_packages.nix`.
