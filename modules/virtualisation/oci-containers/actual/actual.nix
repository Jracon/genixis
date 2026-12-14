{ ... }:

{
  networking.firewall.allowedTCPPorts = [
    5006
  ];

  system.activationScripts.create_actual_directory.text = ''
    mkdir -p /mnt/actual
  '';

  virtualisation.oci-containers.containers.actual = {
    image = "docker.io/actualbudget/actual-server:latest";

    hostname = "actual";
    pull = "newer";

    ports = [
      "5006:5006"
    ];
    volumes = [
      "/mnt/actual:/data"
    ];
  };
}
