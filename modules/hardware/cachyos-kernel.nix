{
  nix-cachyos-kernel,
  pkgs,
  ...
}:

{
  boot.kernelPackages = pkgs.cachyosKernels.linuxPackages-cachyos-latest;

  nixpkgs.overlays = [
    nix-cachyos-kernel.overlays.pinned
  ];
}
