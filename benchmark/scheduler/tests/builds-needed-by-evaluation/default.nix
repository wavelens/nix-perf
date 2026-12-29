# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  coresPerBuilder = 8;
  jobCount = 16;
  secondsPerNeededPackage = 5;

  mkJobs =
    needAs:
    map (number: {
      name = "job-${toString number}";
      kind = "sleep";
      seconds = 0;
      ${needAs} = [
        {
          name = "needed-by-job-${toString number}";
          kind = "sleep";
          seconds = secondsPerNeededPackage;
        }
      ];
    }) (lib.range 1 jobCount);

  packagesByRepo = {
    only-dependency = mkJobs "dependenciesWithoutJob";
    read-by-evaluation = mkJobs "readByEvaluation";
  };

  machines = import ../../scheduler_test_machines.nix {
    inherit pkgs coresPerBuilder;
    builderCount = 1;
  };
in
{
  name = "Builds During Evaluation Test";
  description = "A commit has ${toString jobCount} jobs. The evaluation of each job reads the result of a package that must be built first (import from derivation). The results show when all packages are built, compared to a commit whose jobs only need the same packages as build dependencies.";
  steps = [
    ../../build_attempt_steps.py
    ../../commit_build_time_steps.py
    ./import_build_steps.py
  ];
  flake = lib-perf.writeResourceUseJobFlakeRepo { inherit pkgs packagesByRepo; };
  repositoryNames = lib.attrNames packagesByRepo;
  testUseCapacityScheduler = true;
  machines = machines // {
    server = machines.server // {
      cpuCores = coresPerBuilder;
      configuration.imports = [
        machines.server.configuration
        ../../hydra_evaluator_workers.nix
      ];
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    commit_build_seconds_read_by_evaluation.relevanceDescription = "Tools like haskell.nix build packages during the evaluation and read them. If a scheduler builds these packages one after another, most builders have nothing to do in this time. One after another, the builds of this test need at least ${
      toString (jobCount * secondsPerNeededPackage)
    } seconds.";
    commit_build_seconds_only_dependency.relevanceDescription = "This is the time for the same packages as normal build dependencies. The builder can build ${toString coresPerBuilder} of them at the same time, so the builds need at least ${
      toString (jobCount * secondsPerNeededPackage / coresPerBuilder)
    } seconds. If both results are about the same, builds during the evaluation cost no additional time.";
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 20;
  knownLimits = [
    "Every job reads one package of its own. If one job reads several packages, Nix usually builds them one after another, because each one can decide what the evaluation needs next."
    "A scheduler can only build several of these packages at the same time if it evaluates several jobs at the same time. Gradient uses one evaluation process per CPU core of the server by default. Hydra uses only 1 by default, so this test sets its option `evaluator_workers` to the number of CPU cores. The server has ${toString coresPerBuilder} CPU cores, so both can evaluate as many jobs at the same time as the builder can build."
    "nix, grey-havens, nix-grpc-store and tribuchet evaluate with `nix build`, which evaluates one job after another."
    "grey-havens starts one Slurm job for each package that the evaluation reads. Each of them waits for Slurm and reserves the whole builder. The packages of the other commit share one Slurm job. Its Determinate Nix can evaluate on several CPU cores with the option `eval-cores`, but these Slurm jobs would still run one after another on the only builder. The test keeps the default of 1."
    "The packages wait and use almost no CPU time. The jobs themselves finish at once."
    "The time starts when the test tells the scheduler about the commit and ends with the last build on the builder. It includes the download of the Git repository, but not the report to the developer. All results are the median of 3 commits."
    "Every commit changes all packages. The test doesn't measure a commit whose packages are already built."
    "The server never builds packages itself. The builder also builds the packages that the evaluation reads and the server then copies their results."
    "There is only one builder, so grey-havens can use as many build slots for normal dependencies as the other tools."
    "All virtual machines run on the same computer. The results don't include the delays of a real network."
  ];
}
