# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  smallPackagesPerBuild = 10;
  smallPackageBuildCount = 100;
  smallPackageCount = smallPackagesPerBuild * smallPackageBuildCount;
  dependencies = rec {
    many-dependencies = {
      bytes = 1024;
      inherit smallPackageBuildCount;
    };
    one-dependency = many-dependencies // {
      copySmallPackages = true;
    };
  };
  sharedTest = import ../../shared_dependency_test.nix {
    inherit
      pkgs
      lib
      lib-perf
      dependencies
      smallPackagesPerBuild
      ;
  };
in
sharedTest
// {
  name = "Shared Small Dependencies Test";
  description = "Eight commits arrive at the same time. Each has one package and all of them need the same ${toString smallPackageCount} small packages, which were built before. Eight builders are free. The result is the time until all eight packages are built.";
  metrics = {
    eight_packages_many_dependencies_seconds.relevanceDescription = "Real packages often need hundreds of small ones. A new builder or one that deleted its old packages first has to get all of them. The build can't start before the last one has arrived.";
    eight_packages_one_dependency_seconds.relevanceDescription = "The same commits with one dependency that contains the text of all ${toString smallPackageCount} small packages. A builder needs only this one. For tools that send packages to the builders, the difference to the time with many dependencies is the time for sending many packages. 5 seconds is the best possible result.";
  };
  knownLimits = [
    "The dependencies are finished and all machines are idle before the commits arrive. With most tools, one builder already has all small packages, because it built the package that joins them. The other seven have only the ones they built and need a copy of the rest. The builders of tribuchet delete every package after the build, so all eight need a copy of all of them. A scheduler can also build several packages one after another on the same builder."
    "Both kinds of commits evaluate and check the same number of packages. In one case the dependency contains the store paths of the small packages, in the other case only their text."
    "Each build creates ${toString smallPackagesPerBuild} of the small packages as separate outputs with their own store paths, which shortens the preparation."
    "Every small package contains 1 KiB of text. Real packages are larger. The test `shared-large-dependency` measures the effect of the size."
    "Nix, Hydra and tribuchet send the dependencies from the Nix store of the server to the builders. Gradient and nix-grpc-store send them from their binary cache on the server."
    "The builders of grey-havens don't get packages from each other or from the server. One builder has built all dependencies. Each of the others builds all small packages again, one build after another and for both kinds of commits. These builds take most of its time."
    "With a real network, tools that ask for one package after another lose more time."
  ]
  ++ sharedTest.knownLimits;
}
