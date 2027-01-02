# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  largeMebibytes = 512;
  dependencies = {
    large-dependency.bytes = largeMebibytes * 1024 * 1024;
    small-dependency.bytes = 1024;
  };
  sharedTest = import ../../shared_dependency_test.nix {
    inherit
      pkgs
      lib
      lib-perf
      dependencies
      ;
    # 16 MiB instead of 512 MiB: the test mode shows whether the run works, not how long the copy takes.
    testModeDependencies = dependencies // {
      large-dependency.bytes = 16 * 1024 * 1024;
    };
  };
in
sharedTest
// {
  name = "Shared Large Dependency Test";
  description = "Eight commits arrive at the same time. Each has one package and all of them need the same dependency with ${toString largeMebibytes} MiB, which was built before. Eight builders are free. The result is the time until all eight packages are built.";
  topic = {
    id = "moving-build-results";
    metric = "eight_packages_large_dependency_seconds";
    includesEvaluation = true;
  };
  metrics = {
    eight_packages_large_dependency_seconds.relevanceDescription = "After an update of a compiler or another large package, many builds need the new version at the same time. Every builder has to get it before its build can start.";
    eight_packages_small_dependency_seconds.relevanceDescription = "The same commits with a dependency of 1 KiB. The difference to the time with the large dependency is the additional time that the size of the dependency causes. 5 seconds is the best possible result.";
  };
  knownLimits = [
    "The dependency is finished and all machines are idle before the commits arrive. The builder that built the dependency usually keeps it, so the other seven builders need a copy. The builders of tribuchet delete it after the build, so all eight need a copy. A scheduler can also build several packages one after another on a builder that already has the dependency."
    "The large dependency has ${toString largeMebibytes} files with 1 MiB of text each. zstd compresses it to about 19% of its size. The libraries of LLVM 21 have a similar size and compress equally well."
    "Nix, Hydra, grey-havens and tribuchet send the dependency from the Nix store of the server to the builders. Gradient and nix-grpc-store send it from their binary cache on the server. All of them except Nix and grey-havens compress it with zstd."
  ]
  ++ sharedTest.knownLimits;
}
