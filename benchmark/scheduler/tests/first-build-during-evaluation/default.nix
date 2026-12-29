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
  packageCount = 128;
  secondsPerPackage = 4;
  evalHashCount = 1250;

  mkSlowlyEvaluatedPackage = name: {
    inherit name evalHashCount;
    kind = "sleep";
    seconds = secondsPerPackage;
  };

  packagesByRepo = {
    many-packages = map (number: mkSlowlyEvaluatedPackage "many-${toString number}") (
      lib.range 1 packageCount
    );
    one-package = [ (mkSlowlyEvaluatedPackage "one") ];
  };

  machines = import ../../scheduler_test_machines.nix {
    inherit pkgs coresPerBuilder;
    builderCount = 1;
  };
in
{
  name = "First Build During Evaluation Test";
  description = "A commit has ${toString packageCount} packages and Nix needs about 2 seconds to evaluate each of them. The results show when the first build starts and when all packages are built, compared to a commit with one package.";
  steps = [
    ../../build_attempt_steps.py
    ./first_build_start_steps.py
  ];
  flake = lib-perf.writeResourceUseJobFlakeRepo { inherit pkgs packagesByRepo; };
  repositoryNames = lib.attrNames packagesByRepo;
  testUseCapacityScheduler = true;
  machines = machines // {
    server = machines.server // {
      configuration.imports = [
        machines.server.configuration
        (
          { options, ... }:
          {
            config = lib.optionalAttrs (options.services.hydra ? evaluatorSettings) {
              services.hydra.evaluatorSettings.evaluator_workers = machines.server.cpuCores;
            };
          }
        )
      ];
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    commit_to_first_build_seconds_many_packages.relevanceDescription = "Large repositories need minutes for the evaluation. If a scheduler only starts builds after the whole evaluation, all builders wait for it and developers see the first failed build much later.";
    many_packages_commit_build_seconds.relevanceDescription = "This is the time until the builder has finished all packages, without the report to the developer. It is shorter if the scheduler already builds during the evaluation. The builds alone need at least ${
      toString (packageCount * secondsPerPackage / coresPerBuilder)
    } seconds.";
    commit_to_first_build_seconds_one_package.relevanceDescription = "This is the shortest time until a build can start. If a commit with ${toString packageCount} packages needs about the same time, the scheduler doesn't wait for the evaluation of the other packages.";
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 25;
  knownLimits = [
    "The results also depend on how many CPU cores a tool uses for the evaluation. Gradient uses one process per CPU core of the server by default. Hydra uses only 1 by default, so this test sets its option `evaluator_workers` to ${toString machines.server.cpuCores}. The other tools evaluate with `nix build`, which uses one CPU core."
    "Tools with several evaluation processes have an advantage in this test, because the packages share no part of their evaluation. Gradient and Hydra can evaluate up to ${toString machines.server.cpuCores} packages at the same time. The other tools evaluate one after another."
    "grey-havens uses Determinate Nix, which can evaluate on several CPU cores with its option `eval-cores`. The test keeps the default of 1, because 4 cores didn't make the evaluation of these packages faster."
    "Hydra waits for the evaluation of all packages and then adds all builds to its queue at once. It has no setting to change this."
    "`nix build` always evaluates all packages before it starts the first build. Other programs, such as nix-fast-build, can build with Nix during the evaluation. The benchmark doesn't include them."
    "Nix calculates ${toString evalHashCount} hashes for every package, which needs CPU time but almost no memory. The packages share no part of their evaluation. Packages of nixpkgs share most of their evaluation, so the first one takes much longer than the others."
    "Every package waits for ${toString secondsPerPackage} seconds and uses almost no CPU time. The packages don't depend on each other."
    "Gradient splits the ${toString packageCount} packages into 16 groups of 8. It can only start builds after a whole group is evaluated and at most 5 seconds later. With an evaluation of only a few seconds, its builds start at the end of the evaluation."
    "Every commit changes all packages. The test doesn't measure a commit whose packages are mostly known to the scheduler."
    "The time starts when the test tells the scheduler about the commit. It includes the download of the Git repository. All results are the median of 3 commits."
    "There is only one builder, so grey-havens can use as many build slots for the commit as the other tools."
    "All virtual machines run on the same computer. The results don't include the delays of a real network."
  ];
}
