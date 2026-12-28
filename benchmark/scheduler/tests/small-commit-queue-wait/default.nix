# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  builderCount = 2;
  coresPerBuilder = 8;
  packagesPerLargeCommit = 480;

  mkSleepPackage = name: seconds: {
    inherit name seconds;
    kind = "sleep";
  };

  # Different build times keep the build slots from becoming free all at once.
  mkLargeCommit =
    name:
    map (number: mkSleepPackage "${name}-${toString number}" (5 + lib.mod (number * 7) 11)) (
      lib.range 1 packagesPerLargeCommit
    );

  packagesByRepo =
    lib.genAttrs (map (number: "large-${toString number}") (lib.range 1 builderCount)) mkLargeCommit
    // {
      small = [ (mkSleepPackage "small" 0) ];
    };

  configuration.system.extraDependencies = [ pkgs.coreutils ];
in
{
  name = "Small Commit Queue Test";
  description = "Two commits with ${toString packagesPerLargeCommit} packages each fill the queue and all build slots. Then a commit with one small package arrives. The result is the time until this package is built, compared to the same commit without a queue.";
  steps = ./small_commit_wait_steps.py;
  flake = lib-perf.writeResourceUseJobFlakeRepo { inherit pkgs packagesByRepo; };
  repositoryNames = lib.attrNames packagesByRepo;
  testUseCapacityScheduler = true;
  machines = {
    server = {
      inherit configuration;
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 32 * 1024;
    };
    builder = {
      machineCount = builderCount;
      cpuCores = coresPerBuilder;
      memoryMiB = 8 * 1024;
      diskMiB = 16 * 1024;
      configuration.imports = [
        configuration
        ../../build_process_log.nix
      ];
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    small_commit_seconds_with_full_queue.relevanceDescription = "A nixpkgs update can fill the queue for hours. Developers with a small fix wait for all of it if the scheduler builds the packages in the order of their arrival.";
    small_commit_seconds_without_queue.relevanceDescription = "This is the shortest time a developer waits for the result of a commit, even if all builders are idle.";
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 20;
  knownLimits = [
    "The packages of the large commits wait for 5 to 15 seconds and use almost no CPU time. Real packages often need longer, so build slots become free less often."
    "The time starts after the push of the small commit, when the test tells the scheduler about it. It includes the evaluation of the small commit while the server is busy with the large ones."
    "The result is the median of up to 10 small commits, one after the other. If a small commit waits until more than half of the large packages have started, the test sends no further ones. The result is then based on fewer small commits."
    "Every large commit has as many packages as one builder can build in 10 minutes. A scheduler that builds all packages in the order of their arrival needs about 9 minutes for the small commit. With a longer queue, this time grows."
    "There is one large commit per builder because grey-havens reserves a whole builder for each commit in this benchmark. Its plugin can also start one Slurm job for each package. The test does not measure this mode and its result can be different."
    "Hydra can share build time evenly between repositories. The tested version reads the used build time of a repository only when it loads the repository for the first time. In this test, all repositories count as unused, so Hydra builds in the order of arrival."
    "The test uses the default order of each scheduler. In Hydra and Gradient, an admin can move single builds or commits to the front by hand."
    "Nix has no queue for all commits. Every nix build command waits for a free build slot on its own, so the order depends on chance. It also leaves some build slots free for a few seconds while packages wait. nix-grpc-store gives a free build slot to the nix build command with the fewest running builds. tribuchet builds in the order of arrival, but every nix build command adds only twice as many packages to its queue as all builders can build at the same time."
    "Every builder can build as many packages at the same time as it has CPU cores. Gradient uses its default scheduler settings."
    "The test asks Hydra and Gradient for the result with pauses that grow with the waiting time. This makes the measured time up to 1% too long, or 0.1 seconds."
    "All virtual machines run on the same computer. The results don't include the delays of a real network."
  ];
}
