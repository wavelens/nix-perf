# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

# Real packages for the dispatch mirror tests and the test
# real-package-evaluation-speed. The dispatch mirror test seeds the
# virtual machines with their build inputs, and the flake that the client
# serves salts them, so every measurement compiles exactly these packages.
# A test with N packages takes the first N of the list: the kernel, then the
# browser and the compilers, then the rest by build time.
let
  packageNames = [
    "linux"
    "firefox-unwrapped"
    "ghc"
    "llvmPackages.llvm"
    "gcc-unwrapped"
    "rustc-unwrapped"
    "go"
    "nodejs"
    "openjdk"
    "qt6.qtbase"
    "mesa"
    "gtk4"
    "qemu"
    "systemd"
    "python3"
    "glibc"
    "perl"
    "ruby"
    "erlang"
    "ocaml"
    "emacs"
    "ffmpeg"
    "grpc"
    "boost"
    "postgresql"
    "binutils-unwrapped"
    "cmake"
    "icu"
    "protobuf"
    "openssl"
    "git"
    "curl"
  ];

  attributePath = name: builtins.filter builtins.isString (builtins.split "\\." name);

  takeNames = count: builtins.genList (index: builtins.elemAt packageNames index) count;

  mkBasicDrv =
    {
      name,
      system,
      deps,
    }:
    derivation {
      inherit name system;
      builder = "/bin/sh";
      args = [
        "-c"
        (builtins.concatStringsSep "\n" ((map (dep: "echo ${dep}") deps) ++ [ "echo > $out" ]))
      ];
    };
in
rec {
  inherit packageNames takeNames;

  # The last part of the attribute path: qtbase for qt6.qtbase.
  shortName =
    name:
    let
      parts = attributePath name;
    in
    builtins.elemAt parts (builtins.length parts - 1);

  getPackage =
    pkgs: name: builtins.foldl' (set: attribute: set.${attribute}) pkgs (attributePath name);

  # A copy of the package with another derivation hash and the same build.
  saltPackage =
    salt: package:
    package.overrideAttrs (_: {
      NIX_PERF_SALT = salt;
    });

  # The build inputs of the first count packages: what a machine without
  # substituters needs to build them.
  inputsOf = pkgs: count: map (name: (getPackage pkgs name).inputDerivation) (takeNames count);

  # One small derivation per salted package, with a stable name for the count
  # of built packages, and a root that depends on all of them.
  mkMirrorRoot =
    {
      pkgs,
      count,
      salt,
      system,
    }:
    let
      names = takeNames count;
      mirrors = builtins.genList (
        index:
        let
          name = builtins.elemAt names index;
        in
        mkBasicDrv {
          name = "mirror-${toString (index + 1)}-${shortName name}";
          inherit system;
          deps = [ (saltPackage salt (getPackage pkgs name)) ];
        }
      ) count;
    in
    mkBasicDrv {
      name = "graph-mirror-${toString count}";
      inherit system;
      deps = mirrors;
    };
}
