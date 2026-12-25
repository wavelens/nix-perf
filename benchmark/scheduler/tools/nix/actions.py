# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

nix_builds: list[dict[str, Any]] = []


def wait_for_ci_and_builder() -> None:
    server.wait_for_unit("nix-daemon.socket")
    for builder in running_vms_for_machine_name("builder"):
        server.wait_until_succeeds(f"nix store info --store 'ssh-ng://root@{builder.name}?ssh-key=/etc/builder-ssh-key'")


def build_flake_jobs() -> None:
    commands = []
    for name, url in FLAKE_URLS.items():
        jobs = shlex.quote(f'builtins.attrValues (builtins.getFlake "{url}").hydraJobs')
        commands.append(f"nix build --impure --no-link --json --expr {jobs} > /tmp/{name}.json & processes+=($!)")
    server.succeed("\n".join([*commands, 'for process in "${processes[@]}"; do wait "$process" || exit 1; done']))
    nix_builds[:] = [
        build for name in REPOSITORY_NAMES for build in json.loads(server.succeed(f"cat /tmp/{name}.json"))
    ]


def count_successful_builds() -> int:
    return len(nix_builds)
