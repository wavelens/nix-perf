# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  builderCount = 8;
  secondsPerPackage = 5;
  largeMebibytes = 512;
  programs = import ../../random_file_programs.nix { inherit pkgs; };
  repositoryNamesForSize =
    size:
    [ "${size}-dependency" ]
    ++ map (number: "${size}-commit${toString number}") (lib.range 1 builderCount);
in
{
  name = "Shared Large Dependency Test";
  description = "${toString builderCount} commits arrive at the same time. Each has one package and all of them need the same dependency with ${toString largeMebibytes} MiB, which was built before. ${toString builderCount} builders are free. The result is the time until all ${toString builderCount} packages are built.";
  steps = [
    ../../build_attempt_steps.py
    ./dependency_commit_timing_steps.py
  ];
  flake = lib-perf.writeSharedDependencyJobFlakeRepo {
    inherit pkgs programs secondsPerPackage;
    dependencyBytes = {
      large = largeMebibytes * 1024 * 1024;
      small = 1024;
    };
  };
  repositoryNames = lib.concatMap repositoryNamesForSize [
    "large"
    "small"
  ];
  testUseCapacityScheduler = true;
  machines =
    lib.mapAttrs
      (
        _: machine:
        machine
        // {
          configuration.imports = [
            machine.configuration
            { system.extraDependencies = [ programs ]; }
          ];
        }
      )
      (
        import ../../scheduler_test_machines.nix {
          inherit pkgs builderCount;
          coresPerBuilder = 1;
        }
      );
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    eight_packages_large_dependency_seconds.relevanceDescription = "After an update of a compiler or another large package, many builds need the new version at the same time. Every builder has to get it before its build can start.";
    eight_packages_small_dependency_seconds.relevanceDescription = "The same commits with a dependency of 1 KiB. The difference to the time with the large dependency is the additional time that the size of the dependency causes. ${toString secondsPerPackage} seconds is the best possible result.";
  };
  timeoutSeconds = 1800;
  expectedMeasurementMinutes = 25;
  knownLimits = [
    "Every package waits for ${toString secondsPerPackage} seconds and uses almost no CPU time. Each builder has 1 CPU core and builds one package at a time."
    "The dependency is finished and all machines are idle before the commits arrive. The builder that built the dependency usually keeps it, so the other ${toString (builderCount - 1)} builders need a copy. The builders of tribuchet delete it after the build, so all ${toString builderCount} need a copy. A scheduler can also build several packages one after another on a builder that already has the dependency."
    "The time includes the evaluation of all commits."
    "Each measurement has 5 rounds with new packages for each size, in alternating order. The results are the medians."
    "The large dependency has ${toString largeMebibytes} files with 1 MiB of text each. zstd compresses it to about 19% of its size. The libraries of LLVM 21 have a similar size and compress equally well."
    "Nix, Hydra and tribuchet send the dependency from the Nix store of the server to the builders. Gradient and nix-grpc-store send it from their binary cache on the server. All of them except Nix compress it with zstd."
    "The builders of grey-havens don't get packages from each other or from the server. They build the dependency again, so its time contains these builds. Writing the dependency takes only a few seconds here, but a real compiler can take hours."
    "tribuchet can fail this test. A builder prepares the next package while another package is still in progress. Sometimes the prepared package never starts, even though the builder is free again."
    "All repositories belong to the same Hydra or Gradient project."
    "All virtual machines run on the same computer. The results don't include the limits of a real network."
  ];
}
