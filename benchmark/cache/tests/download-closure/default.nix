# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib, ... }:
import ../../common_download_test.nix { inherit pkgs lib; }
// {
  name = "Download Closure Test";
  description = "Download a package and all its dependencies from a binary cache into an empty Nix store. The package is one of six programs, each 1-2 GB unpacked.";
}
