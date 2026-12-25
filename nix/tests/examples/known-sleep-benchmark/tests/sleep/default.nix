# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ lib, ... }: {
  name = "Sleep";
  description = "Example for verifying the measurement program. Both tools take a known amount of time.";
  steps = ./test_steps.py;
  machines.client = {
    cpuCores = 1;
    memoryMiB = 1024;
  };
  possibleInputs = map (number: "number-${toString number}") (lib.range 1 20);
  metrics.seconds = { };
  timeoutSeconds = 60;
  knownLimits = [ "This is an example. Both tools only sleep." ];
}
