# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

# The overview page shows one row per topic, in this order. A test joins a topic with its option `topic`.
# The numbers of the topics compare every tool with the baseline tool.
{
  baselineTool = "nix";
  topics = [
    {
      id = "evaluating-nix-code";
      name = "Evaluating Nix code";
      description = "How long the evaluation of Nix code takes: modules, imports of nixpkgs, caught errors, regular expressions, lock files and real packages.";
    }
    {
      id = "writing-the-build-graph";
      name = "Writing the build graph";
      description = "How long a tool needs to write the .drv files of new packages, with many, shared or imported dependencies and with large texts.";
    }
    {
      id = "repositories-and-inputs";
      name = "Repositories and flake inputs";
      description = "How long an evaluation waits for the Git repository, its source files and the inputs of the flake.";
    }
    {
      id = "several-evaluations";
      name = "Several evaluations at once";
      description = "How long many jobs or several flakes take when a tool can use 8 CPU cores.";
    }
    {
      id = "evaluation-memory";
      name = "Memory of the evaluation";
      description = "How much memory the evaluation of a very large flake needs.";
    }
  ];
}
