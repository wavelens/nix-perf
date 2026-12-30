# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  outputs =
    { self }:
    let
      selected = builtins.fromJSON (builtins.readFile ./benchmark.json);
      settings = builtins.fromJSON (builtins.readFile ./settings.json);
      stopsWithError = builtins.elem selected.repository_name settings.repositoriesWithErrors;
      isEven = number: builtins.bitAnd number 1 == 0;

      checkPlatform =
        name: platforms:
        if builtins.elem selected.system platforms then
          true
        else if stopsWithError then
          throw "The package ${name} isn't available on ${selected.system}."
        else
          false;

      isAvailable =
        name:
        let
          result = builtins.tryEval (checkPlatform name [ "unsupported-platform" ]);
        in
        result.success && result.value;

      mkJob =
        number:
        let
          name = "package-${toString number}";
          checkTexts = builtins.genList (check: "${name}-check-${toString check}") settings.checksPerPackage;
        in
        {
          inherit name;
          value = derivation {
            inherit name;
            inherit (selected) system;
            version = "${
              if isEven number then selected.input else selected.shared_input
            } ${selected.repository_name}";
            successfulChecks = builtins.filter isAvailable checkTexts;
            builder = "/bin/sh";
            args = [
              "-c"
              "echo > $out"
            ];
          };
        };
    in
    {
      hydraJobs = builtins.listToAttrs (builtins.genList mkJob settings.packageCount);
    };
}
