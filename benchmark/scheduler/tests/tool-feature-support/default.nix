# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  features = lib-perf.nixFeatureLabels // {
    recursive-nix = "Recursive Nix";
  };
  configuration = {
    imports = [ ../../../../nix/machines/all_nix_features.nix ];
    system.extraDependencies = [ pkgs.nix ];
  };
in
{
  name = "Feature Support Test";
  description = "Evaluate and build one small package for each Nix feature. A CI system supports a feature if it reports the build as successful.";
  steps = ./check_features.py;
  flake = lib-perf.writeSingleFeatureFlake pkgs;
  repositoryNames = lib.attrNames features;
  inherit features;
  featuresRelevanceDescription = "Flakes that use an unsupported feature often need changes before this tool can build them.";
  machines = {
    server = {
      inherit configuration;
      cpuCores = 4;
      memoryMiB = 8 * 1024;
      diskMiB = 32 * 1024;
    };
    builder = {
      inherit configuration;
      cpuCores = 2;
      memoryMiB = 4 * 1024;
      diskMiB = 16 * 1024;
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  sizes = lib.genAttrs [ "small" "full" ] (_: {
    machineSets = 1;
    inputsPerMachineSet = 1;
    repetitions = 1;
  });
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 15;
  knownLimits = [
    "The server must not build packages itself. If a feature fails, the test allows builds on the server and tries again. A yellow check mark means that only the second try worked."
    "A check mark means that one small package worked. It doesn't mean that every use of the feature works."
    "The test trusts the result that the CI system reports. It doesn't read the built file."
    "A cross can also mean that the CI system had no result after 180 seconds. The list of errors shows the reason."
    "All experimental features are on in the Nix settings of the server and the builder."
    "Hydra refuses import from derivation by default. The benchmark allows it."
  ];
}
