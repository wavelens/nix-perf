# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    _:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      chains = builtins.fromJSON (builtins.readFile ./chains.json);
      textBySize = builtins.listToAttrs (
        map (textKiB: {
          name = toString textKiB;
          value = builtins.readFile (./. + "/text-${toString textKiB}.json");
        }) chains.textKiBPerChain
      );

      mkPackage =
        name: attributes: script:
        derivation (
          attributes
          // {
            inherit name;
            inherit (selected) system;
            builder = "/bin/sh";
            args = [
              "-c"
              script
            ];
          }
        );

      addBuild =
        builds: textKiB:
        let
          number = builtins.length builds;
          firstLine = "build-${toString number} ${selected.input}";
          attributes = {
            packageLock = "${firstLine}\n${textBySize.${toString textKiB}}";
            passAsFile = [ "packageLock" ];
          };
        in
        builds
        ++ [
          (mkPackage "build-${toString number}" attributes ''
            : ${if number == 0 then "" else builtins.elemAt builds (number - 1)}
            read -r uptime _ < /proc/uptime
            read -r line < "$packageLockPath"
            [ "$line" = "${firstLine}" ] || exit 1
            echo "$uptime" > $out
          '')
        ];

      builds = builtins.foldl' addBuild [ ] (
        builtins.concatMap (
          textKiB: builtins.genList (_: textKiB) chains.buildsPerChain
        ) chains.textKiBPerChain
      );
    in
    {
      hydraJobs.job = mkPackage "start-times" { } ''
        for build in ${toString builds}; do
          read -r uptime < "$build"
          echo "$uptime"
        done > $out
      '';
    };
}
