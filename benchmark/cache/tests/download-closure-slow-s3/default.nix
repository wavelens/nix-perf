# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
import ../../common_download_test.nix {
  inherit pkgs lib;
  storageVmDelayMs = 20;
}
// {
  name = "Download Closure Slow S3 Test";
  description = "Download a package and all its dependencies from a binary cache into an empty Nix store. The package is one of six programs, each 1-2 GB unpacked. The S3 storage answers 20 ms later, like a storage in another data center. harmonia and gradient-file don't use this storage.";
}
