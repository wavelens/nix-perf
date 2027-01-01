# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  pkgs,
  lib,
  lib-perf,
  jobCounts ? {
    few-jobs = 5000;
    many-jobs = 50000;
  },
  ...
}:
{
  name = "Evaluation Memory Test";
  description = "Evaluate ${toString jobCounts.many-jobs} jobs with 20 environment variables and 5 dependencies each. The results are the highest memory use and its growth with every additional job.";
  steps = [
    ../../evaluator_test_steps.py
    ./memory_test_steps.py
  ];
  flake = lib-perf.writeMemoryTestJobFlakeRepo {
    inherit pkgs jobCounts;
    layerCount = 20;
    dependenciesPerJob = 5;
    variablesPerJob = 20;
  };
  repositoryNames = lib.attrNames jobCounts;
  machines.client = import ../../evaluator_machine.nix;
  possibleInputs = map (number: "salt-${toString number}") (lib.range 1 20);
  topic = {
    id = "evaluation-memory";
    metric = "peak_eval_memory_increase_mib";
    includesEvaluation = false;
  };
  metrics = {
    peak_eval_memory_increase_mib = {
      unit = "MiB";
      relevanceDescription = "Shows how much memory the evaluation of a very large repository used. With too little memory, evaluation can slow down or stop.";
    };
    max_mem_increase_kib_per_extra_derivation = {
      unit = "KiB/derivation";
      relevanceDescription = "Shows how fast the memory use grows with the number of packages. A low value matters most for large repositories. Real packages can need more memory.";
    };
  };
  timeoutSeconds = 7200;
  expectedMeasurementMinutes = 10;
  knownLimits = [
    "The memory includes all processes of the machine: the tool, its workers, the Nix daemon and, for Gradient, its server and database. It is read every 0.05 seconds and leaves out files that Linux keeps in memory."
    "Both results exclude memory from before evaluation (for example, an idle Gradient server or evix daemon). Both evaluations start with a freshly started virtual machine, so no tool keeps memory from a previous evaluation."
    "The memory per additional job compares ${toString jobCounts.many-jobs} with ${toString jobCounts.few-jobs} jobs. Memory doesn't always grow evenly, so other sizes can give other values."
    "Nix evaluates all jobs in one process. fix also uses one process, with one thread for each of the 8 CPU cores that share one heap. The other tools use one worker process for each core, which needs more memory and less time. The workers evaluate shared dependencies again, so the memory per additional job includes several copies of the same job."
    "Garbage collectors wait longer if more memory is free. The machine has 48 GiB and the tools keep their own garbage collection settings, so a tool may also work with less memory than shown."
    "The result of Gradient includes its PostgreSQL database. The benchmark allows the database to use up to 12 GiB of memory for saved data, a quarter of the machine. The default is 512 MiB, so Gradient may need less memory with it."
    "Gradient restarts evaluation processes above 2 GiB. The default of nix-eval-jobs, iets and evix is 4 GiB."
    "The test checks that the .drv file of every job exists. It would not notice a job that a tool left out of its results but evaluated as a dependency of another job."
    "The jobs use no nixpkgs code. Real packages also need memory for functions and module options."
  ];
}
