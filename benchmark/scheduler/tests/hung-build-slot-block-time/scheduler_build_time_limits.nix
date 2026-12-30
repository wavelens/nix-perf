# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ silentBuildTimeout, buildTimeout }:
{ options, lib, ... }:
{
  config = lib.mkMerge [
    (lib.optionalAttrs (!(options.services ? tribuchet-worker)) {
      nix.settings = {
        max-silent-time = silentBuildTimeout;
        timeout = buildTimeout;
      };
    })
    (lib.optionalAttrs (options.services ? gradient.build) {
      services.gradient.build = {
        defaultMaxSilentSecs = silentBuildTimeout;
        defaultTimeoutSecs = buildTimeout;
      };
    })
    (lib.optionalAttrs (options.services.hydra ? queueRunner) {
      services.hydra.queueRunner.settings = {
        maxSilentTime = silentBuildTimeout;
        inherit buildTimeout;
      };
    })
    (lib.optionalAttrs (options.services ? tribuchet-worker) {
      services.tribuchet-worker.settings = {
        max-silent-time-secs = silentBuildTimeout;
        build-timeout-secs = buildTimeout;
      };
    })
  ];
}
