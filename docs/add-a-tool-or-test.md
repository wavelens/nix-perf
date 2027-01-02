# Add a Tool or a Test

Benchmark types are folders inside `benchmark/`, such as `benchmark/scheduler/`. Every tool and every test has its own folder there. The flake finds new folders automatically and creates one command per pair: `nix run .#<type>-<tool>-<test>`. The command `nix run .#<type>-all-<test>` compares all tools. Add new files to git (`git add`). Otherwise Nix won't see them.

## Tool

`tools/<tool>/default.nix` sets 3 options.

- `version`: shown in the report
- `machines.<name>`: NixOS settings that install the tool on the test machines
- `actions`: Python file, or a list of Python files, with the functions that control the tool

Tools of the same type define the same functions, so a single test works with all of them. Each scheduler defines these constants and functions.

- `PACKAGE_STORE_MACHINE_KIND`: `"builder"` if the Nix store of the builders contains the finished packages, `"server"` if only the store of the server contains them
- `wait_for_ci_and_builder()`: return as soon as the CI system accepts work and knows the flake
- `set_builder_builds_enabled(enabled)`: let the connected builders start builds, or stop them from doing so. Tools without a build queue do nothing here.
- `queue_all_builds()`: evaluate the `hydraJobs` of every flake. Return as soon as the builds only wait for a builder.
- `build_evaluated_flakes()`: let all builders start at the same time, then return after completion of all builds
- `count_successful_builds()`: count of successful builds in the last evaluation of every flake
- `evaluate_and_build_flake(repository_name, timeout_seconds)`: evaluate one flake and build all of its `hydraJobs` while all builders run. Raise `ToolFailure` with the reason if this fails.
- `start_flake_build(repository_name)`: start the evaluation of a new flake and the builds of all its `hydraJobs`, then return without waiting for them
- `wait_until_commits_are_queued(repository_names)`: return when the tool has added all packages from `start_flake_build` to its queue
- `wait_until_commits_succeed(repository_names)`: return when all builds of these repositories from `start_flake_build` or `queue_all_builds` have succeeded and fail if one of them failed
- `enable_local_builds_and_wait_for_ci()`: switch the server to its NixOS specialisation `server-builds-packages`, which allows builds on the server. Return as soon as the CI system accepts work again.
- `build_log_command(derivation)`: the shell command that prints the complete log of a finished build. It runs on the server after `evaluate_and_build_flake` and gets the path of the `.drv` file.
- `check_packages_listed(store_paths)`: fail if the server doesn't list all of these finished packages yet. It runs right after the time measurement of a build and reads no package content.
- `verify_delivered_package(store_path)`: read the complete package from the server and fail if its content is wrong or missing

The server must not build packages itself. Tools import `noServerBuilds` from `build_machines.nix` there and use `simulated_remote_cache.nix` as their only remote binary cache.

Each binary cache defines these functions.

- `wait_until_cache_accepts_uploads()`: return as soon as the cache accepts uploads
- `get_upload_command()`: shell command that uploads packages with all their dependencies. The tests add the store paths at the end and run it on `server` or `client`. It ends as soon as clients can download the packages.
- `restart_cache_and_database()`: restart the cache software and its database to clear anything that the upload left in memory
- `get_binary_cache_url()`: address that Nix clients use as `substituters`
- `nix_signing_public_key()`: key that Nix clients use to check the signatures of the packages
- `configure_cache_retention()`: prepare the cache so that a cleanup deletes packages older than 14 days
- `delete_unused_cache_packages(used_packages)`: run the cleanup, keep the packages in the list and wait for the end
- `upload_with_build_data(output, derivation)`: upload a package with everything else the tool can upload, such as the build log and the file list
- `protect_package_from_deletion(store_path)`: make the cleanup keep this package forever

If a feature of `tool-feature-support-benchmark` needs another setting, add it to the server as a NixOS specialisation with the name of the feature. Describe the setting in `/etc/feature-setting`.

Each evaluator defines these functions.

- `wait_until_service_ready()`: return as soon as the background service of the tool accepts work. Tools without a service do nothing here.
- `evaluate_flake(repository_name, timeout_seconds)`: evaluate the `hydraJobs` of one flake and write all .drv files. Raise `ToolFailure` with the reason if this fails. `evaluate_flake_as_user(command, timeout_seconds)` does this for a command and also finds errors in its JSON output.
- `evaluate_all_flake_jobs(repository_name, timeout_seconds)`: evaluate every job in the `hydraJobs` of one flake with all workers and write all .drv files. Raise `ToolFailure` with the reason if this fails.
- `evaluate_all_flake_jobs_cached(repository_name, timeout_seconds)`: the same with the evaluation cache of the tool, if it has one. The file `job_attributes_file_path(repository_name)` contains the attribute of every job. Put `get_flake_address(repository_name)` in front of it to get the address.
- `last_reported_drv_store_paths_command(repository_name)`: shell command that prints the paths of the .drv files that the tool reported for the last evaluation with any of these functions. Return `None` if the command of the tool doesn't print them.

Tools with a PostgreSQL database import `nix/machines/postgres_vm_settings.nix`, so they all get the same settings.

See `benchmark/scheduler/tools/hydra/` for a complete example.

## Test

All new tests measure speed, memory, storage, or network usage for work that users do every day. The results depend on the architecture of the tool. Don't add tests for error handling (full disk, crashes, restart cases, offline servers) or for items that a tool can fix in a few commits. Submit an issue for that tool instead.

`tests/<test>/default.nix` describes the test. All options with default values are in `nix/lib/test_options.nix`. The important ones are below.

- `name` and `description`: heading of the test on the website and the text below "Testing setup"
- `machines.<name>`: number of virtual machines, CPU cores, memory, disk, NixOS configuration. Same for every tool. The machine `client` always exists. With multiple clients, `client` is the first one in Python.
- `build`: the package for the test to build. The command `nix build .#<test>` can build this package directly without starting a benchmark.
- `flake`: Folder with `flake.nix` inside. The client serves it as a git repository. `FLAKE_URLS` contains the address of each repository. The file `benchmark.json` next to `flake.nix` contains the selected input and the system.
- `repositoryNames`: names of these git repositories, `[ "flake1" ]` by default. The names are in `REPOSITORY_NAMES` in Python and `repositoryNames` in NixOS settings.
- `maxBuildsPerBuilder`: Number of packages that every builder can build at the same time, 32 by default. Only schedulers use this. Tools get it as a module argument with the same name.
- `testUseCapacityScheduler`: Whether schedulers use their settings for builders with different CPU cores or memory, `false` by default. If true, Gradient uses its default scheduling policy and every builder can build as many packages at the same time as it has CPU cores. Name the machines `builder1`, `builder2` and so on. They all get the configuration that the tool has for `builder`.
- `testSpreadCommitPackages`: Whether the scheduler has to be able to build the packages of one commit on several builders. grey-havens then starts one Slurm job per package instead of one per commit. Only schedulers use this. The default is `false`.
- `possibleInputs`: List of inputs. A random value selects the inputs for the run.
- `expectedMeasurementMinutes`: Typical duration of one measurement, 1 by default. AWS runs require a `--max-runtime` that covers all measurements.
- `metrics.<name>`: Unit, the better direction (lower or higher) and the smallest difference of interest. `relevanceDescription` says why users of the tool care about this value. The website shows it as "Why it is important".
- `testMode.timeoutSeconds` and `testMode.flake`: time limit and smaller flake for [`--test-mode`](how-it-measures.md#test-mode). By default, the time limit is `timeoutSeconds`, but 900 at most, and the flake is `flake`. A smaller flake needs the same outputs, and the test must save the same metrics with it. A metric that is the difference of two times can become negative if the packages are too small.
- `knownLimits`: What the results don't show
- `topic`: Optional. The `id` of a topic from the list `topics` in `benchmark/<type>/topics.nix`, the one `metric` of the test that counts for it and whether this metric is a time that includes the evaluation (`includesEvaluation`). [Summary by Topic](how-it-measures.md#summary-by-topic) describes what the website does with it.
- `resultVersion`: Version of the measuring method, 1 by default. Increase it when a change to the test changes its values. The website doesn't compare tools that were measured with different versions.
- `features`: Nix features that the test checks, with the text for the table on the website. `featuresRelevanceDescription` says why users care about them. A test needs `metrics`, `features` or both.
- `steps`: Python file, or a list of Python files, with 3 functions

Each function receives the selected input as an argument. They run in this order, each measurement in new virtual machines.

- `prepare`: everything that must not be measured, for example waiting for a service
- `measure`: save all metrics. Use `with save_elapsed_seconds("seconds"):`
- `check`: fail when the tool did no real work

The website shows every test folder automatically. The graphs appear after the first published results.

## Functions for Both Files

- Every machine is a Python variable with that name (example: `client.succeed("command")`). All methods appear in the NixOS manual.
- `save_elapsed_seconds(metric)`: time the `with` block
- `save_metric_value(metric, value)`: store any other numeric value
- `save_feature_support(feature, error, partial_reason)`: store the error text of a feature, or `None` if the tool supports it. The website shows a yellow check mark for features with a `partial_reason`.
- `commit_new_input(repository_name, changed_keys)`: change the input of a flake and commit it, so tools evaluate the flake again
- `run_client_command_with_timeout(command, timeout_seconds)`: run a command of the tool on the client. A failure raises `ToolFailure`.
- `ToolFailure(reason)`: error for a failure of the tool. A feature test shows it as unsupported. All other errors make the measurement fail.
- `running_vms_for_machine_name(name)`: all virtual machines of one entry in `machines`, for example all builders
- `measured_rounds(count)`: how often a test repeats its measured part: `count`, or 1 in the test mode. `TEST_MODE` is true there.
- `wait_for_condition(function)`: repeat a function until the return value is true
- `sync_and_wait_for_vms_idle(vms)`: Flush unsaved files to disk and wait until all VMs go idle. All VMs count as idle when they use less than 500 ms of CPU time over 5 seconds. Some tools always run in the background. All VMs also count as idle after 30 seconds of steady usage below 1,500 ms. Tests that measure CPU time disable this second rule with the parameter `count_steady_cpu_as_idle`.
- `call_api_from_vm(url, method, body, headers)`: send a JSON request from the client

Both Python files go through a Nix check during the command build. Missing functions and wrong types show up before the machines boot.

## Try It

- `nix run .#scheduler-hydra-build-chain -- --size single`: one measurement of the tool and one of its duplicate
- `nix run .#scheduler-all-build-chain -- --test-mode`: one short measurement of every tool and all steps of a run. Nothing stores its values.
- `nix run .#scheduler-hydra-build-chain -- --interactive hydra`: start the machines and open a Python shell with all functions
- `nix run .#scheduler-all-build-chain -- --parallel 6`: faster on larger computers, with lower accuracy
- `nix flake check`: run all examples and check them. The virtual machines need `extra-sandbox-paths = /dev/net` in the settings of the Nix daemon.

Results and the report `index.html` live in `local-results/`. Find the machine output in folder `logs/`.
