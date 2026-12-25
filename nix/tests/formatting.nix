# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib }:
pkgs.runCommand "check-nix-formatting" { } ''
  set -euo pipefail

  cd "${../..}"
  ${lib.getExe pkgs.fd} --extension nix --size +2b --exec-batch ${lib.getExe pkgs.nixfmt} --check
  touch "$out"
''
