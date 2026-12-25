/*
  SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>

  SPDX-License-Identifier: MIT
*/

{
  description = "Trustworthy, reproducible benchmarks for the Nix ecosystem";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs =
    {
      self,
      nixpkgs,
      flake-utils,
      ...
    }:
    flake-utils.lib.eachSystem [ "x86_64-linux" "aarch64-linux" "aarch64-darwin" ] (
      system:
      let
        pkgs = import nixpkgs { inherit system; };
      in
      {
        checks.reuse = import ./nix/tests/reuse.nix {
          inherit pkgs;
          inherit (pkgs) lib;
        };
        formatter = pkgs.nixfmt;
      }
    )
    // {
      lib = import ./nix/lib { inherit (nixpkgs) lib; };
    };
}
