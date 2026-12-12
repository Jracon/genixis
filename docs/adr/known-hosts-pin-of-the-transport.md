---
created: 2026-12-11
status: accepted
---
# The known-hosts pin of the leg transport rides a read-only bind

A record of the register, made 2026-12-11. The index of the register sits in docs/decisions.md.

Made: the worker leg of issue 805, inside the brief of the issue. The tier and the dispatcher environment are security spine, so the owner reviews the change line by line and merges (docs/adr/spine-work-by-agents.md).

## Context

The ssh command of the request file of every leg pins the forge host key through the option UserKnownHostsFile, and the dispatcher derived the path per instance: the legacy instance through the path that the code computes from its own project dir, and every produced instance through DISPATCHER_KNOWN_HOSTS, which named the copy inside the main/ checkout of the legacy project (modules/services/dispatcher/dispatcher.nix, modules/services/dispatcher/runtime.py). ProtectHome=tmpfs hides every home path that no bind names, and no bind carried the checkout of the legacy project into the leg units of a produced project, so the pin named a path that no leg of a produced project could read: StrictHostKeyChecking=yes ended each fetch and each push of those legs at the host key check (issue 805). The legs of Minecraft_Recomposed issues 214 and 227 hit the failure, and the issues 768 and 869 of this repository name the same view from inside such units.

## Decision

The transport pins the host key at the deployed home copy of the committed line: the file .ssh/forge_known_hosts of the home of dev, which ssh.nix writes from the committed pin beside the ssh config of the owner, so every host that the flake configures carries the file by build and no leg depends on the checkout of another project. The leg template binds that file read-only into every leg unit, and the bind names the file alone, because the rest of the home ssh tree holds private keys that no leg may read (modules/services/sandbox-tier.nix, forgeKnownHosts). The dispatcher units name the same path through DISPATCHER_KNOWN_HOSTS for every instance, and the leg-units gate holds the entry of the dispatcher environment, the read-only bind of the tier, and the home.file deployment of the pin together, so a later change of any side fails the build (lib/checks.nix).

## Options that lost

Bind the copy of the legacy checkout read-only into every leg unit, the smaller diff, because it keeps the transport of the produced legs bound to the mutable checkout of another project: a checkout is standing state of the host rather than build output, and the pin then fails again when the checkout moves or sits on another branch, the class that the issues 768 and 869 name. Turn strict host-key checking off for the legs, because the check is the trust boundary of the loop and a changed host key must stop a leg, never pass it (issue 805, rejected). Bind the whole home ssh tree or the whole home read-only, because the tree holds private keys and the home holds more than a leg may read: the push key rides the agent socket of the leg alone, and the pin is the one public file that the transport needs (issue 805, rejected).

## Consequences

Every leg of every instance reads the pin through the bind, and a host that deploys no pin stops its leg units at start, because the bind carries no minus prefix: the failure lands before any session runs. A rotation of the forge host key reaches the legs at the next home switch, not at the next fetch of the legacy checkout, and the rotation stays a one-line commit of the new public key beside the rebuild (docs/secrets.md). The units of the legs of the legacy instance gain a bind that they did not need, because the project-root bind and the overlay lowerdir of those units already carried the checkout copy. The code default of runtime.py follows the home copy, so a hand run of the dispatcher code outside the units names the same path as the units do.

## Status

accepted.

## Reopens

a second forge host key that the transport of one leg must serve, or a ruling that a key rotation must reach the legs faster than a home switch does.
