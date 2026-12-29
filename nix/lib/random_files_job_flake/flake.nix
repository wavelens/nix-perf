# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    _:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      size = builtins.fromJSON (builtins.readFile ./result_size.json);
      programs = builtins.appendContext size.programs { ${size.programs}.path = true; };

      saveLargeFile = "cat > $out/file && [ $(wc --bytes < $out/file) = ${toString size.totalBytes} ]";
      saveSmallFiles = "split --bytes=${toString size.smallFileBytes} --suffix-length=4 - $out/file-";
      saveFiles =
        {
          deleted-large-file = "${saveLargeFile} && rm $out/file";
          deleted-small-files = "${saveSmallFiles} && rm -r $out && mkdir $out";
          large-file = saveLargeFile;
          small-files = saveSmallFiles;
        }
        .${builtins.head (builtins.split "[0-9]+$" selected.repository_name)};
    in
    {
      hydraJobs = builtins.listToAttrs (
        map (name: {
          inherit name;
          value = derivation {
            name = "random-files";
            inherit (selected) system;
            salt = "${selected.input}-${name}";
            builder = "/bin/sh";
            args = [
              "-c"
              ''
                export PATH=${programs}/bin
                mkdir $out
                openssl enc -aes-256-ctr -nosalt -pbkdf2 -pass "pass:$salt" < /dev/zero 2> /dev/null \
                  | base64 --wrap=0 | head --bytes=${toString size.totalBytes} | (${saveFiles})
              ''
            ];
          };
        }) size.jobNames
      );
    };
}
