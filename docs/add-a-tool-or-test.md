# Add a Tool or a Test

Benchmark types are folders inside `benchmark/`, such as `benchmark/scheduler/`. Every tool and every test has its own folder there. The flake finds new folders automatically and creates one command per pair: `nix run .#<type>-<tool>-<test>`. The command `nix run .#<type>-all-<test>` compares all tools. Add new files to git (`git add`). Otherwise Nix won't see them.

## Tool

`tools/<tool>/default.nix` sets 3 options.

- `version`: shown in the report
- `machines.<name>`: NixOS settings that install the tool on the test machines
- `actions`: Python file with the functions that control the tool

Tools of the same type define the same functions, so a single test works with all of them. Each scheduler defines these functions.

- `wait_for_ci_and_builder()`: return as soon as the CI system accepts work and knows the flake
- `queue_all_builds()`: evaluate the `hydraJobs` of every flake while no builder can start a build. Return as soon as the builds only wait for a builder.
- `build_evaluated_flakes()`: let all builders start at the same time, then return after completion of all builds
- `count_successful_builds()`: count of successful builds in the last evaluation of every flake

Each binary cache defines these functions.

- `wait_until_cache_accepts_uploads()`: return as soon as the cache accepts uploads
- `publish_store_path(store_path)`: upload the package with all its dependencies from the machine `server`. Return as soon as clients can download it.
- `restart_cache_and_database()`: restart the cache software and its database to clear anything that the upload left in memory
- `get_binary_cache_url()`: address that Nix clients use as `substituters`
- `nix_signing_public_key()`: key that Nix clients use to check the signatures of the packages

Tools with a PostgreSQL database import `nix/machines/postgres_vm_settings.nix`, so they all get the same settings.

See `benchmark/scheduler/tools/hydra/` for a complete example.

## Test

`tests/<test>/default.nix` describes the test. All options with default values are in `nix/lib/test_options.nix`. The important ones are below.

- `name` and `description`: heading and text of the test on the website
- `machines.<name>`: number of virtual machines, CPU cores, memory, disk, NixOS configuration. Same for every tool. The machine `client` always exists.
- `build`: the package for the test to build. The command `nix build .#<test>` can build this package directly without starting a benchmark.
- `flake`: Folder with `flake.nix` inside. The client serves it as a git repository. `FLAKE_URLS` contains the address of each repository. The file `benchmark.json` next to `flake.nix` contains the selected input and the system.
- `repositoryCount`: number of these git repositories, 1 by default. Tools build all of them at the same time. The names are in `REPOSITORY_NAMES` in Python and `repositoryNames` in NixOS settings.
- `possibleInputs`: List of inputs. A random value selects the inputs for the run.
- `expectedMeasurementMinutes`: Typical duration of one measurement, 1 by default. AWS runs require a `--max-runtime` that covers all measurements.
- `metrics.<name>`: Unit, the better direction (lower or higher) and the smallest difference of interest
- `knownLimits`: What the results don't show
- `steps`: Python file with 3 functions

Each function receives the selected input as an argument. They run in this order, each measurement in new virtual machines.

- `prepare`: everything that must not be measured, for example waiting for a service
- `measure`: save all metrics. Use `with save_elapsed_seconds("seconds"):`
- `check`: fail when the tool did no real work

The website shows every test folder automatically. The graphs appear after the first published results.

## Functions for Both Files

- Every machine is a Python variable with that name (example: `client.succeed("command")`). All methods appear in the NixOS manual.
- `save_elapsed_seconds(metric)`: time the `with` block
- `save_metric_value(metric, value)`: store any other numeric value
- `running_vms_for_machine_name(name)`: all virtual machines of one entry in `machines`, for example all builders
- `wait_for_condition(function)`: repeat a function until the return value is true
- `call_api_from_vm(url, method, body, headers)`: send a JSON request from the client

Both Python files go through a Nix check during the command build. Missing functions and wrong types show up before the machines boot.

## Try It

- `nix run .#scheduler-hydra-build-chain -- --size single`: one measurement of the tool and one of its duplicate
- `nix run .#scheduler-hydra-build-chain -- --interactive hydra`: start the machines and open a Python shell with all functions
- `nix run .#scheduler-all-build-chain -- --parallel 6`: faster on larger computers, with lower accuracy
- `nix flake check`: run all examples and check them

Results and the report `index.html` live in `local-results/`. Find the machine output in folder `logs/`.
