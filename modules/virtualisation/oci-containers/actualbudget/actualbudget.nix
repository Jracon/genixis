{ ... }:

{
  networking.firewall.allowedTCPPorts = [
    5006
  ];

  system.activationScripts.create_actualbudget_directory.text = ''
    mkdir -p /mnt/actualbudget
  '';

  virtualisation.oci-containers.containers.actualbudget = {
    image = "docker.io/actualbudget/actual-server:latest";

    hostname = "actualbudget";
    pull = "newer";

    ports = [
      "5006:5006"
    ];
    volumes = [
      "/mnt/actualbudget:/data"
    ];
  };
}
