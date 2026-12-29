# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    _:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      settings = builtins.fromJSON (builtins.readFile ./package_settings.json);
      programs = builtins.appendContext settings.programs { ${settings.programs}.path = true; };
      size = builtins.head (builtins.split "-" selected.repository_name);

      mkPackage =
        pname: script:
        derivation {
          name = "${pname}-${selected.shared_input}";
          inherit pname;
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

      dependency = mkPackage "${size}-dependency" ''
        mkdir $out
        openssl enc -aes-256-ctr -nosalt -pbkdf2 -pass "pass:$version" < /dev/zero 2> /dev/null \
          | base64 --wrap=0 | head --bytes=${toString (settings.dependencyBytes.${size} / 4)} \
          | split --bytes=64K --filter='cat > block; cat block block block block' \
          | split --bytes=1M --suffix-length=4 - $out/file-
      '';
    in
    {
      hydraJobs.job =
        if selected.repository_name == dependency.pname then
          dependency
        else
          mkPackage selected.repository_name ''
            test -s ${dependency}/file-aaaa
            sleep ${toString settings.secondsPerPackage}
            echo > $out
          '';
    };
}
