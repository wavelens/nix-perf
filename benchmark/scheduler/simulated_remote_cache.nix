# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{ pkgs }:
let
  inherit (pkgs) lib;
  portWithPackages = 443;
  portsWithoutPackages = [
    8442
    8443
    8444
    8445
  ];
  ports = portsWithoutPackages ++ [ portWithPackages ];
  portUrl =
    port: "https://client" + lib.optionalString (port != portWithPackages) ":${toString port}";
  publicKey = "nix-perf-remote-cache-only-for-benchmark-machines:Ha/YV42ANO/e9IPxu5lcBdQgxbiBgbAZHfVQasC9RJU=";
  certificates =
    pkgs.runCommand "remote-cache-certificates" { nativeBuildInputs = [ pkgs.openssl ]; }
      ''
        mkdir $out && cd $out
        new_key="-newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes"
        openssl req -x509 $new_key -days 36500 -subj "/CN=nix-perf" -keyout ca.key -out ca.crt
        openssl req -new $new_key -subj "/CN=client" -keyout client.key -out client.csr
        printf 'subjectAltName=DNS:client\nbasicConstraints=critical,CA:FALSE\n' > client.ext
        openssl x509 -req -days 36500 -in client.csr -CA ca.crt -CAkey ca.key -extfile client.ext -out client.crt
      '';
in
{
  urls = count: map portUrl (lib.takeEnd count ports);

  inherit publicKey;
  signingKey = "nix-perf-remote-cache-only-for-benchmark-machines:30QWirzlQ00w24MlW+xLviL21U3iAQMBFSPafJa3kModr9hXjYA07970g/G7mVwF1CDFuIGBsBkd9VBqwL1ElQ==";

  cacheTrustConfiguration = {
    imports = [ ./remote_cache_count_option.nix ];
    security.pki.certificateFiles = [ "${certificates}/ca.crt" ];
    nix.settings.trusted-public-keys = [ publicKey ];
  };

  clientConfiguration = {
    networking.firewall.allowedTCPPorts = ports;

    services.nginx = {
      enable = true;
      additionalModules = [ pkgs.nginxModules.njs ];
      appendConfig = "worker_rlimit_nofile 65536;";
      eventsConfig = "worker_connections 16384;";
      commonHttpConfig = ''
        js_import simulated_remote_cache from ${./simulated_remote_cache.js};
        log_format port_and_request '$server_port $request';
      '';
      virtualHosts.client = {
        onlySSL = true;
        listen = map (port: {
          addr = "0.0.0.0";
          inherit port;
          ssl = true;
        }) ports;
        extraConfig = "access_log /var/log/nginx/access.log port_and_request;";
        sslCertificate = "${certificates}/client.crt";
        sslCertificateKey = "${certificates}/client.key";
        locations = {
          "/".extraConfig = "js_content simulated_remote_cache.delayThenServeFile;";
          "@package" = {
            root = "/srv/remote-cache";
            extraConfig = ''
              log_not_found off;
              if ($server_port != ${toString portWithPackages}) {
                return 404;
              }
            '';
          };
          "= /nix-cache-info".return = ''200 "StoreDir: /nix/store\nWantMassQuery: 1\nPriority: 40\n"'';
        };
      };
    };
  };
}
