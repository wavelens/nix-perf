# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

inputs:
{
  pkgs,
  lib,
  nodes,
  repositoryNames,
  secretsDir,
  ...
}:
{
  imports = [ (import ./gradient_ci_server.nix inputs) ];

  environment.etc.gitconfig.text = lib.mkDefault "[safe]\n  directory = *\n";

  systemd.services.gradient-test-secrets = {
    path = [ pkgs.openssh ];
    script = lib.mkAfter ''
      ssh-keygen -q -t ed25519 -N "" -f project-ssh-key
      cut -d: -f2 /etc/gradient-worker-peers | tr -d '\n' > worker-token
    '';
  };

  services.gradient = {
    proto.public = true;
    outbound.allowedNonPublicNetworkTargets = lib.attrNames nodes;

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
      workers = lib.mapAttrs (_: node: {
        worker_id = node.services.gradient.worker.id;
        projects = [ "benchmark" ];
        token_file = "${secretsDir}/worker-token";
        created_by = "admin";
      }) (lib.filterAttrs (_: node: node.services.gradient.worker.enable or false) nodes);
    };
  };
}
