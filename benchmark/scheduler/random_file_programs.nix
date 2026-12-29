# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs }:
pkgs.buildEnv {
  name = "random-file-programs";
  paths = [
    pkgs.coreutils
    pkgs.openssl.bin
  ];
  pathsToLink = [ "/bin" ];
}
