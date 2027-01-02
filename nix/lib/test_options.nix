# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ lib, config, ... }:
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
      description = "Virtual machines of the test. The machine client always exists. With multiple clients, the test scripts use the first one as client.";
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

    storePaths = mkOption {
      type = types.listOf types.package;
      default = [ ];
      description = "Store paths, with their closures, that every virtual machine has before the measurement. A test that builds real packages puts their build inputs here: the virtual machines have no substituters.";
    };

    repositoryNames = mkOption {
      type = types.addCheck (types.nonEmptyListOf types.nonEmptyStr) lib.allUnique;
      default = [ "flake1" ];
      description = "Names of the git repositories with this flake. Each repository has its own input.";
    };

    maxBuildsPerBuilder = positiveOption 32 "Number of packages that every builder can build at the same time. Only schedulers use this.";

    testUseCapacityScheduler = mkOption {
      type = types.bool;
      default = false;
      description = "Whether schedulers use their settings for builders with different CPU cores or memory. If true, Gradient uses its default scheduling policy and every builder can build as many packages at the same time as it has CPU cores. Only schedulers use this.";
    };

    testSpreadCommitPackages = mkOption {
      type = types.bool;
      default = false;
      description = "Whether the scheduler has to be able to build the packages of one commit on several builders. grey-havens then starts one Slurm job per package instead of one per commit. Only schedulers use this.";
    };

    possibleInputs = mkOption {
      type = types.addCheck (types.nonEmptyListOf types.nonEmptyStr) lib.allUnique;
      description = "All inputs that a run can select. The functions prepare, measure and check get the selected input as their argument.";
    };

    steps = mkOption {
      type = types.coercedTo types.path lib.singleton (types.nonEmptyListOf types.path);
      description = "Python file, or a list of Python files, with the functions prepare, measure and check. They run in this order for every measurement.";
    };

    metrics = mkOption {
      description = "Metrics that the function measure saves.";
      type = types.attrsOf (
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
            relevanceDescription = mkOption {
              type = types.nonEmptyStr;
              description = "Why users of the tool care about this value. The website shows this text as \"Why it is important\".";
            };
          };
        }
      );
      default = { };
    };

    topic = mkOption {
      default = null;
      description = "Topic of the test on the overview page of its benchmark type. The page shows one aggregate per topic and tool. Tests without metrics and tests that fit no topic have none.";
      type = types.nullOr (
        types.submodule {
          options = {
            id = mkOption {
              type = types.nonEmptyStr;
              description = "The id of a topic in the file topics.nix of the benchmark type.";
            };
            metric = mkOption {
              type = types.nonEmptyStr;
              description = "The one metric of this test that counts for the topic.";
            };
            includesEvaluation = mkOption {
              type = types.bool;
              description = "Whether this metric is a time that includes the evaluation. All tests of a topic need the same answer.";
            };
          };
        }
      );
    };

    features = mkOption {
      type = types.attrsOf types.nonEmptyStr;
      default = { };
      description = "Nix features that the function measure checks. The website shows which tool supports which feature. The attribute name identifies the feature in Python. The value is the text in the table.";
    };

    featuresRelevanceDescription = mkOption {
      type = types.nonEmptyStr;
      description = "Why users of the tool care about these features. Required if the test checks features. The website shows this text as \"Why it is important\".";
    };

    sizes = mkOption {
      type = types.attrsOf sizeType;
      description = "How much a run measures. The command line option --size selects one of them.";
    };

    resultVersion = positiveOption 1 "Version of the measuring method. Increase it when a change to the test changes its values. The website doesn't compare tools that were measured with different versions.";

    timeoutSeconds = positiveOption 600 "Time limit in seconds for each of the functions prepare, measure and check.";

    testMode = {
      timeoutSeconds = mkOption {
        type = types.ints.positive;
        default = lib.min config.timeoutSeconds 900;
        defaultText = lib.literalExpression "lib.min timeoutSeconds 900";
        description = "Time limit in seconds for each of the functions prepare, measure and check in the test mode (`--test-mode`). The test mode only shows whether a whole run works, so a tool that needs longer there fails early instead of after hours.";
      };
      flake = mkOption {
        type = types.nullOr types.path;
        default = config.flake;
        defaultText = lib.literalExpression "flake";
        description = "Directory with a smaller flake.nix that the machine client serves instead of `flake` in the test mode. It needs the same outputs, and the functions prepare, measure and check must save the same metrics with it.";
      };
    };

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
        machineSets = 3;
        inputsPerMachineSet = 3;
        repetitions = 1;
      };
    };
  };
}
