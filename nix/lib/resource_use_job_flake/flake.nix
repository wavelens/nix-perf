# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    _:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      settings = builtins.fromJSON (builtins.readFile ./package_settings.json);
      readStorePath = path: builtins.appendContext path { ${path}.path = true; };
      coreutils = readStorePath settings.coreutils;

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
        failure = package: "sleep ${toString package.seconds}; log_attempt failure; exit 1";
        hang = package: ''
          trap "" TERM
          sleep infinity &
          while true; do
            ${if package.printOutput then "echo waiting" else ":"}
            sleep 1
          done
        '';
        disk = package: ''
          reserve_disk_space() {
            ${readStorePath settings.utilLinux}/bin/fallocate --length ${toString package.mebibytes}MiB large-file
          }
          sleep ${toString package.secondsBeforeDiskUse}
          if ! reserve_disk_space; then
            sleep ${toString package.secondsUntilFailure}
            reserve_disk_space || cat /dev/zero > rest-of-disk
          fi
          sleep ${toString (package.seconds - package.secondsBeforeDiskUse)}
        '';
        text = package: ''
          mkdir $out
          base64 --wrap=0 /dev/urandom | head --bytes=${toString (package.mebibytes * 256)}K \
            | split --bytes=64K --filter='cat > block; cat block block block block' \
            | split --bytes=1M --suffix-length=4 - $out/file-
          sleep ${toString package.seconds}
        '';
        cpu = package: ''
          for core in $(seq $NIX_BUILD_CORES); do
            { i=$((${toString package.additions} / NIX_BUILD_CORES)); while [ $i -gt 0 ]; do i=$((i-1)); done; } &
          done
          wait
        '';
      };

      # Hashes need almost no memory. nix-eval-jobs restarts processes that use too much of it.
      oneMiBText = builtins.concatStringsSep "" (builtins.genList (_: "0123456789abcdef") (64 * 1024));
      hashTextRepeatedly =
        count:
        builtins.foldl' (_: _: builtins.hashString "sha512" oneMiBText) "" (
          builtins.genList (number: number) count
        );

      mkPackage =
        package:
        let
          version = if package.isShared or false then selected.shared_input else selected.input;
          readPackages = map (read: builtins.readFile (mkPackage read)) (package.readByEvaluation or [ ]);
        in
        builtins.deepSeq
          [
            (hashTextRepeatedly (package.evalHashCount or 0))
            readPackages
          ]
          derivation
          {
            name = "${package.name}-${version}";
            pname = package.name;
            inherit version;
            inherit (selected) system;
            requiredSystemFeatures = package.requiredSystemFeatures or [ ];
            dependencies =
              map (name: hydraJobs.${name}) (package.dependsOn or [ ])
              ++ map mkPackage (package.dependenciesWithoutJob or [ ]);
            PATH = "${coreutils}/bin";
            builder = "/bin/sh";
            args = [
              "-c"
              ''
                set -e
                ${builtins.readFile ./build_attempt_log.sh}
                ${commands.${package.kind} package}
                log_attempt success
                test -e $out || echo > $out
              ''
            ];
          };

      hydraJobs = builtins.listToAttrs (
        map (package: {
          inherit (package) name;
          value = mkPackage package;
        }) settings.packagesByRepo.${selected.repository_name}
      );
    in
    {
      inherit hydraJobs;
    };
}
