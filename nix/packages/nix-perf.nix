# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  lib,
  stdenvNoCC,
  python3,
  runCommand,
  fetchurl,
  makeWrapper,
  util-linux,
  openssh,
  nix,
  qemu-utils,
  atkinson-hyperlegible-next,
}:
let
  dependencies = ps: [
    ps.boto3
    ps.jinja2
    ps.py-ecc
    ps.pydantic
    ps.scipy
  ];
  testDependencies = ps: [
    ps.boto3-stubs
    ps.moto
    ps.mypy
    ps.pytest
    ps.scipy-stubs
  ];
  python = python3.withPackages dependencies;
  pythonForTests = python3.withPackages (ps: dependencies ps ++ testDependencies ps);
  plotly = fetchurl {
    url = "https://registry.npmjs.org/plotly.js-basic-dist-min/-/plotly.js-basic-dist-min-3.6.0.tgz";
    hash = "sha256-NO4YDc00Ka+XOid8pj+xyjA0SA2beEaY2uaDRdfcguA=";
  };
  websiteFiles =
    runCommand "website-files"
      {
        nativeBuildInputs = [
          (python3.withPackages (ps: [
            ps.brotli
            ps.fonttools
          ]))
        ];
      }
      ''
        mkdir $out
        tar --extract --file=${plotly} --strip-components=1 --directory=$out package/plotly-basic.min.js
        pyftsubset "${atkinson-hyperlegible-next}/share/fonts/truetype/AtkinsonHyperlegibleNext[wght].ttf" --unicodes=U+0020-017F,U+2010-2026,U+00D7,U+2212 \
          --layout-features='*' --flavor=woff2 --output-file=$out/website.woff2
      '';
in
stdenvNoCC.mkDerivation {
  name = "nix-perf";

  src = lib.fileset.toSource {
    root = ../..;
    fileset = lib.fileset.unions [
      ../../agent
      ../../website
      ../../pyproject.toml
      ../tests/unit
    ];
  };

  nativeBuildInputs = [ makeWrapper ];
  nativeCheckInputs = [
    openssh
    pythonForTests
    util-linux
  ];

  env.NIX_PERF_WEBSITE_FILES = websiteFiles;

  dontBuild = true;
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    mypy
    python -m pytest --quiet -p no:cacheprovider nix/tests/unit
    runHook postCheck
  '';

  installPhase = ''
    runHook preInstall
    mkdir -p $out/share/nix-perf
    cp -r agent website $out/share/nix-perf
    makeWrapper ${lib.getExe python} $out/bin/nix-perf \
      --add-flags "-P -m agent" \
      --set PYTHONPATH $out/share/nix-perf \
      --set PYTHONDONTWRITEBYTECODE 1 \
      --set NIX_PERF_WEBSITE_FILES ${websiteFiles} \
      --suffix PATH : ${
        lib.makeBinPath [
          util-linux
          openssh
          nix
          qemu-utils
        ]
      }
    runHook postInstall
  '';

  passthru = { inherit pythonForTests websiteFiles; };
  meta.mainProgram = "nix-perf";
}
