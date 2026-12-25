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
  secretsDir = "/var/lib/gradient-test-secrets";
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
        config,
        nodes,
        repositoryNames,
        ...
      }:
      {
        imports = [ workerConfiguration ];

        environment.etc.gitconfig.text = "[safe]\n  directory = *\n";

        systemd.services.gradient-test-secrets = {
          requiredBy = [ "gradient-server.service" ];
          before = [ "gradient-server.service" ];
          path = [
            pkgs.libargon2
            pkgs.openssh
            pkgs.openssl
            pkgs.nix
          ];
          serviceConfig = {
            Type = "oneshot";
            RemainAfterExit = true;
            UMask = "0077";
          };
          script = ''
            mkdir -p ${secretsDir}
            cd ${secretsDir}
            openssl rand -base64 48 > jwt
            openssl rand -base64 48 > crypt
            printf %s admin_password | argon2 "$(openssl rand -hex 8)" -id -e | tr -d '\n' > admin-password
            ssh-keygen -q -t ed25519 -N "" -f project-ssh-key
            nix --extra-experimental-features nix-command key generate-secret --key-name main | cut -d: -f2 | tr -d '\n' > cache-key
            printf %s ${workerToken} > worker-token
          '';
        };

        services.postgresql.package = pkgs.postgresql_19;

        services.gradient = {
          enable = true;
          localWorker = false;
          worker.capabilities = {
            eval = true;
            build = false;
          };
          packages = {
            server = packages.gradient;
            frontend = packages.gradient-frontend;
          };
          domain = "server";
          useTls = false;
          reverseProxy.nginx.enable = true;
          postgres = {
            enable = true;
            sharedBuffers = "${toString (config.virtualisation.memorySize / 4)}MB";
            effectiveCacheSize = "${toString (config.virtualisation.memorySize * 3 / 4)}MB";
            workMem = "64MB";
            maintenanceWorkMem = "1GB";
          };
          database = {
            maxConnections = 64;
            cache.maxConnections = 64;
          };
          proto.public = true;
          outbound.allowedNonPublicNetworkTargets = [ "client" ];
          secrets = {
            jwtFile = "${secretsDir}/jwt";
            cryptFile = "${secretsDir}/crypt";
          };

          state = {
            users.admin = {
              email = "admin@example.com";
              password_file = "${secretsDir}/admin-password";
              superuser = true;
            };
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
            caches.main = {
              signing_key_file = "${secretsDir}/cache-key";
              projects = [ "benchmark" ];
              public = true;
              created_by = "admin";
              upstream_caches = [ ];
            };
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
