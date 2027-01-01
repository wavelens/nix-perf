# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  flakeCount ? 8,
  breadth ? 50,
  depth ? 20,
  ...
}:
let
  graph = {
    inherit breadth depth;
    sharedBottomLayerCount = depth / 2;
  };
  machine = import ../../evaluator_machine.nix;
  flakes = toString flakeCount;

  states = {
    first_eval = "This is the case for new packages, when a tool has to write every .drv file.";
    half_of_graph_known = "This is the case for a normal commit, when a tool has to write only the .drv files of changed packages.";
    whole_graph_known = "This is the case for commits that change only documentation. The tools evaluate, but write no .drv files.";
    same_commit = "This is the case for repeated evaluations of the same commit. An evaluation cache can answer them.";
  };
in
{
  name = "Simultaneous Evaluation Speed Test";
  description = "Evaluate ${flakes} different flakes on one machine at once and, for comparison, one after another, until all evaluations are finished. Each flake has one package with ${toString (breadth * depth)} dependencies of its own. The evaluators need little time for these packages, so the test mostly shows how fast several evaluations read and write .drv files in the same Nix store.";
  steps = [
    ../../evaluator_test_steps.py
    ./simultaneous_evaluation_steps.py
  ];
  repositoryNames = lib.genList (index: "flake${toString (index + 1)}") flakeCount;
  flake = lib-perf.writeBenchmarkGraphRepo (graph // { inherit pkgs; });
  machines.client = machine // {
    configuration.imports = [
      machine.configuration
      (
        { options, ... }:
        {
          config = lib.optionalAttrs ((options.services.gradient.worker or { }) ? eval) {
            services.gradient.worker.eval.maxConcurrent = flakeCount;
          };
        }
      )
    ];
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "several-evaluations";
    metric = "first_eval_seconds_at_once";
    includesEvaluation = true;
  };
  metrics = lib.concatMapAttrs (state: stateDescription: {
    "${state}_seconds_at_once".relevanceDescription =
      "A CI server often receives commits of several projects at the same moment. No build of the last project can start before this time. ${stateDescription}";
    "${state}_speedup_at_once" = {
      unit = "× speedup";
      better = "higher";
      relevanceDescription = "The time of the evaluations one after another divided by their time at once. 1 means that it doesn't help to evaluate several projects at the same time. ${stateDescription}";
    };
  }) states;
  timeoutSeconds = 2 * 3600;
  expectedMeasurementMinutes = 25;
  knownLimits = import ../../evaluator_one_job_limits.nix ++ [
    "The machine has ${toString machine.cpuCores} CPU cores. A tool that uses one core per evaluation can reach a speedup of ${flakes}. iets and fix already use all cores for a single evaluation, so they can gain less. A high speedup doesn't mean that a tool is fast. Compare the times first."
    "The flakes share no packages. In real projects, evaluations often need the same new packages at the same time. This test doesn't show whether tools then repeat work or wait for each other."
    "All tools write .drv files through one Nix daemon and its database allows only one writer at a time. This limits all tools."
    "Every evaluation gets the same settings in both cases. Command line tools and evix can therefore start more workers for all evaluations together than the machine has CPU cores. The Gradient worker accepts up to ${flakes} evaluations at the same time in this test, its default is 1. They share its ${toString machine.cpuCores} evaluation processes."
    "If no package changed, all .drv files exist already. For iets, which prints no .drv paths, the test can't notice a wrong result there, only new .drv files."
    "Every command line tool runs as one process per flake. evix has one daemon for all of them."
    "Every result is the median of 3 rounds. The machine is idle before each measurement. The order of the two cases changes with every round."
    "The packages have no source files and use no nixpkgs code. The results say nothing about the memory use of large evaluations at the same time."
  ];
}
