# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

inputs:
{
  pkgs,
  options,
  secretsDir,
  ...
}:
let
  packages = inputs.gradient.packages.${pkgs.stdenv.hostPlatform.system};
in
{
  imports = [
    inputs.gradient.nixosModules.gradient
    ./postgres_vm_settings.nix
  ];

  _module.args.secretsDir = "/var/lib/gradient-test-secrets";

  systemd.services.gradient-test-secrets = {
    requiredBy = [ "gradient-server.service" ];
    before = [ "gradient-server.service" ];
    path = [
      pkgs.libargon2
      pkgs.openssl
      pkgs.nix
    ];
    unitConfig.ConditionPathExists = "!${secretsDir}";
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
      nix --extra-experimental-features nix-command key generate-secret --key-name main | cut -d: -f2 | tr -d '\n' > cache-key
    '';
  };

  services.postgresql.package = pkgs.postgresql_19;

  # The Gradient module writes an nginx configuration that two newer gixy checks reject. They change nothing at runtime.
  services.nginx.checkConfig.skips = options.services.nginx.checkConfig.skips.default ++ [
    "worker_rlimit_nofile_vs_connections"
    "hash_without_default"
  ];

  services.gradient = {
    enable = true;
    localWorker = false;
    packages = {
      server = packages.gradient;
      frontend = packages.gradient-frontend;
    };
    domain = "server";
    useTls = false;
    reverseProxy.nginx.enable = true;
    postgres = {
      enable = true;
      sharedBuffers = null;
      effectiveCacheSize = null;
      workMem = null;
      maintenanceWorkMem = null;
    };
    database = {
      maxConnections = 64;
      cache.maxConnections = 64;
    };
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
      caches.main = {
        signing_key_file = "${secretsDir}/cache-key";
        public = true;
        created_by = "admin";
        pull_through = false;
        upstream_caches = [ ];
      };
    };
  };
}
