# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ lib, ... }: {
  name = "Build chain";
  description = "An example for checking the measurement program. Two small packages form the chain.";
  steps = ./test_steps.py;
  flake = ./flake;
  machines = {
    server.memoryMiB = 4096;
    builder.memoryMiB = 4096;
  };
  possibleInputs = map (number: "text-${toString number}") (lib.range 1 20);
  metrics.seconds = { };
  timeoutSeconds = 180;
  knownLimits = [ "This is an example. Its results say nothing about the speed of the tools." ];
}
