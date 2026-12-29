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
  chainLength = 15;
  independentPackageCount = 105;
  secondsPerPackage = 10;
  bestSeconds = chainLength * secondsPerPackage;

  sleepingPackage =
    { name, ... }@package:
    {
      kind = "sleep";
      seconds = secondsPerPackage;
    }
    // package;

  packagesByRound =
    round:
    let
      slotFillingRepo = "round${toString round}-filler";
      measuredRepo = "round${toString round}-measured";
      packageName =
        kind: position: number:
        "round${toString round}-package-${lib.fixedWidthNumber 3 position}-${kind}-${toString number}";
      # Schedulers that sort by name reach the chain at evenly spread positions, one per round.
      chainPackageName =
        number:
        packageName "chain" (lib.mod (21 * round - 11 + 37 * (number - 1)) independentPackageCount) number;
    in
    {
      ${slotFillingRepo} = map (
        number:
        sleepingPackage {
          name = "${slotFillingRepo}-${toString number}";
          seconds = 60;
        }
      ) (lib.range 1 coresPerBuilder);

      ${measuredRepo} =
        map (
          number:
          sleepingPackage {
            name = chainPackageName number;
            dependsOn = lib.optional (number > 1) (chainPackageName (number - 1));
          }
        ) (lib.range 1 chainLength)
        ++ map (number: sleepingPackage { name = packageName "independent" (number - 1) number; }) (
          lib.range 1 independentPackageCount
        );
    };

  packagesByRepo = lib.mergeAttrsList (map packagesByRound (lib.range 1 5));
in
{
  name = "Longest Chain First Test";
  description = "A commit has a chain of ${toString chainLength} packages that depend on each other and ${toString independentPackageCount} independent packages. The builder can build ${toString coresPerBuilder} packages at the same time. The results show whether the scheduler starts the chain first and how long the whole commit takes.";
  steps = [
    ../../running_build_count_steps.py
    ../../build_attempt_steps.py
    ./chain_before_independent_steps.py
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
    seconds_until_all_packages_built_with_chain_contention.relevanceDescription = "Packages that depend on each other can only be built one after the other. If their chain starts late, most build slots are empty at the end and wait for it. ${toString bestSeconds} seconds is the best possible result.";
    long_chain_first_package_rank = {
      unit = "position in the build order";
      relevanceDescription = "Shows directly how the scheduler orders packages. With 1 to ${toString coresPerBuilder}, the chain starts at once. A random order leads to about 50 on average.";
    };
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 30;
  knownLimits = [
    "Every package waits for ${toString secondsPerPackage} seconds and uses almost no CPU time. Real build times differ and a scheduler can't know them before the first build."
    "Another commit fills all build slots first. The packages of the measured commit can only start after the evaluation of the whole commit. The time starts with the first of these packages and ends with the last one. It doesn't include the evaluation."
    "The best possible time is ${toString bestSeconds} seconds. The time that a scheduler needs between two packages of the chain is part of the result, ${toString (chainLength - 1)} times per commit. The dispatch speed tests measure it separately."
    "Each measurement builds 5 commits and the results are their mean. The names place the first package of the chain at position 11, 32, 53, 74 or 95 of the packages that can start at once. A tool that sorts by name therefore gets 53 on average."
    "nix-grpc-store gets at most 64 and tribuchet at most 16 packages of a commit at the same time. The remaining packages wait inside the nix build command. For tribuchet, the order therefore comes mostly from Nix."
    "The commit has one chain and the packages outside of it have no dependencies. The test can't show whether a scheduler prefers the longest chain or the package that most other packages wait for."
    "Hydra uses its default order `WithRdeps`, which prefers packages that many others depend on. In this test, only packages of the chain have others that depend on them. The setting `WithCriticalPath` prefers the longest chain, but Hydra then recalculates the order only once per minute."
    "Gradient uses its default scheduler settings, which prefer long chains. nix-grpc-store also prefers them, but one second of waiting counts as much as 4 more packages in the chain. Packages that wait longer are therefore often built first and no setting changes this. Nix, grey-havens and tribuchet have no setting for the order."
    "The position in the build order only covers the first package of the chain. A scheduler can start the chain at once and still delay its later packages. Only the total time shows this."
    "There is only one builder, so grey-havens can use as many build slots for the commit as the other tools."
  ];
}
