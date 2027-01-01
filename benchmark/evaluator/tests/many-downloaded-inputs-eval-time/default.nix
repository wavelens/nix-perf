# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  otherInputsPerRound ? 100,
  ...
}:
let
  archiveServerDelayMs = 20;
  roundCount = 7;
  inputCountsByRepo = {
    twenty-input-benchmark = 20;
    cache-fill-benchmark = otherInputsPerRound;
  };
  measuredInputCount = inputCountsByRepo.twenty-input-benchmark;
  flake = lib-perf.writeManyInputUsageFlakes {
    inherit pkgs roundCount inputCountsByRepo;
    archiveServerUrl = "http://flake-input-archive-server";
    filesPerInput = 50;
    bytesPerFile = 2048;
  };
in
{
  name = "Many Downloaded Inputs Evaluation Time Test";
  description = "Evaluate a flake with ${toString measuredInputCount} inputs before and after the machine downloads ${
    toString (roundCount * otherInputsPerRound)
  } inputs of other flakes. The results show whether a tool becomes slower with the number of inputs that it has ever downloaded.";
  steps = [
    ../../evaluator_test_steps.py
    ../../flake_input_timing_steps.py
    ./many_downloaded_inputs_steps.py
  ];
  inherit flake;
  repositoryNames = lib.attrNames inputCountsByRepo;
  machines = {
    client = import ../../evaluator_machine.nix;
    flake-input-archive-server = import ../../evaluator_archive_server_machine.nix {
      inherit (flake) archives;
      delayMs = archiveServerDelayMs;
    };
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "repositories-and-inputs";
    metric = "new_inputs_eval_after_other_downloads_seconds";
    includesEvaluation = true;
  };
  metrics = lib.mapAttrs (_: relevanceDescription: { inherit relevanceDescription; }) {
    known_inputs_eval_before_other_downloads_seconds = "Most commits don't change the inputs of a flake. This value shows how long a tool needs on a machine that has downloaded only these inputs.";
    known_inputs_eval_after_other_downloads_seconds = "CI machines evaluate commits of many projects. If this value is much higher than the value before the other downloads, evaluations become slower over time.";
    new_inputs_eval_before_other_downloads_seconds = "The first evaluation of a project downloads its inputs. This value shows how long that takes on a machine that has downloaded few inputs.";
    new_inputs_eval_after_other_downloads_seconds = "CI machines regularly evaluate new projects. A tool that searches all saved inputs for each new input needs longer on a machine that has downloaded many inputs.";
  };
  timeoutSeconds = 7200;
  expectedMeasurementMinutes = 20;
  knownLimits = import ../../evaluator_one_job_limits.nix ++ [
    "Each result is the median of three evaluations of a whole flake."
    "Before the other downloads, the machine has downloaded only the ${toString measuredInputCount} known inputs. The three evaluations with new inputs then add ${toString measuredInputCount} inputs each."
    "After the other downloads, the machine has also run more evaluations and stored more packages. A small part of the difference can come from these, not from the inputs."
    "Nobody removes the tool cache during the test. Tools without automatic cleanup keep every input on real machines too."
    "The package reads one file from every input."
    "Gradient downloads the inputs in a separate step and also saves them in its own binary cache before it reports the evaluation as finished."
    "The inputs are archives with 50 text files of 2 KiB. The network to the web server has a round trip time of ${toString archiveServerDelayMs} ms and a speed of 1 Gbit/s."
  ];
}
