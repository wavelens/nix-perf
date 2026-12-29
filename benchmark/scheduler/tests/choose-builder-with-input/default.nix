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
  coresPerBuilder = 4;
  commitCount = 4;
  waitSeconds = 20;
  dependencySeconds = 25;
  mebibytesBySize = {
    large = 512;
    small = 1;
  };

  commitNumbers = lib.range 1 commitCount;
  waitRepos = lib.genAttrs' commitNumbers (
    number:
    lib.nameValuePair "wait-${toString waitSeconds}-commit${toString number}" [
      {
        name = "wait-${toString number}";
        kind = "sleep";
        seconds = waitSeconds;
      }
    ]
  );
  dependencyReposForSize =
    size: mebibytes:
    lib.genAttrs' commitNumbers (
      number:
      let
        name = "${size}-${toString number}";
      in
      lib.nameValuePair "${size}-commit${toString number}" [
        {
          name = "${name}-dependency";
          kind = "text";
          inherit mebibytes;
          seconds = dependencySeconds;
        }
        {
          name = "${name}-dependent";
          kind = "sleep";
          seconds = 2;
          dependsOn = [ "${name}-dependency" ];
        }
      ]
    );
  packagesByRepo = waitRepos // lib.concatMapAttrs dependencyReposForSize mebibytesBySize;

  machines = import ../../scheduler_test_machines.nix {
    inherit pkgs builderCount coresPerBuilder;
  };
in
{
  name = "Choose Builder With Input Test";
  description = "${toString commitCount} commits each build a package with ${toString mebibytesBySize.large} MiB and then a small package that needs it. ${toString builderCount} builders are free at that moment, but each large package is only on the one that built it. The results show whether the small package runs on that builder and how long it waits.";
  steps = [
    ../../build_attempt_steps.py
    ./dependent_build_wait_and_builder_count_steps.py
  ];
  flake = lib-perf.writeResourceUseJobFlakeRepo { inherit pkgs packagesByRepo; };
  repositoryNames = lib.attrNames packagesByRepo;
  testUseCapacityScheduler = true;
  machines = {
    server = machines.server // {
      diskMiB = 64 * 1024;
    };
    builder = machines.builder // {
      diskMiB = 32 * 1024;
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    avg_builders_large_dependency = {
      unit = "builders";
      relevanceDescription = "The average number of builders used for a large package and the small package that needs it. With 1, both always ran on the same builder. With 2, the small package always ran on another builder, which first had to download ${toString mebibytesBySize.large} MiB.";
    };
    wait_seconds_large_dependency.relevanceDescription = "The time between the end of a build with ${toString mebibytesBySize.large} MiB and the start of the next build that needs it. It is lost for every step of a commit.";
    wait_seconds_small_dependency.relevanceDescription = "The same time after a build with ${toString mebibytesBySize.small} MiB. The difference to the time with the large package is caused by its size.";
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 20;
  knownLimits = [
    "Gradient and nix-grpc-store prefer a builder that already has the needed packages. Hydra and Nix choose the builder with the fewest builds and with tribuchet the first free builder takes the next build. They only find the right builder by chance."
    "grey-havens reserves one builder for the whole commit, so both packages are always built there."
    "The workers of tribuchet delete every result after they have sent it to the server. They have to download the large package again even if both packages run on the same builder."
    "Before the commits arrive, ${toString commitCount} other builds start that take ${toString waitSeconds} seconds. Hydra and Nix therefore put the large packages on the other builders and all ${toString builderCount} builders are free when these are finished. Without the other builds, a scheduler that starts with the first builder of its list would often choose the right one by chance."
    "The waiting time starts when the program of the first build ends. It includes the hash calculation of the result, its upload to the server and, if needed, the download to another builder."
    "The large package has ${toString mebibytesBySize.large} files with 1 MiB of text each. zstd compresses it to about 19% of its size. Nix and grey-havens don't compress their transfers."
    "Each measurement has 10 rounds with new packages, 5 with the large and 5 with the small size in alternating order. All results are averages, because a scheduler can choose the right builder in one round and another one in the next."
    "Every builder has ${toString coresPerBuilder} CPU cores and builds up to ${toString coresPerBuilder} packages at the same time. The test doesn't show whether a scheduler waits for the right builder while all its build slots are taken."
    "The start and end times come from the clocks of the builders. The test sets them to the clock of the host at the start, so they differ by less than 0.05 seconds."
    "All virtual machines run on the same computer. The results don't include the limits of a real network, where the download takes longer."
  ];
}
