# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  ...
}:
let
  chainLength = 16;
  independentPackageCount = 64;
  delayMs = 100;

  instantPackage = name: dependsOn: {
    inherit name dependsOn;
    kind = "sleep";
    seconds = 0;
  };
  chainPackageName = number: "chain-${toString number}";

  packagesByRepo = {
    dependent = map (
      number:
      instantPackage (chainPackageName number) (lib.optional (number > 1) (chainPackageName (number - 1)))
    ) (lib.range 1 chainLength);
    independent = map (number: instantPackage "independent-${toString number}" [ ]) (
      lib.range 1 independentPackageCount
    );
  };
in
{
  name = "Far Builder Network Delay Test";
  description = "The only builder is far away from the server: every answer over the network takes ${toString delayMs} ms longer. One commit has ${toString chainLength} tiny packages that depend on each other, another has ${toString independentPackageCount} tiny independent packages. The results show the time until each commit is built, with and without the delay.";
  steps = [ ./far_builder_steps.py ];
  flake = lib-perf.writeResourceUseJobFlakeRepo { inherit pkgs packagesByRepo; };
  repositoryNames = lib.attrNames packagesByRepo;
  machines = import ../../scheduler_test_machines.nix {
    inherit pkgs;
    builderCount = 1;
    coresPerBuilder = 4;
  };
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "moving-build-results";
    metric = "dependent_packages_100ms_delay_seconds";
    includesEvaluation = true;
  };
  metrics = {
    dependent_packages_100ms_delay_seconds.relevanceDescription = "Builders for macOS or ARM often run in another data center than the server. If the scheduler waits for many answers of the builder per package, a chain of packages takes much longer.";
    dependent_packages_0ms_delay_seconds.relevanceDescription = "The same chain with a builder close to the server. The difference to the time with the delay is the time lost to waiting for the network.";
    independent_packages_100ms_delay_seconds.relevanceDescription = "The builder can build 32 of these packages at the same time. A scheduler that talks to the builder about one package after another can't use this if the builder is far away.";
    independent_packages_0ms_delay_seconds.relevanceDescription = "The same independent packages with a builder close to the server. The difference to the time with the delay is the time lost to waiting for the network.";
  };
  timeoutSeconds = 3 * 3600;
  expectedMeasurementMinutes = 20;
  knownLimits = [
    "Each time is the median of 3 commits with new packages. It starts when the tool gets the task to build the commit, so it includes the evaluation on the server, which needs no builder. It ends when Hydra or Gradient reports success, or when the command of the other tools ends."
    "The test asks Hydra and Gradient for the result with pauses that grow with the waiting time. The measured time can be up to 1% or 0.1 seconds too long, whichever is more."
    "The builder delays every packet that it sends to the server by ${toString delayMs} ms. This is similar to the distance between Europe and the east coast of the USA. The network loses no packets and its bandwidth isn't limited."
    "Requests from the builder to the simulated public binary cache aren't delayed, because public caches usually have a server near the builder. The builders of nix-grpc-store also ask a cache on the server and these requests are delayed."
    "The packages do nothing and their results are tiny. Real builds take longer, so the delay is a smaller part of their total time. The test `build-result-transfer-speed` measures large results."
    "The benchmark changes three default settings for connections in all scheduler tests. A builder accepts 64 SSH logins at the same time instead of 10, for Nix and grey-havens. nix-grpc-store can use 2,048 streams per connection instead of 1,024. The Gradient worker opens at most 64 connections to Nix on its builder instead of 304."
  ];
}
