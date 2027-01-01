# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  moduleCount = 1000;
  optionsPerGroup = 4;
  optionGroupCountsByRepo = {
    few-options = 1;
    many-options = 20;
  };
in
{
  name = "Module Option Evaluation Speed Test";
  description = "Evaluate ${toString moduleCount} modules with ${
    toString (optionsPerGroup * optionGroupCountsByRepo.many-options)
  } options each with the module system of NixOS. The result is the additional time per option compared to ${toString moduleCount} modules with ${
    toString (optionsPerGroup * optionGroupCountsByRepo.few-options)
  } options each.";
  steps = [
    ../../evaluator_test_steps.py
    ./repository_timing_steps.py
  ];
  flake = lib-perf.writeModuleOptionCountsJobFlakeRepo {
    inherit
      pkgs
      moduleCount
      optionsPerGroup
      optionGroupCountsByRepo
      ;
  };
  repositoryNames = lib.attrNames optionGroupCountsByRepo;
  machines.client = import ../../evaluator_machine.nix;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "evaluating-nix-code";
    metric = "elapsed_us_per_option";
    includesEvaluation = true;
  };
  metrics = {
    elapsed_us_per_option = {
      unit = "µs/option";
      relevanceDescription = "A NixOS configuration has thousands of options. This time is part of the wait before every system update.";
    };
    cpu_us_per_option_all_cores = {
      unit = "µs/option";
      relevanceDescription = "CI systems evaluate many configurations on one machine. The CPU time decides how many of them fit, even if a tool spreads the work over many cores.";
    };
  };
  timeoutSeconds = 3600;
  expectedMeasurementMinutes = 5;
  knownLimits = [
    "Both flakes use `lib.evalModules` from nixpkgs and have the same number of modules. The time for loading a module and starting the program doesn't count."
    "One quarter of the options are numbers, one quarter text, one quarter lists and one quarter attribute sets. Every option has a default value and a definition from another module. The definitions use `mkForce`, `mkDefault`, `mkBefore` and `mkIf`, and some read the value of another option."
    "The options are synthetic. Real NixOS modules also use submodules and packages."
    "Every measurement uses 5 commits per flake and takes the median. Every commit changes the text in most options, but not the numbers."
    "The flake has one job. Only iets and fix spread its evaluation over all CPU cores, the other tools use one. The CPU time adds up the processor time of all cores and compares the work itself."
    "The processor time covers the whole virtual machine. For Gradient this includes its server and database."
    "`nix`, `nix-eval-jobs` and `evix` use the evaluator of Nix 2.35. Gradient uses the one of Nix 2.36 with its own changes. `iets` and `fix` have their own evaluators."
  ];
}
