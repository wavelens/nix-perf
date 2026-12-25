# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  name,
  test,
  tool,
  vmNames,
}:
let
  servesFlake = test.flake != null;
  repositoryNames = lib.optionals servesFlake (
    lib.genList (index: "flake${toString (index + 1)}") test.repositoryCount
  );

  clientConfiguration = {
    environment.systemPackages = [
      pkgs.curl
      pkgs.gitMinimal
    ];
    system.extraDependencies = lib.optional servesFlake "${test.flake}";

    services.gitDaemon = lib.mkIf servesFlake {
      enable = true;
      basePath = "/srv/git";
      exportAll = true;
    };
    systemd.tmpfiles.rules = lib.mkIf servesFlake [ "d /srv/git 0755 git git" ];
  };

  sharedConfiguration = {
    _module.args = {
      inherit repositoryNames;
      inherit (test) timeoutSeconds;
    };
    documentation.enable = false;
    networking.firewall.enable = false;
    nix = {
      enable = true;
      settings = {
        experimental-features = [
          "nix-command"
          "flakes"
        ];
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
        (tool.machines.${machineName} or { })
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
    (builtins.readFile ./measure_in_virtual_machines.py)
    (builtins.readFile tool.actions)
    (builtins.readFile test.steps)
    ''
      run_vm_measurements(
          {"prepare": prepare, "measure": measure, "check": check},
          flake_directory=${if servesFlake then ''"${test.flake}"'' else "None"},
          system="${pkgs.stdenv.hostPlatform.system}",
          timeout_seconds=${toString test.timeoutSeconds},
      )
    ''
  ];
}).driver
