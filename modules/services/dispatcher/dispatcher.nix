{
  config,
  lib,
  pkgs,
  ...
}:

let
  # the one list of the dispatcher instances (lib/dispatcher-instances.nix,
  # machine decision 25): the generator below produces one receiver service,
  # one run service, one poll service and timer, and one sweep timer per
  # entry, with the port and the state directory of the entry
  instances = import ../../../lib/dispatcher-instances.nix;

  # the gateway of the Podman default bridge. The forgejo container sits on
  # that bridge, so its webhook deliveries reach the host here with no
  # firewall opening. Verified on the host: the default bridge is the network
  # named `podman`, subnet 10.88.0.0/16, gateway 10.88.0.1. Confirm it with
  # `podman network inspect podman` and switch to the poll fallback when it
  # differs (see README.md in this directory)
  bridgeGateway = "10.88.0.1";

  # the state directory root of the instances. Every entry takes its name
  # as the suffix of its state directory
  # (modules/services/backup/default.nix derives the dispatcher-state
  # member of the backup set from the same shape)
  stateDir = "%h/.local/state/dispatcher";
  instanceStateDir = inst: "${stateDir}-${inst.name}";

  # the unit-name suffix of one instance: the name of the entry
  instanceSuffix = inst: "-${inst.name}";

  # the user manager of a lingering user starts with no login environment,
  # so the units name the two profiles that hold project, tea, git, claude.
  # The store path of python3 comes first, so a spawned leg runs the two
  # allowlisted harness commands itself (issue #96). The store path of go
  # comes second, so a spawned leg runs the Go gate of the project tool
  # itself (issue #110): a worktree holds go from its devShell only when
  # the direnv environment of that worktree loaded, and a spawn outside a
  # loaded environment starts the leg with no toolchain. The spawn arms the
  # trunk envrc of the project before it starts the session (issue 898,
  # runtime.py, allow_main_envrc), so the direnv environment of a worktree
  # whose envrc matches the trunk loads into the leg and carries the
  # toolchain of the project shell, the pinned series of each project. The
  # two store paths stay the floor below that load: a project that carries
  # no envrc, and a load that fails, still run the harness commands and the
  # go gate
  unitPath = "${pkgs.python3}/bin:${pkgs.go}/bin:/etc/profiles/per-user/dev/bin:/run/current-system/sw/bin";

  # the dispatcher program and its modules ship in one store path, because
  # dispatcher.py imports the modules that sit beside it
  dispatcherSources = pkgs.runCommand "dispatcher-sources" { } ''
    mkdir -p $out
    cp ${./dispatcher.py} $out/dispatcher.py
    cp ${./records.py} $out/records.py
    cp ${./common.py} $out/common.py
    cp ${./sessions.py} $out/sessions.py
    cp ${./runtime.py} $out/runtime.py
    cp ${./events.py} $out/events.py
    cp ${./campaigns.py} $out/campaigns.py
    cp ${./gates.py} $out/gates.py
    cp ${./inflight.py} $out/inflight.py
    cp ${./wake.py} $out/wake.py
    cp ${./spawning.py} $out/spawning.py
    cp ${./spool.py} $out/spool.py
    cp ${./receiver.py} $out/receiver.py
    cp ${./fallback.py} $out/fallback.py
  '';
  dispatcher = "${pkgs.python3}/bin/python3 ${dispatcherSources}/dispatcher.py";

  # no sandbox option may enter these user units: each of them must reach the
  # ssh config of dev, the tea login, and the whole home, and every sandbox
  # option in a user unit implies a user namespace (systemd 262,
  # systemd.exec(5), ProtectHome=), where root-owned files read as nobody and
  # ssh refuses its own config (verified on services, the run of issue 93).
  # The legs are bounded instead: each spawned leg runs inside an instance
  # of the leg-unit template on the system manager, whose properties the
  # sandbox tier authored (modules/services/sandbox-tier.nix, issue 607).
  # Inside that unit no ssh file of dev is visible, so the git transport of
  # a leg runs through an agent that the dispatcher starts with the push
  # key alone, and the options of the ssh command come from the dispatcher,
  # not from a config file
  commonEnvironment = [
    "PATH=${unitPath}"
    # a login shell of dev exports TMUX_TMPDIR through the Home Manager
    # session variables, so tmux puts its socket under /run/user/1000. The
    # user manager sources no profile, so without this line every unit
    # reaches /tmp/tmux-1000/default instead: each spawned leg opens its
    # view window on that second server, in a second session named after
    # the project, and no attach of the owner shows it (issue #143). %t is
    # the runtime directory of the user (systemd.unit(5), Specifiers)
    "TMUX_TMPDIR=%t"
    # the sandbox tier of the legs (issue 607): with the knob set, each
    # spawn starts a leg-unit template instance on the system manager and
    # passes only the per-spawn argv and env through the request file of
    # the leg state (modules/services/dispatcher/leg-run.py). The template
    # pairs and the polkit delegation live in the tier module
    # (modules/services/sandbox-tier.nix), which activates with the same
    # webhook secret condition that gates this module, so the knob and the
    # templates land together
    "DISPATCHER_TIER=1"
    # the permission mode of the plain legs: the units run them under auto,
    # the deployment interim of issue 826. The tracked-file edit of a plain
    # leg denies under dontAsk at the deployed harness builds, and the probes
    # of issue 826 proved each repository-side suppression dead: the allow
    # rules, the switch carriers, and the hook allows. The canary of auto
    # passed the identical edit in the same background shape. The code
    # default of spawning.py stays dontAsk, so the stub harness keeps the
    # denying mode. Remove this entry when a harness build passes the
    # plain-leg tracked-file edit under dontAsk again
    "DISPATCHER_PERMISSION_MODE=auto"
    # the plans of the two leg roles: the knobs set the deployment
    # value to claude, so the automatic legs spend the claude quota
    # first and the zai plan serves the remainder (issue 1033). The
    # code default of spawning.py stays zai. A plan label of an entity
    # overrides the knobs (issue 996). A unit change back moves every
    # leg.
    "DISPATCHER_WORKER_PLAN=claude"
    "DISPATCHER_REVIEWER_PLAN=claude"
    # the git transport of a leg inside the tier: ssh to the forge through
    # the tailnet name of this host (the forge ssh port of the container
    # mapping, ssh.nix and forgejo.nix hold the other halves), the key from
    # an agent that holds the push key alone, and the host key pinned by
    # the deployed home copy of the committed known_hosts file (ssh.nix
    # writes it beside the ssh config of the owner), which the tier binds
    # read-only into every leg unit (issue 805)
    "DISPATCHER_PUSH_KEY=%h/.ssh/claude-bot"
    "DISPATCHER_KNOWN_HOSTS=%h/.ssh/forge_known_hosts"
    "DISPATCHER_FORGE_HOST=forgejo.local.jracon.xyz"
    "DISPATCHER_FORGE_SSH_HOST=services"
    "DISPATCHER_FORGE_SSH_PORT=222"
    # the forge login of the dispatcher (issue 1051): its comment and label
    # writes run through the tea login of this name, whose token the owner
    # adds to the tea config of dev (docs/secrets.md, Forge Logins). The
    # login name sets the author rule: a delivery of this author starts no leg
    "DISPATCHER_LOGIN=dispatcher-bot"
    "DISPATCHER_TEA_LOGIN=dispatcher-bot"
  ];

  # the env entries of one instance. Every entry sets its state directory,
  # its repository, and its project dir, so the generated config holds no
  # default that the code of the program could drift away from. The trunk
  # set of the project is no env entry: it lives in the git config of the
  # clone (machine decision 30 of the README of this directory)
  instanceEnvironment = inst: [
    "DISPATCHER_STATE_DIR=${instanceStateDir inst}"
    "DISPATCHER_REPO=${inst.repository}"
    "DISPATCHER_PROJECT=${inst.projectDir}"
  ];

  instanceServices =
    inst:
    let
      suffix = instanceSuffix inst;
    in
    {
      "dispatcher-poll${suffix}" = {
        Service = {
          Environment = commonEnvironment ++ instanceEnvironment inst;
          ExecStart = "${dispatcher} poll";
          Type = "oneshot";
        };
      };

      "dispatcher-receiver${suffix}" = {
        Service = {
          Environment =
            commonEnvironment
            ++ instanceEnvironment inst
            ++ [
              "DISPATCHER_BIND=${bridgeGateway}"
              "DISPATCHER_PORT=${toString inst.port}"
              "DISPATCHER_WEBHOOK_SECRET_FILE=${config.age.secrets.dispatcher_webhook.path}"
            ];
          ExecStart = "${dispatcher} serve";
          # the sweep inside the receiver starts background agent sessions
          # through `project spawn --headless`, each inside a transient user
          # scope (issue #93), so the session machinery sits beside this
          # unit. A restart must still not kill that machinery: the daemon
          # that a leg started before the scopes existed lives on in the
          # cgroup of this unit, so only the python process is killed
          KillMode = "process";
          Restart = "on-failure";
          RestartSec = "5s";
        };
        Install.WantedBy = [ "default.target" ];
      };

      "dispatcher-run${suffix}" = {
        Service = {
          Environment = commonEnvironment ++ instanceEnvironment inst;
          ExecStart = "${dispatcher} run";
          Type = "oneshot";
        };
      };
    };

  instanceTimers =
    inst:
    let
      suffix = instanceSuffix inst;
    in
    {
      "dispatcher-poll${suffix}" = {
        Timer = {
          OnBootSec = "2min";
          OnUnitActiveSec = "2min";
          Unit = "dispatcher-poll${suffix}.service";
        };
        # the fallback of the receiver: off by default, because the timer
        # carries no Install entry. When the bridge facts fail, the owner
        # stops the receiver of the instance and starts this timer
        # (systemctl --user, as dev). See README.md in this directory
      };

      "dispatcher-sweep${suffix}" = {
        Timer = {
          OnBootSec = "2min";
          OnUnitActiveSec = "1min";
          Unit = "dispatcher-run${suffix}.service";
        };
        # always on: it sweeps events the receiver of the instance queued
        # but could not process, so a crash costs at most one minute
        Install.WantedBy = [ "timers.target" ];
      };
    };
in
{
  # the service exists only when the owner has created the secret file with
  # `agenix -e` (the pattern of the zai plan secret): nothing changes on the
  # host until then, so the module is additive and reversible
  config = lib.mkIf (builtins.pathExists ./webhook.age) {
    age.secrets.dispatcher_webhook = {
      file = ./webhook.age;

      # the receivers run as user services of dev, so the secret file must
      # be readable for dev and for no other non-root user
      group = "users";
      mode = "0400";
      owner = "dev";
    };

    # the user services must run at boot, with no dev login session
    users.users.dev.linger = true;

    # traffic from a container to the bridge gateway enters the input chain
    # of the host, so a forgejo container reaches a receiver only with a
    # firewall rule. The rule names the bridge interface, so no other network
    # can reach the port, and it lists the port of every instance of the
    # list, because every webhook delivery rides that interface
    networking.firewall.interfaces.podman0.allowedTCPPorts = map (inst: inst.port) instances;

    home-manager.users.dev.systemd.user = {
      services = lib.foldl' (units: inst: units // instanceServices inst) { } instances;

      timers = lib.foldl' (units: inst: units // instanceTimers inst) { } instances;
    };
  };
}
