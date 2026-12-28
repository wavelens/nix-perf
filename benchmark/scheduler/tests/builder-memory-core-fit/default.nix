# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  packageSet =
    prefix: count: settings:
    lib.genAttrs (map (number: "${prefix}-${toString number}") (lib.range 1 count)) (name: [
      ({ inherit name; } // settings)
    ]);

  mediumPackages = packageSet "medium" 8 {
    kind = "memory";
    mebibytes = 1536;
  };

  packagesByRepo =
    packageSet "large" 3 {
      kind = "memory";
      mebibytes = 5 * 1024;
    }
    // mediumPackages
    // packageSet "cpu-heavy" 3 {
      kind = "cpu";
      additions = 40 * 1000 * 1000;
    }
    // {
      all-medium = lib.concatLists (lib.attrValues mediumPackages);
      memory-per-core = [
        {
          name = "memory-per-core";
          kind = "memoryPerCore";
          mebibytes = 1024;
          requiredSystemFeatures = [ "eight-cores" ];
        }
      ];
    };

  configuration.system.extraDependencies = [ pkgs.coreutils ];

  mkBuilder =
    {
      cpuCores,
      memoryGiB,
      systemFeatures ? [ ],
    }:
    {
      inherit cpuCores;
      memoryMiB = memoryGiB * 1024;
      diskMiB = 16 * 1024;
      configuration = {
        imports = [
          configuration
          ../../build_process_log.nix
        ];
        nix.settings.system-features = systemFeatures;
        # NixOS tests stop a virtual machine that runs out of memory. Here only the build must fail.
        boot.kernel.sysctl."vm.panic_on_oom" = 0;
      };
    };
in
{
  name = "Builder Choice Test";
  description = "The builders have different numbers of CPU cores and different amounts of memory. The packages need a lot of memory or CPU time, but don't declare it. The table shows which builder each scheduler chooses and what it does after a build ran out of memory.";
  steps = [
    ../../build_attempt_steps.py
    ./builder_choice_steps.py
  ];
  flake = lib-perf.writeResourceUseJobFlakeRepo { inherit pkgs packagesByRepo; };
  repositoryNames = lib.attrNames packagesByRepo;
  testUseCapacityScheduler = true;
  features = {
    one-fitting-builder = "Builds a new 5 GiB package that fits in the memory of only one builder";
    new-large-version = "Builds a new version of the 5 GiB package without running out of memory";
    fewer-cores = "Builds a new package that runs out of memory if it uses all CPU cores";
    remembered-memory-per-core = "Builds a new version of the package that needs memory per CPU core without running out of memory";
    parallel-builds = "Builds several packages in parallel without running out of memory";
    most-cores = "Builds a new version of a CPU-heavy package on the builder with the most CPU cores";
  };
  featuresRelevanceDescription = "Builders often differ in memory and CPU core count. Schedulers that ignore this can cause commit failures or leave the fastest builders idle.";
  machines = {
    server = {
      inherit configuration;
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 32 * 1024;
    };
    builder1 = mkBuilder {
      cpuCores = 2;
      memoryGiB = 3;
    };
    builder2 = mkBuilder {
      cpuCores = 2;
      memoryGiB = 12;
    };
    builder3 = mkBuilder {
      cpuCores = 8;
      memoryGiB = 3;
      systemFeatures = [ "eight-cores" ];
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  sizes = {
    single = {
      machineSets = 1;
      inputsPerMachineSet = 1;
      repetitions = 1;
    };
    full = {
      machineSets = 1;
      inputsPerMachineSet = 3;
      repetitions = 1;
    };
  };
  timeoutSeconds = 3 * 3600;
  expectedMeasurementMinutes = 30;
  knownLimits = [
    "The builders have 2 cores and 3 GiB, 2 cores and 12 GiB and 8 cores and 3 GiB of memory. They are listed in this order, so the smallest one is first. Other sizes can lead to other results."
    "There are three 5 GiB packages and three CPU-heavy packages. A row gets a check mark only if all of them pass."
    "A yellow check mark means that all packages were built, but some builds ran out of memory first. Its text lists every attempt with the builder and the number of CPU cores."
    "The memory-heavy packages fill their memory at once and hold it for 20 seconds. Real packages use memory less evenly."
    "The package that needs less memory with fewer cores requires a system feature that only the builder with 8 cores has. The scheduler can't move it to another builder."
    "This package is built first. The 5 GiB packages follow, then the 1.5 GiB packages one after another and in parallel, then the CPU-heavy packages. The CPU-heavy packages are built once before the version that counts. Schedulers that learn from earlier builds can behave differently in another order."
    "No package declares how much memory it needs, as in nixpkgs. grey-havens can reserve memory and CPU cores in Slurm if the author of a package adds this to the package. The test doesn't use this."
    "Every builder can build as many packages at the same time as it has CPU cores."
    "Nix can't read how many CPU cores a builder has. In its settings, the speed factor of each builder is its number of CPU cores, as an admin would enter it by hand. Hydra sorts builders by CPU cores and pauses builders under high CPU or memory load. Gradient uses its default scheduler settings, which consider free memory, CPU cores and earlier builds."
    "grey-havens reserves a whole builder for each commit, so all packages of one commit run on the same builder. Slurm gets no preferred builder. Its manual advises to use small builders first and the smallest one is already first in the list."
    "nix-grpc-store sends a build to a builder that already has many of its dependencies, or to the one with the most free build slots. Memory doesn't affect the choice, and it doesn't repeat builds that ran out of memory. It has no setting for either."
    "In tribuchet, a builder with a free build slot takes the next waiting build. Memory and CPU cores don't affect the choice and it doesn't repeat builds that ran out of memory. All builds get one CPU core count from the server. Here that count is 8, the core count of the largest builder. The builders can't offer custom system features such as `eight-cores`, so no builder accepts the package that needs it."
    "The table doesn't show how long the retries take. A commit without a result after 15 minutes counts as failed. The test doesn't cancel it, so it can still use a builder during the next commits."
  ];
}
