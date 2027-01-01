# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

# The overview page shows one row per topic, in this order. A test joins a topic with its option `topic`.
# The numbers of the topics compare every tool with the baseline tool.
{
  baselineTool = "nix-s3-direct";
  topics = [
    {
      id = "uploading-new-packages";
      name = "Uploading new packages";
      description = "How long new packages take to reach the cache, from many tiny packages to a single large file.";
    }
    {
      id = "uploading-known-packages";
      name = "Uploads of known packages";
      description = "What an upload costs when the cache already has the packages or their dependencies.";
    }
    {
      id = "downloading-packages";
      name = "Downloading packages";
      description = "What one machine pays to get packages from the cache or to learn that the cache doesn't have them, in time or in network round trips.";
    }
    {
      id = "many-clients";
      name = "Many clients at once";
      description = "How long uploads and downloads take while other machines use the cache at the same time.";
    }
    {
      id = "deleting-old-packages";
      name = "Deleting old packages";
      description = "How fast the cache deletes unused packages and how long uploads take during a deletion.";
    }
    {
      id = "memory-and-storage";
      name = "Memory and storage";
      description = "How much memory the cache server needs during uploads and how much storage the packages take.";
    }
  ];
}
