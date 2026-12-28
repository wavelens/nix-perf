# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    _:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      settings = builtins.fromJSON (builtins.readFile ./package_settings.json);
      coreutils = builtins.appendContext settings.coreutils { ${settings.coreutils}.path = true; };

      # The program tail keeps a line without an end in memory until its input ends.
      fillMemory = mebibytes: ''
        { head -c ${toString mebibytes}M /dev/zero; sleep 20; } | tail --lines=1 > /dev/null
      '';

      commands = {
        memory = package: fillMemory package.mebibytes;
        memoryPerCore = package: ''
          process_ids=
          for core in $(seq $NIX_BUILD_CORES); do
            { ${fillMemory package.mebibytes} } &
            process_ids="$process_ids $!"
          done
          for process_id in $process_ids; do wait $process_id; done
        '';
        sleep = package: "sleep ${toString package.seconds}";
        cpu = package: ''
          for core in $(seq $NIX_BUILD_CORES); do
            { i=$((${toString package.additions} / NIX_BUILD_CORES)); while [ $i -gt 0 ]; do i=$((i-1)); done; } &
          done
          wait
        '';
      };

      mkPackage =
        package:
        derivation {
          name = "${package.name}-${selected.input}";
          pname = package.name;
          version = selected.input;
          inherit (selected) system;
          requiredSystemFeatures = package.requiredSystemFeatures or [ ];
          PATH = "${coreutils}/bin";
          builder = "/bin/sh";
          args = [
            "-c"
            ''
              set -e
              log_attempt() {
                attempt="$PWD/build-attempt,$pname,$1,$(date +%s),$NIX_BUILD_CORES"
                mkdir "$attempt"
                ln -s "$PATH/true" "$attempt/true"
                "$attempt/true"
              }
              log_attempt start
              ${commands.${package.kind} package}
              log_attempt success
              echo > $out
            ''
          ];
        };
    in
    {
      hydraJobs = builtins.listToAttrs (
        map (package: {
          inherit (package) name;
          value = mkPackage package;
        }) settings.packagesByRepo.${selected.repository_name}
      );
    };
}
