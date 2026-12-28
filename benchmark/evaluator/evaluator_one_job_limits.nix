# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

[
  "The flake has one job. Only iets and fix can spread the evaluation of one job over many CPU cores. The other tools use only one of their workers."
  "iets runs `iets build --no-build`, because `iets eval-jobs` has no evaluation cache. This command prints no .drv paths, so for iets the test only checks that all .drv files exist and that no new ones appear if no package has changed."
  "evix runs with its daemon and `--replay`. The daemon doesn't check for changes, which is safe because the address of the flake contains the commit."
  "gradient is a Gradient server with one worker on the same machine. Its time includes the download of the repository, the database and the wait for the result, which the test requests every 0.1 seconds or less often."
]
