# The one list of the dispatcher instances (machine decision 25 of
# modules/services/dispatcher/README.md): one dispatcher instance serves one
# repository, with its own units, its own state directory, and its own
# webhook. The consumers of this list:
#
# - modules/services/dispatcher/dispatcher.nix generates one receiver
#   service, one run service, one poll service and timer, and one sweep
#   timer per entry, and the firewall rule that opens the port of every
#   entry on the podman interface.
# - modules/services/sandbox-tier.nix generates one leg-unit-<project>@ and
#   one leg-agent-<project>@ template pair per entry, bound to the project
#   root and the leg state root of the entry.
# - modules/services/backup/default.nix derives the dispatcher-state and
#   leg-state members of the backup set from each entry, the state
#   directory and the leg state root of the entry (issue 761).
# - lib/checks.nix runs the leg-units gate over every generated pair, the
#   dispatcher-instances gate over the fields of each entry (issue 765):
#   a malformed entry fails the flake check before a rebuild, and the
#   backup-scripts-fixture over the members of the set (issue 761).
#
# Fields:
#
# - name: the suffix of the unit names and of the state directory of the
#   instance. The entry with legacy true keeps the unsuffixed names of the
#   first deployment, so its journal keeps its name and the live loop
#   migrates with no state loss.
# - repository: the one repository that the receiver of the instance serves.
# - projectDir: the directory of the project under ~/projects of dev. It is
#   also the project segment of the leg template names, so it must hold
#   letters, digits, and underscore only: the charset of the polkit regex of
#   the tier, and the charset that dispatcher.py computes for the same
#   segment from DISPATCHER_PROJECT.
# - port: the webhook port of the receiver, on the podman bridge gateway.
# - legacy: true for the entry that keeps the unsuffixed unit names and the
#   state directory of the first deployment, and false for every other
#   entry.
#
# The trunk set of a project is no field of an entry: it lives in the git
# config of the clone of the project (machine decision 30 of the dispatcher
# README, the multi-valued project.trunks key), so a person names the trunks
# of a project with one git config command per trunk in main/ of its clone.
[
  {
    name = "genixis";
    repository = "jracon/genixis";
    projectDir = "genixis";
    port = 8741;
    legacy = true;
  }
  {
    name = "minecraft-recomposed";
    repository = "jracon/Minecraft_Recomposed";
    projectDir = "minecraft_recomposed";
    port = 8742;
    legacy = false;
  }
]
