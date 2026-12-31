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
    builder1 = 4;
    builder2 = 8;
    builder3 = 16;
  };
  kvmBuilder = "builder2";

  graph = import ./commit_package_graph.nix { inherit lib coresByBuilder kvmBuilder; };
  bestSeconds = graph.shortestBuildSeconds;

  pullRequestPackageNames = lib.concatMap (map (package: package.name)) (
    lib.attrValues (lib.filterAttrs (name: _: lib.hasPrefix "pull-request-" name) graph.packagesByRepo)
  );
  sharedPackageCount = lib.count (
    package: lib.elem package.name pullRequestPackageNames
  ) graph.packagesByRepo.package-update;

  machines = import ../../scheduler_test_machines.nix {
    inherit pkgs;
    builderCount = 1;
    coresPerBuilder = coresByBuilder.${kvmBuilder};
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
{
  name = "Mixed Job Optimal Schedule Test";
  description = "An update to 300 packages, 3 pull requests and 5 small commits arrive within 190 seconds. Many packages depend on each other and eight of them are 512 MiB large. The 3 builders have different numbers of CPU cores and a 1 Gbit/s network. The results show how close each scheduler can get to the optimal time and how long small commits wait.";
  resultVersion = 2;
  steps = [
    ../../build_attempt_steps.py
    ./scheduled_commit_build_steps.py
  ];
  flake =
    pkgs.runCommand "scheduled-commit-flake"
      {
        schedule = builtins.toJSON {
          inherit (graph) commitPushDelaysByRepo shortestBuildSeconds;
        };
        passAsFile = [ "schedule" ];
      }
      ''
        cp -r --no-preserve=mode ${
          lib-perf.writeResourceUseJobFlakeRepo {
            inherit pkgs;
            inherit (graph) packagesByRepo;
          }
        } $out
        cp $schedulePath $out/commit_push_time_and_best_seconds.json
      '';
  repositoryNames = lib.attrNames graph.packagesByRepo;
  testUseCapacityScheduler = true;
  testSpreadCommitPackages = true;
  machines = {
    server = machines.server // {
      cpuCores = 8;
      diskMiB = 64 * 1024;
      configuration.imports = [
        machines.server.configuration
        ../../hydra_evaluator_workers.nix
      ];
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
        (kvmConfiguration (name == kvmBuilder))
      ];
    }
  ) coresByBuilder;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "scheduling-quality";
    metric = "commit_build_span_over_best_time";
    includesEvaluation = true;
  };
  metrics = {
    commit_build_span_over_best_time = {
      unit = "times the best possible time";
      relevanceDescription = "This is the total build time of all commits divided by ${toString bestSeconds} seconds. No scheduler can finish in less than ${toString bestSeconds} seconds, so 1 is the best result. A value of 2 means the same builder can complete only half as many commits per day.";
    };
    commit_to_package_build_seconds_full_queue.relevanceDescription = "Developers with small fixes often push while large updates fill all builders. This metric measures the time until builders build the package for that commit. Schedulers that build packages in arrival order make this time grow long.";
    network_gibibytes_sent = {
      unit = "GiB";
      relevanceDescription = "Every copy of a package between two machines uses the network, which is often slower than in this test or costs money per GiB. This is the amount of data that all machines sent to each other until all commits were built. A scheduler that builds a package where its large dependencies already are sends less.";
    };
    builds_per_package = {
      unit = "builds";
      relevanceDescription = "Pull requests often contain packages that another commit already builds. This is the number of builds that the builders started, divided by the number of different packages. A value of 1 means that no package was built twice. A higher value means that builders repeated work.";
    };
  };
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 20;
  knownLimits = [
    "The best possible time is the maximum of three values. The first value is the longest dependency chain, including the arrival of that commit. The second value is the total build time of all packages divided by all build slots. The third value is the build time of KVM packages divided by the build slots of the only builder with KVM. These numbers leave out evaluation, copying between machines and the time until a build starts. Real schedules don't reach exactly 1. A simulation without these delays reached 1.1 with the best simple order and 1.5 with a random order."
    "The test used artificial packages with random build times. Half needed up to 7 seconds. Some needed 1 minute. Most packages only waited and used almost no CPU time. Every 25th package needed 120 seconds of CPU time and used all the CPU cores that the builder gave it."
    "The set has 300 update packages in total. 8 of them are large. The 8 large packages write 512 MiB each. Each large package is a dependency of 2 to 9 other packages. Builders without a large package need to copy the package before the build, so the builder choice changes the result. All other packages write at most 64 MiB."
    "Text inside the package can compress to 19% of its size. All tools except Nix and grey-havens compress the package before the copy. Network transfers then carry less data."
    "Creating the text for a 512 MiB package can take extra time. A trial outside the VM took about 11 seconds. This is not part of the best possible time."
    "All measurements use new packages, so no scheduler can get their build times. This test doesn't show how much a scheduler can gain from previous builds."
    "Packages need little memory. This test doesn't cover the scheduler's handling of free memory on builders."
    "Each small commit had one package with a 2-second build. The clock started when the test notified the scheduler about the commit. The clock stopped when the builder finished the package, evaluation included. The measurement excluded the copy to the server. The result was the median across five commits."
    "There are 4 jobs in a pull request. The jobs read the results of packages that need a build first (import from derivation). Hydra's default is one job at a time. This test set `evaluator_workers` to the CPU core count of the server. Tools without a web server evaluate one job after another with `nix build`."
    "This test gives Slurm one CPU core per package for grey-havens, while a build can use all CPU cores of its builder, like other tools. Three scheduler tests use one Slurm job per package for grey-havens: this test, `shared-large-dependency`, `shared-small-dependencies`. Others reserve the whole builder, one Slurm job per commit."
    "grey-havens asks Slurm for the job status at intervals that double from 0.05 to 6.4 seconds. The results include this wait."
    "Nix doesn't keep a queue for all commits. `nix build` commands each wait for free build slots on their own. A tribuchet command can request at most 56 packages at once. Commands for nix-grpc-store can request at most 64. Remaining packages wait inside the command."
    "Builders build as many packages at once as they have CPU cores. Nix can use the number of CPU cores on each builder as a speed factor. Default settings of the scheduler apply to Gradient. Hydra can sort builders by their number of CPU cores."
    "The amount of sent data was the sum over the network interfaces of the server, the client and the three builders. It included the packages, the commits and all messages between the tools. It was not the size of the packages: tools that compress a package send less, and a package that goes from a builder to the server and from there to another builder counts twice."
    "${toString sharedPackageCount} of the ${toString (lib.length graph.packagesByRepo.package-update)} update packages were also part of at least one pull request, which arrived while the update was still in progress. The number of builds per package counted every start of a build on a builder. Finished packages of an earlier commit don't need another build, so the value only rises if a tool builds a package again while it is in progress or already done."
    "Virtual machines send at most 1 Gbit/s each. All virtual machines run on the same computer and share its disk without a speed limit. Results exclude actual network latency."
  ];
}
