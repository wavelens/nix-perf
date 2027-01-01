# Evaluators

A comparison of programs that evaluate Nix code.

## Tools

- `nix`: `nix path-info --derivation`, because `nix eval` doesn't use the evaluation cache. Tests that don't measure the cache use `nix eval` for many jobs, because it needs less time per job.
- `nix-eval-jobs`: Nix with many parallel workers. All `nix-eval-jobs` workers share 32 GiB of memory. With 8 workers this is the default of 4 GiB for each one.
- `gradient`: a Gradient server with one worker. The tasks only evaluate and don't build. The worker has the sizes that the Gradient guide [Tune Evaluation Speed](https://github.com/wavelens/gradient/blob/main/docs/src/guides/tune-evaluations.md) recommends for 8 CPU cores and 32 GB of memory. It restarts evaluation processes above 2 GiB. The default of `nix-eval-jobs`, `iets` and `evix` is 4 GiB.
- `iets`: `iets build --no-build`, because `iets eval-jobs` doesn't use the evaluation cache. Tests that don't measure the cache use `iets eval-jobs` for many jobs. It never falls back to Nix.
- `evix`: `evix eval` with its daemon. The option `--replay` repeats an earlier result without a check for changes. That is safe because the address of the flake contains the commit.
- `fix`: `fix instantiate` for one job. `fix instantiate` accepts only derivations, so for all jobs it is `fix eval --json --read-write-mode` of the `drvPath` of each job, which writes the .drv files like `nix eval`. Its own evaluator runs in one process with one thread for each CPU core. It has no evaluation cache across runs for commands that write .drv files.

Every command line tool gets the address of the flake with its commit, for example `git+file:///srv/git/flake1?rev=<commit>`. With a plain folder path, tools also search every file for uncommitted changes. Tools with a worker option get one worker for each CPU core. They all write .drv files through the Nix daemon and the command line tools run as a normal user. `flake.lock` pins the versions and the report shows them.

## Tests

- `derivation-graph-write-speed`: one package with 10,000 new dependencies
- `ifd-import-speed`: one package that imports 500 files from other builds, 50 of them one after another
- `shared-dependency-evaluation-speed`: 20,000 jobs that share 20,000 dependencies, and 20,000 jobs with one dependency of their own each. The difference shows how much work parallel workers repeat.
- `git-repo-copy-speed`: a flake in a Git repository with 50,000 files, compared to the same flake in a repository with 2 files. It shows how fast a tool copies a repository into the Nix store.
- `commit-history-eval-time`: a small flake in a Git repository with 1,000,000 commits, compared to the same flake in a repository with a few commits. It shows how much time a long history costs for every new commit.
- `filtered-source-copy-speed`: 200 packages that select 10,000 files of their repository with a filter function, compared to the same packages without source files. It shows how fast a tool filters source files and copies them into the Nix store.
- `import-file-count-speed`: the code of 24,576 generated packages in 8 large files or in one small file per package, compared to the same flake without imports. It shows how long a tool needs to read the files after a commit that changes all of them or only one.
- `large-package-text-evaluation-speed`: 200 packages with 1 MiB of text in each .drv file, compared to the same packages with 1 KiB. It shows how long a tool needs to hash and write large texts.
- `many-dependency-package-evaluation-speed`: 200 packages that each depend on the same 1,000 small packages, compared to the same packages with one dependency each. It shows how long a tool needs to collect dependencies and to write them.
- `caught-error-evaluation-speed`: 100 packages that each run 1,000 checks, where every check stops with an error that the flake catches, compared to the same checks without errors. It shows how much time an error costs.
- `lock-file-parsing-speed`: 20 lock files with 1,000 packages each in the TOML format of `Cargo.lock`, compared to the same flake without parsing. It shows how long a tool needs to parse the files after a commit that changes all of them or only one.
- `requirements-line-regex-speed`: 100 packages that each read a file with 5,000 lines through regular expressions, compared to the same files with `builtins.split` only and without regular expressions. It shows how long a tool needs for `builtins.split` and `builtins.match`.
- `flake-input-eval-time`: a flake with 100 inputs that its package reads, one with 100 unused inputs and one without inputs. It shows how long the first evaluation with new inputs takes, how long an update of half of the inputs takes and whether inputs slow down later evaluations.
- `many-downloaded-inputs-eval-time`: a flake with 20 inputs, evaluated before and after the machine downloads 700 inputs of other flakes. It shows whether a tool becomes slower with the number of inputs that it has ever downloaded.
- `flake-evaluation-memory`: 50,000 jobs with 20 environment variables and 5 dependencies each. It shows the highest memory use and its growth with every additional job.
- `module-option-eval-speed`: 1,000 modules with 80 options each, compared to 1,000 modules with 4 options each. It shows how fast a tool evaluates the module system of NixOS.
- `parallel-eval-speed`: 32 independent configurations, as one job each and as one large job, with 8 CPU cores and with 1. It shows how much faster more CPU cores make an evaluation.
- `simultaneous-evaluation-speed`: 8 flakes with 1,000 packages each, all evaluated at once and one after another. It shows how fast several evaluations read and write .drv files in the same Nix store.
- `repeated-nixpkgs-import-speed`: 240 jobs that each import nixpkgs with their own overlay, compared to 40 such jobs. It shows the additional time for every further import.
- `monorepo-flake-evaluation-speed`: 1,000 packages from a Git repository with all files of nixpkgs. It shows how long a tool needs to load and evaluate a large repository.
- `real-package-evaluation-speed`: 32 large packages such as Linux, Firefox and GHC. nixpkgs is an input of the flake.
- `tool-feature-support`: a table that shows which tool supports which Nix feature

`caught-error-evaluation-speed`, `derivation-graph-write-speed`, `ifd-import-speed`, `large-package-text-evaluation-speed`, `many-dependency-package-evaluation-speed`, `shared-dependency-evaluation-speed`, `simultaneous-evaluation-speed`, `monorepo-flake-evaluation-speed`, `requirements-line-regex-speed` and `real-package-evaluation-speed` measure four states: no .drv files known, some known after a commit, all known after a commit and the same commit again. Before that, each tool evaluates a different flake or commit once, so the first start of the program doesn't count.

Most tests repeat their evaluations, use the median and wait until the machine is idle before every timed evaluation. There are these exceptions:

- `commit-history-eval-time`, `monorepo-flake-evaluation-speed` and `real-package-evaluation-speed` run the first evaluation only once per measurement.
- `git-repo-copy-speed` and `flake-evaluation-memory` run every evaluation only once per measurement.
- `tool-feature-support` doesn't wait for an idle machine.

All graphs work at any size. The arguments at the top of each `default.nix` set it. Only the list of large packages in `real-package-evaluation-speed` ends at 32.

The features are small flakes in `nix/lib/single_feature_flake/`. A new file there and a new line in `feature_labels.nix` add a row to the tables of the evaluators and schedulers. For a row in only one table, the line belongs in the `default.nix` of that test.

All tests use one machine with 8 CPU cores and 48 GiB of memory. `flake-input-eval-time` and `many-downloaded-inputs-eval-time` have a second machine that offers the inputs over HTTP.

## Topics

The overview page shows one number per topic and tool: how many times worse the tool is than the baseline tool of `topics.nix`, as the geometric mean over the tests of the topic. [How nix-perf Measures](../../docs/how-it-measures.md#summary-by-topic) describes the method. `topics.nix` names the baseline tool and lists the topics, and each test names its topic and the one metric that counts in its `default.nix`.

| Topic | Tests | Metric of each test |
| --- | --- | --- |
| Evaluating Nix code | `module-option-eval-speed` | `elapsed_us_per_option` |
| | `repeated-nixpkgs-import-speed` | `additional_elapsed_ms_per_import` |
| | `caught-error-evaluation-speed` | `with_errors_first_eval_seconds` |
| | `requirements-line-regex-speed` | `with_regex_first_eval_seconds` |
| | `lock-file-parsing-speed` | `parsed_lock_files_all_changed_seconds` |
| | `import-file-count-speed` | `small_files_import_all_changed_seconds` |
| | `real-package-evaluation-speed` | `first_eval_seconds` |
| Writing the build graph | `derivation-graph-write-speed`, `ifd-import-speed` | `first_eval_ms_per_derivation` |
| | `shared-dependency-evaluation-speed` | `ms_per_derivation_shared_dependencies` |
| | `many-dependency-package-evaluation-speed` | `many_dependencies_first_eval_seconds` |
| | `large-package-text-evaluation-speed` | `large_text_first_eval_seconds` |
| Repositories and flake inputs | `git-repo-copy-speed` | `first_eval_us_per_file` |
| | `filtered-source-copy-speed` | `first_eval_with_source_files_seconds` |
| | `monorepo-flake-evaluation-speed` | `first_eval_seconds` |
| | `commit-history-eval-time` | `long_history_new_commit_seconds` |
| | `flake-input-eval-time` | `used_inputs_first_eval_seconds` |
| | `many-downloaded-inputs-eval-time` | `new_inputs_eval_after_other_downloads_seconds` |
| Several evaluations at once | `parallel-eval-speed` | `independent_jobs_eval_seconds_8_cores` |
| | `simultaneous-evaluation-speed` | `first_eval_seconds_at_once` |
| Memory of the evaluation | `flake-evaluation-memory` | `peak_eval_memory_increase_mib` |

- This grouping is a first proposal. Every test counts with its first evaluation or with the evaluation after a change to all files, so evaluations of known packages don't count.
- All times are evaluations, so the tests state that their metric includes the evaluation. Only the memory does not.
- `tool-feature-support` has no topic.
