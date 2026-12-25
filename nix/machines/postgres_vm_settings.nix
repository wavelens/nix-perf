# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ config, ... }:
let
  memoryMiB = config.virtualisation.memorySize;
in
{
  services.postgresql.settings = {
    shared_buffers = "${toString (memoryMiB / 4)}MB";
    effective_cache_size = "${toString (memoryMiB * 3 / 4)}MB";
    work_mem = "64MB";
    maintenance_work_mem = "1GB";
    max_connections = 200;
    random_page_cost = 1.1;
    synchronous_commit = "off";
    wal_buffers = "64MB";
    wal_compression = "zstd";
    checkpoint_timeout = "15min";
  };
}
