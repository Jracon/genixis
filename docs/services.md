# services

Host services beyond the containers: the factory dispatcher, the tailnet, the sync, the Reticulum node, the backups timer, and the layers that keep a spawn storm off the host `services`.

## Five Host Services

Five host services run on the NixOS hosts:

1. Dispatcher on `services`: the factory loop that turns forge events into agent sessions (modules/services/dispatcher/).
2. Tailscale: `media` and `services` run the subnet router, `desktop` the client (modules/services/tailscale/).
3. Syncthing on `media` and `services` (modules/services/syncthing.nix).
4. Reticulum node rnsd on `media` and `services` (modules/services/reticulum.nix).
5. Backups timer on `services`: the daily archive of the backup set (modules/services/backup/; docs/backups.md).

## Dispatcher

Dispatcher rules, at their realization in modules/services/dispatcher/dispatcher.nix:

1. A module activates only when the encrypted webhook secret is committed, and the user `dev` lingers.
2. One dispatcher instance serves one repository, with its own units and its own state directory (machine decision 25 of dispatcher/README.md). The instance list `lib/dispatcher-instances.nix` holds the entries, and the generator in dispatcher.nix produces one unit set per entry. The units of one instance are three systemd user services of `dev`: the receiver service, and the oneshots `dispatcher-run` and `dispatcher-poll`. Each unit name carries the suffix of the instance.
3. A sweep timer runs every minute from boot. A poll timer is the fallback path and stays off by default.
4. A receiver binds the podman bridge gateway `10.88.0.1` on the port of its entry, and the firewall opens the port of every entry on the podman interface only.
5. A unit environment sets `TMUX_TMPDIR` to the runtime directory of the user, so the view windows of the legs join the tmux server of the login.
6. A receiver verifies the HMAC signature of each delivery and enqueues the event. A sweep claims one event per pass, with a minimum spacing of sixty seconds between spawns, and starts each leg with `project spawn --headless` inside a sandboxed template instance of the sandbox tier. The spawn allows the trunk envrc of the project on the host before each session (issue 898): the allow record starts the direnv chain of the worktree claim, so the environment of the project loads into the leg and carries the toolchain of its gates, the pinned series of the project shell, while the unit PATH of python3 and go stays the floor (runtime.py, allow_main_envrc).
7. Exit codes 11 and 12 retry twice, code 7 pings the owner, and code 2 marks a dispatcher defect (dispatcher/README.md).
8. A readiness gate parks an issue whose brief answers no ambiguity class of the factory skill, with the missing classes named in one comment, and no leg starts. The watched start of the `/watch` command runs no gate: the windowed worker asks the unanswered classes in the session, and the typed answers fill the lines (dispatcher/README.md).
9. A person starts a leg also by a status label: the rough label starts a refinement leg on any issue content, the ready label starts the worker through the gate, a plain answer of a person on an issue that holds the ask label starts the refinement continuation, and a label change of the agent login starts no leg. Four agent-authored transitions are ruled and start their continuations inside a bound: the cleared ask label of a final refinement starts the research leg and the worker leg with the ready label that the dispatcher writes, the research record starts its adversarial review, and the mid-run park of a worker leg writes the ask label (dispatcher/README.md).
10. Full rules of the loop, above all the leg types, the status labels, the readiness gate, the red gate, and the in-flight map, sit in the README of the module.
11. The sandbox tier of issue 607 bounds each spawned leg (modules/services/sandbox-tier.nix): each leg runs as an instance of one root-authored service template of the pair of its dispatcher instance (one pair per entry of `lib/dispatcher-instances.nix`) on the system manager, which enforces the IP firewall of the tier in the kernel (the user manager skips it for non-root), a polkit delegation scoped to the leg template names and the start and stop verbs answers the spawn and stop calls of the receiver, and a local squid on the loopback answers as the allowlisting forward proxy, with the plan endpoints of the flake as the source of its allowlist beside the forge, github, the nix cache, and the crate registry of the rust toolchain. The overlay tier of issues 827 and 936 bounds the writes of each leg: `+`-prefixed `ExecStartPre` lines of the leg template mount one copy-on-write layer at the view path of the per-leg layer directory, because the manager of systemd 262 builds one fresh mount namespace for every process it forks for a unit, so no mount of a control command reaches the main processes and no session ever saw the `!`-prefixed mount lines of the first shape (issue 936), the view entry of `BindPaths` binds the overlaid tree over the project root of every process of the unit, the state entry binds the real leg state over the view path, and an `ExecStopPost` line takes the view down at the stop, every write of the session lands in the per-leg layer directory below `~/.leg-overlay`, a root of its own beside the cache carve-out where the unit binds the layer directory of its own leg alone (issue 866), and the cache carve-out names the caches that the tools of a leg write, one bind per entry with the minus prefix in the place of the whole cache tree, with the model cache of qmd bound read-only beside them, because the whole-tree bind carried every cache of every leg into every unit (issue 867, docs/adr/cache-carve-out-names-tool-caches.md), the dispatcher reconciles the shared tree of the branch with the forge before each spawn, discards the layer at the teardown of the leg, and keeps the layer of a failed spawn until the next spawn prunes it, so the output of the overlay path of a failure stays readable (issue 883), and the push through the reviewed pull request stays the only route through which work of a leg survives (docs/adr/overlay-tier-per-leg.md). The first `ExecStartPre` line of the leg template is the start sitter of issue 893: the cgroup of a unit with the cgroup exit type empties between the exit of the last control process and the registration of the initial process, the empty-cgroup handling of systemd 262 fires the stop path inside that window, and a start job then answers done over a unit that ran nothing, so the sitter backgrounds one bounded sleep that keeps the cgroup non-empty from the first control process of the start until the initial process registers. A generation that removes the templates leaves a running leg running to its end: both templates carry the X-StopOnRemoval directive of the Unit section, which unitConfig renders and the switch tool reads in the loaded unit at a removal (issue 883, the ruling of the owner of 2026-12-11). The agent template also carries the X-RestartIfChanged and X-StopIfChanged directives of the Service section, which the switch tool reads and systemd ignores as the reserved prefix, so a rebuild restarts no loaded agent instance. The leg-unit template carries neither directive, under the bisection ruling of issue 886 (the owner record of 2026-12-12): after the switch of 2026-12-12 10:42 wrote the three directives into both templates, every start of a leg unit with complete state answered success and ran nothing, so the bisection dropped the pair from the leg-unit template. The start skipped again under the generation without the pair, and the manager trace of issue 893 cleared the pair: the empty-cgroup stop of the start window is the trigger, and the start sitter closes it. The pair stays off the leg-unit template under the standing ruling, and a rebuild that changes the leg template restarts a loaded leg-unit instance again. The sandbox probe harness of the tier quotes each control of a spawned leg on `services`: a write outside the carve-outs, a read in `~/.ssh`, direct egress, a proxy bypass, the placement of the supervisor socket and the session process of the leg, the overlay of the project root, the layer tree of the leg against the other legs, the cache carve-out of the unit against the whole cache tree (issue 867), the shell of the project on the PATH of the session (issue 898), and the forge protections of the hook. The tier that the probes measure is spine: an agent writes it, and the owner reviews it line by line and merges it. The harness runs live on the host alone, never in the gate (dispatcher/README.md).

Workaround record, the start sitter of the leg template. Context: systemd 262 ends a unit with the cgroup exit type inside its own start when the cgroup empties between the exit of the last control process and the registration of the initial process, so every first start of a fresh leg-unit instance answered success and ran nothing (issues 886 and 893). Decision: the first `ExecStartPre` line of the leg template backgrounds one bounded sleep of 600 seconds, which keeps the cgroup non-empty across the whole start. Options that lost: a root `ExecStart` wrapper that folds the mounts into the initial process and drops to the user of the template, because it moves the privilege drop from the manager into a script and widens the spine. A change away from the cgroup exit type, because the main-process tracking that the default exit type needs guesses one process of a cgroup that holds the supervisor and its sessions, and the incident of issue 634 disproved the guess. An upstream defect report alone, because it repairs no start of the loop while it waits on the systemd project, and the tracker issue of the defect carries it. Consequences: each leg unit carries one sleep process for the first 600 seconds of its life, a stop of the unit kills the sleep with the cgroup, and the systemd defect itself stays. Status: keep as a stated design. Reopen trigger: a systemd release that starts a unit with the cgroup exit type and control processes without the sitter, proven with the probe recipe of issue 886 by the owner.

The loop end to end, from the `/loop` comment of a person to the merge of the owner. The register allows the diagram where a structure outgrows prose (docs/adr/architecture-diagrams-allowed.md). The viewer draws the mermaid fence (mkdocs.yml), and the source stays a plain read. The factory skill is modules/programs/cli/claude/skills/factory/SKILL.md, and the deep reference of the loop holds the full rules (modules/services/dispatcher/README.md). Each claim of the diagram names the source that backs it.

```mermaid
flowchart TD
    P["a person writes /loop on an open issue<br/>(dispatcher/README.md)"] --> GT{"the readiness gate:<br/>six answered classes?<br/>(dispatcher/README.md)"}
    WT["a person writes /watch on the same issue:<br/>no gate runs, and the windowed worker<br/>asks the unanswered classes in the session<br/>(dispatcher/README.md)"] --> EV
    GT -->|no| PK["one park comment names the missing classes,<br/>and no leg starts (dispatcher/README.md)"]
    GT -->|yes| EV["the event waits in the spool<br/>(dispatcher/README.md)"]
    EV --> SW
    subgraph SWEEP["the sweep, one pass per minute (dispatcher/README.md)"]
        SW["one event per pass, sixty seconds between spawns"] --> FE["fetch of origin in the clone:<br/>no leg starts on a base it cannot verify"]
    end
    FE --> SP
    subgraph UNIT["the leg unit and its bounds"]
        SP["the spawn starts the branch at the serving trunk<br/>and refuses a stale base (session_claim.go)"] --> SB["the leg-unit template of the tier bounds the leg:<br/>carve-outs, kernel IP firewall, memory bound,<br/>allowlisting proxy, copy-on-write layer of the writes<br/>(sandbox-tier.nix)"]
        SB --> KEY["one ssh agent holds the push key alone:<br/>the leg signs its push and never reads the key<br/>(dispatcher/README.md)"]
    end
    KEY --> WK
    subgraph WORK["the worker leg on its branch (factory skill)"]
        WK["work the issue, one topic per commit"] --> LG["the gate of the leg: format check,<br/>flake check, subject check"]
        LG --> CM["catch-up merge with the serving trunk"]
    end
    CM --> PU["push of the branch through the forge hook<br/>(forge-hook.py)"]
    PU --> PR["pull request against the trunk: owner brief,<br/>closing line, test evidence (factory skill)"]
    PR --> RD
    subgraph REV["the reviewer leg (factory skill)"]
        RD["the opened pull request starts it<br/>(dispatcher/README.md): read the diff at the<br/>merge base, run the gate of the project"] --> VD{"verdict"}
    end
    VD -->|CHANGES| WA["/wake starts the worker continuation<br/>of the pull request (dispatcher/README.md)"]
    WA --> WK
    VD -->|APPROVED| OQ["the queue of the owner holds reviewed<br/>pull requests only (Loop and Reachability)"]
    OQ --> MG["the owner reviews and merges. No leg merges<br/>(factory skill)"]
```

Deferred with a trigger: beads as a runtime dependency, when the shared queue earns it.

## Naming Chain of the Forge

1. This repository owns no address for the forge name. A router DNS override resolves the name on the LAN, and the tailnet delegates `local.jracon.xyz` to the router through split DNS, so the name resolves wherever Tailscale runs (docs/adr/forge-naming-chain.md). Short host names resolve through MagicDNS on the tailnet, or through the DNS of the router on the LAN, which registers the DHCP host names under the search domain `localdomain` (ssh.nix).
2. State that this chain rests on sits outside the repository: the router override, the split DNS delegation, and the subnet-route toggle of the Tailscale app on the Mac (docs/adr/forge-naming-chain.md).
3. A claim of reachability names its process chain. Chains differ: a login shell, a tmux server, a background session, and a daemon each hold their own macOS Local Network state (the reachability record of 2026-11-08 on issue 204; issues 122 and 289). A background session runs under a daemon host, and the grant follows the parent of that host. A daemon host that launchd starts holds no grant. A daemon host that a session inside tmux starts inherits the grant of the tmux server (issue 289). A probe of a background session names the parent of its daemon host before it reads the reachability as evidence.
4. No headless leg runs on Darwin. Headless legs run on `services`, because the macOS Local Network gate blocks the LAN address in a daemon chain (the transport record on issue 166; issues 122 and 289).

Workaround record, the ssh route of the forge in the ssh config secret (docs/adr/earlier-records-clause-scope.md). Context: a macOS Local Network privacy block once stopped a tmux server that WezTerm had started from reaching the LAN, and the route over MagicDNS filled the gap. Decision: the ssh config secret keeps the route, and the launchd tmux server agent removed the cause (tmux.nix). Options that lost: the transport alternatives live in docs/adr/forge-naming-chain.md, which supersedes the transport half of this record. Consequences: the route stays in the secret after its cause ended. Status: keep as a stated design. Reopen trigger: the next rewrite of the ssh config secret. When the trigger fires, the route can leave the secret at no extra cost.

## Tailscale

1. Server side on `media` and `services`: the auth key comes from the secret and is non-ephemeral by explicit setting, the node advertises the subnet route `10.0.0.0/24` and the tag `tag:genixis`, and the firewall trusts the tailscale interface (server.nix).
2. A networkd dispatcher rule fixes the UDP receive offload of the default route interface, a tuning for the subnet routing (server.nix).
3. Client side on `desktop`: a one-time `tailscale up`, no auth key, no accepted routes, and the open firewall (client.nix). Its client accepts no routes on purpose: it sits on the LAN that the servers advertise, and accepted routes would carry its LAN replies out over the tailnet.
4. Mac is the one client that accepts the subnet routes. It runs an App Store app, which the flake installs but cannot manage, and the setting Use Tailscale Subnets holds the toggle, so a reinstall needs the toggle again (the transport record on issue 166).
5. Split DNS delegation of `local.jracon.xyz` sits in the admin console of the tailnet, and the flake does not manage it. Read the state of a node with `tailscale dns status` (the transport record on issue 166).

## Syncthing

1. Syncthing runs with its data under `/mnt/syncthing` and its default ports open (modules/services/syncthing.nix).
2. Topology, the devices and the folders, is committed in lib/syncthing.nix, and it is empty today. Device IDs stay out of the repository: each machine names them in its local.nix under `syncthing-device-ids`, and a peer without an ID is skipped, so CI evaluates without them.
3. A host syncs only the folders that list it. Folders land under the data directory of the host, and the Home Manager side reads the same topology for the non-root users, so both layers share one source (modules/programs/cli/syncthing.nix).
4. The native service is the only syncthing instance on each host. A container peer once claimed the same ports and the same data directory on media, and the owner removed it with the verdict of issue 370.

## Reticulum Node

1. rnsd runs as an AutoInterface node that discovers peers through UDP multicast, with the ports open (reticulum.nix; issue 233).
2. Scope of the phase: the transport mode stays off, and the one interface section carries the peer discovery.
3. A daemon runs under a dynamic user and keeps its generated identity under /var/lib/rnsd. This repository commits no identity.
4. CLI tools come from pkgs.rns for every Home Manager user (packages.nix). Each user holds one instance beside the daemon, because each reads its own config directory.

## Webdav Share

The webdav share of the game saves is gone. Issue 551 removed the module, so no host builds the unit. The saves tree `/mnt/media/games/saves/` stays on the host, and the owner archives it after the migration (issue 551). The RetroArch installs sync saves and states through the endpoint `https://romm.local.jracon.xyz/api/sync/retroarch/` of RomM, with the credentials of a RomM account (docs/containers.md).

Workaround record, the share without authentication (docs/adr/earlier-records-clause-scope.md). Context: the only consumer of the share was the sync of retroarch saves, and the retroarch client supported no credentials. Decision: the service ran with no authentication. Options that lost: authentication on the service, because the consumer supported none. Consequences: the sync needed no login, and every peer of the tailnet could read the share. Status: solve, with issue 551 as the source. The reopen trigger fired: RetroArch 1.22 gained Cloud Sync with a webdav driver and credentials, and RomM 5.4.0 serves the same gap with authentication. The service left the flake, because a second server holds no duty.

## Spawn-Storm Resilience

Four layers bound every spawn storm on the host `services`, ranked by how much future they survive (issue 267):

1. Memory boundary: the slice `user-1000` carries `MemoryHigh = 10G` and `MemoryMax = 12G` as a drop-in, and the module pins the uid of `dev` to 1000 with an assertion (user-slice-memory.nix). Every spawn path of the user manager and every session scope lands in that slice, also paths that do not exist today. The leg units of the sandbox tier are the one spawn path outside it: issue 607 moved them to the system manager on 2026-11-21, so the drop-in bounds no leg. The leg templates of the tier carry the leg bound instead, and each leg unit holds its `MemoryHigh` and `MemoryMax` from its template (sandbox-tier.nix). Measured basis of the leg bound (issue 672): the host holds sixteen GiB of memory and eight GiB of zram, the user slice ran at its 12G cap, and six uncapped leg units of 0.7 to 1.7 GiB each ran beside it, so the host crossed its memory wall on 2026-11-25 and reset with no clean shutdown record.
2. Zram: enabled at fifty percent of memory, an eight GiB device on the sixteen GiB host (zram.nix).
3. Watchdog: the softdog kernel module loads as the fallback, and `RuntimeWatchdogSec = 30s` makes PID 1 ping the device about every fifteen seconds. A hang resets the host within about thirty seconds (watchdog.nix). A reset takes the node cleanly offline, so the tailnet failover to `media` engages.
4. Spawn gate: `project spawn` and `project ide open` read the memory headroom of the host and refuse below two GiB, with exit code 12. Dispatcher retries the refusal twice (memorygate.go; dispatcher/README.md).

Dispatcher adds its own pacing: one leg per sweep pass and a minimum spacing of sixty seconds (Dispatcher section above).

Why these layers: on 2026-11-09, thirteen session windows in ninety-five seconds filled the sixteen GiB host with anonymous pages. That host ran no swap, so the kernel could only reclaim page cache. Every executable page faulted in, was evicted, and faulted again. The host ran at about one percent speed for sixteen minutes, until a power cut. Allocation always succeeded, so the OOM killer never ran. This is the no-swap livelock (issue 267). The kernel boundary is first because it needs no cooperation. Zram turns the pressure into degradation. The watchdog catches the rest. The tool gate is fourth, because an agent can bypass the tool with raw tmux (issue 267).

Three refinements landed with the layers:

1. Slice cap covers the session scopes of ssh logins too, not only the user manager, because a tmux server that an ssh login starts lands in the session scope of that login (issue 271; user-slice-memory.nix).
2. Gate reads MemAvailable plus SwapFree, and it fails open on a host without /proc/meminfo, because it is a courtesy layer (memorygate.go).
3. Ide builder answers for an open window before the gate runs, so an open window stays reachable below the floor, because it is where a person stops a session (issue 273; cmd_ide.go).

Deferred with a trigger: the microVM tier, only if the unit sandbox or the proxy fail (docs/adr/sandbox-tier-nixos-only.md).

Owner verifies the layers after a rebuild of services (issue 267, acceptance):

1. Storm test: open thirteen session windows inside two minutes from an ssh login of dev, with project spawn and a five-second sleep between them. A host passes when ssh answers, one container answers on its port, and the subnet route stays up. Close the stress worktrees afterwards.
2. Hang test: freeze init.scope as root with a write of 1 to /sys/fs/cgroup/init.scope/cgroup.freeze. A root cgroup itself exposes no freeze file, so init.scope is the path that runs (issue 272). This command resets the host by design.
3. Failover test: during the hang, from a client off the LAN, reach one address of 10.0.0.0/24 through media, and after the reset reach it again with no manual step.

Open verifications, with no recorded outcome:

1. Hardware watchdog of the host `services` with wdctl. Softdog stays the fallback until it passes (watchdog.nix; issue 267).
2. Three owner tests above.
3. Re-measure of the standing stack.

Register of pending owner actions tracks them (issue 236).

## Loop Observability

1. The surface of the loop is the board, the agent view, and the derived record of a campaign. No tool beyond these three is built (issue 356, L10).
2. The board: `project board` joins the frontier of the project with the open issues and the open pull requests of the forge, read through tea with no write (cmd_board.go). Verified 2026-11-13: the command is wired, its join holds tests (cmd_board_test.go), and the surface record of its build is the comment of 2026-11-06 on issue 102.
3. The agent view: `claude agents` lists the background sessions of the legs, and `claude attach` opens one. The view window of a leg shows its work live (dispatcher/README.md).
4. The derived record: the campaign close record of the factory skill derives from the forge alone, because no leg reads a transcript (issue 563). The loop writes no second record (issue 350, D13).

## Loop and Reachability

1. Instruction reaches the loop over text, and no launch or resume path of a daemon reads it. Dispatcher owns every launch of a session (Stance item 8, docs/design.md; dispatcher/README.md).
2. The loop runs on the services of this repository, and it improves their work (Stance item 9, docs/design.md).
3. The forge answers over several paths: the LAN, the tailnet with the subnet route, and the mirror (Stance item 6, docs/design.md; docs/adr/forge-naming-chain.md).
4. Everything that reaches the owner passed an agent review first. A queue of the owner holds only reviewed pull requests.
5. Agent-generated state joins the backup set as it appears: transcripts, memory, dispatcher state (docs/backups.md).
6. Dispatcher is security spine: an agent writes it, and the owner reviews it line by line and merges it.

## Purpose of the Services

Purpose of the topic: the factory loop and the sync run on the hardware of the owner, unattended, and the forge answers through more than one path. No spawner makes the host unusable: failure stays inside the sessions of the dev user, the host answers or resets, and the LAN keeps its internet path through the failover. Stance items 2 and 6 of docs/design.md state the criteria, and issue 267 states the goal of the resilience layers.

## Change the Services

Change the dispatcher:

1. Edit dispatcher.py or dispatcher.nix, and the README in the same commit.
2. Run `python3 modules/services/dispatcher/dispatcher-test.py` in the worktree when python3 is on the path. CI runs it on every pull request either way.

Add a syncthing folder: declare the folder and its devices in lib/syncthing.nix, and name the device IDs in the local.nix of each machine.

Change a resilience limit: edit the module of the layer, and cite the measured basis. Numbers of the incident: sixteen GiB of memory, no disk swap, about three GiB of standing stack outside the slice, so the caps leave about one GiB of headroom when the cap binds (issue 267). Re-measure the standing stack after a rebuild with free and systemd-cgtop, and lower the caps when the stack grows past four GiB.

Reach the forge over ssh: the route lives in docs/runbook.md, with the ssh layer of docs/secrets.md.
