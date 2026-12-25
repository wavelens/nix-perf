# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

nix_derivations: list[str] = []
nix_builds: list[dict[str, Any]] = []


def wait_for_ci_and_builder() -> None:
    server.wait_for_unit("nix-daemon.socket")
    for builder in running_vms_for_machine_name("builder"):
        server.wait_until_succeeds(f"nix store info --store 'ssh-ng://root@{builder.name}?ssh-key=/etc/builder-ssh-key'")


def queue_all_builds() -> None:
    nix_derivations.clear()
    for url in FLAKE_URLS.values():
        derivations = shlex.quote(
            f'map (job: "${{job.drvPath}}^*") (builtins.attrValues (builtins.getFlake "{url}").hydraJobs)'
        )
        nix_derivations.extend(json.loads(server.succeed(f"nix eval --impure --json --expr {derivations}")))


def build_evaluated_flakes() -> None:
    nix_builds[:] = json.loads(server.succeed(f"nix build --no-link --json {shlex.join(nix_derivations)}"))


def count_successful_builds() -> int:
    return len(nix_builds)
