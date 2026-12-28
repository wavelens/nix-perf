# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

let
  tracing = "/sys/kernel/tracing";
  startedPrograms = "${tracing}/events/sched/sched_process_exec";
in
{
  # The kernel sees the programs of every build, even if the sandbox of a tool can't write to files of the builder.
  systemd.services.build-process-log = {
    wantedBy = [ "multi-user.target" ];
    unitConfig.RequiresMountsFor = tracing;
    preStart = ''
      echo 'filename ~ "*/build-attempt,*"' > ${startedPrograms}/filter
      echo 1 > ${startedPrograms}/enable
      touch /run/build-attempts
    '';
    script = ''
      cat ${tracing}/trace_pipe \
        | sed --unbuffered --quiet --regexp-extended 's|.*/build-attempt,([^,]+),([^,]+),([^,]+),([^/]+)/.*|\1 \2 \3 \4|p' \
        >> /run/build-attempts
    '';
    serviceConfig.OOMScoreAdjust = -1000;
  };
}
