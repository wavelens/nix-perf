# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

# The overview page shows one row per topic, in this order. A test joins a topic with its option `topic`.
# The numbers of the topics compare every tool with the baseline tool.
{
  baselineTool = "nix";
  topics = [
    {
      id = "overhead-per-build";
      name = "Overhead per build";
      description = "The time that a tool adds to every build, measured with packages that finish immediately. The evaluation is not part of this time.";
    }
    {
      id = "result-transfer-speed";
      name = "Result transfer speed";
      description = "How fast one large build result gets from the builder to the server.";
    }
    {
      id = "moving-build-results";
      name = "Moving build results";
      description = "How long commits take when the builders and the server have to send packages to each other. The time includes the evaluation of the commits.";
    }
    {
      id = "using-the-cache";
      name = "Using the cache";
      description = "What a dependency from a remote binary cache costs, in time or in requests.";
    }
    {
      id = "server-memory";
      name = "Memory of the server";
      description = "How much memory the server needs while builds run or wait.";
    }
    {
      id = "scheduling-quality";
      name = "Scheduling quality";
      description = "How close the build time of large and small commits that arrive one after another comes to the best possible schedule.";
    }
  ];
}
