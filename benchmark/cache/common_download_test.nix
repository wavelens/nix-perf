# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  storageVmDelayMs ? 0,
}:
let
  packages = {
    emacs = pkgs.emacs-nox;
    inherit (pkgs)
      ffmpeg
      firefox
      gimp
      inkscape
      vlc
      ;
  };
  storage = import ./cache_storage.nix { inherit pkgs lib; };
in
{
  steps = ./test_steps.py;
  machines = {
    server = {
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 32 * 1024;
      configuration.environment.etc = lib.mapAttrs' (
        name: package: lib.nameValuePair "package-links/${name}" { source = package; }
      ) packages;
    };
    storage = {
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 32 * 1024;
      configuration = storage.garageSettings { inherit storageVmDelayMs; };
    };
    client = {
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 32 * 1024;
    };
  };
  possibleInputs = lib.attrNames packages;
  metrics = {
    seconds = { };
    client_received_megabytes.unit = "MB";
  };
  timeoutSeconds = 1800;
  expectedMeasurementMinutes = 5;
  knownLimits = [
    "The tools store packages in different places. niks3, gradient-s3 and nix-s3-direct use the S3 storage on a separate virtual machine. harmonia and gradient-file use the disk of the server."
    "Clients of niks3 and nix-s3-direct read directly from the S3 storage. Gradient sends all packages through its own server."
    "nix-s3-direct has no cache server. It shows how fast Nix itself can download from the S3 storage."
    "The S3 storage is Garage on one machine. Results with AWS S3 can differ. The developers of Gradient test with Garage, the developers of niks3 test with RustFS."
    "Every tool compresses packages with its own default settings, so the download sizes differ. nix-s3-direct uses zstd like Gradient and niks3, because the default of Nix is the slower xz."
    "Gradient and niks3 share the same PostgreSQL settings for memory, connections and disk writes, sized for this server. The Gradient developers chose them, not the niks3 developers. Gradient requires PostgreSQL 19 and its NixOS module sets a few more values. niks3 uses the default PostgreSQL version of NixOS."
    "The benchmark doesn't measure uploads. Before the download, the cache software, its database and the S3 storage restart and the file caches inside the virtual machines are emptied. Real caches can respond faster for popular packages."
    "The computer that runs the virtual machines can keep their disks in its memory. Reads from disk are then faster than on a real server, for every tool."
    "One client downloads alone. The results say nothing about many clients at the same time."
    "All virtual machines run on the same computer. The results don't include the limits of a real network."
  ]
  ++
    lib.optional (storageVmDelayMs > 0)
      "Only the S3 storage answers later. The client reaches the server without a delay. This is an advantage for Gradient, because its server answers all requests of the client. Clients of niks3 and nix-s3-direct wait ${toString storageVmDelayMs} ms for every answer.";
}
