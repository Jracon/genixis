{
  config,
  lib,
  pkgs,
  ...
}:

let
  # the sandbox tier of issue 607, section S of issue 393: the bounds of each
  # spawned leg on this host. The tier has two halves, and this file is
  # security spine (docs/agent-context.md, Trust criterion 10): an agent wrote
  # it, and the owner reviews it line by line and merges it
  # (docs/adr/spine-work-by-agents.md). The oracle of the tier is the probe
  # harness of the dispatcher module (modules/services/dispatcher/sandbox-probe.py):
  # a run inside a spawned session quotes each control, and the run exits 0
  # when every control holds.
  #
  # half one, the forward proxy: squid answers on the loopback alone, and its
  # dstdomain allowlist is the only route of a leg to an off-tailnet address.
  # half two, the unit templates: the transient-looking service template pairs
  # below are the units of each leg, one leg-unit-<project>@ and one
  # leg-agent-<project>@ pair per dispatcher instance
  # (lib/dispatcher-instances.nix, machine decision 25), each pair bound to
  # the project root of its instance. Half three, the overlay tier (issues
  # 827 and 936): the leg template mounts one copy-on-write layer at the
  # view path of the per-leg layer directory and binds the view over the
  # project root before its session runs, so the write surface of a leg is
  # the layer, and the host discards the layer when the leg ends. They live on
  # the system manager, because
  # only the system manager runs as root and so enforces the IP firewall: the
  # user manager skips IPAddressDeny and IPAddressAllow for non-root (the
  # manager warning of the first tier spawn, 2026-11-21 10:52), so the raw
  # egress and proxy-bypass controls of the oracle quoted the open state and
  # the owner ruled the system manager with delegation (issue 607, the record
  # of 2026-11-24). The dispatcher, a user service, starts and stops the
  # instances through systemctl, and the polkit delegation below grants that
  # for the template names of the generated pairs alone. A StartUnit call
  # carries no unit properties, so a leg-named grant cannot be abused to
  # smuggle a User= or an opened IPAddressAllow into a leg unit; the
  # transient-unit property path of systemd-run could, which is why the tier
  # uses template instances. The per-spawn data of a leg rides the request
  # file that the dispatcher writes and the ExecStart of the leg template
  # reads (modules/services/dispatcher/leg-run.py)

  # the instances of the dispatcher (machine decision 25): one template pair
  # per entry, each pair bound to the project root of its entry
  dispatcherInstances = import ../../lib/dispatcher-instances.nix;

  # the home of dev, the user whose legs the tier bounds
  devHome = config.home-manager.users.dev.home.homeDirectory;
  devUid = config.users.users.dev.uid;

  # the project root of one instance: the checkout with main/ and the
  # worktrees beside it, the project memory, and the per-leg state that the
  # dispatcher writes (modules/services/dispatcher/dispatcher.py,
  # prepare_leg_runtime)
  projectRootOf = inst: "${devHome}/projects/${inst.projectDir}";

  # the per-leg state of one instance (dispatcher.py, LEG_STATE_ROOT): the
  # instance name of each template unit names the branch, and the binds and
  # output paths of the templates derive the per-leg paths from %i the way
  # leg_slug derives the state directory
  legStateRootOf = inst: "${projectRootOf inst}/.claude-legs";

  # the overlay layer tree of one instance (issues 827 and 866): one
  # writable copy-on-write layer per leg, in a root of its own beside the
  # cache carve-out. The tree sat inside the carve-out until issue 866, and
  # every leg unit binds the whole cache tree, so every leg of every
  # project wrote and read the layer of every other leg through it. The
  # own root plus the per-leg bind of legBinds close that channel. The
  # dispatcher prepares and removes the per-leg directory below it
  # (runtime.py, layer_dir), and the tree sits outside the staged members
  # of the backup set (docs/backups.md), which fits a layer that exists
  # to be discarded
  layerTreeOf = inst: "${devHome}/.leg-overlay/${inst.projectDir}";

  # the socket directory of the tmux server of the owner: a leg opens its
  # view window through the socket that sits there
  # (modules/services/dispatcher/dispatcher.nix, TMUX_TMPDIR). The bind names
  # the directory alone, because a bind of the socket file itself goes stale
  # when the server restarts, and the whole runtime directory of dev stays
  # out: it also holds the private socket of the systemd user manager, and a
  # leg that reaches that socket starts further transient user units that
  # carry none of the tier properties, so every bound of the tier would be
  # escapable from inside the leg (the review of pull request 615). The minus
  # prefix lets the unit start when no tmux server runs yet; such a leg opens
  # no view window, and the window is a view, not a need of the leg
  tmuxSocketDir = "/run/user/${toString devUid}/tmux-${toString devUid}";
  # the socket of the nix daemon: nix build and nix eval of a leg reach the
  # daemon through it, and a connect to a unix socket needs write access to
  # its inode, so the read-only tree of ProtectSystem=strict would refuse it
  nixDaemonSocket = "/nix/var/nix/daemon-socket";
  # the tailnet range: the CGNAT block that every tailnet address lives in,
  # and the address of the resolver of the tailnet, 100.100.100.100, with it.
  # DNS of a leg flows to that resolver or to the local stub of resolved, so
  # both stay reachable
  tailnetRange = "100.64.0.0/10";
  # the container address of the forge on the default bridge of Podman
  # (lib/oci-containers.nix, forgeContainerAddress: the container claims
  # the address with a static assignment). The entry is deliberate, and it
  # bounds one address: the ssh port of the forge is the publish of its
  # container, and a publish of Podman is a DNAT rule that rewrites the
  # destination of a connect to the container address. The egress filter of
  # a leg unit reads the destination after that rewrite, so the allow list
  # must name the container address, and no entry for an address of this
  # host can pass the publish: the owner probe of 2026-11-25 ran a
  # root-level unit that allowlisted the LAN address of the publish, and
  # its connect still timed out (issue 658). The entry carries the ssh port
  # and the http port of the forge alone, because the address is the
  # container and no other port listens on it. The owner reviews the entry
  # line by line (docs/adr/spine-work-by-agents.md)
  inherit (import ../../lib/oci-containers.nix) forgeContainerAddress;
  # the loopback prefixes of the allow entry: the numeric expansion that
  # resource-control(5), Table 1, defines for the symbolic token localhost.
  # The transient-unit property path of systemd-run parses address prefixes
  # only, so it refuses the token with Failed to parse IP address prefix:
  # the first tier spawn of 2026-11-21 10:52 died before its unit was
  # created. The numeric form holds the same addresses on both paths, the
  # unit file and the property path, and the leg-units check of
  # lib/checks.nix rejects each allow entry that is no address prefix
  loopbackPrefixes = [
    "127.0.0.0/8"
    "::1"
  ];
  proxyPort = 3128;
  proxyUrl = "http://127.0.0.1:${toString proxyPort}";

  # the endpoint host of one plan: the same option that writes the plan files
  # (modules/programs/cli/claude.nix), so the proxy allowlist and the plans
  # share one source. The form of a base URL is https://host[/path]; the
  # assertion rejects any other form, so a new plan with a new form fails the
  # build instead of silently leaving the endpoint out of the allowlist
  planHost =
    url:
    let
      groups = builtins.match "https://([^/]+).*" url;
    in
    assert groups != null;
    builtins.head groups;
  planHosts = lib.unique (
    map (plan: planHost plan.baseUrl) (
      lib.attrValues config.home-manager.users.dev.genixis.claude.plans
    )
  );

  # the fixed entries beside the plan endpoints: the forge, github, the
  # binary cache of nix, and the two hosts of the crate registry of the
  # rust toolchain (index.crates.io answers the sparse index,
  # static.crates.io the crate files). The rule for a later entry: the
  # entry names a registry host of one toolchain, one ecosystem
  # contributes one closed set of hosts, and no entry names the domain of
  # one project, because the list is the egress boundary of every leg and
  # a project domain would open egress that no gate reviews. The trigger
  # for per-instance proxy scoping, the option E restructure of issue
  # 769: the registry of a second ecosystem enters this list
  fixedEntries = [
    "forgejo.local.jracon.xyz"
    "github.com"
    ".github.com"
    "cache.nixos.org"
    "index.crates.io"
    "static.crates.io"
  ];

  # a dot entry of dstdomain covers the bare host beside each subdomain, and
  # squid 7 ignores a covered pair with a warning at parse time: the first
  # switch of the tier logged the covered pair of github. The filter drops
  # each bare host whose dot entry sits in the same list, so the derivation
  # writes no covered pair, whatever side of the list the pair comes from
  allowlist =
    let
      hosts = planHosts ++ fixedEntries;
    in
    lib.filter (host: !builtins.elem ".${host}" hosts) hosts;

  # the token of the plan of every leg: an agenix secret of the home of
  # dev. Agenix decrypts each secret into /run/user/<uid>/agenix.d/
  # <generation>, points the symlink /run/user/<uid>/agenix at the live
  # generation, and the plans file zai.token names the entry zai_token of
  # that tree (modules/programs/cli/claude.nix, age.secrets.zai_token). The
  # plans bind carries the symlink alone: ProtectHome=tmpfs also hides
  # /run/user, so the target stayed absent inside the unit, and the plan
  # check of the first tier spawn after the rebuild of 2026-11-21 12:47
  # died on the dangling link. The read-only bind resolves the symlink
  # chain at unit start, and each spawn builds a fresh unit, so a rotation
  # under a new generation reaches every later leg. The bind names the
  # token alone: the whole agenix tree would expose every user secret to
  # every leg. The minus prefix keeps the unit startable while no
  # zai_token.age sits in the tree: the plan check of the spawn then names
  # the missing token through the envelope, where a hard bind would stop
  # the unit before any message could say why
  planToken = "/run/user/${toString devUid}/agenix/zai_token";

  # the known-hosts pin of the leg transport (issue 805): the ssh command
  # that the request file carries points UserKnownHostsFile at the deployed
  # home copy of the committed pin (ssh.nix deploys it beside the ssh
  # config of the owner), so a leg reaches the file only through a bind,
  # because ProtectHome=tmpfs hides every home path that no bind names. The
  # bind names the file alone, because the rest of the home ssh tree holds
  # private keys that no leg may read: the push key rides the agent socket
  # of the leg alone. The entry carries no minus prefix, because a host
  # that deploys no pin must stop the unit: StrictHostKeyChecking=yes is
  # the trust boundary of the loop, and a leg that fails the host key
  # check must fail closed, never pass an unknown key. The read-only shape
  # keeps a leg from writing its own pin over the trust anchor
  forgeKnownHosts = "${devHome}/.ssh/forge_known_hosts";

  # the environment entries that the templates carry, and so the dispatcher
  # never passes: the proxy variables, because the model endpoints of a leg
  # answer through the proxy only (the raw egress is closed by the IP
  # firewall of the system manager), and GOPATH and CARGO_HOME, which move
  # the module cache of the go gate and the home of cargo into the writable
  # binds of the cache carve-out (legCacheCarveOut below), because the home
  # of dev is read-only inside a leg and both
  # toolchains write their caches under it by default, so the per-leg state
  # of a branch holds its harness data alone and the backup member of the
  # leg state stays small (docs/backups.md). The variables carry both cases,
  # because the toolchain of a leg reads either (curl the lowercase, the go
  # tools of tea the uppercase). no_proxy keeps the loopback out of the
  # proxy, and ssh reads none of them, so ssh to the tailnet stays direct.
  # The per-leg environment (the config directory, the agent socket, the git
  # transport, PATH, TMUX_TMPDIR) rides the request file
  # (modules/services/dispatcher/leg-run.py), because the dispatcher derives
  # it per spawn and a template is authored once
  proxyEnvironment = {
    http_proxy = proxyUrl;
    https_proxy = proxyUrl;
    HTTP_PROXY = proxyUrl;
    HTTPS_PROXY = proxyUrl;
    no_proxy = "localhost,127.0.0.1,::1";
    NO_PROXY = "localhost,127.0.0.1,::1";
    GOPATH = "${devHome}/.cache/go";
    CARGO_HOME = "${devHome}/.cache/cargo";
  };

  # the bounds that every template shares: the whole file system read-only
  # beside the binds, every home hidden behind an empty read-only file
  # system (systemd.exec(5), ProtectHome=), a private /tmp, and no new
  # privileges. The capability set and the syscall filter differ between
  # the two templates since the overlay tier (issue 827): the leg unit
  # mounts its overlay through privileged ExecStartPre lines, so it carries
  # its own two entries below, and the agent unit keeps the empty set and
  # the plain service filter. The memory bound stays out of this set too,
  # because the two services differ in size: the leg unit runs the whole
  # work of a branch, and the agent unit holds one key, so each template
  # carries its own memory bound below. In a system unit no sandbox option
  # implies a user namespace: the manager is root and applies every bound
  # itself
  commonBounds = {
    ProtectSystem = "strict";
    ProtectHome = "tmpfs";
    PrivateTmp = true;
    NoNewPrivileges = true;
  };

  # the capability and syscall bounds of both templates: no process of a
  # unit of the tier mounts. The overlay view of the leg mounts through
  # the "+" control lines in the namespace of the manager
  # (legOverlayMounts below). Those lines skip every bound of the unit
  # (systemd.service(5), Table 2). Every process that the bounds reach
  # runs as dev with no capability. The sitter, the session processes of
  # the leg, and the agent run under those bounds. The empty capability
  # set and the plain service filter hold them. The bounding set of the leg
  # template carried CAP_SYS_ADMIN, and its syscall filter carried
  # @mount, for the mounts of the first shape (issue 827). Those lines
  # ran under the "!" prefix inside the namespaces of the unit, and no
  # session ever saw them (issue 936)
  serviceMountBound = {
    CapabilityBoundingSet = "";
    SystemCallFilter = [ "@system-service" ];
  };

  # the memory bound of each leg unit (issue 672): a system unit with
  # User=dev lands under system.slice, so the drop-in on user-1000.slice
  # of the spawn-storm layers bounds no leg, and the reset of 2026-11-25
  # traced to exactly that gap: six uncapped leg units of 0.7 to 1.7 GiB
  # and growing ran beside the user slice at its 12G cap, on the host
  # with 16 GiB of memory and 8 GiB of zram, and the host crossed its
  # memory wall with no clean shutdown record. The bound follows the
  # shape of the user-slice cap (modules/hardware/user-slice-memory.nix):
  # MemoryHigh sits above the measured peak of a working leg, so reclaim
  # starts inside the unit and the leg keeps running, and MemoryMax ends
  # a leg that passes its bound inside its unit, so one runaway leg dies
  # without a host reset. The leg-units check of lib/checks.nix guards
  # the finite values of every template
  legMemoryBound = {
    MemoryHigh = "2G";
    MemoryMax = "3G";
  };

  # the memory bound of the agent unit: ssh-agent holds the push key
  # alone and allocates almost nothing, so a bound far below the leg
  # bound stays generous for it, and the smallest unit of the tier keeps
  # a kernel cap too
  agentMemoryBound = {
    MemoryHigh = "64M";
    MemoryMax = "128M";
  };

  # the cache carve-out of the leg template (issue 867): one entry per
  # cache below the cache tree of the home that a tool of a leg writes,
  # bound one directory each in the place of the bind of the whole tree,
  # which carried every cache of every leg into every unit read-write. The
  # enumeration named each entry with a probe run inside a leg and quoted
  # it on the issue: the eval, fetcher, and binary caches of the nix CLI
  # below nix, the eval cache of the treefmt formatter behind nix fmt below
  # treefmt (the formatter of the flake is nixfmt-tree, flake.nix), the go
  # build cache below go-build, the go module cache below go (the GOPATH of
  # proxyEnvironment, bound from the first directory that a session outside
  # the tier creates), the cargo home below cargo (the CARGO_HOME of
  # proxyEnvironment, which the cargo gates of the produced project fill
  # through the two registry hosts of the proxy allowlist), and the
  # per-worktree caches of the harness below claude-cli-nodejs. Every entry
  # carries the minus prefix, because a host holds none of the directories
  # before its first tool run outside the tier, and a hard bind would stop
  # every leg unit at its start. The bound caches stay shared between the
  # legs of every project by design, one copy per host, and the record of
  # the register names the residual channel and the caches that no tool of
  # a leg writes (docs/adr/cache-carve-out-names-tool-caches.md). The
  # leg-units gate and the cache-bound control of the probe harness guard
  # the names (lib/checks.nix,
  # modules/services/dispatcher/sandbox-probe.py)
  legCacheCarveOut = [
    "-${devHome}/.cache/go"
    "-${devHome}/.cache/go-build"
    "-${devHome}/.cache/cargo"
    "-${devHome}/.cache/nix"
    "-${devHome}/.cache/treefmt"
    "-${devHome}/.cache/claude-cli-nodejs"
  ];

  # the read side of the cache tree (issue 867): qmd keeps its three ggml
  # models below qmd/models, and the query commands of the search tools of
  # a leg read them, so the read-only bind keeps that tool working while
  # no leg writes the tree. The minus prefix keeps a host startable before
  # the owner installs the models, and the cache-bound control of the probe
  # harness quotes the bind
  legCacheReadBind = [ "-${devHome}/.cache/qmd" ];

  # the writable and read-only file-system entries of the leg template of
  # one instance. The per-leg daemon socket entry mounts the socket
  # directory of the leg state over the hardcoded daemon root of the
  # harness (/tmp/cc-daemon-<uid>, dispatcher.py, daemon_socket_paths and
  # DAEMON_TMP_ROOT), so the supervisor socket lands in the leg state,
  # stays reachable from outside the unit through the host-side link, and
  # the rest of /tmp stays private (issue 633). The per-leg layer entry
  # (issue 866) binds the layer directory of the unit's own leg alone, so
  # the probe harness reads the upper tree of the layer through it and no
  # leg reaches the layer of another leg: the layer tree sits outside the
  # cache carve-out, and the carve-out names the caches that the tools of
  # the leg write instead of the whole cache tree (issue 867,
  # legCacheCarveOut and legCacheReadBind above). The view entry binds
  # the overlay view over the project root. The control lines of the
  # overlay tier mount that view on the host (legOverlayMounts below).
  # The state entry binds the real leg state over the view path, the
  # deliberate hole of the view. The view entry carries no minus prefix.
  # A view source that no spawn prepared must fail the start of the unit
  # at the namespace setup. A minus-prefixed entry that binds nothing
  # hands the session the shared tree with no overlay. The layer
  # entry of
  # ReadWritePaths carries the minus prefix, because the bind alone names
  # the writable surface, the dispatcher prepares the directory before the
  # unit starts, and a start that names no layer fails closed at the mount
  # lines. systemd applies the bind entries after the private tmp is set
  # up, the way the plan token bind lands over the home that
  # ProtectHome=tmpfs hides
  legBinds =
    inst:
    let
      root = projectRootOf inst;
    in
    {
      BindPaths = [
        "${layerTreeOf inst}/%i/view:${projectRootOf inst}"
        "${legStateRootOf inst}/%i"
      ]
      ++ legCacheCarveOut
      ++ [
        "${devHome}/.local/share/direnv"
        "-${tmuxSocketDir}"
        nixDaemonSocket
        "${layerTreeOf inst}/%i"
        "${legStateRootOf inst}/%i/daemon-socket:/tmp/cc-daemon-${toString devUid}"
      ];
      ReadWritePaths = [
        root
      ]
      ++ legCacheCarveOut
      ++ [
        "${devHome}/.local/share/direnv"
        "-${tmuxSocketDir}"
        nixDaemonSocket
        "-${layerTreeOf inst}/%i"
      ];
      BindReadOnlyPaths = [
        "${devHome}/.claude"
        "${devHome}/.config/project/plans"
        "-${planToken}"
        "${devHome}/.config/tea"
        forgeKnownHosts
      ]
      ++ legCacheReadBind;
    };

  # the start sitter of the leg template (issue 893): one plain control
  # process that backgrounds a bounded sleep before the mount lines run.
  # The cgroup of an ExitType=cgroup unit holds every control process of
  # its start. The exit of the last control process leaves the cgroup
  # empty until the manager registers the initial process of ExecStart,
  # and the empty-cgroup handling of systemd 262 fires the stop path
  # inside that window. The manager trace of 2026-12-12 shows one unit
  # change from start-pre to start and to final-sigterm in one instant.
  # The kill lands on the newborn process before its exec completes, and
  # the start job answers done. Every first start of a fresh instance
  # name then answered success and ran nothing (issues 886 and 893). The
  # agent templates hold no control processes, so the cgroup of an agent
  # gains its first process at ExecStart and the window never opens. The
  # sitter gives the leg unit the same protection. The sleep stays in the
  # cgroup from the first control process of the start until the initial
  # process registers, so the cgroup never empties inside a start. The
  # sitter runs as the user of the template, reads no file, and prints no
  # line, so it adds no privilege and no output to the spawn streams. The
  # sleep ends on its own: a sleep that never ended would keep the unit
  # active forever, because the unit ends when its cgroup empties, and
  # the span of 600 seconds outlasts every start phase of the unit. A
  # stop of the unit kills the sleep with the cgroup, so the pre-spawn
  # stop, the retry stop, and the teardown all clear it
  legStartSitter = "${pkgs.runtimeShell} -c '${pkgs.coreutils}/bin/sleep 600 &'";

  # the overlay mounts of the leg unit of one instance (issues 827 and
  # 936): the control lines below mount one copy-on-write view of the
  # project root. The ExecStopPost line of the template takes the view
  # down again. The mount line sets the overlay. The lowerdir is the
  # project root itself, the shared tree of the owner and of every leg.
  # The upperdir and the workdir are the per-leg layer directory that the
  # dispatcher prepares in the layer tree (runtime.py, layer_dir). The
  # mount targets the view path of the layer directory. The manager of
  # systemd 262 builds one fresh mount namespace for every process it
  # forks for a unit. The fork of each command calls the namespace setup
  # on its own (src/core/exec-invoke.c, the call of setup_namespace in
  # the forked child). The setup unshares CLONE_NEWNS per fork
  # (src/core/namespace.c, setup_namespace). A mount that a control
  # command runs lands in the namespace of that command alone. It dies
  # with the command. It reaches no process of the unit that the manager
  # forks later. The mount lines of the first shape of the tier ran under
  # the "!" prefix, and no overlay ever reached a session through them.
  # The mkdir of the first line landed in the per-unit private tmp that
  # every fork shares. The mounts of the following lines died with their
  # control processes (issue 936). The host discards the
  # layer at the teardown of the leg. The state entry of legBinds above keeps the one deliberate hole in
  # the view. The per-leg state of the branch (.claude-legs/%i) is shared
  # by the dispatcher and the leg. It holds the request file that
  # ExecStart reads and the spawn streams that the append directives
  # write. It also holds the config directory with the harness state and
  # the transcripts, and the agent socket. The view covers the whole
  # project root, so no path inside the unit resolves to the real state
  # directory after it. The state entry binds the real state directory
  # over the view path. The sources of BindPaths resolve through the root
  # that the manager still sees, before the setup of a fork applies the
  # view. The chase of a bind source in apply_one_mount carries that
  # order (src/core/namespace.c). Both routes resolve to one inode. The
  # writes of the harness reach the host state. That keeps the resume of
  # a later leg and the liveness read of the dispatcher working.
  # The lines carry the "+" prefix, which skips every bound of the unit
  # (systemd.service(5), Table 2). They run in the namespace of the
  # manager and mount on the host. The mkdir line builds the view
  # directory of the layer, and the mount line mounts the overlay at it.
  # No line covers a path of the shared tree of the host. The view path
  # sits inside the per-leg layer tree, below the write surface of the
  # project root. The dispatcher prepares the view directory beside the
  # upper and work directories before the unit starts (runtime.py,
  # prepare_leg_layer). The first control fork of the unit is the start
  # sitter above. It is an unprefixed fork, and its namespace setup
  # chases every bind source of legBinds through the root that the
  # manager still sees. A view source that no spawn prepared kills that
  # fork with status 226/NAMESPACE. That failure class struck the host on
  # 2026-12-11, and issue 975 records the class. The mkdir line of this
  # list runs after the sitter. It stays the guard of the path and builds
  # it only as the second builder. The lines run before ExecStart. The
  # view entry of legBinds above binds the overlaid tree over the project
  # root of every process that the manager forks for the unit. Every
  # write of the leg through the view lands in the layer. The push
  # through the reviewed pull request stays the only route through which
  # work of a leg survives (standing principle 6 of issue 74). The start
  # fails closed. A layer directory or a view source that the dispatcher
  # did not prepare ends the start before ExecStart. A mount that the
  # kernel refuses ends it the same way. The manager runs no ExecStart,
  # so no session writes a shared tree that carries no overlay. The stop
  # line of ExecStopPost takes the view down when the
  # unit ends, because the dispatcher removes the layer directory as dev.
  # A stop that leaves the view mounted strands it on the host. The prune
  # of the next spawn runs as rmtree under ignore_errors (runtime.py,
  # prepare_leg_layer), so it cannot die on the busy mountpoint. The
  # stale view survives the prune. The mount line of the next start
  # stacks the fresh overlay over the stale view. The stale view stays on
  # the host until a person unmounts it. The "-"
  # beside the "+" prefix keeps the stop green when the view already came
  # down. The daemon socket bind above resolves its source at unit setup,
  # through the root that the manager still sees. It keeps the real
  # socket directory of the leg state whatever the view covers
  legOverlayMounts = inst: [
    "+${pkgs.coreutils}/bin/mkdir -p ${layerTreeOf inst}/%i/view"
    (
      "+${pkgs.util-linux}/bin/mount -t overlay overlay"
      + " -o lowerdir=${projectRootOf inst},upperdir=${layerTreeOf inst}/%i/upper,workdir=${layerTreeOf inst}/%i/work"
      + " ${layerTreeOf inst}/%i/view"
    )
  ];

  # the removal of the overlay view at the stop of the leg unit: the
  # counterpart of the mount lines above (legOverlayMounts)
  legOverlayUnmount = inst: [
    "+-${pkgs.util-linux}/bin/umount ${layerTreeOf inst}/%i/view"
  ];

  # the removal half of the switch ruling of issue 883, option a of the
  # owner (2026-12-11): a generation that removes the templates must leave
  # a running leg running to its end. The unitConfig entry renders
  # X-StopOnRemoval=false into the Unit section (commonUnitText of
  # nixos/lib/systemd-lib.nix of the locked nixpkgs, the carrier that
  # nixpkgs itself uses for an X- key, X-StopOnReconfiguration of the keys
  # target, nixos/modules/system/boot/systemd.nix), which the switch tool
  # reads in the loaded unit at a removal of the templates
  # (switch-to-configuration-ng src/main.rs), so a removal generation stops
  # no running leg. The entry guards a leg only when the generation it
  # started under already carried it, because the switch tool reads the
  # current unit at a removal. Both templates carry it
  removalSteady = {
    unitConfig = {
      X-StopOnRemoval = false;
    };
  };

  # the restart half of the same ruling, now on the agent template alone
  # under the bisection ruling of issue 886 (the owner record of
  # 2026-12-12): the two first-class options render the
  # X-RestartIfChanged=false and X-StopIfChanged=false lines into the
  # Service section of the unit (systemd-lib.nix of the locked nixpkgs,
  # serviceToUnit), where the switch tool reads them and systemd ignores
  # the reserved X- prefix, so a changed agent template stops and
  # restarts no loaded agent instance, and each later spawn starts under
  # the new template. The leg-unit template carried the same pair from
  # issue 885 until the switch of 2026-12-12 10:42, and every start of a
  # leg unit with complete state after that switch answered success and
  # ran nothing: no invocation record, no timestamp, and a manager
  # journal of one full start cycle with zero runtime, while a start
  # with one bind source missing ran the unit and failed at the setup
  # (the probe runs of the park comment of issue 886). The bisection of
  # issue 886 dropped the pair on the suspicion of the probe. The probe
  # start after the rebuild of 2026-12-12 13:43 skipped again, so the
  # pair carries no blame: the manager trace of issue 893 names the
  # trigger, the empty-cgroup stop inside the start window of an
  # ExitType=cgroup unit with control processes, and the start sitter of
  # legStartSitter above closes that window. The pair stays off the leg
  # template under the standing ruling. The drop reopens the restart
  # half of issue 883
  # on the leg units alone: a rebuild that changes the leg template
  # restarts a loaded leg-unit instance again, and that restart dies at
  # the namespace setup when the layer bind of the new template names a
  # directory that no spawn prepared (the incident of 2026-12-11
  # 20:47:03, status 226/NAMESPACE, the cause that wrote the pair). No
  # leg unit was loaded on the boot of the bisection, so the rebuild of
  # the bisection restarts nothing
  agentSwitchSteady = removalSteady // {
    restartIfChanged = false;
    stopIfChanged = false;
  };

  # the template of the leg unit of one instance. Type=forking makes the
  # unit outlive the spawn: the initial process exits after the envelope,
  # and the supervisor of the leg and its sessions stay in the cgroup.
  # ExitType=cgroup keeps the unit active while one process of the cgroup
  # stays (systemd.service(5), ExitType=): the unit ends when the last
  # process leaves. The default ExitType=main ends the unit when the
  # process that the manager tracks as the main process exits, and
  # Type=forking gives the manager no reliable rule for that process over a
  # cgroup that holds the supervisor and its sessions (systemd.service(5),
  # GuessMainPID=). The run of issue 634 lost the unit that way: the exit
  # of the session process ended the unit, the kill phase of that stop
  # killed the supervisor, and the harness restart of the session found no
  # supervisor inside the unit and started the session process outside it.
  # With the cgroup exit type the supervisor survives the exit of a session
  # process, and the session process that the restart starts runs as a
  # process of the supervisor, inside the cgroup of the unit. The stdout
  # and stderr of the unit land in files of the leg state (%i expands in
  # the append paths, load-fragment.c runs the value through
  # unit_path_printf), because the envelope carries the exit code in meta
  # and the files replace the pipe for both. The IP firewall holds in the
  # kernel here: the leg reaches the loopback, the tailnet, and nothing
  # else, so the model endpoints answer only through the proxy. The
  # ExecStartPre lines of the start sitter and the overlay mounts run
  # before ExecStart, so the request executor reads the request file
  # through the leg-state bind over the overlay view, and the ExecStopPost
  # line of the overlay takes the view down at the stop of the unit
  legUnitService =
    inst:
    {
      description = "the leg of the factory loop of ${inst.name}, instance %i";
      environment = proxyEnvironment;
      serviceConfig = {
        Type = "forking";
        ExitType = "cgroup";
        User = "dev";
        ExecStart = "${pkgs.python3}/bin/python3 ${./dispatcher/leg-run.py} ${legStateRootOf inst}/%i";
        ExecStartPre = [ legStartSitter ] ++ legOverlayMounts inst;
        ExecStopPost = legOverlayUnmount inst;
        StandardOutput = "append:${legStateRootOf inst}/%i/spawn.out";
        StandardError = "append:${legStateRootOf inst}/%i/spawn.err";
        IPAddressDeny = "any";
        IPAddressAllow = loopbackPrefixes ++ [
          tailnetRange
          forgeContainerAddress
        ];
      }
      // commonBounds
      // legBinds inst
      // legMemoryBound
      // serviceMountBound;
    }
    // removalSteady;

  # the template of the agent unit of one leg: the agent holds the push key
  # alone, touches nothing but its socket, and answers no network address,
  # so it runs under the shared bounds wherever they bite and carries no
  # allow entry: both access lists default to empty, so IPAddressDeny=any
  # alone leaves it no network address at all (systemd.resource-control(5),
  # the lists are empty by default). The agent never reads a file, so the
  # leg state bind serves the socket alone
  legAgentService =
    inst:
    {
      description = "the ssh agent of one leg of ${inst.name}, instance %i";
      serviceConfig = {
        User = "dev";
        ExecStart = "${pkgs.openssh}/bin/ssh-agent -D -a ${legStateRootOf inst}/%i/agent.sock";
        IPAddressDeny = "any";
        BindPaths = [ "${legStateRootOf inst}/%i" ];
        ReadWritePaths = [ "${legStateRootOf inst}/%i" ];
      }
      // commonBounds
      // agentMemoryBound
      // serviceMountBound;
    }
    // agentSwitchSteady;

  # the polkit delegation of the tier (the ruling of the owner on issue 607,
  # the record of 2026-11-24): the receiver, a user service of dev, starts
  # and stops the leg instances on the system manager, and polkit answers
  # those calls. The rule grants the action
  # org.freedesktop.systemd1.manage-units only when the subject is dev, the
  # unit detail names a leg template instance, and the verb is start or
  # stop; systemd 262 passes the unit name and the verb of each call as
  # polkit details (bus_verify_manage_units_async_impl,
  # src/core/dbus-util.c of the locked systemd, and the StartTransientUnit
  # and StartUnit/StopUnit methods that route through it). The verb check
  # is load-bearing: SetUnitProperties rides the same action with the verb
  # set-property, and a grant without the verb check would let any dev
  # process rewrite the bounds of a running leg, for example IPAddressAllow.
  # The unit check is load-bearing too: without it the grant would cover
  # every unit of the host. The template name must carry the project
  # segment beside the pair kind, letters, digits, and underscore only, so
  # the grant covers the generated pairs alone and no other name of the
  # leg- prefix, and the instance charset is the leg slug set, so an
  # escaped or path-like instance name cannot widen the grant
  polkitRule = ''
    polkit.addRule(function(action, subject) {
        if (action.id != "org.freedesktop.systemd1.manage-units") {
            return;
        }
        if (subject.user != "dev") {
            return;
        }
        var unit = action.lookup("unit");
        var verb = action.lookup("verb");
        if (!unit || (verb != "start" && verb != "stop")) {
            return;
        }
        if (!/^leg-(unit|agent)-[A-Za-z0-9_]+@[A-Za-z0-9-]*\.service$/.test(unit)) {
            return;
        }
        return polkit.Result.YES;
    });
  '';

  # the squid config: the loopback alone listens, the allowlist is the only
  # destination, CONNECT runs against port 443 alone, and nothing is cached,
  # so the proxy keeps no state and no backup entry (docs/backups.md)
  #
  # configText replaces the whole file that the nixos module of the lock
  # writes (nixos/modules/services/networking/squid.nix), so this text
  # carries each runtime line of the module default itself. Without
  # pid_filename, squid opens its pid file inside the read-only store prefix
  # of its package and stops at pre-start: the failure of the first switch
  # of the tier. The pid line answers the PIDFile line of the unit, which
  # names /run/squid.pid. Without cache_effective_user, squid drops to
  # nobody and cannot write its logs, so the user line names the squid user
  # that the pre-start of the module hands the log directory to, and the two
  # log lines land under /var/log/squid, the one directory that the
  # pre-start creates
  squidConfig = ''
    http_port 127.0.0.1:${toString proxyPort}
    acl local_src src localhost 127.0.0.0/8 ::1
    acl allowed_dst dstdomain ${toString allowlist}
    acl ssl_ports port 443
    http_access deny CONNECT !ssl_ports
    http_access allow local_src allowed_dst
    http_access deny all
    cache deny all
    cache_effective_user squid squid
    pid_filename /run/squid.pid
    cache_log stdio:/var/log/squid/cache.log
    access_log stdio:/var/log/squid/access.log
  '';
in
{
  # the tier serves the legs of the dispatcher, so it exists exactly when the
  # dispatcher module is active (its webhook secret is committed)
  config = lib.mkIf (builtins.pathExists ./dispatcher/webhook.age) {
    services.squid = {
      enable = true;
      configText = squidConfig;
    };

    # the polkit daemon answers the spawn and stop calls of the receivers.
    # The delegation grants nothing beyond the template names of the
    # generated pairs with the two verbs, so the daemon exists for the tier
    # alone on this host
    security.polkit = {
      enable = true;
      extraConfig = polkitRule;
    };

    # the template pairs of the tier, one pair per dispatcher instance of
    # lib/dispatcher-instances.nix. Nothing wants them, so no instance
    # runs at boot: the dispatcher starts each instance at spawn time and
    # the manager collects it when the cgroup empties. The templates carry
    # every bound of the tier, so the properties of a leg unit are
    # root-authored here and never arrive through a spawn call
    systemd.services = builtins.foldl' (units: pair: units // pair) { } (
      map (inst: {
        "leg-unit-${inst.projectDir}@" = legUnitService inst;
        "leg-agent-${inst.projectDir}@" = legAgentService inst;
      }) dispatcherInstances
    );
  };
}
