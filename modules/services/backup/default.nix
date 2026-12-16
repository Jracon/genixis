{
  pkgs,
  ...
}:

let
  # The shared timer shape of the daily oneshots (lib/oci-containers.nix).
  oci = import ../../../lib/oci-containers.nix;

  # The one list of the dispatcher instances
  # (lib/dispatcher-instances.nix, machine decision 25): each entry adds
  # its state directory and its leg state root to the set, so a new
  # instance joins the backup with no edit here (issue 761).
  instances = import ../../../lib/dispatcher-instances.nix;

  # The archive-name suffix of the members of one entry: the name of the
  # entry, the suffix of its state directory
  # (modules/services/dispatcher/dispatcher.nix).
  memberSuffix = inst: "-${inst.name}";

  # The members of the backup set: the archive entry name and the source
  # path of each member (docs/backups.md). The dispatcher members hold the
  # state directory of each entry and the leg state root of each entry
  # (modules/services/sandbox-tier.nix, legStateRootOf).
  members = [
    {
      name = "transcripts";
      path = "/home/dev/.claude/projects";
    }
  ]
  ++ (map (inst: {
    name = "dispatcher-state${memberSuffix inst}";
    path = "/home/dev/.local/state/dispatcher${memberSuffix inst}";
  }) instances)
  # The memory member derives from no instance list. The user
  # instructions layer rules each project-local memory empty, so no
  # later instance adds a memory member. The set holds the one
  # genixis tree as the safety net of the owner
  # (docs/adr/no-per-instance-memory-members.md).
  ++ [
    {
      name = "memory";
      path = "/home/dev/projects/genixis/.claude/memory";
    }
  ]
  ++ (map (inst: {
    name = "leg-state${memberSuffix inst}";
    path = "/home/dev/projects/${inst.projectDir}/.claude-legs";
  }) instances)
  ++ [
    {
      name = "forgejo-data";
      path = "/mnt/forgejo/data";
    }
  ];

  # The number of daily archives that the timer keeps (docs/backups.md).
  keep = 30;

  # The public half of the age recipient. The private half stays with the
  # owner and sits on no host of this repository (docs/backups.md).
  recipient = ./backups.pub;

  stageLinks = builtins.concatStringsSep "\n" (
    map (member: ''ln -s ${member.path} "$STAGE"/${member.name}'') members
  );

  memberNames = builtins.concatStringsSep " " (map (member: member.name) members);
in
{
  system.activationScripts.create_backups_directories.text = ''
    mkdir -p /mnt/backups
    chmod 700 /mnt/backups
  '';

  systemd = {
    services.backups = {
      description = "Write the daily archive of the backup set (docs/backups.md)";

      path = [
        pkgs.age
        pkgs.coreutils
        pkgs.gnutar
      ];

      script = ''
        set -euo pipefail

        DATE=$(date +%Y-%m-%d)
        BACKUP_DIR=/mnt/backups
        STAGE=$(mktemp -d)
        trap 'rm -rf "$STAGE"' EXIT

        # Stage each member under its archive entry name. The tar step
        # follows each link, so each source lands under its member name.
        ${stageLinks}

        mkdir -p "$BACKUP_DIR"

        # Sweep the failure path of earlier runs: a stray unencrypted tar
        # under the landing stays readable until a person removes it, so
        # each run removes every plaintext name before it writes (issue
        # 528). The globs end in .tar and in .part, so they never match an
        # encrypted archive.
        rm -f "$BACKUP_DIR"/backups-*.tar "$BACKUP_DIR"/backups-*.tar.age.part

        # One stream holds every member: tar writes no archive to the
        # disk, and age encrypts the stream with the pinned recipient key,
        # because the transcripts and the dispatcher state can hold secret
        # text (docs/backups.md). The .part name keeps a partial stream of
        # a failed run out of the archive names, and the move lands the
        # final name only after age wrote the stream whole.
        tar -C "$STAGE" -chf - ${memberNames} | age -R ${recipient} -o "$BACKUP_DIR/backups-$DATE.tar.age.part"
        mv "$BACKUP_DIR/backups-$DATE.tar.age.part" "$BACKUP_DIR/backups-$DATE.tar.age"

        # Retention: the archive names sort by date, so the oldest archive
        # sits first in the glob. Keep the newest ${toString keep} archives.
        shopt -s nullglob
        archives=("$BACKUP_DIR"/backups-*.tar.age)
        excess=$(( ''${#archives[@]} - ${toString keep} ))
        if (( excess > 0 )); then
          for (( i = 0; i < excess; i++ )); do
            rm -- "''${archives[$i]}"
          done
        fi
      '';

      serviceConfig = {
        Type = "oneshot";
        User = "root";
      };
    };

    timers.backups = oci.dailyTimer "backups";
  };
}
