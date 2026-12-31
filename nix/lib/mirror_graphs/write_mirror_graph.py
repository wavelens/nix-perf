#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

"""Write the real derivation graph of the first packages of nix/lib/mirror_packages.nix as JSON.

Usage: write_mirror_graph.py <nixpkgs path> <mirror_packages.nix> <system> <package count> <target.json>

The graph has every derivation that Nix needs to build the packages without a binary cache, from the bootstrap
tools up, with the real dependencies between them. It only evaluates. Nothing is built or downloaded. Run it again
for all files in this folder after an update of nixpkgs or of the package list.
"""

import functools
import json
import subprocess
import sys


def run_for_json(command: list[str]) -> object:
    return json.loads(subprocess.run(command, check=True, capture_output=True, text=True).stdout)


def short_name(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def main() -> None:
    nixpkgs, mirror_packages, system, count, target = sys.argv[1:6]
    expression = (
        f"let mirror = import {mirror_packages};"
        f' pkgs = import {nixpkgs} {{ system = "{system}"; config = {{ }}; overlays = [ ]; }};'
        f" in map (name: (mirror.getPackage pkgs name).drvPath) (mirror.takeNames {count})"
    )
    packages = run_for_json(["nix-instantiate", "--eval", "--strict", "--json", "--read-write-mode", "--expr", expression])
    assert isinstance(packages, list)
    shown = run_for_json(
        ["nix", "--extra-experimental-features", "nix-command", "derivation", "show", "--recursive", *packages]
    )
    assert isinstance(shown, dict)
    derivations = shown.get("derivations", shown)
    inputs = {
        short_name(path): sorted(short_name(name) for name in derivation.get("inputDrvs") or derivation["inputs"]["drvs"])
        for path, derivation in derivations.items()
    }
    sys.setrecursionlimit(1_000_000)

    @functools.cache
    def layer(name: str) -> int:
        return 1 + max((layer(dependency) for dependency in inputs[name]), default=0)

    # Layer 1 has no dependencies. Inside a layer the order follows the package names, without the hashes.
    order = sorted(inputs, key=lambda name: (layer(name), name[33:], name))
    number = {name: index for index, name in enumerate(order)}
    layer_sizes: dict[int, int] = {}
    for name in order:
        layer_sizes[layer(name)] = layer_sizes.get(layer(name), 0) + 1
    graph = {
        "system": system,
        "package_count": int(count),
        "derivations": len(order),
        "dependencies_total": sum(len(dependencies) for dependencies in inputs.values()),
        "layers": max(layer_sizes),
        "largest_layer": max(layer_sizes.values()),
        "most_dependencies_of_one_derivation": max(len(dependencies) for dependencies in inputs.values()),
        "packages": [number[short_name(path)] for path in packages],
        "layer_of_derivation": [layer(name) for name in order],
        "dependencies": [[number[dependency] for dependency in inputs[name]] for name in order],
    }
    with open(target, "w", encoding="utf-8") as file:
        json.dump(graph, file, separators=(",", ":"))
        file.write("\n")
    print({key: value for key, value in graph.items() if not isinstance(value, list)})


if __name__ == "__main__":
    main()
