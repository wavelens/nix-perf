# How nix-perf Measures

## Measurement

- All measurements start new virtual machines, so files and caches from earlier measurements don't carry over.
- Each virtual machine uses dedicated physical CPU cores if enough are available. The report states when they were shared. Every measurement checks this at the end and fails if a virtual machine used other cores.
- A random value selects the inputs and the order of the measurements. Official runs use the first public drand value to appear after the commit. The value is unknown at commit time. Commits before 2026-12-31 use the first value 24 hours after the commit.
- The run measures one tool twice under two names. This shows how much the average over all machine sets differs by chance. A difference between two tools counts only if it is larger than that.
- Failed measurements stay in the results. Comparisons skip any tool with a failed measurement.
- Failed measurements of the twice-measured tool lead the noise check to ignore this input for this machine set. Fewer than two machine sets left lead to no noise check and no tool comparison on the website.

## Comparison

1. The median of all repetitions for each tool, input and machine set
2. The ratio between the two tools for each input
3. The geometric mean of these ratios for each machine set
4. A 95% t-interval of the logarithms across all machine sets

A tool is better only if the whole interval is outside a difference with no practical impact and outside the 95% interval of the two measurements of the same tool. A machine set is one computer on AWS or one repetition of the whole measurement on a local computer.

## Runs on AWS

`nix run .#scheduler-all-build-chain -- --aws` rents one computer per machine set, runs the benchmark there, copies the results back and terminates the computers. The normal AWS login from the AWS command line or environment variables is enough.

- `--max-runtime 24`: Maximum time in hours for each machine set, including new computers after AWS takes one away. All computers terminate themselves before this time ends, even if they lose the connection. The run prints the maximum cost before it rents the computers: hours × price per hour × number of computers. A run with all tools needs at least 9 hours for `dispatch-speed-chain`, 13 for `dispatch-speed-many` and 33 for `dispatch-speed-wide`.
- `--aws-machine`: `c6gd.metal` (Arm, $2.46 per hour) or `m6id.metal` (x86, $7.59 per hour). In AWS GovCloud they cost $2.97 and $9.61.
- `--aws-spot`: Rent spot machines. AWS sells them at a lower, changing price, but can take them away at any time. The run then discards the results of this machine set and measures it again from the start on a new computer. The run prints the current spot price and never pays more than the normal price per hour. AWS has a separate vCPU limit for spot machines (quota `L-34B43A08`).
- `--aws-region`: `us-east-1` (default), or the `us-gov-west-1` and `us-gov-east-1` regions of AWS GovCloud. GovCloud needs its own AWS login. The region needs a default VPC, which some GovCloud accounts don't have. `us-gov-east-1` doesn't offer `m6id.metal`.
- `--aws-image ami-…`: Your own NixOS image instead of the newest official one. AWS GovCloud probably needs this option, because we know of no official NixOS images there.
- `--official-results`: Accept only committed code, all tools or a single tool, a size `full` and a random value derived from the commit.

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
