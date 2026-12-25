# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  inputs,
  ...
}:
let
  packages = inputs.gradient.packages.${pkgs.stdenv.hostPlatform.system};
  workerToken = "bml4LXBlcmYgd29ya2VyIHRva2VuLCBvbmx5IGZvciBiZW5jaG1hcmsgbWFjaGlu";

  workerUuidFromVmName =
    vmName:
    let
      part = start: length: lib.substring start length (builtins.hashString "sha256" vmName);
    in
    "${part 0 8}-${part 8 4}-4${part 12 3}-8${part 15 3}-${part 18 12}";

  workerConfiguration =
    { config, ... }:
    {
      imports = [ inputs.gradient.nixosModules.gradient ];

      nix.package = packages.gradient-nix;
      environment.etc.gradient-worker-peers.text = "*:${workerToken}\n";

      services.gradient.worker = {
        enable = true;
        packages.gradient = packages.gradient;
        serverUrl = "ws://server/proto";
        id = workerUuidFromVmName config.networking.hostName;
        peersFile = "/etc/gradient-worker-peers";
      };
    };
in
{
  version = "main ${inputs.gradient.shortRev}";
  actions = ./actions.py;

  machines = {
    server =
      {
        nodes,
        repositoryNames,
        secretsDir,
        ...
      }:
      {
        imports = [
          workerConfiguration
          (import ../../../../nix/machines/gradient_ci_server.nix inputs)
        ];

        environment.etc.gitconfig.text = "[safe]\n  directory = *\n";

        systemd.services.gradient-test-secrets = {
          path = [ pkgs.openssh ];
          script = lib.mkAfter ''
            ssh-keygen -q -t ed25519 -N "" -f project-ssh-key
            printf %s ${workerToken} > worker-token
          '';
        };

        services.gradient = {
          worker.capabilities = {
            eval = true;
            build = false;
          };
          proto.public = true;
          outbound.allowedNonPublicNetworkTargets = [ "client" ];

          state = {
            projects.benchmark = {
              private_key_file = "${secretsDir}/project-ssh-key";
              created_by = "admin";
            };
            tasks = lib.genAttrs repositoryNames (repositoryName: {
              project = "benchmark";
              repository = "git://client/${repositoryName}";
              wildcard = [ "hydraJobs.**" ];
              created_by = "admin";
              triggers = [
                {
                  type = "polling";
                  active = false;
                  config.interval_secs = 3600;
                }
              ];
            });
            caches.main.projects = [ "benchmark" ];
            workers = lib.mapAttrs (vmName: _: {
              worker_id = workerUuidFromVmName vmName;
              projects = [ "benchmark" ];
              token_file = "${secretsDir}/worker-token";
              created_by = "admin";
            }) (lib.filterAttrs (vmName: _: vmName == "server" || lib.hasPrefix "builder" vmName) nodes);
          };
        };
      };

    builder = { config, ... }: {
      imports = [ workerConfiguration ];

      nix.settings.max-jobs = lib.mkForce config.virtualisation.cores;

      services.gradient.worker = {
        capabilities = {
          eval = false;
          build = true;
        };
        build = {
          maxConcurrent = config.virtualisation.cores;
          metrics = true;
        };
      };
    };
  };
}
