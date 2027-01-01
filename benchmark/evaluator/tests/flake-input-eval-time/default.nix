# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  inputCount ? 100,
  ...
}:
let
  archiveServerDelayMs = 20;
  inputCountsByRepo = {
    no-inputs = 0;
    unused-inputs = inputCount;
    used-inputs = inputCount;
  };
  flake = lib-perf.writeManyInputUsageFlakes {
    inherit pkgs inputCountsByRepo;
    archiveServerUrl = "http://flake-input-archive-server";
    roundCount = 4;
    filesPerInput = 50;
    bytesPerFile = 2048;
  };
in
{
  name = "Flake Input Evaluation Time Test";
  description = "Evaluate a flake with ${toString inputCount} inputs that a web server offers as archives. The network has a round trip time of ${toString archiveServerDelayMs} ms. The results show how long the first evaluation with new inputs takes and whether inputs slow down later evaluations.";
  steps = [
    ../../evaluator_test_steps.py
    ../../flake_input_timing_steps.py
    ./flake_input_steps.py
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
    metric = "used_inputs_first_eval_seconds";
    includesEvaluation = true;
  };
  metrics = lib.mapAttrs (_: relevanceDescription: { inherit relevanceDescription; }) {
    used_inputs_first_eval_seconds = "A new CI machine downloads all inputs before it can evaluate the packages. A tool that downloads several inputs at the same time needs less time.";
    unused_inputs_first_eval_seconds = "A `flake.lock` file often lists many inputs that the selected packages don't need. A tool that skips them needs about as long as for a flake without inputs.";
    first_eval_no_inputs_seconds = "Shows how long the first evaluation takes without inputs. The first evaluation with unused inputs can't be much faster.";
    all_inputs_package_change_same_lock_eval_seconds = "Most commits don't change `flake.lock`. This value shows how long a tool needs if all inputs are already on the machine.";
    half_inputs_change_eval_seconds = "Some updates to `flake.lock` change only part of the inputs. Tools that keep the unchanged inputs download only new inputs.";
    all_inputs_no_package_or_lock_change_eval_seconds = "Some commits change only documentation. Tools still evaluate the new commit before they know that the package and its inputs did not change.";
    unused_inputs_package_change_eval_seconds = "Unused inputs stay in `flake.lock` for years. This value shows whether they slow down the evaluation of every commit.";
    commit_eval_seconds_no_inputs = "Shows how long an evaluation after a commit takes without inputs. After a commit that changes the package, the results with inputs can't be much lower.";
    same_commit_eval_seconds = "CI systems evaluate the same commit again after a restart or for another branch. A tool with an evaluation cache returns the saved result.";
  };
  timeoutSeconds = 7200;
  expectedMeasurementMinutes = 20;
  knownLimits = import ../../evaluator_one_job_limits.nix ++ [
    "Every result is the time of a whole evaluation."
    "In a first evaluation, the machine has never downloaded the inputs of the flake. After the update of half of the inputs, it already has the other half. Later commits don't change `flake.lock`, so the machine already has all inputs that the tool needs."
    "All measurements use three different input sets, and each result is the median. The three sets each receive one commit that updates half of the inputs. Three commits then change only the package, and three commits change neither the package nor `flake.lock`."
    "Inputs from all previous rounds remain on the machine. More downloaded inputs mean more time for each known input in Nix (NixOS/nix#11444), so the numbers climb with each round."
    "The package of the flake with used inputs reads one file from every input."
    "The inputs are archives with 50 text files of 2 KiB. Inputs from GitHub use the same kind of archive, but also need a redirect and an encrypted connection. A large input such as nixpkgs takes longer to unpack."
    "The inputs aren't flakes. The evaluation of their `flake.nix` files isn't part of the result."
    "The web server sends at most 1 Gbit/s."
    "Gradient downloads the inputs in a separate step and also saves them in its own binary cache before it reports the evaluation as finished."
    "The evaluation of the same commit uses the flake with used inputs."
  ];
}
