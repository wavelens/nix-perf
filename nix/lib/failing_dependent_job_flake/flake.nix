# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    _:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      settings = builtins.fromJSON (builtins.readFile ./failure_settings.json);
      coreutils = builtins.appendContext settings.coreutils { ${settings.coreutils}.path = true; };

      mkPackage =
        name: command:
        derivation {
          inherit name;
          pname = name;
          PATH = "${coreutils}/bin";
          inherit (selected) system;
          salt = selected.input;
          builder = "/bin/sh";
          args = [
            "-c"
            command
          ];
        };

      failingPackage = mkPackage "failing-package" ''
        set -e
        ${builtins.readFile ./build_attempt_log.sh}
        sleep ${toString settings.secondsUntilFailure}
        log_attempt failure
        exit 1
      '';
    in
    {
      hydraJobs = builtins.listToAttrs (
        builtins.genList (number: {
          name = "job-${toString number}";
          value = mkPackage "dependent-package-${toString number}" "echo ${failingPackage} > $out";
        }) settings.dependentCountsByRepo.${selected.repository_name}
      );
    };
}
