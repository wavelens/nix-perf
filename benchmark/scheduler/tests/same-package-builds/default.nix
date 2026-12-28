# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  builderCount = 4;
  coresPerBuilder = 4;
  commitCount = 4;
  sharedPackageCount = 32;
  secondsPerPackage = 30;
  bestSeconds = sharedPackageCount * secondsPerPackage / (builderCount * coresPerBuilder);

  packagesByRound =
    round:
    let
      sharedPackages = map (number: {
        name = "round${toString round}-shared-${toString number}";
        kind = "sleep";
        seconds = secondsPerPackage;
        isShared = true;
      }) (lib.range 1 sharedPackageCount);
    in
    lib.genAttrs
      (map (commit: "round${toString round}-commit${toString commit}") (lib.range 1 commitCount))
      (
        repositoryName:
        sharedPackages
        ++ [
          {
            name = "${repositoryName}-own-package";
            kind = "sleep";
            seconds = 0;
            dependsOn = map (package: package.name) sharedPackages;
          }
        ]
      );

  packagesByRepo = lib.mergeAttrsList (map packagesByRound (lib.range 1 5));
in
{
  name = "Same Package Build Test";
  description = "${toString commitCount} commits in ${toString commitCount} repositories need the same ${toString sharedPackageCount} new packages at the same time. The results show how often the builders build each of these packages and how long all commits take.";
  steps = [
    ../../running_build_count_steps.py
    ../../build_attempt_steps.py
    ./four_commit_package_build_count_steps.py
  ];
  flake = lib-perf.writeResourceUseJobFlakeRepo { inherit pkgs packagesByRepo; };
  repositoryNames = lib.attrNames packagesByRepo;
  testUseCapacityScheduler = true;
  machines = import ../../scheduler_test_machines.nix { inherit pkgs builderCount coresPerBuilder; };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    shared_package_build_count_for_four_commits = {
      unit = "builds per package";
      relevanceDescription = "Several pull requests often need the same new packages, for example after an update of the main branch. No binary cache has them yet. 1 is the best result. ${toString commitCount} means that every commit builds all packages again.";
    };
    four_commit_shared_package_build_seconds.relevanceDescription = "Shows how much time repeated builds cost. ${toString bestSeconds} seconds is the best possible result. If every commit builds all packages again, it takes at least ${
      toString (commitCount * bestSeconds)
    } seconds.";
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 25;
  knownLimits = [
    "Every shared package waits for ${toString secondsPerPackage} seconds and uses almost no CPU time. The builders can build ${
      toString (builderCount * coresPerBuilder)
    } packages at the same time, so half of the shared packages wait in the queue."
    "The scheduler gets the commits directly one after another. The test fails if a shared package is finished before the scheduler knows all ${toString commitCount} commits, because a later commit could then use the finished package. Commits that arrive later aren't tested."
    "Each measurement has 5 rounds with new packages. The number of builds is the one of the worst round and the time is the median. The time includes the evaluation of the commits."
    "grey-havens reserves a whole builder for each commit in this benchmark and the builders don't share their packages, so every commit builds all packages. Its plugin can also start one Slurm job for each package. The test doesn't measure this mode."
    "Nix, nix-grpc-store, tribuchet and grey-havens get one nix build command per commit. All commands run on the same server as the same user."
    "All repositories belong to the same Hydra or Gradient project."
    "The packages are almost empty, so copies between the machines take little time."
  ];
}
