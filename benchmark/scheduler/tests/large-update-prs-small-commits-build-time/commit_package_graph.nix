# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  lib,
  coresByBuilder,
  kvmBuilder,
}:
let
  sum = lib.foldl' builtins.add 0;
  maximum = lib.foldl' lib.max 0;
  buildSlots = sum (lib.attrValues coresByBuilder);
  mostCores = maximum (lib.attrValues coresByBuilder);

  smallCommits = map (number: "small-commit-${toString number}") (lib.range 1 5);

  commitPushDelaysByRepo = {
    package-update = 0;
    pull-request-1 = 20;
    pull-request-2 = 40;
    pull-request-3 = 60;
  }
  // lib.listToAttrs (lib.imap0 (index: name: lib.nameValuePair name (90 + 25 * index)) smallCommits);

  hashTextBelowLimit =
    text: limit:
    lib.mod (lib.fromHexString (builtins.substring 0 12 (builtins.hashString "sha256" text))) limit;
  selectByHash = text: values: lib.elemAt values (hashTextBelowLimit text (lib.length values));

  buildSeconds = [
    2
    2
    3
    3
    4
    4
    5
    6
    7
    8
    10
    12
    16
    22
    35
    60
  ];
  outputMebibytes = lib.genList (_: 0) 10 ++ [
    1
    1
    4
    4
    16
    64
  ];
  largeOutputPackagePositions = [
    23
    35
    48
    65
    84
    93
    95
    117
  ];

  mkPackageSettings =
    repositoryName: basePackages: packages: number:
    let
      id = "${repositoryName}-${toString number}";
      nameOf =
        number:
        "package-${
          builtins.substring 0 10 (builtins.hashString "sha256" "${repositoryName}-${toString number}")
        }";
      candidates = lib.filter (package: !package ? requiredSystemFeatures) (packages ++ basePackages);
      candidateCount = lib.length candidates;
      # The product of two random numbers picks the first packages more often. Those are the libraries that most of nixpkgs needs.
      selectDependency =
        position:
        let
          select = part: hashTextBelowLimit "${id}-dependency-${toString position}-${part}" candidateCount;
        in
        (lib.elemAt candidates (select "first" * select "second" / candidateCount)).name;
      dependencyCount =
        if candidates == [ ] then
          0
        else
          selectByHash "${id}-count" [
            0
            1
            1
            2
            2
            3
          ];
      isInLongChain = lib.mod number 20 == 0;
    in
    {
      name = nameOf number;
      isShared = true;
      dependsOn = lib.unique (
        map selectDependency (lib.range 1 dependencyCount)
        ++ lib.optional (isInLongChain && number > 20) (nameOf (number - 20))
      );
    }
    // (
      if lib.mod number 25 == 12 then
        {
          kind = "cpu";
          totalCpuSeconds = 120;
        }
      else if lib.mod number 10 == 9 then
        {
          kind = "sleep";
          seconds = 30;
          requiredSystemFeatures = [ "kvm" ];
        }
      else
        {
          kind = "text";
          seconds = if isInLongChain then 14 else selectByHash "${id}-seconds" buildSeconds;
          mebibytes =
            if repositoryName == "package-update" && lib.elem number largeOutputPackagePositions then
              512
            else
              selectByHash "${id}-mebibytes" outputMebibytes;
        }
    );

  mkPackages =
    repositoryName: count: basePackages:
    lib.foldl' (
      packages: number: packages ++ [ (mkPackageSettings repositoryName basePackages packages number) ]
    ) [ ] (lib.range 1 count);

  updatePackages = mkPackages "package-update" 300 [ ];
  updatePackagesByName = lib.listToAttrs (
    map (package: lib.nameValuePair package.name package) updatePackages
  );

  withNeededUpdatePackages =
    packages:
    let
      dependenciesOf =
        package:
        map (name: {
          key = name;
          package = updatePackagesByName.${name};
        }) (lib.filter (name: updatePackagesByName ? ${name}) package.dependsOn);
      needed = builtins.genericClosure {
        startSet = lib.concatMap dependenciesOf packages;
        operator = { package, ... }: dependenciesOf package;
      };
    in
    packages ++ map (item: item.package) needed;

  mkPullRequest = name: withNeededUpdatePackages (mkPackages name 50 (lib.take 150 updatePackages));

  packagesReadByEvaluation = map (number: {
    name = "job-with-evaluation-build-${toString number}";
    isShared = true;
    kind = "sleep";
    seconds = 2;
    readByEvaluation = [
      {
        name = "needed-by-evaluation-${toString number}";
        isShared = true;
        kind = "sleep";
        seconds = 10;
      }
    ];
  }) (lib.range 1 4);

  packagesByRepo = {
    package-update = updatePackages;
    pull-request-1 = mkPullRequest "pull-request-1";
    pull-request-2 = mkPullRequest "pull-request-2";
    pull-request-3 = mkPullRequest "pull-request-3" ++ packagesReadByEvaluation;
  }
  // lib.genAttrs smallCommits (name: [
    {
      inherit name;
      isShared = true;
      kind = "sleep";
      seconds = 2;
    }
  ]);

  # No scheduler can beat any of these times, so the largest one is closest to the best possible time.
  shortestBuildSeconds =
    let
      secondsOf = package: package.seconds or (package.totalCpuSeconds / mostCores);
      withArrivals = lib.concatLists (
        lib.mapAttrsToList (
          repositoryName: packages:
          map (package: {
            inherit package;
            arrival = commitPushDelaysByRepo.${repositoryName};
          }) (lib.concatMap (package: [ package ] ++ (package.readByEvaluation or [ ])) packages)
        ) packagesByRepo
      );
      packagesByName = lib.mapAttrs (_: copies: {
        inherit (lib.head copies) package;
        arrival = lib.foldl' lib.min (lib.head copies).arrival (map (copy: copy.arrival) copies);
      }) (lib.groupBy (copy: copy.package.name) withArrivals);
      earliestPackageFinishSecond = lib.mapAttrs (
        _:
        { package, arrival }:
        secondsOf package
        + maximum (
          [ arrival ]
          ++ map (name: earliestPackageFinishSecond.${name}) (
            (package.dependsOn or [ ]) ++ map (read: read.name) (package.readByEvaluation or [ ])
          )
        )
      ) packagesByName;
      allPackages = lib.mapAttrsToList (_: { package, ... }: package) packagesByName;
      slotSeconds = packages: sum (map secondsOf packages);
    in
    maximum (
      lib.attrValues earliestPackageFinishSecond
      ++ [
        (slotSeconds allPackages / buildSlots)
        (
          slotSeconds (lib.filter (package: package ? requiredSystemFeatures) allPackages)
          / coresByBuilder.${kvmBuilder}
        )
      ]
    );
in
assert lib.all (
  position:
  let
    package = lib.elemAt updatePackages (position - 1);
  in
  package.mebibytes or 0 == 512
  && lib.any (other: lib.elem package.name other.dependsOn) updatePackages
) largeOutputPackagePositions;
{
  inherit packagesByRepo commitPushDelaysByRepo shortestBuildSeconds;
}
