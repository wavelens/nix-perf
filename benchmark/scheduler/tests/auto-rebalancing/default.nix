# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  coresByBuilder = {
    builder1 = 8;
    builder2 = 4;
    builder3 = 2;
    builder4 = 8;
  };
  # This builder builds the large dependencies before the measurement, so it is the only one that has them.
  loadedBuilder = "builder1";
  slowLinkBuilder = "builder4";
  slowLinkMbitPerSecond = 50;
  slowLinkGbitPerSecond = slowLinkMbitPerSecond / 1000.0;
  slowLinkDelayMs = 20;

  largeDependencyCount = 4;
  largeMebibytes = 512;
  lightCommitDelaySeconds = 20;
  warmUpPackageCount = 44;

  # The build times and output sizes are fixed, so every run builds the same graph. As in a real system,
  # most packages are small and quick and a few are large and slow. Every list is one level of the graph.
  group = count: seconds: mebibytes: { inherit count seconds mebibytes; };
  heavyLevels = [
    [
      (group 10 10 1)
      (group 5 16 4)
      (group 3 24 16)
      (group 4 40 64)
      (group 2 56 128)
    ]
    [
      (group 4 10 1)
      (group 4 16 4)
      (group 3 24 16)
      (group 1 40 64)
    ]
    [
      (group 2 10 1)
      (group 2 16 4)
      (group 2 24 16)
    ]
    [
      (group 1 16 4)
      (group 1 24 16)
    ]
  ];
  lightLevels = [
    [
      (group 14 4 1)
      (group 6 8 4)
      (group 4 16 16)
      (group 4 34 64)
    ]
    [
      (group 4 4 1)
      (group 4 8 4)
      (group 4 16 16)
    ]
    [
      (group 2 4 1)
      (group 2 8 4)
    ]
  ];
  # The last build step of a system: one long package, short packages that each need the one before and
  # a final package that needs all of them and writes almost nothing.
  longSeconds = 120;
  longMebibytes = 256;
  chainPackageCount = 3;
  chainSeconds = 5;
  chainMebibytes = 1;
  finalSeconds = 1;

  sum = lib.foldl' builtins.add 0;
  maximum = lib.foldl' lib.max 0;
  buildSlots = sum (lib.attrValues coresByBuilder);
  totalSeconds = packages: sum (map (package: package.seconds) packages);
  # The time of the longest chain of packages that depend on each other.
  criticalPathSeconds =
    packages:
    let
      finishSeconds = lib.listToAttrs (
        map (
          package:
          lib.nameValuePair package.name (
            package.seconds + maximum (map (name: finishSeconds.${name}) (package.dependsOn or [ ]))
          )
        ) packages
      );
    in
    maximum (lib.attrValues finishSeconds);

  # Every package above the first level needs two packages of the level below it.
  makeLevels =
    prefix: levels:
    let
      addLevel =
        state: groups:
        let
          sizes = lib.concatMap (entry: lib.genList (_: entry) entry.count) groups;
          previous = state.level;
          pick = index: (lib.elemAt previous (lib.mod index (lib.length previous))).name;
          level = lib.imap0 (index: size: {
            name = "${prefix}-${toString (lib.length state.packages + index + 1)}";
            inherit (size) seconds mebibytes;
            kind = "text";
            dependsOn = lib.optionals (previous != [ ]) (
              lib.unique [
                (pick index)
                (pick (index + 1))
              ]
            );
          }) sizes;
        in
        {
          inherit level;
          packages = state.packages ++ level;
        };
    in
    (lib.foldl' addLevel {
      packages = [ ];
      level = [ ];
    } levels).packages;

  largeDependencyName = number: "large-dependency-${toString number}";
  largeDependencies = map (number: {
    name = largeDependencyName number;
    isShared = true;
    kind = "text";
    seconds = 0;
    mebibytes = largeMebibytes;
    # Only the loaded builder offers this feature. The packages don't use KVM.
    requiredSystemFeatures = [ "kvm" ];
  }) (lib.range 1 largeDependencyCount);

  # Both heavy commits contain the same packages, so a scheduler can build each of them once.
  heavyPackages = lib.imap0 (
    index: package:
    package
    // {
      isShared = true;
      dependsOn = [
        (largeDependencyName (lib.mod index largeDependencyCount + 1))
      ]
      ++ package.dependsOn;
    }
  ) (makeLevels "heavy" heavyLevels);

  lightPackages = makeLevels "light" lightLevels;

  longPackage = {
    name = "system-long";
    kind = "text";
    seconds = longSeconds;
    mebibytes = longMebibytes;
  };
  chainPackages = map (number: {
    name = "system-short-${toString number}";
    kind = "text";
    seconds = chainSeconds;
    mebibytes = chainMebibytes;
    dependsOn = [
      (if number == 1 then longPackage.name else "system-short-${toString (number - 1)}")
    ];
  }) (lib.range 1 chainPackageCount);
  finalInputs = largeDependencies ++ [ longPackage ] ++ chainPackages;
  finalPackage = {
    name = "system-final";
    kind = "sleep";
    seconds = finalSeconds;
    dependsOn = map (package: package.name) finalInputs;
  };
  systemPackages = [ longPackage ] ++ chainPackages ++ [ finalPackage ];

  warmUpDependency = {
    name = "warm-up-dependency";
    kind = "text";
    seconds = 0;
    mebibytes = 64;
  };
  warmUpPackages = map (number: {
    name = "warm-up-${toString number}";
    kind = "text";
    seconds = 5;
    mebibytes = 4;
    dependsOn = [ warmUpDependency.name ];
  }) (lib.range 1 warmUpPackageCount);

  otherPackages = heavyPackages ++ lightPackages;
  # No scheduler can beat any of these times, so the largest one is closest to the best possible time.
  # The large dependencies exist before the measurement.
  otherCommitsBestSeconds = maximum [
    (criticalPathSeconds (largeDependencies ++ heavyPackages))
    (lightCommitDelaySeconds + criticalPathSeconds lightPackages)
    (totalSeconds otherPackages / buildSlots)
  ];
  systemCommitBestSeconds = criticalPathSeconds (largeDependencies ++ systemPackages);
  bestSeconds = maximum [
    otherCommitsBestSeconds
    systemCommitBestSeconds
    (totalSeconds (otherPackages ++ systemPackages) / buildSlots)
  ];

  packagesByRepo = {
    large-dependencies = largeDependencies;
    warm-up = [ warmUpDependency ] ++ warmUpPackages;
    heavy-commit-1 = largeDependencies ++ heavyPackages;
    heavy-commit-2 = largeDependencies ++ heavyPackages;
    light-commit = lightPackages;
    system-commit = largeDependencies ++ systemPackages;
  };

  settings = {
    inherit
      loadedBuilder
      slowLinkBuilder
      slowLinkGbitPerSecond
      slowLinkDelayMs
      bestSeconds
      otherCommitsBestSeconds
      ;
    commitPushDelaysByRepo = {
      heavy-commit-1 = 0;
      heavy-commit-2 = 0;
      light-commit = lightCommitDelaySeconds;
      system-commit = 0;
    };
    heavyPackages = map (package: package.name) heavyPackages;
    lightPackages = map (package: package.name) lightPackages;
    systemPackages = map (package: package.name) systemPackages;
    finalPackage = finalPackage.name;
    finalInputs = map (package: package.name) finalInputs;
    # The package before the final one is the last input that gets built.
    lastInput = (lib.last chainPackages).name;
    dependenciesByPackage = lib.listToAttrs (
      map (package: lib.nameValuePair package.name (package.dependsOn or [ ])) (
        otherPackages ++ systemPackages
      )
    );
  };

  machines = import ../../scheduler_test_machines.nix {
    inherit pkgs;
    builderCount = 1;
    coresPerBuilder = coresByBuilder.${loadedBuilder};
  };

  # tribuchet ignores the Nix setting and offers KVM on every builder where all users can open /dev/kvm.
  kvmConfiguration =
    hasKvm:
    if hasKvm then
      {
        nix.settings.system-features = lib.mkForce [ "kvm" ];
        systemd.tmpfiles.rules = [ "c /dev/kvm 0666 root root - 10:232" ];
      }
    else
      {
        nix.settings.system-features = lib.mkForce [ ];
        services.udev.extraRules = ''KERNEL=="kvm", MODE="0600"'';
      };
in
assert lib.mod (totalSeconds otherPackages) buildSlots == 0;
{
  name = "Auto Rebalancing Test";
  description = "4 builders have 8, 4, 2 and 8 CPU cores. One of them already has four dependencies with ${toString largeMebibytes} MiB each. Another one has a slow network with ${toString slowLinkMbitPerSecond} Mbit/s and ${toString slowLinkDelayMs} ms delay. Two commits with the same ${toString (lib.length heavyPackages)} packages arrive at the same time and every package needs one of the dependencies. A third commit arrives at the same time and ends like the build of a system: a package that takes ${toString longSeconds} seconds, ${toString chainPackageCount} short packages that each need the one before and a final package that needs all of them and the four dependencies. A commit with ${toString (lib.length lightPackages)} packages without these dependencies arrives ${toString lightCommitDelaySeconds} seconds later. Build times and output sizes differ from package to package and packages depend on each other. The results show how close each scheduler gets to the best possible time, how long builders without the dependencies stay unused, how often a package is built, how much data moves over the slow network and what the final package costs.";
  steps = [
    ../../build_attempt_steps.py
    ./uneven_builder_load_steps.py
  ];
  flake =
    pkgs.runCommand "uneven-builder-load-flake"
      {
        settings = builtins.toJSON settings;
        passAsFile = [ "settings" ];
      }
      ''
        cp -r --no-preserve=mode ${
          lib-perf.writeResourceUseJobFlakeRepo { inherit pkgs packagesByRepo; }
        } $out
        cp $settingsPath $out/uneven_builder_load_settings.json
      '';
  repositoryNames = lib.attrNames packagesByRepo;
  testUseCapacityScheduler = true;
  testSpreadCommitPackages = true;
  machines = {
    server = machines.server // {
      diskMiB = 64 * 1024;
    };
  }
  // lib.mapAttrs (
    name: cpuCores:
    machines.builder
    // {
      inherit cpuCores;
      diskMiB = 32 * 1024;
      configuration.imports = [
        machines.builder.configuration
        (kvmConfiguration (name == loadedBuilder))
      ];
    }
  ) coresByBuilder;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    commit_build_span_over_best_time = {
      unit = "times the best possible time";
      relevanceDescription = "This is the time until all four commits are built, divided by ${toString bestSeconds} seconds. No scheduler can finish in less than ${toString bestSeconds} seconds, so 1 is the best result. The long chain of the system commit sets this time, so a scheduler gets close to 1 only if it starts this chain early and moves its results quickly.";
    };
    other_commits_build_span_over_best_time = {
      unit = "times the best possible time";
      relevanceDescription = "This is the time until all packages of the three other commits are built, divided by ${toString otherCommitsBestSeconds} seconds. A scheduler gets close to 1 only if it uses all builders and gives each of them the packages that fit its network.";
    };
    final_step_wait_seconds.relevanceDescription = "The last step of a system build often needs many large packages and does almost nothing itself. This is the time from the end of its last input to its start. It is short if the scheduler runs it on a builder that already has the inputs.";
    final_step_received_mebibytes = {
      unit = "MiB";
      relevanceDescription = "This is the data that the builder of the final package received from the end of its last input to its start. A builder that already has the inputs receives almost nothing. Others have to get up to ${
        toString (largeDependencyCount * largeMebibytes + longMebibytes)
      } MiB before compression.";
    };
    seconds_until_builders_without_dependencies_build.relevanceDescription = "New work often needs packages that only one builder has. If the scheduler keeps this work on that builder, the builder has a long queue while the others have nothing to do. This is the time from the arrival of the first commits until the two builders with a fast network and without the dependencies have both started one of the waiting packages.";
    builds_per_package = {
      unit = "builds";
      relevanceDescription = "A push to a branch and its pull request, or two branches with the same update, often contain the same packages. A value of 1 means that every package was built once. A value of 2 means that the builders did all the work twice.";
    };
    slow_network_mebibytes = {
      unit = "MiB";
      relevanceDescription = "Builders in another data center or at a cloud provider often have a slower or more expensive network. This is the amount of data that the builder with the slow network received and sent during the builds. A scheduler that sends packages with large dependencies there moves much more data than one that sends the packages without dependencies.";
    };
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 23;
  sizes = lib.genAttrs [ "small" "full" ] (_: {
    machineSets = 3;
    inputsPerMachineSet = 1;
    repetitions = 1;
  });
  knownLimits = [
    "The best possible time is the longest of three kinds of values: the longest chain of packages that depend on each other, the arrival of a commit plus its longest chain and the total build time of all packages divided by all ${toString buildSlots} build slots. It is ${toString bestSeconds} seconds for all commits and ${toString otherCommitsBestSeconds} seconds without the system commit. These numbers leave out evaluation, writing and copying outputs and the time until a build starts, so real schedules don't reach exactly 1."
    "Every package writes its output and then only waits, so it uses little CPU time. The build times and sizes are a fixed table that is shaped like a system, not measured from one. The builders differ in the number of packages they can build at the same time, which is their number of CPU cores, not in the speed of one build."
    "The data of the final package is counted on the network interface of its builder, so it includes other transfers of this builder at the same time. The final package is normally the last one to build. Tools that compress packages before the copy receive less. Copies that finish before the last input is built are not counted. If the final package starts more than once, the first start counts."
    "Only one builder can build the four large dependencies, because they require a system feature that only this builder offers. It builds them before the measurement. The other builders get a copy from the server, which takes about 4 seconds per dependency with the fast network and about 80 seconds with the slow one if the tool doesn't compress it. The builders of tribuchet delete every package after the build, so all four builders need a copy."
    "The dependencies have ${toString largeMebibytes} files with 1 MiB of text each. zstd compresses them to about 19% of their size. All tools except Nix and grey-havens compress a package before the copy, so they move less data."
    "Machines with the fast network send at most 1 Gbit/s. The builder with the slow network sends and receives at most ${toString slowLinkMbitPerSecond} Mbit/s and every packet that it sends takes ${toString slowLinkDelayMs} ms longer. Its requests to the simulated public binary cache are delayed in the same way."
    "Before the measurement, a commit with ${toString warmUpPackageCount} other packages is built with the same network limits. Then all machines wait for 330 seconds. A scheduler that learns the network speed of its builders from earlier transfers can use what it measured there. Gradient reads these values at most every 5 minutes. The measured packages are new, so no scheduler knows their build times."
    "The time until the builders without the dependencies build starts when the test gives the first two commits to the tool, so it includes their evaluation. If one of these builders never builds a package with a dependency, the value is the time until all commits are built."
    "The number of builds per package counts every start of a build on a builder, for the packages of all four commits. The two commits with the same packages start within about a second. Tools without a web server run one `nix build` command per commit."
    "The amount of data counts everything that the network interface of the slow builder received and sent, including the connection to the scheduler itself. The value isn't good or bad on its own: a scheduler that never uses this builder moves almost no data, but needs more time."
    "No builder joins or leaves during the measurement."
    "Builders build as many packages at once as they have CPU cores. Nix can use the number of CPU cores on each builder as a speed factor. Default settings of the scheduler apply to Gradient. Hydra can sort builders by their number of CPU cores."
    "This test uses one Slurm job per package for grey-havens, with one CPU core each. grey-havens asks Slurm for the job status at intervals that double from 0.05 to 6.4 seconds. The results include this wait."
    "Nix doesn't keep a queue for all commits. `nix build` commands each wait for free build slots on their own. A tribuchet command can request at most 44 packages at once and a command for nix-grpc-store at most 64. Remaining packages wait inside the command."
    "Each measurement builds the commits once, in new virtual machines. All virtual machines run on the same computer and share its disk without a speed limit."
  ];
}
