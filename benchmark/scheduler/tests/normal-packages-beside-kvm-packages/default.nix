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
  normalPackageCount = 64;
  kvmPackageCount = 160;
  secondsPerPackage = 10;
  rounds = 3;
  secondsOnOneBuilder = packageCount: toString (packageCount * secondsPerPackage / coresPerBuilder);

  # Two of every seven names belong to normal packages, so schedulers that sort by name mix both kinds.
  isNormal = number: lib.mod number 7 == 2 || lib.mod number 7 == 5;

  mkPackage =
    repositoryName: number:
    {
      name = "${repositoryName}-${lib.fixedWidthNumber 3 number}-${
        if isNormal number then "normal" else "kvm"
      }";
      kind = "sleep";
      seconds = secondsPerPackage;
    }
    // lib.optionalAttrs (!isNormal number) { requiredSystemFeatures = [ "kvm" ]; };

  packagesByRepo = lib.genAttrs (map (round: "round${toString round}") (lib.range 1 rounds)) (
    repositoryName:
    map (mkPackage repositoryName) (lib.range 0 (normalPackageCount + kvmPackageCount - 1))
  );

  machines = import ../../scheduler_test_machines.nix {
    inherit pkgs coresPerBuilder;
    builderCount = 1;
  };
  mkBuilder =
    configuration:
    machines.builder
    // {
      configuration.imports = [
        machines.builder.configuration
        configuration
      ];
    };
in
{
  name = "Waiting KVM Packages Test";
  description = "A commit has ${toString normalPackageCount} normal packages and ${toString kvmPackageCount} packages that need KVM for virtual machines, which only one of the two builders offers. The results are the time until all normal packages are built and the time until the whole commit is built.";
  steps = [
    ../../build_attempt_steps.py
    ./normal_package_time_steps.py
  ];
  flake = lib-perf.writeResourceUseJobFlakeRepo { inherit pkgs packagesByRepo; };
  repositoryNames = lib.attrNames packagesByRepo;
  testUseCapacityScheduler = true;
  machines = {
    inherit (machines) server;
    builder1 = mkBuilder {
      nix.settings.system-features = lib.mkForce [ "kvm" ];
      systemd.tmpfiles.rules = [ "c /dev/kvm 0666 root root - 10:232" ];
    };
    # tribuchet ignores the Nix setting and offers KVM on every builder where all users can open /dev/kvm.
    builder2 = mkBuilder {
      nix.settings.system-features = lib.mkForce [ ];
      services.udev.extraRules = ''KERNEL=="kvm", MODE="0600"'';
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  metrics = {
    commit_packages_without_kvm_build_seconds.relevanceDescription = "NixOS tests need KVM and often only a few builders offer it. If the waiting tests block the queue, the other builder is idle although there are normal packages to build. That builder alone can build all normal packages in ${secondsOnOneBuilder normalPackageCount} seconds.";
    commit_all_packages_build_seconds.relevanceDescription = "The builder with KVM needs ${secondsOnOneBuilder kvmPackageCount} seconds for the packages that only it can build. The commit takes longer if this builder also builds normal packages.";
  };
  timeoutSeconds = 3 * 3600;
  expectedMeasurementMinutes = 30;
  knownLimits = [
    "Every package waits for ${toString secondsPerPackage} seconds and uses almost no CPU time. The packages that need KVM don't use it, they only declare it with `requiredSystemFeatures`. Real NixOS tests often need several minutes."
    "The best possible schedule builds all normal packages on the builder without KVM: ${secondsOnOneBuilder normalPackageCount} seconds for them and ${secondsOnOneBuilder kvmPackageCount} seconds for the whole commit. A shorter time for the normal packages is possible if the builder with KVM also builds some of them, but then the whole commit takes longer."
    "The time starts with the first build of the commit and ends with the last normal package or the last package of the commit. It doesn't include the evaluation before the first build."
    "The names of both kinds of packages are mixed evenly, so a scheduler that sorts by name doesn't prefer one kind."
    "Nix, nix-grpc-store and tribuchet use one nix build command for the commit. In nix-grpc-store, this command requests at most 64 builds at the same time, in tribuchet 32. Waiting packages with KVM count toward this limit and the other packages wait inside the command. A second commit has its own command and its own limit."
    "grey-havens reserves one whole builder for each commit in this benchmark. All packages run on the builder with KVM and the other one stays idle. Its plugin can also start one Slurm job for each package. The test does not measure this mode and its result can be different."
    "Every builder can build as many packages at the same time as it has CPU cores, here ${toString coresPerBuilder}. Gradient uses its default scheduler settings."
    "Every result is the median of ${toString rounds} commits. The packages of every commit are new."
    "All virtual machines run on the same computer. The results don't include the delays of a real network."
  ];
}
