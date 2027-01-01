# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  configurationCount ? 32,
  ...
}:
let
  moduleCount = 250;
  groupCount = 20;
  machine = import ../../evaluator_machine.nix;
  cores = toString machine.cpuCores;
in
{
  name = "Parallel Evaluation Speed Test";
  description = "Evaluate ${toString configurationCount} independent configurations with ${toString moduleCount} modules each, first as one job per configuration and then as one large job with all of them. Each evaluation runs with ${cores} CPU cores and with 1.";
  steps = [
    ../../evaluator_test_steps.py
    ./core_count_timing_steps.py
  ];
  flake = lib-perf.writeConfigJobsFlakeRepo {
    inherit
      pkgs
      configurationCount
      moduleCount
      groupCount
      ;
  };
  repositoryNames = [
    "all-configs-one-job"
    "one-job-per-config"
  ];
  machines.client = machine;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "several-evaluations";
    metric = "independent_jobs_eval_seconds_8_cores";
    includesEvaluation = true;
  };
  metrics = {
    independent_jobs_eval_seconds_8_cores.relevanceDescription = "CI systems often evaluate many jobs of one commit, for example one per package or machine. Builds can start only after this time.";
    large_job_eval_seconds_8_cores.relevanceDescription = "A single large job, for example the configuration of a whole system, delays every build that depends on it. This is the time that a developer waits for its evaluation.";
    independent_jobs_speedup_8_vs_1 = {
      unit = "× speedup";
      better = "higher";
      relevanceDescription = "Shows whether a larger machine helps when a commit has many jobs. ${cores} is ideal, 1 means that the additional CPU cores do nothing.";
    };
    large_job_speedup_8_vs_1 = {
      unit = "× speedup";
      better = "higher";
      relevanceDescription = "Shows whether a larger machine helps when the work is in a single job. ${cores} is ideal, 1 means that the additional CPU cores do nothing.";
    };
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 20;
  knownLimits = [
    "A high speedup doesn't mean that a tool is fast. A slow tool can use all CPU cores well and still need more time than a fast tool with one core. Compare the times first."
    "For the evaluation with 1 CPU core, Linux turns off the other cores of the virtual machine. Tools with a worker option get one worker for each active CPU core. The Gradient worker keeps running with its settings for ${cores} CPU cores."
    "Many processors run at a higher clock speed while only one core is busy. This lowers the speedup of all tools."
    "Both flakes evaluate the same configurations. They use `lib.evalModules` from nixpkgs with ${toString (4 * groupCount)} synthetic options per module and share nothing except the library. Real jobs often share dependencies and parallel workers can then repeat work. The Shared Dependency test measures that."
    "Every job writes only one .drv file. The test therefore doesn't show whether a tool writes .drv files in parallel and it has no evaluations with partly known .drv files."
    "The large job needs more than 4 GiB of memory, which is the default limit of one `nix-eval-jobs` worker. The test therefore gives all workers together 32 GiB, also when there is only one."
    "The time includes the start of the program and the loading of the flake. These parts run on one core and lower the speedup of fast tools more."
    "Every measurement evaluates 3 commits per flake and number of CPU cores and takes the median. Every commit changes the text in most options, so no evaluation cache helps."
    "`nix` evaluates with one thread. `nix-eval-jobs`, `evix` and Gradient distribute whole jobs over worker processes. `iets` and `fix` can also split the work of one job. For the flake with one job, `iets` runs `iets build --no-build`, because `iets eval-jobs` evaluates a single job on one core. For `iets`, the test checks only the saved .drv files and not the paths that the command prints."
  ];
}
