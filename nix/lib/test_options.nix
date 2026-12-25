# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ lib, ... }:
let
  inherit (lib) mkOption types;

  positiveOption =
    default: description:
    mkOption {
      type = types.ints.positive;
      inherit default description;
    };

  sizeType = types.submodule {
    options = {
      machineSets = mkOption {
        type = types.ints.positive;
        description = "Number of independent machine sets.";
      };
      inputsPerMachineSet = mkOption {
        type = types.ints.positive;
        description = "Number of inputs for each machine set.";
      };
      repetitions = mkOption {
        type = types.ints.positive;
        description = "Number of measurements for each tool and input.";
      };
    };
  };
in
{
  options = {
    name = mkOption {
      type = types.nonEmptyStr;
      description = "Name of the test on the website.";
    };

    description = mkOption {
      type = types.nonEmptyStr;
      description = "What the test measures. The website shows this text below the name.";
    };

    machines = mkOption {
      description = "Virtual machines of the test. The machine client always exists.";
      default = { };
      type = types.attrsOf (
        types.submodule {
          options = {
            machineCount = positiveOption 1 "Number of identical virtual machines. Multiple machines use names that end in a number. Examples are builder1 and builder2.";
            cpuCores = positiveOption 2 "Number of CPU cores.";
            memoryMiB = positiveOption 2048 "Memory in MiB.";
            diskMiB = positiveOption 8192 "Disk size in MiB.";
            configuration = mkOption {
              type = types.deferredModule;
              default = { };
              description = "NixOS configuration that is the same for all tools.";
            };
          };
        }
      );
    };

    build = mkOption {
      type = types.nullOr types.package;
      default = null;
      description = "The package for the test to build. The flake output is `legacyPackages.<system>.<test>`.";
    };

    flake = mkOption {
      type = types.nullOr types.path;
      default = null;
      description = "Directory with a flake.nix that the machine client serves as a git repository.";
    };

    repositoryCount = positiveOption 1 "Number of git repositories with this flake. Each repository has its own name (flake1, flake2 and so on) and its own input.";

    possibleInputs = mkOption {
      type = types.addCheck (types.nonEmptyListOf types.nonEmptyStr) lib.allUnique;
      description = "All inputs that a run can select. The functions prepare, measure and check get the selected input as their argument.";
    };

    steps = mkOption {
      type = types.path;
      description = "Python file with the functions prepare, measure and check. They run in this order for every measurement.";
    };

    metrics = mkOption {
      description = "Metrics that the function measure saves.";
      type = types.addCheck (types.attrsOf (
        types.submodule {
          options = {
            unit = mkOption {
              type = types.nonEmptyStr;
              default = "seconds";
              description = "Unit of the metric.";
            };
            better = mkOption {
              type = types.enum [
                "lower"
                "higher"
              ];
              default = "lower";
              description = "Which values are better.";
            };
            smallestRelevantDifference = mkOption {
              type = types.numbers.positive;
              default = 0.05;
              description = "Differences below this share do not matter in practice. 0.05 means 5%.";
            };
          };
        }
      )) (metrics: metrics != { });
    };

    sizes = mkOption {
      type = types.attrsOf sizeType;
      description = "How much a run measures. The command line option --size selects one of them.";
    };

    timeoutSeconds = positiveOption 600 "Time limit in seconds for each of the functions prepare, measure and check.";

    expectedMeasurementMinutes = positiveOption 1 "The typical duration of one measurement, in minutes. The minimum time limit that an AWS run accepts and the time limit of the Gradient app derive from this value.";

    duplicateTool = mkOption {
      type = types.nullOr types.nonEmptyStr;
      default = null;
      description = "Tool that is measured twice to find out how noisy the run is. The default is the first tool.";
    };

    knownLimits = mkOption {
      type = types.nonEmptyListOf types.nonEmptyStr;
      description = "What the results of this test do not show.";
    };
  };

  config = {
    machines.client = { };
    sizes = lib.mapAttrs (_: lib.mkDefault) {
      single = {
        machineSets = 1;
        inputsPerMachineSet = 1;
        repetitions = 1;
      };
      small = {
        machineSets = 3;
        inputsPerMachineSet = 1;
        repetitions = 2;
      };
      full = {
        machineSets = 5;
        inputsPerMachineSet = 5;
        repetitions = 5;
      };
    };
  };
}
