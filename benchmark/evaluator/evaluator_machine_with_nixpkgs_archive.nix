# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs, lib }:
let
  nixpkgsArchive = pkgs.runCommand "nixpkgs-archive" { } ''
    mkdir $out
    tar --create --gzip --file=$out/nixpkgs.tar.gz --sort=name --mode=u+w --transform='s,^\.,nixpkgs,' \
      --directory=${pkgs.path} .
  '';
in
lib.recursiveUpdate (import ./evaluator_machine.nix) {
  configuration.systemd.services.nixpkgs-archive = {
    wantedBy = [ "multi-user.target" ];
    serviceConfig.ExecStart = "${lib.getExe pkgs.darkhttpd} ${nixpkgsArchive} --port 8000";
  };
}
