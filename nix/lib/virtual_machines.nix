# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  name,
  test,
  tool,
  vmNames,
  machineNameWithoutNumber,
}:
let
  servesFlake = test.flake != null;
  kernelBridgeNetwork = import ./kernel_bridge_network.nix { inherit pkgs lib; };
  repositoryNames = lib.optionals servesFlake test.repositoryNames;

  clientConfiguration = {
    environment.systemPackages = [ pkgs.curl ];
    programs.git = {
      enable = true;
      package = pkgs.gitMinimal;
      config.safe.directory = "*";
    };
    system.extraDependencies = lib.optionals servesFlake (
      lib.unique [
        "${test.flake}"
        "${test.testMode.flake}"
      ]
    );

    services.gitDaemon = lib.mkIf servesFlake {
      enable = true;
      basePath = "/srv/git";
      exportAll = true;
    };
    systemd.tmpfiles.rules = lib.mkIf servesFlake [ "d /srv/git 0755 git git" ];
  };

  sharedConfiguration = { nodes, config, ... }: {
    imports = [ kernelBridgeNetwork.virtualMachineModule ];
    _module.args = {
      inherit repositoryNames;
      inherit (test) timeoutSeconds testUseCapacityScheduler testSpreadCommitPackages;
      maxBuildsPerBuilder =
        if test.testUseCapacityScheduler then config.virtualisation.cores else test.maxBuildsPerBuilder;
    };
    documentation.enable = false;
    system.extraDependencies = test.storePaths;
    networking = {
      firewall.enable = false;
      # Gradient counts all IPv6 clients of a network as one client in its request limits.
      extraHosts = lib.mkForce (
        lib.concatMapAttrsStringSep "" (
          vmName: node: "${node.networking.primaryIPAddress} ${vmName}\n"
        ) nodes
      );
    };
    # Log output to the serial console pauses the virtual machine, so tools with many log lines would appear slower.
    services.journald.settings.Journal.ForwardToConsole = lib.mkForce false;
    nix = {
      enable = true;
      settings = {
        experimental-features = [
          "nix-command"
          "flakes"
        ];
        flake-registry = "";
        substituters = lib.mkForce [ ];
      };
    };
    virtualisation = {
      useNixStoreImage = true;
      writableStore = true;
      writableStoreUseTmpfs = false;
    };
  };
in
kernelBridgeNetwork.startInOwnNetwork
  (pkgs.testers.runNixOSTest {
    inherit name;
    globalTimeout = 3 * test.timeoutSeconds + 900;
    node.pkgsReadOnly = false;
    defaults = sharedConfiguration;

    nodes = lib.concatMapAttrs (
      machineName: machine:
      lib.genAttrs (vmNames machineName machine) (_: {
        imports = [
          machine.configuration
          (tool.machines.${machineName} or tool.machines.${machineNameWithoutNumber machineName} or { })
        ]
        ++ lib.optional (machineName == "client") clientConfiguration;

        virtualisation = {
          cores = machine.cpuCores;
          memorySize = machine.memoryMiB;
          diskSize = machine.diskMiB;
        };
      })
    ) test.machines;

    testScript = lib.concatStringsSep "\n\n" [
      "REPOSITORY_NAMES = ${builtins.toJSON repositoryNames}"
      "TEST_SPREAD_COMMIT_PACKAGES = ${if test.testSpreadCommitPackages then "True" else "False"}"
      (lib.optionalString (test.machines.client.machineCount > 1) "client = client1")
      (builtins.readFile ./measure_in_virtual_machines.py)
      (lib.concatMapStringsSep "\n\n" builtins.readFile tool.actions)
      (lib.concatMapStringsSep "\n\n" builtins.readFile test.steps)
      ''
        run_vm_measurements(
            {"prepare": prepare, "measure": measure, "check": check},
            flake_directory=${if servesFlake then ''"${test.flake}"'' else "None"},
            system="${pkgs.stdenv.hostPlatform.system}",
            timeout_seconds=${toString test.timeoutSeconds},
            test_mode_flake_directory=${if servesFlake then ''"${test.testMode.flake}"'' else "None"},
            test_mode_timeout_seconds=${toString test.testMode.timeoutSeconds},
        )
      ''
    ];
  }).driver
