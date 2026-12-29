# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

import hashlib
import json
import sys
from pathlib import Path


def write_package(number: int) -> str:
    digest = hashlib.sha256(str(number).encode()).hexdigest()
    dependencies = list(dict.fromkeys(f"dependency-{int(digest[start : start + 3], 16)}" for start in range(0, 30, 3)))
    arguments = "".join(f"      {name},\n" for name in ["mkDerivation", "fetchurl", "stdenv", "lib", *dependencies])
    build_inputs = "".join(f"        {name}\n" for name in dependencies[1:])
    return f"""  package-{number} = callPackage (
    {{
{arguments}    }}:
    mkDerivation rec {{
      pname = "package-{number}";
      version = "1.{number % 90}.{number % 7}";
      src = fetchurl {{
        url = "https://example.org/${{pname}}/${{pname}}-${{version}}.tar.gz";
        sha256 = "{digest}";
      }};
      isLibrary = {"true" if number % 3 else "false"};
      buildInputs = [
{build_inputs}      ]
      ++ lib.optionals stdenv.hostPlatform.isLinux [ {dependencies[0]} ];
      postPatch = ''
        substituteInPlace src/main.c --replace-fail "/usr/share/${{pname}}" "$out/share/${{pname}}"
        substituteInPlace Makefile --replace-fail "/usr/local" "$out"
      '';
      installPhase = ''
        runHook preInstall
        install -D --mode=755 build/${{pname}} "$out/bin/${{pname}}"
        install -D --mode=644 share/config.toml "$out/share/${{pname}}/config.toml"
        runHook postInstall
      '';
      meta = {{
        description = "Generated package with the number {number}";
        homepage = "https://example.org/package-{number}";
        license = lib.licenses.mit;
        mainProgram = pname;
      }};
    }}
  ) {{ }};
"""


def write_files(folder: Path, file_count: int, package_count: int) -> None:
    folder.mkdir()
    packages_per_file = package_count // file_count
    for index in range(file_count):
        first_package = index * packages_per_file
        packages = "".join(write_package(first_package + offset) for offset in range(packages_per_file))
        (folder / f"{index}.nix").write_text(
            f'{{ callPackage }}:\n{{\n  fileVersion = "initial-{index}";\n{packages}}}\n'
        )


output = Path(sys.argv[1])
settings = json.loads(sys.argv[2])
for folder_name, count in settings["fileCounts"].items():
    write_files(output / folder_name, count, settings["packageCount"])
