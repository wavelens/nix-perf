# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  config,
  lib,
  options,
  ...
}:
{
  config = lib.optionalAttrs (options.services.hydra ? evaluatorSettings) {
    services.hydra.evaluatorSettings.evaluator_workers = config.virtualisation.cores;
  };
}
