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
  packagesPerChain = 10;
  secondsPerPackage = 1;
  roundCount = 3;
  unusedPathCount = 100000;
  deletedPathsPerRun = 5000;
  timeoutMinutes = 20;
  packageCount = coresPerBuilder * packagesPerChain;
  bestSeconds = packagesPerChain * secondsPerPackage;

  mkPackages =
    repositoryName:
    lib.mapCartesianProduct
      (
        { chain, position }:
        let
          packageName = number: "${repositoryName}-${toString chain}-${toString number}";
        in
        {
          name = packageName position;
          kind = "sleep";
          seconds = secondsPerPackage;
          dependsOn = lib.optional (position > 1) (packageName (position - 1));
        }
      )
      {
        chain = lib.range 1 coresPerBuilder;
        position = lib.range 1 packagesPerChain;
      };

  packagesByRepo = lib.genAttrs (
    [ "warm-up" ]
    ++ lib.concatMap (round: [
      "round${toString round}-with-gc"
      "round${toString round}-without-gc"
    ]) (lib.range 1 roundCount)
  ) mkPackages;
in
{
  name = "Garbage Collection During Builds Test";
  description = "The Nix garbage collector runs again and again on the only builder while a commit with ${toString packageCount} short packages builds. The results are the time until the commit is built, compared to the same commit without the garbage collector and how many builds it needs.";
  steps = [
    ../../build_attempt_steps.py
    (builtins.toFile "garbage_collection_constants.py" ''
      ROUND_COUNT = ${toString roundCount}
      UNUSED_PATH_COUNT = ${toString unusedPathCount}
      DELETED_PATHS_PER_RUN = ${toString deletedPathsPerRun}
      COMMIT_TIMEOUT_SECONDS = ${toString timeoutMinutes} * 60
    '')
    ./garbage_collection_steps.py
  ];
  flake = lib-perf.writeResourceUseJobFlakeRepo { inherit pkgs packagesByRepo; };
  repositoryNames = lib.attrNames packagesByRepo;
  testUseCapacityScheduler = true;
  machines = import ../../scheduler_test_machines.nix {
    inherit pkgs coresPerBuilder;
    builderCount = 1;
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    build_commit_gc_seconds.relevanceDescription = "Builders need to delete old packages regularly, often while they build. The deletion can slow down the builds and a tool that doesn't protect its packages on the builder can lose one that the next build needs.";
    build_commit_without_gc_seconds.relevanceDescription = "The same commit on a builder where the garbage collector doesn't run. The difference is the time that a commit loses to the garbage collector.";
    build_commit_gc_build_count = {
      unit = "builds";
      relevanceDescription = "${toString packageCount} is the best result, one build for each package. A higher number means that the scheduler had to build packages again, for example because the garbage collector deleted a result that the commit still needed.";
    };
  };
  timeoutSeconds = 3 * 3600;
  expectedMeasurementMinutes = 25;
  knownLimits = [
    "The commit has ${toString coresPerBuilder} chains of ${toString packagesPerChain} packages. Every package waits for ${toString secondsPerPackage} second and needs the result of the package before it. The best possible time is ${toString bestSeconds} seconds."
    "Each measurement has ${toString roundCount} rounds. A round builds one commit with and one without the garbage collector and the order changes from round to round. The times are medians and the number of builds is the average. The packages of every commit are new."
    "Before every commit, the builder gets ${toString unusedPathCount} new unused store paths. `nix-store --gc` deletes about ${toString deletedPathsPerRun} of them per run and starts again until the commit is built. The automatic garbage collection of Nix also deletes a limited amount per run if `max-free` is set. The commit starts after the first path is deleted. For the commit without the garbage collector, all unused paths stay in the store until the commit is built."
    "If a commit takes longer than the deletion of all unused paths, the later runs only look for new ones. They can still delete results of the commit that the tool doesn't protect. The collector runs about 10 times per commit. Real builders run it less often, so a package that a build still needs is deleted less often there."
    "The unused paths are texts of a few bytes. Real garbage also has large files, whose deletion takes longer on a slow disk."
    "A measurement fails if a commit fails or takes longer than ${toString timeoutMinutes} minutes."
    "A builder can delete a package between the moment when the tool finds it there and the start of the build that needs it. Since version 2.36, the Nix client protects these packages first. Version 2.35, the default version of NixOS in this benchmark, doesn't. The report shows the version of plain Nix. Gradient and grey-havens bring their own Nix versions. The benchmark doesn't add any protection."
    "The time includes the evaluation of the commit. The tools send the results to the server or to a cache at different times, which is part of the time."
    "With only one builder, a scheduler can't move the builds to another one."
    "Every builder can build as many packages at the same time as it has CPU cores, here ${toString coresPerBuilder}. Gradient uses its default scheduler settings."
    "All virtual machines run on the same computer. The results don't include the delays of a real network."
  ];
}
