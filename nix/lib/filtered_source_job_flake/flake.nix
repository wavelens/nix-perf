# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    _:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      inherit (builtins.fromJSON (builtins.readFile ./folder_file_counts_and_name_prefix.json))
        folderCount
        selectedFilePrefix
        ;
      filesFolder = "${toString ./.}/files";

      copySelectedFiles =
        folder:
        let
          packageFolder = "${filesFolder}/${folder}";
          hasSelectedPrefix =
            path:
            builtins.substring 0 (builtins.stringLength selectedFilePrefix) (baseNameOf path)
            == selectedFilePrefix;
        in
        builtins.path {
          name = "package-source";
          path = ./.;
          filter =
            path: _:
            path == filesFolder
            || path == packageFolder
            || (dirOf path == packageFolder && hasSelectedPrefix path);
        };

      getSource =
        {
          filtered-sources = copySelectedFiles;
          no-sources = _: "none";
        }
        .${selected.repository_name};
    in
    {
      hydraJobs = builtins.listToAttrs (
        builtins.genList (
          index:
          let
            folder = toString (index + 1);
          in
          {
            name = "job-${folder}";
            value = derivation {
              name = "job-${folder}";
              inherit (selected) system;
              salt = selected.input;
              source = getSource folder;
              builder = "/bin/sh";
              args = [
                "-c"
                "echo > $out"
              ];
            };
          }
        ) folderCount
      );
    };
}
