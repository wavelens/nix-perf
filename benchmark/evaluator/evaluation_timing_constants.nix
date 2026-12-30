# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  repositoryTestStates,
  newDrvCountByState,
  dependencyCountsByRepo,
}:
builtins.toFile "evaluation_timing_constants.py" ''
  REPOSITORY_TEST_STATES: dict[str, list[str]] = ${builtins.toJSON repositoryTestStates}
  NEW_DRV_COUNT_BY_STATE: dict[str, int] = ${builtins.toJSON newDrvCountByState}
  DEPENDENCY_COUNTS_BY_REPO: dict[str, int] = ${builtins.toJSON dependencyCountsByRepo}
''
