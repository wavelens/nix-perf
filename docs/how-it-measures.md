# How nix-perf Measures

## Measurement

- All measurements start new virtual machines, so files and caches from earlier measurements don't carry over.
- Each virtual machine uses dedicated physical CPU cores if enough are available. The report states when they were shared. Every measurement checks this at the end and fails if a virtual machine used other cores.
- A random value selects the inputs and the order of the measurements. Official runs use the first public drand value to appear after the commit. The value is unknown at commit time. Commits before 2026-12-31 use the first value 24 hours after the commit.
- The run measures one tool twice under two names. This shows how much the average over all machine sets differs by chance. A difference between two tools counts only if it is larger than that.
- Failed measurements stay in the results. Comparisons skip any tool with a failed measurement.
- Failed measurements of the twice-measured tool lead the noise check to ignore this input for this machine set. Fewer than two machine sets left lead to no noise check and no tool comparison on the website. The overview tables mark only the other tools then.

## Comparison

1. The median of all repetitions for each tool, input and machine set
2. The ratio between the two tools for each input
3. The geometric mean of these ratios for each machine set
4. A 95% t-interval of the logarithms across all machine sets

A tool is better only if the whole interval is outside a difference with no practical impact and outside the 95% interval of the two measurements of the same tool. A machine set is one computer on AWS or one repetition of the whole measurement on a local computer.

## Summary by Topic

The overview page of a benchmark type starts with one number per topic and tool. A topic is a group of tests that answer the same question, for example "Overhead per build" for the schedulers or "Downloading packages" for the binary caches. `benchmark/<type>/topics.nix` lists the topics with a name and a description. A test joins a topic with its option `topic`, which also names the one metric of the test that counts.

1. The ratio between the tool and the baseline tool of each test, from the comparison above. The baseline tool is the default tool of the benchmark type, for example `nix` for the schedulers, and `topics.nix` names it as `baselineTool`. The ratio says how many times worse the tool is. The baseline tool has 1 and a better tool has less than 1, for metrics where lower is better and for metrics where higher is better. Ratios have no unit, so seconds, MiB and requests fit into one number.
2. The geometric mean of these ratios over all tests of the topic. Every test has the same weight.

- A tool gets no number for a topic if a test of the topic has no result of it that can be compared, for example because the test did not run yet. The page shows "incomplete" and "2 of 3 tests" instead.
- A tool with a failed measurement in some tests of a topic keeps a number: the geometric mean over its other tests. "failed 1 of 4 tests" stands next to it in the table and in the chart. This number comes from fewer tests than the numbers of the other tools, so it gets no bold or underline and doesn't count when the marks of the other tools are chosen. A tool that failed all tests of a topic shows "failed".
- A test counts as soon as two tools with comparable runs exist for its metric. The page says how many tests of a topic count and lists the others. It labels a number that comes from only one test with "single test".
- Times that include the evaluation and times that don't never share a topic. Every test states this in its option `topic` and the website refuses to build if a topic mixes them.
- The interval of a number is the geometric mean of the lower ends and the geometric mean of the upper ends of the 95% intervals of its tests. The baseline tool counts as exactly 1 there. The standard error of a mean is never larger than the mean of the standard errors, even if the tests depend on each other. The interval is therefore at least as wide as a 95% interval of the number, and wider than necessary if the tests are independent. In a topic that compares with the best tool, it doesn't account for the fact that the same measurements also select this tool.
- If a test has no interval, for example with one machine set, the page shows the lowest and the highest ratio of the tests instead. This range is not an interval. It looks like one on the page, but a note appears on it under the pointer and screen readers read "Lowest and highest test" before it.
- A topic compares with the best tool of each test instead if the baseline tool has no number for the topic, or if the benchmark type names no baseline tool. The best tool then has 1 and no tool has less. The row of the topic says "Compared with the best tool". The best tool of a test is the best of the measured tools, so a new tool can change the numbers of the other tools there. The interval and the lowest and highest test come from the comparison of each tool with the tool that has 1, in both cases. No number is converted from one to the other.
- Bold marks the best number of a topic and underline the second best. A tool shares the mark if its interval reaches the interval of the marked number, or if it shows the same number. A number without an interval, for example with one machine set, counts as an interval of itself, so the lowest and highest test never make two tools share a mark. No tool has a mark if all tools share the first one.
- "Show Rendered Image" on the overview page opens the same numbers as a chart: a file without background that follows the light or dark setting of the viewer. The topics stand in two columns and each topic has one bar per tool. The bars start at the line of 1 and their length is logarithmic: each line doubles the number. A bar to the left is a tool that is better than the baseline tool. A thin line over the end of a bar shows the interval of the number, and a dashed line the lowest and the highest test instead. Bold and underline mark the same tools as in the table. A tool with 1 keeps a short mark, a tool without a number has no bar and a topic without a comparison is left out. Below the topics, a table shows the features of the feature tables of the benchmark type with one mark per tool: a green check for yes, a yellow check for partly, a red cross for no and a short line for not checked. The last lines list the versions of the tools in the runs of the chart.
- A number per topic hides in which tests a tool is good or bad. Each topic links to the ratios of its tests, and the table of all results below it stays the same.
- The topics change nothing about the measurements. Results from before the topics get the topic of the current test. A test counts only if its results have the metric that the topic names.

## Runs on AWS

`nix run .#scheduler-all-build-chain -- --aws` rents one computer per machine set, runs the benchmark there, copies the results back and terminates the computers. The normal AWS login from the AWS command line or environment variables is enough.

- `--max-runtime 24`: Maximum time in hours for each machine set, including new computers after AWS takes one away. All computers terminate themselves before this time ends, even if they lose the connection. The run prints the maximum cost before it rents the computers: hours × price per hour × number of computers. A run with all tools needs at least 9 hours for `dispatch-speed-chain`, 13 for `dispatch-speed-many` and 33 for `dispatch-speed-wide`.
- `--aws-machine`: `c6gd.metal` (Arm, $2.46 per hour) or `m6id.metal` (x86, $7.59 per hour). In AWS GovCloud they cost $2.97 and $9.61.
- `--aws-spot`: Rent spot machines. AWS sells them at a lower, changing price, but can take them away at any time. The run then discards the results of this machine set and measures it again from the start on a new computer. The run prints the current spot price and never pays more than the normal price per hour. AWS has a separate vCPU limit for spot machines (quota `L-34B43A08`).
- `--aws-region`: `us-east-1` (default), or the `us-gov-west-1` and `us-gov-east-1` regions of AWS GovCloud. GovCloud needs its own AWS login. The region needs a default VPC, which some GovCloud accounts don't have. `us-gov-east-1` doesn't offer `m6id.metal`.
- `--aws-image ami-…`: Your own NixOS image instead of the newest official one. AWS GovCloud probably needs this option, because we know of no official NixOS images there.
- `--official-results`: Accept only committed code, all tools (also [without some of them](#run-without-a-tool)) or a single tool, a size `full` and a random value derived from the commit.

Use `nix run .#upload-aws-image` to get a NixOS image into a region without an official image:

- `nix run .#upload-aws-image -- --aws-region us-gov-west-1` copies the newest NixOS 26.11 image into your AWS account and prints its ID for `--aws-image`. Add `--aws-machine m6id.metal` for the x86 image.
- The image comes from the build server of the NixOS project and Nix checks its signature. Your computer needs about 10 GB of free disk space and uploads about 4 GB.
- AWS charges for the storage of the image until you delete it: `aws ec2 deregister-image --region us-gov-west-1 --image-id ami-… --delete-associated-snapshots`.

If AWS has no free machine, the run tries again every 5 minutes until too little of `--max-runtime` is left. If a computer fails or the time runs out, the run keeps all finished measurements and is marked as stopped early. Such a run can't be published.

## Compare Tools from Different Runs

Every tool can run on its own. The same tool can also run for official results: `nix run .#scheduler-hydra-build-chain -- --aws --official-results --size full`. The website shows the latest runs of all tools together for each test. A new tool or a new version doesn't require rerunning other tools.

- Tools from the same run: the website can compare them with the procedure above.
- Tools from different runs: the website can compare the mean of all machine sets for one tool with the mean for the other tool (95% Welch t-interval on logarithms). This comparison can include differences between computers. It can account for the larger noise in both runs.
- The website can't claim which is better when computers, inputs, virtual machines, or test versions differ. It can rank the largest group of comparable tools and mark the rest with ⚠. Runs of different sizes are comparable. Local runs and runs on AWS follow the same rule.
- A ⚠ next to a tool: the latest run is not official or used an old test version.
- "Published only" can show the latest official run for each tool and hide tools without an official run. The checkbox is on by default. Browser cookies store the choice.

## Run Without a Tool

`nix run .#scheduler-all-build-chain -- --without-tool gradient` measures all tools except the named one. Repeat the option to leave out more tools. It works for local runs, with `--aws`, with `--gradient` and for official results.

- The run states it: `run.json` lists the tools in `without_tools`, `definition.json` contains only the measured tools, and the report of the run shows "Left out". The command to repeat the run has the same option.
- The run still measures one tool twice. If the left-out tool is the twice-measured one, the first remaining tool by name takes its place. The scheduler tests measure `gradient` twice, so a run without `gradient` measures `grey-havens` twice.
- The results of each measured tool go into its own folder as always. The left-out tool keeps its latest earlier run on the website, and the rules of [Compare Tools from Different Runs](#compare-tools-from-different-runs) decide if it is comparable with the new results.
- A later run of only the left-out tool, like `nix run .#scheduler-gradient-build-chain`, adds it again without measuring the other tools again.
- Only a run of all tools can leave tools out, and at least one tool must remain.

## Exit Code of a Run

- 0: the run is complete and every measurement has a result.
- 2: the run is complete, but some measurements failed. The results are saved with these failures and can be published.
- 1: the run is broken. It stopped early, could not start or could not save its results. Measure it again.

A run with `--aws` or `--gradient` ends with the same codes. The program of each rented computer or exec job follows them as well, so an exec job whose tool failed a measurement shows as failed in Gradient with the exit code 2, and its results are still downloaded.

## Test Mode

`nix run .#scheduler-all-build-chain -- --test-mode` checks that a whole run works, from the first virtual machine to the report. It finds errors of a tool, a test or the run itself in minutes, which otherwise show up after hours of measurements. Its values are not benchmark results.

- Every tool is measured once per machine set, with one input. This includes the second measurement of the twice-measured tool. The default size is `single` with one machine set. `--size full` uses every machine set of an official run.
- The functions `prepare`, `measure` and `check` get the time limit `testMode.timeoutSeconds` of the test, 15 minutes at most by default. A test can serve the smaller flake `testMode.flake` and measures one round where it normally repeats its measured part.
- The virtual machines and the tools are the same as in a normal run. Only the time limit, the flake and the number of rounds differ.
- At the end, the results pass the same steps as a publication in a folder that is deleted afterwards: the copy into the folders of the tools, the check that the planned measurements are all there and the comparison of the tools. With `--official-results`, the run also follows all rules of official results, before the start and at the end: committed code on GitHub, a public random value, `--size full` and separate CPU cores.
- The run ends with the exit code 2 if a measurement fails, like every run. It also lists every tool with `ok` or with its first error.
- It works for local runs, with `--aws` and with `--gradient`. Every machine set is still one rented computer or one exec job, so this also checks the upload and the download of the results.
- `run.json` contains `"test_mode": true`, the report shows "Test mode: not benchmark results" and the default folder name starts with `test-mode-`. `copy-results` refuses such a run and the website refuses to build with one. A run in the test mode never has the source of official results.
- The test mode can't find errors that only appear with the full size of the packages or only in some measurements.

## Stop a Failing Tool Early

`-- --stop-tool-after-failures 3` stops measuring a tool in a machine set after 3 of its measurements failed there in a row. The run records the other measurements of this tool in the machine set as failed with the reason "Not measured", without starting their virtual machines. A tool that fails every time then costs 3 time limits per machine set and not one for every measurement.

- Official results use 5 by default: `--official-results` alone is the same as `--official-results --stop-tool-after-failures 5`. `--stop-tool-after-failures 0` measures everything. Runs without `--official-results` measure everything by default.
- The two names of the twice-measured tool count together. A successful measurement starts the count again.
- The other tools are measured as always. Comparisons already skip a tool with a failed measurement.
- `run.json` contains the number in `stop_tool_after_failures` and the report shows it. The command to repeat the run has the same option.

## Publish Results

1. `nix run . -- copy-results <folder>` copies the results into the repository. Official results go to `benchmark/<type>/tools/<tool>/results/`, all others to `benchmark/<type>/local-results/`.
2. Use `git add benchmark` to add the copied results to git. Nix ignores files that git doesn't track.
3. Use `nix build .#website` to build the website. The build step can mark runs within `local-results/` as "Incomplete Benchmark". Latest runs of each tool count, even when older runs are larger. Older runs stay listed.

## Known Gaps

- Commit timestamps come from the committer and can be wrong. Only the push time on GitHub shows that the commit is older than its random value.
- The website can check the commit time and the random value that a run stores. It can't check whether the results are real. Repeat the run to verify the results.
- Results record the kernel of the AWS machine, but not the NixOS image. Official results can come from a custom image (`--aws-image`).
- Results don't record whether AWS took a spot machine away and the run measured a machine set again.
- No external log records runs. Unwanted results can therefore get dropped.
- Virtual machines run a little slower than real hardware.
