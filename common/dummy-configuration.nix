{
  ...
}:

{
  boot.loader.systemd-boot.enable = true;

  networking.hostId = "12345678";

  system.stateVersion = "26.11"; # CI stand-in; no stateful data sits behind this pin

  fileSystems."/" = {
    device = "/dev/disk/dummy";
    fsType = "ext4";
  };
}
