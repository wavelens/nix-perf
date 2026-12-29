# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT


def build_signed_dependencies(repository_name: str) -> None:
    packages = shlex.quote(f'(builtins.getFlake "{FLAKE_URLS[repository_name]}").remoteCachePackages')
    cache = "file:///srv/remote-cache?compression=zstd&secret-key=/etc/remote-cache-signing-key"
    client.succeed(
        f"nix build --refresh --impure --no-link --print-out-paths --option substitute false --expr {packages} > /tmp/packages",
        f"nix copy --to {shlex.quote(cache)} --stdin < /tmp/packages",
    )
