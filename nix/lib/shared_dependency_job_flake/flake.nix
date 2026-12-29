# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    _:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      settings = builtins.fromJSON (builtins.readFile ./package_settings.json);
      programs = builtins.appendContext settings.programs { ${settings.programs}.path = true; };
      dependencyName = builtins.head (builtins.split "-commit" selected.repository_name);
      dependencySettings = settings.dependencies.${dependencyName};

      mkPackage =
        {
          pname,
          script,
          outputs ? [ "out" ],
          smallPackages ? [ ],
        }:
        derivation {
          name = "${pname}-${selected.shared_input}";
          inherit pname outputs smallPackages;
          passAsFile = [ "smallPackages" ];
          version = selected.shared_input;
          inherit (selected) system;
          PATH = "${programs}/bin";
          builder = "/bin/sh";
          args = [
            "-c"
            ''
              set -e
              ${builtins.readFile ./build_attempt_log.sh}
              ${script}
              log_attempt success
            ''
          ];
        };

      writeRandomText = output: bytes: ''
        mkdir ''$${output}
        openssl enc -aes-256-ctr -nosalt -pbkdf2 -pass "pass:$pname-${output}-$version" < /dev/zero 2> /dev/null \
          | base64 --wrap=0 | head --bytes=${toString (bytes / 4)} \
          | split --bytes=64K --filter='cat > block; cat block block block block' \
          | split --bytes=1M --suffix-length=4 - ''$${output}/file-
      '';

      smallPackages = builtins.concatLists (
        builtins.genList (
          number:
          (mkPackage rec {
            pname = "${dependencyName}-small-${toString number}";
            outputs = builtins.genList (output: "out${toString output}") settings.smallPackagesPerBuild;
            script = builtins.concatStringsSep "\n" (map (output: writeRandomText output 1024) outputs);
          }).all
        ) (dependencySettings.smallPackageBuildCount or 0)
      );

      dependency = mkPackage {
        pname = dependencyName;
        inherit smallPackages;
        script = ''
          ${writeRandomText "out" dependencySettings.bytes}
          ${
            if dependencySettings.copySmallPackages or false then
              "for package in $(cat $smallPackagesPath); do cat $package/*; done"
            else
              "cat $smallPackagesPath"
          } > $out/small-packages
        '';
      };
    in
    {
      hydraJobs.job =
        if selected.repository_name == dependency.pname then
          dependency
        else
          mkPackage {
            pname = selected.repository_name;
            script = ''
              test -s ${dependency}/file-aaaa
              sleep ${toString settings.secondsPerPackage}
              echo > $out
            '';
          };
    };
}
