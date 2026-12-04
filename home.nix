{
  config,
  lib,
  pkgs,
  ...
}:

let
  username = config.home.username;
in
{
  home = {
    # the extension of the collision backups of every home. One option
    # decides it for a home of a system build and for the standalone rehome
    # of fish.nix, which passes no extension flag
    backupFileExtension = "backup";

    # set by the NixOS/nix-darwin Home Manager module; only needed for standalone homeConfigurations
    homeDirectory = lib.mkDefault (
      if pkgs.stdenv.hostPlatform.isDarwin then
        "/Users/${username}"
      else if username == "root" then
        "/root"
      else
        "/home/${username}"
    );
    # the migration baseline, not the version of Home Manager in use;
    # raising it opts every home into the state migrations of the release notes
    stateVersion = "26.11";
  };
}
