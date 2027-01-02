# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ lib, inputs }:
let
  duplicateSuffix = "-duplicate";

  mirrorGraph = import ./mirror_graph.nix;

  readTopics = file: lib.optionalAttrs (builtins.pathExists file) (import file);

  listDirectoryNames =
    path:
    lib.optionals (builtins.pathExists path) (
      lib.attrNames (lib.filterAttrs (_: kind: kind == "directory") (builtins.readDir path))
    );

  isConfigured = path: lib.trim (builtins.readFile (path + "/default.nix")) != "";

  evaluateOptions =
    {
      optionsModule,
      path,
      arguments,
    }:
    (lib.evalModules {
      modules = [
        optionsModule
        (lib.setDefaultModuleLocation path { config = import path arguments; })
      ];
    }).config;

  vmNames =
    machineName: machine:
    if machine.machineCount == 1 then
      [ machineName ]
    else
      lib.genList (index: "${machineName}${toString (index + 1)}") machine.machineCount;

  machineNameWithoutNumber = name: lib.head (builtins.match "(.*[^0-9])[0-9]*" name);

  makeArguments = pkgs: {
    inherit
      pkgs
      lib
      lib-perf
      inputs
      ;
  };

  readTestOptions =
    pkgs: path:
    evaluateOptions {
      optionsModule = ./test_options.nix;
      inherit path;
      arguments = makeArguments pkgs;
    };

  lib-perf = {
    inherit (import ./dependency_graph.nix) mkGraph mkGraphRoot mkGraphRoots;

    mirror = import ./mirror_packages.nix;
    inherit mirrorGraph;

    writeBenchmarkGraphRepo =
      {
        pkgs,
        breadth,
        depth,
        sharedBottomLayerCount ? 0,
      }:
      pkgs.runCommand "graph-${toString breadth}x${toString depth}-flake" { } ''
        mkdir $out
        cp ${./derivation_graph_flake/flake.nix} $out/flake.nix
        cp ${./dependency_graph.nix} $out/dependency_graph.nix
        echo ${
          lib.escapeShellArg (builtins.toJSON { inherit breadth depth sharedBottomLayerCount; })
        } > $out/graph_size.json
      '';

    writeBenchmarkMirrorRepo =
      { pkgs, packageCount }:
      pkgs.runCommand "mirror-${toString packageCount}-flake" { } ''
        mkdir $out
        cp ${./mirror_flake/flake.nix} $out/flake.nix
        cp ${./mirror_graph.nix} $out/mirror_graph.nix
        cp ${mirrorGraph.graphFile pkgs.stdenv.hostPlatform.system packageCount} $out/mirror.json
      '';

    writeImportGraphRepo =
      {
        pkgs,
        breadth,
        depth,
        sharedBottomLayerCount ? 0,
      }:
      pkgs.runCommand "import-graph-${toString breadth}x${toString depth}-flake" { } ''
        mkdir $out
        cp ${./imported_file_graph_flake/flake.nix} $out/flake.nix
        echo ${
          lib.escapeShellArg (builtins.toJSON { inherit breadth depth sharedBottomLayerCount; })
        } > $out/graph_size.json
      '';

    writeManyJobFlakeRepo =
      {
        pkgs,
        jobCount,
        sharedLayerCount,
        additionsPerDerivation,
      }:
      pkgs.runCommand "many-job-flake" { } ''
        mkdir $out
        cp ${./job_dependency_graph_flake/flake.nix} $out/flake.nix
        echo ${
          lib.escapeShellArg (builtins.toJSON { inherit jobCount sharedLayerCount additionsPerDerivation; })
        } > $out/graph_size.json
      '';

    writePrintAndDiscardJobFlakeRepo =
      {
        pkgs,
        packageCount,
        linesPerPackage,
      }:
      pkgs.runCommand "print-and-discard-job-flake" { } ''
        mkdir $out
        cp ${./print_and_discard_job_flake/flake.nix} $out/flake.nix
        echo ${
          lib.escapeShellArg (builtins.toJSON { inherit packageCount linesPerPackage; })
        } > $out/log_size.json
      '';

    writeRandomFilesJobFlakeRepo =
      {
        pkgs,
        programs,
        totalBytes,
        smallFileBytes,
        jobNames ? [ "job" ],
      }:
      pkgs.runCommand "random-files-job-flake" { } ''
        mkdir $out
        cp ${./random_files_job_flake/flake.nix} $out/flake.nix
        echo ${
          lib.escapeShellArg (
            builtins.toJSON {
              programs = "${programs}";
              inherit totalBytes smallFileBytes jobNames;
            }
          )
        } > $out/result_size.json
      '';

    writeSharedDependencyJobFlakeRepo =
      {
        pkgs,
        programs,
        secondsPerPackage,
        smallPackagesPerBuild,
        dependencies,
      }:
      pkgs.runCommand "shared-dependency-job-flake" { } ''
        mkdir $out
        cp ${./shared_dependency_job_flake/flake.nix} $out/flake.nix
        cp ${./build_attempt_log.sh} $out/build_attempt_log.sh
        echo ${
          lib.escapeShellArg (
            builtins.toJSON {
              programs = "${programs}";
              inherit secondsPerPackage smallPackagesPerBuild dependencies;
            }
          )
        } > $out/package_settings.json
      '';

    writeDependencyChainJobFlakeRepo =
      {
        pkgs,
        packagesPerDependencyGroup,
        dependencyGroupCountsPerChain,
        buildsPerChain,
        # Only for the smaller flake of the test mode: the dependency counts per chain that the metrics name.
        metricDependencyCountsPerChain ? null,
      }:
      pkgs.runCommand "dependency-chain-job-flake" { } ''
        mkdir $out
        cp ${./dependency_chain_job_flake/flake.nix} $out/flake.nix
        echo ${
          lib.escapeShellArg (
            builtins.toJSON (
              {
                inherit packagesPerDependencyGroup dependencyGroupCountsPerChain buildsPerChain;
              }
              // lib.optionalAttrs (metricDependencyCountsPerChain != null) {
                inherit metricDependencyCountsPerChain;
              }
            )
          )
        } > $out/dependency_build_counts.json
      '';

    writeJobCountFlakeRepo =
      { pkgs, jobCountsByRepo }:
      pkgs.runCommand "independent-package-job-flake" { } ''
        mkdir $out
        cp ${./independent_package_job_flake/flake.nix} $out/flake.nix
        echo ${lib.escapeShellArg (builtins.toJSON jobCountsByRepo)} > $out/repository_job_counts.json
      '';

    writeSleepJobFlakeRepo =
      {
        pkgs,
        packageCount,
        secondsPerPackage,
      }:
      pkgs.runCommand "sleep-job-flake" { } ''
        mkdir $out
        cp ${./sleep_job_flake/flake.nix} $out/flake.nix
        echo ${
          lib.escapeShellArg (
            builtins.toJSON {
              coreutils = "${pkgs.coreutils}";
              inherit packageCount secondsPerPackage;
            }
          )
        } > $out/sleep_settings.json
      '';

    writeResourceUseJobFlakeRepo =
      { pkgs, packagesByRepo }:
      pkgs.runCommand "resource-use-job-flake" { } ''
        mkdir $out
        cp ${./resource_use_job_flake/flake.nix} $out/flake.nix
        cp ${./build_attempt_log.sh} $out/build_attempt_log.sh
        echo ${
          lib.escapeShellArg (
            builtins.toJSON {
              coreutils = "${pkgs.coreutils}";
              inherit packagesByRepo;
            }
          )
        } > $out/package_settings.json
      '';

    writeFailingDependentJobFlakeRepo =
      {
        pkgs,
        dependentCountsByRepo,
        secondsUntilFailure,
      }:
      pkgs.runCommand "failing-dependent-job-flake" { } ''
        mkdir $out
        cp ${./failing_dependent_job_flake/flake.nix} $out/flake.nix
        cp ${./build_attempt_log.sh} $out/build_attempt_log.sh
        echo ${
          lib.escapeShellArg (
            builtins.toJSON {
              coreutils = "${pkgs.coreutils}";
              inherit dependentCountsByRepo secondsUntilFailure;
            }
          )
        } > $out/failure_settings.json
      '';

    writeMemoryTestJobFlakeRepo =
      {
        pkgs,
        jobCounts,
        layerCount,
        dependenciesPerJob,
        variablesPerJob,
      }:
      assert lib.all (count: lib.mod count layerCount == 0 && count / layerCount >= dependenciesPerJob) (
        lib.attrValues jobCounts
      );
      pkgs.runCommand "memory-test-job-flake" { } ''
        mkdir $out
        cp ${./memory_test_job_flake/flake.nix} $out/flake.nix
        echo ${
          lib.escapeShellArg (
            builtins.toJSON {
              inherit
                jobCounts
                layerCount
                dependenciesPerJob
                variablesPerJob
                ;
            }
          )
        } > $out/job_counts.json
      '';

    writeModuleOptionCountsJobFlakeRepo =
      {
        pkgs,
        moduleCount,
        optionsPerGroup,
        optionGroupCountsByRepo,
      }:
      pkgs.runCommand "generated-option-values-job-flake" { } ''
        mkdir $out
        cp ${./generated_option_values_job_flake/flake.nix} $out/flake.nix
        cp ${./generated_module_configuration.nix} $out/generated_module_configuration.nix
        cp -r ${pkgs.path + "/lib"} $out/lib
        echo ${
          lib.escapeShellArg (
            builtins.toJSON { inherit moduleCount optionsPerGroup optionGroupCountsByRepo; }
          )
        } > $out/module_option_group_counts.json
      '';

    writeConfigJobsFlakeRepo =
      {
        pkgs,
        configurationCount,
        moduleCount,
        groupCount,
      }:
      pkgs.runCommand "independent-configuration-job-flake" { } ''
        mkdir $out
        cp ${./independent_configuration_job_flake/flake.nix} $out/flake.nix
        cp ${./generated_module_configuration.nix} $out/generated_module_configuration.nix
        cp -r ${pkgs.path + "/lib"} $out/lib
        echo ${
          lib.escapeShellArg (builtins.toJSON { inherit configurationCount moduleCount groupCount; })
        } > $out/configuration_module_option_counts.json
      '';

    writeOverlayJobFlakeRepo =
      { pkgs, importCountsByRepo }:
      pkgs.runCommand "overlay-job-flake" { } ''
        mkdir $out
        cp ${./overlay_job_flake/flake.nix} $out/flake.nix
        echo ${lib.escapeShellArg (builtins.toJSON importCountsByRepo)} > $out/nixpkgs_import_counts.json
      '';

    writeNixpkgsMonorepo =
      { pkgs, jobCount }:
      let
        jobNames = import ./evenly_spaced_package_names.nix {
          inherit pkgs;
          count = jobCount;
        };
      in
      pkgs.runCommand "nixpkgs-monorepo" { } ''
        cp -r --no-preserve=mode ${pkgs.path} $out
        cp ${./nixpkgs_monorepo_flake/flake.nix} $out/flake.nix
        echo ${lib.escapeShellArg (builtins.toJSON jobNames)} > $out/job_names.json
      '';

    writeRealPackageJobFlake =
      { pkgs, packageCount }:
      assert packageCount <= lib.length (import ./mirror_packages.nix).packageNames;
      pkgs.runCommand "real-package-job-flake" { } ''
        mkdir $out
        cp ${./real_package_job_flake/flake.nix} $out/flake.nix
        cp ${./mirror_packages.nix} $out/mirror_packages.nix
        echo ${toString packageCount} > $out/package_count.json
      '';

    writeManyRemoteCachePackagesFlakeRepo =
      { pkgs, dependencyCountsByRepo }:
      pkgs.runCommand "remote-cache-dependency-job-flake" { } ''
        mkdir $out
        cp ${./remote_cache_dependency_job_flake/flake.nix} $out/flake.nix
        echo ${lib.escapeShellArg (builtins.toJSON dependencyCountsByRepo)} > $out/dependency_counts.json
      '';

    writeSelfSourceJobFlake =
      pkgs:
      pkgs.runCommand "self-source-job-flake" { } ''
        mkdir $out
        cp ${./self_source_job_flake/flake.nix} $out/flake.nix
      '';

    writeFilteredFolderSourcePackagesFlake =
      {
        pkgs,
        folderCount,
        filesPerFolder,
        selectedFilePrefix,
      }:
      pkgs.runCommand "filtered-source-job-flake" { } ''
        mkdir $out
        cp ${./filtered_source_job_flake/flake.nix} $out/flake.nix
        echo ${
          lib.escapeShellArg (builtins.toJSON { inherit folderCount filesPerFolder selectedFilePrefix; })
        } > $out/folder_file_counts_and_name_prefix.json
      '';

    writeManyGeneratedFilesJobFlakeRepo =
      {
        pkgs,
        packageCount,
        fileCounts,
      }:
      assert lib.all (count: lib.mod packageCount count == 0) (lib.attrValues fileCounts);
      pkgs.runCommand "generated-nix-flake" { nativeBuildInputs = [ pkgs.python3 ]; } ''
        mkdir $out
        cp ${./generated_nix_flake/flake.nix} $out/flake.nix
        python3 -I ${./generated_nix_flake/write_nix_files.py} $out ${
          lib.escapeShellArg (builtins.toJSON { inherit packageCount fileCounts; })
        }
      '';

    writeLockFileJobFlakeRepo =
      {
        pkgs,
        lockFileCount,
        packagesPerLockFile,
      }:
      pkgs.runCommand "lock-file-job-flake" { nativeBuildInputs = [ pkgs.python3 ]; } ''
        mkdir $out
        cp ${./lock_file_job_flake/flake.nix} $out/flake.nix
        python3 -I ${./lock_file_job_flake/write_lock_files.py} $out/lock-files ${
          lib.escapeShellArg (builtins.toJSON { inherit lockFileCount packagesPerLockFile; })
        }
      '';

    writeRequirementsFileJobFlakeRepo =
      {
        pkgs,
        packageCount,
        linesPerFile,
      }:
      pkgs.runCommand "requirements-file-job-flake" { nativeBuildInputs = [ pkgs.python3 ]; } ''
        mkdir $out
        cp ${./requirements_file_job_flake/flake.nix} $out/flake.nix
        echo ${toString packageCount} > $out/package_count.json
        python3 -I ${./requirements_file_job_flake/write_requirements_files.py} $out/requirements ${toString packageCount} ${toString linesPerFile}
      '';

    writePackageTextChainJobFlakeRepo =
      {
        pkgs,
        textKiBPerChain,
        buildsPerChain,
      }:
      pkgs.runCommand "package-text-chain-job-flake" { nativeBuildInputs = [ pkgs.python3 ]; } ''
        mkdir $out
        cp ${./package_text_chain_job_flake/flake.nix} $out/flake.nix
        echo ${
          lib.escapeShellArg (builtins.toJSON { inherit textKiBPerChain buildsPerChain; })
        } > $out/chains.json
        ${lib.concatMapStringsSep "\n" (textKiB: ''
          python3 -I ${./package_text_job_flake/write_npm_lock_file.py} $out/text-${toString textKiB}.json ${toString (textKiB * 1024)}
        '') (lib.unique textKiBPerChain)}
      '';

    writePackageTextJobFlakeRepo =
      {
        pkgs,
        packageCount,
        textKiBByRepo,
      }:
      pkgs.runCommand "package-text-job-flake" { nativeBuildInputs = [ pkgs.python3 ]; } ''
        mkdir $out
        cp ${./package_text_job_flake/flake.nix} $out/flake.nix
        echo ${toString packageCount} > $out/package_count.json
        ${lib.concatMapAttrsStringSep "\n" (name: textKiB: ''
          python3 -I ${./package_text_job_flake/write_npm_lock_file.py} $out/${name}.json ${toString (textKiB * 1024)}
        '') textKiBByRepo}
      '';

    writeSharedDependencyCountJobFlakeRepo =
      {
        pkgs,
        packageCount,
        dependencyCount,
        dependencyCountsByRepo,
      }:
      pkgs.runCommand "shared-dependency-count-job-flake" { } ''
        mkdir $out
        cp ${./shared_dependency_count_job_flake/flake.nix} $out/flake.nix
        echo '{ "packages": ${toString packageCount}, "dependencies": ${toString dependencyCount} }' > $out/package_counts.json
        ${lib.concatMapAttrsStringSep "\n" (
          name: count: "echo ${toString count} > $out/${name}.json"
        ) dependencyCountsByRepo}
      '';

    writeTryEvalFlakeRepo =
      {
        pkgs,
        packageCount,
        checksPerPackage,
        repositoriesWithErrors,
      }:
      pkgs.runCommand "try-eval-flake" { } ''
        mkdir $out
        cp ${./try_eval_flake/flake.nix} $out/flake.nix
        cp ${
          builtins.toFile "settings.json" (
            builtins.toJSON {
              inherit
                packageCount
                checksPerPackage
                repositoriesWithErrors
                ;
            }
          )
        } $out/settings.json
      '';

    writeManyInputUsageFlakes =
      {
        pkgs,
        archiveServerUrl,
        roundCount,
        inputCountsByRepo,
        filesPerInput,
        bytesPerFile,
      }:
      pkgs.runCommand "flake-inputs-job-flake"
        {
          outputs = [
            "out"
            "archives"
          ];
          nativeBuildInputs = [
            pkgs.nix
            pkgs.python3
          ];
          settings = builtins.toJSON {
            inherit
              archiveServerUrl
              roundCount
              inputCountsByRepo
              filesPerInput
              bytesPerFile
              ;
          };
        }
        ''
          python3 -I ${./flake_inputs_job_flake/create_flake_input_archives.py} "$settings" $out/rounds $archives
          cp ${./flake_inputs_job_flake/packages.nix} $out/packages.nix
        '';

    writeSingleFeatureFlake =
      pkgs:
      pkgs.runCommand "single-feature-flake" { } ''
        cp -r --no-preserve=mode ${./single_feature_flake} $out
        echo ${lib.escapeShellArg (builtins.toJSON "${pkgs.nix}")} > $out/nix_package.json
      '';

    nixFeatureLabels = import ./single_feature_flake/feature_labels.nix;

    writeBenchmarkDefinition =
      {
        pkgs,
        type,
        testPath,
        toolPaths,
      }:
      let
        testName = baseNameOf testPath;
        test = readTestOptions pkgs testPath;
        tools = lib.mapAttrs (
          _: path:
          evaluateOptions {
            optionsModule = ./tool_options.nix;
            inherit path;
            arguments = makeArguments pkgs;
          }
        ) toolPaths;

        duplicateTool =
          if tools ? ${toString test.duplicateTool} then
            test.duplicateTool
          else
            lib.head (lib.attrNames tools);

        checkTool =
          name: tool:
          let
            testMachines = lib.attrNames test.machines;
            unknownMachines = lib.subtractLists (testMachines ++ map machineNameWithoutNumber testMachines) (
              lib.attrNames tool.machines
            );
          in
          lib.throwIf (name == "all" || lib.hasSuffix duplicateSuffix name)
            "${type}: a tool can't have the name ${name}."
            lib.throwIf
            (unknownMachines != [ ])
            "${type}/${name}: the test ${testName} doesn't have the machines ${toString unknownMachines}."
            tool;

        definition = {
          schema_version = 1;
          inherit type;
          test = testName;
          inherit (test) name description;
          machines = lib.mapAttrs (machineName: machine: {
            vm_names = vmNames machineName machine;
            cpu_cores = machine.cpuCores;
            memory_mib = machine.memoryMiB;
            disk_mib = machine.diskMiB;
          }) test.machines;
          tools = lib.mapAttrs (name: tool: {
            inherit (tool) version;
            start_program = lib.getExe (
              import ./virtual_machines.nix {
                inherit
                  pkgs
                  lib
                  test
                  vmNames
                  machineNameWithoutNumber
                  ;
                tool = checkTool name tool;
                name = "${type}-${name}-${testName}";
              }
            );
          }) tools;
          duplicate_tool = duplicateTool;
          possible_inputs = test.possibleInputs;
          timeout_seconds = test.timeoutSeconds;
          test_mode_timeout_seconds = test.testMode.timeoutSeconds;
          expected_measurement_minutes = test.expectedMeasurementMinutes;
          metrics = lib.mapAttrs (_: metric: {
            inherit (metric) unit better;
            smallest_relevant_difference = metric.smallestRelevantDifference;
            relevance_description = metric.relevanceDescription;
          }) test.metrics;
          inherit (test) features;
          result_version = test.resultVersion;
          sizes = lib.mapAttrs (_: size: {
            machine_sets = size.machineSets;
            inputs_per_machine_set = size.inputsPerMachineSet;
            repetitions = size.repetitions;
          }) test.sizes;
          known_limits = test.knownLimits;
        };
      in
      pkgs.writeText "${type}-${testName}.json" (builtins.toJSON definition);

    writeBenchmarkTypesJson =
      { pkgs, directory }:
      pkgs.writeText "benchmark-types.json" (
        builtins.toJSON (
          lib.genAttrs (listDirectoryNames directory) (type: {
            tools = listDirectoryNames (directory + "/${type}/tools");
            topics = (readTopics (directory + "/${type}/topics.nix")).topics or [ ];
            topic_baseline_tool = (readTopics (directory + "/${type}/topics.nix")).baselineTool or null;
            tests = lib.genAttrs (listDirectoryNames (directory + "/${type}/tests")) (
              folder:
              let
                test = readTestOptions pkgs (directory + "/${type}/tests/${folder}");
              in
              {
                inherit (test) name description;
                result_version = test.resultVersion;
                topic =
                  if test.topic == null then
                    null
                  else
                    {
                      inherit (test.topic) id metric;
                      includes_evaluation = test.topic.includesEvaluation;
                    };
                relevance_descriptions =
                  lib.mapAttrs (_: metric: metric.relevanceDescription) test.metrics
                  // lib.optionalAttrs (test.features != { }) {
                    supported_features = test.featuresRelevanceDescription;
                  };
              }
            );
          })
        )
      );

    benchmarkBuilds =
      { pkgs, directory }:
      lib.foldl' lib.attrsets.unionOfDisjoint { } (
        map (
          type:
          let
            testsDir = directory + "/${type}/tests";
            builds = lib.genAttrs (listDirectoryNames testsDir) (
              test: (readTestOptions pkgs (testsDir + "/${test}")).build
            );
          in
          lib.filterAttrs (_: build: build != null) builds
        ) (listDirectoryNames directory)
      );

    makeFlakeApps =
      {
        pkgs,
        agent,
        source,
        type,
        toolsDir,
        testsDir,
      }:
      let
        toolPaths = lib.filterAttrs (_: isConfigured) (
          lib.genAttrs (listDirectoryNames toolsDir) (name: toolsDir + "/${name}")
        );

        app =
          {
            name,
            testPath,
            toolPaths,
          }:
          let
            test = readTestOptions pkgs testPath;
            size = test.sizes.small;
            toolsWithDuplicate = lib.length (lib.attrNames toolPaths) + 1;
            measurements = toolsWithDuplicate * size.machineSets * size.inputsPerMachineSet * size.repetitions;
          in
          lib.nameValuePair name {
            type = "app";
            meta = {
              description = "Run the ${baseNameOf testPath} test for ${lib.concatStringsSep ", " (lib.attrNames toolPaths)}";
              gradient = {
                dependsOn = null;
                cpus = 64;
                memoryMb = 128 * 1024;
                timeout = 10 * 3600 + measurements * test.expectedMeasurementMinutes * 60;
              };
            };

            program = toString (
              pkgs.writeShellScript name ''
                export NIX_PERF_APP=${name} NIX_PERF_SOURCE=${source}
                export NIX_PERF_REVISION=${source.rev or source.dirtyRev or "unknown"} NIX_PERF_COMMIT_TIME=${
                  toString (source.lastModified or 0)
                }
                exec ${lib.getExe agent} run ${
                  lib-perf.writeBenchmarkDefinition {
                    inherit
                      pkgs
                      type
                      testPath
                      toolPaths
                      ;
                  }
                } "$@"
              ''
            );
          };

        apps = lib.concatMap (
          testName:
          let
            testPath = testsDir + "/${testName}";
          in
          [
            (app {
              name = "${type}-all-${testName}";
              inherit testPath toolPaths;
            })
          ]
          ++ lib.mapAttrsToList (
            tool: path:
            app {
              name = "${type}-${tool}-${testName}";
              inherit testPath;
              toolPaths.${tool} = path;
            }
          ) toolPaths
        ) (listDirectoryNames testsDir);

        names = map (entry: entry.name) apps;
      in
      lib.throwIfNot (lib.allUnique names)
        "${type}: two tools and tests have the same combined name: ${toString names}"
        (lib.listToAttrs apps);
  };
in
lib-perf
