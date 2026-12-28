# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

[
  "`nix` runs `nix path-info --derivation` with the address of every job, because `nix eval` doesn't use the evaluation cache. One process evaluates all jobs on one CPU core. The test lists the names of all jobs before the measurement and gives them to `nix`. The other tools find the jobs themselves."
  "`iets` runs `iets build --no-build`, because `iets eval-jobs` doesn't use the evaluation cache. This command prints no .drv paths, so for `iets` the test only checks that all .drv files exist. After a commit that changes no package, these files exist already. The test can't notice a wrong result of `iets` there, only new .drv files. For the other tools it also checks that they report the .drv file of every job."
  "`fix` runs without its option `--incremental`, which is off by default. In a trial with the monorepo test, the option made repeated evaluations of the same commit slower than the first one and saved 9 GB of data. `fix` uses one process with one thread per CPU core."
  "`fix` and `nix-eval-jobs` have no evaluation cache that works with these commands. They evaluate everything again for the same commit."
  "`nix-eval-jobs`, evix and Gradient split the jobs across one worker process per CPU core. `iets` uses one thread per CPU core."
  "evix runs with its daemon and `--replay`. The daemon doesn't check for changes, which is safe because the address of the flake contains the commit."
]
