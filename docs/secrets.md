# secrets

How the repository stores secrets and key material, and which key decrypts what.

## Key Channels

This repository holds two key channels, and no key crosses them:

1. System channel. Each host that consumes a system secret holds one host key, and the key decrypts only the secrets of that host. Its identity is `/root/.ssh/genixis_host` on Linux and `/Users/<primary user>/.ssh/genixis_host` on Darwin, set by common/agenix.nix. A host that declares no system secret holds no host key, so the file need not exist there.
2. User channel. User key `~/.ssh/genixis_user` is the only key a Home Manager layer reads, set by ssh.nix of modules/programs/cli. It decrypts the three user secrets, so each names every user key.

Each key of the two channels is a native age key pair of the post-quantum hybrid type ML-KEM-768 + X25519. A public half carries the age1pq1 prefix. age-keygen generates a pair of this type by default. For each encrypted file, age-inspect names the recipient type mlkem768x25519. agenix-rules.nix names no ssh-ed25519 recipient. age warns on each use of a legacy key of that type, and a future version of age blocks encryption with it (https://age-encryption.org/pq-warning).

## Rules File and Inventory

One rules file, agenix-rules.nix, maps each encrypted file to its recipients:

1. User secrets, for every user key (`dev`, `jademeskill`, `root`): `.ssh/config.age`, `modules/programs/cli/claude/zai_token.age`, and `modules/programs/cli/claude/claude_oauth.age`, the OAuth setup token of the claude plan (issue 995).
2. Secrets of the host `services`: the dispatcher webhook, the caddy environment, the dawarich pair, the forgejo runner tokens, the invidious triple, the mealie, monica, and vaultwarden environments, the monica database, the radicale pair, the wger pair.
3. Secrets of the host `media`: the gluetun environment, the recyclarr environment, the romm pair.
4. One secret crosses two hosts: the tailscale client secret names both `media` and `services`.

Public halves sit in the repository: `.ssh/agenix/hosts/<host>.pub` for the two hosts and `.ssh/agenix/users/<user>.pub` for the three users. readKey in agenix-rules.nix strips the trailing newline, so an empty recipient never reaches agenix.

## Plan Tokens

Plan tokens are user secrets, and the inventory above lists the encrypted token of each plan. A plan names one token form: the API-key form, which the settings bytes of a session turn into an `apiKeyHelper`, or the OAuth form, which the session-start path of the project tool reads and exports into the process environment of the claude call (issue 995). docs/agent-context.md states when the plan is on, where the token lands, and how a session reads it. The token rule lives in the Security Law below, and the record docs/adr/plan-oauth-token-carrier.md states the carrier shape of the OAuth form.

## Forge Logins

The forge holds one login for each role, so the author of a write names the actor. The tokens of the forge logins sit outside this repository, except where the Secret column names a file. The scopes of the agent login rest on docs/runbook.md, section Onboard a Machine to the Forge. The scopes of the other rows rest on the issues that name them, and the forge holds the proof.

The repository role is the collaborator permission of a login on one repository, and it is separate from the token scope. A write needs both. The Repository role column names the role that each login must hold, not a role that a check read. The owner grants each role on the forge, and no check of this repository reads it. A repository that a dispatcher instance serves is one entry of lib/dispatcher-instances.nix.

| Login | Role | Repository role | Token scope | Secret |
| --- | --- | --- | --- | --- |
| `jracon` | The owner. Reviews and merges pull requests, and holds every human-only label. | Owner. | The owner account. No token of this login serves automation. | None in this repository. |
| `genixis-bot` | The input update of the CI workflow (docs/ci.md, section Input Update). Pushes `flake.lock` to `main`. | Write on `jracon/genixis`. | Write on this repository, and read on the user. | The Actions secret `GENIXIS_BOT_TOKEN` of the forge. |
| `claude-bot` | The agent login. The legs write comments, labels, and pushes of their own branches under it. | Write on each repository that a dispatcher instance serves. | User read, repository write, and issue write. | The tea login state of each machine, and the push key `~/.ssh/claude-bot`. |
| The reviewer login of issue 1012 | The reviewer leg writes its verdict under it. | Open: issue 1012 sets the role. | Open: issue 1012 sets the scope. | Open: issue 1012 sets the secret. |
| `dispatcher-bot` | The dispatcher. Writes its comments and labels under it (issue 1051). | Write on each repository that a dispatcher instance serves. The read role posts a comment, but the forge answers 403 to each label removal (issue 1081). | Issue write, and user read. No push scope. | The tea login `dispatcher-bot` in the tea config of `dev` on `services`. The units name it through `DISPATCHER_TEA_LOGIN` (modules/services/dispatcher/dispatcher.nix). |

The dispatcher starts no leg on a comment or a label delivery whose author is `dispatcher-bot`, and a wake label counts only from the agent login (modules/services/dispatcher/README.md, section The wake rule and its bound).

A leg names no tea login. It writes under the login that tea picks from the tea config of the host. Keep `claude-bot` as the default tea login. The dispatcher refuses a spawn under another login (modules/services/dispatcher/README.md, section Dispatcher rules).

## SSH Layer Rules

1. `programs.ssh` runs with no default config, and it includes the decrypted `~/.ssh/genixis_config`.
2. A hand-managed `~/.ssh/known_hosts` stays first and writable, and the committed `forge_known_hosts` only supplements it.
3. One host key of the forge is public material, pinned under `[forgejo.local.jracon.xyz]:222` in forge-known-hosts. A pin makes each client fail closed when the forge rotates its host key, and a rotation is a one-line commit of the new public key.
4. Login keys of the machines sit in `.ssh/authorized/<machine>.pub`, authorized for root and for each Home Manager user by common/ssh.nix. This repository holds two: `m2pro-mbp.pub` and `services-dev.pub`.
5. Each ssh daemon of a NixOS host accepts no password, and root logs in with a key only.

Each host that loads the agenix module gets the agenix CLI as a system package. A fish wrapper of agenix opens a secret in the editor pane of an ide window.

## Agenix on Darwin

On Darwin, the agenix Home Manager module decrypts the secrets of a user in a launchd agent, `activate-agenix`. The module puts the decrypted files into the per-user temp directory by default. macOS treats that directory as scratch space, so the decrypted files disappeared while the user stayed logged in (issue 698). modules/programs/darwin/default.nix sets `age.secretsDir` to `~/.local/state/agenix` and `age.secretsMountPoint` to `~/.local/state/agenix.d`. No cleanup of the system removes that directory, so the decrypted files stay readable for the full life of the login session.

The module sets `KeepAlive` on the agent, and launchd starts the script again every 10 seconds, also after exit code 0. Each run replaces the secrets directory, so a reader can find no token file. modules/programs/darwin/default.nix overrides `KeepAlive` to `false` and keeps `RunAtLoad`, so the agent runs once per login. To decrypt the secrets again without a new login, start the agent by hand:

```console
launchctl kickstart -k gui/$(id -u)/org.nix-community.home.activate-agenix
```

The module sets each decrypted file to mode 0400, so only the owner reads it. The directory that holds the decrypted files has mode 0751, so no other user lists it.

## Structure View of the Secrets Topology

This section is the structure view of the secrets topology, under the criterion of docs/design.md (Layering and Trust, item 4). It states what runs when, and what relies on what else. Each claim names the file that backs it. A change that adds, removes, or re-routes an event or a dependency updates this view in the same pull request.

### What runs when

The owner runs the encrypt path, and docs/runbook.md holds its steps. A new recipient puts its public half under `.ssh/agenix/` first and its entry in the rules file second. The command `agenix -e` writes the encrypted file last. Inside an ide window, the fish wrapper of agenix opens the secret in the editor pane and blocks until the buffer closes (modules/programs/cli/fish.nix, functions.agenix).

The system channel runs on the two NixOS server hosts. The server roles load common/agenix.nix beside the agenix NixOS module (flake.nix, serverRoleModules). common/agenix.nix sets the host key of the platform as the identity path and puts the agenix CLI into the system packages (common/agenix.nix, age.identityPaths). The module decrypts each declared secret in the activation scripts of the system (agenix.nixosModules.default, system.activationScripts.agenixInstall). Each decryption lands in a new generation under `/run/agenix.d`, and the symlink `/run/agenix` points at the live generation (agenix.nixosModules.default, age.secretsDir). The desktop role loads no agenix module, so the desktop host holds no host key (flake.nix, desktopConfiguration). No secret of the inventory names the Darwin host, so its system channel decrypts nothing (agenix-rules.nix).

The user channel runs in every home of every platform. The home module list of the flake loads the Home Manager module of agenix for each home (flake.nix, homeModules). ssh.nix names the user key as the only identity of the channel (modules/programs/cli/ssh.nix, age.identityPaths). A plan turns on exactly when its encrypted token file sits in the tree: zai through zai_token, claude through claude_oauth (modules/programs/cli/claude.nix, age.secrets).

Each activation of a home decrypts the user secrets. On Linux, the decryption builds a new generation under `/run/user/<uid>/agenix.d` and points `/run/user/<uid>/agenix` at it (modules/services/sandbox-tier.nix, planToken). On Darwin, the launchd agent `activate-agenix` carries the decryption, and the section Agenix on Darwin states when it runs.

Each consumer reads the decrypted file through the path attribute of its age.secrets entry:

1. `programs.ssh` includes the decrypted ssh_config, and SSH Layer Rules item 1 states the rule (modules/programs/cli/ssh.nix, includes).
2. The dispatcher receivers read the webhook secret through the environment of their units, which run as user services of dev (modules/services/dispatcher/dispatcher.nix, DISPATCHER_WEBHOOK_SECRET_FILE).
3. Each container module reads its environment file or its config file, for example the caddy environment (modules/virtualisation/oci-containers/caddy/caddy.nix).
4. The tailscale server reads the client secret as its auth key file (modules/services/tailscale/server.nix, authKeyFile).
5. The sandbox tier binds the plan tokens alone, read-only, into each leg unit: the API-key token of zai and the OAuth token of claude (modules/services/sandbox-tier.nix, planToken and oauthPlanToken).
6. The two runner daemons read their runner tokens through the `token_url` entry of each instance, which names the path attribute of its secret (modules/virtualisation/oci-containers/forgejo/forgejo.nix, secrets.server.connections.default.token_url).

### What relies on what else

The rules file is the one map from each encrypted file to its recipients, and the section Rules File and Inventory above states it. The wiring around it:

| Part | What it holds | Consumers |
| --- | --- | --- |
| `agenix-rules.nix` | the recipients of each encrypted file | the agenix CLI on the encrypt path |
| `.ssh/agenix/` | the public halves of the two channels | `agenix-rules.nix`, through readKey |
| `common/agenix.nix` | the host key path of each platform, the agenix CLI package | the agenix modules of NixOS and Darwin (flake.nix, serverRoleModules and darwinConfiguration) |
| `modules/programs/cli/ssh.nix` | the user key path, the ssh_config secret | the Home Manager module of agenix, `programs.ssh` |
| `modules/programs/cli/claude.nix` | the zai_token and claude_oauth secrets and their bind to the plans | the plan of each session, the sandbox tier |
| `modules/programs/darwin/default.nix` | the Darwin secrets directories, the KeepAlive override | the launchd agent `activate-agenix` |

## Security Law

Security Law of this topic, at its application (docs/design.md holds the map):

1. No secret in the clear. Every secret is an agenix file. No plaintext secret is committed, and no key is inlined in a module.
2. Two key channels, and no key crosses them. A host key decrypts only the secrets that its host consumes, and a user key decrypts the user secrets. A host that declares no system secret holds no host key. Separation keeps a host breach from the user secrets, and the reverse.
3. A token reaches a process only through a file that the process reads. No token sits in a command argument, where a process list shows it. No token sits in a plan file, because the store is readable by every user of the machine. The record docs/adr/project-tool-plan-tokens.md states the origin of the token rule.
4. A forwarded socket is a trust grant. A grant reaches every process of the login that holds it, so each forward serves one connection and ends with it.
5. A secret that agenix cannot decrypt fails every secret of that user, so a missing key stops the whole home, not one service.
6. Secrets topology is security spine: an agent writes it, and the owner reviews it line by line and merges it.
7. No rotation cadence binds the tokens and keys of the inventory. The rotation of a single secret stays a manual step that its own cause starts, because the repository holds no mechanism that makes a swap of keys across machines easy. The record docs/adr/no-rotation-cadence.md states the reason and the event that reopens the decision.
8. A capture that moves coordination text into repository content runs only after a content rule for it sits in this tree. The rule of the thread store: a thread holds only text that the forge already shows in the clear, and no secret and no session transcript enters it (docs/threads.md).

## Purpose of the Secrets

Purpose of the topic: this repository carries its full secret inventory in the clear, as public keys and encrypted files, and each host opens only its own share. Security Law above states the criterion.

## Find a Secret

A procedure for a new secret crosses topics, so it lives in docs/runbook.md. An ssh route to the forge lives there too.

To find which hosts decrypt a secret, read the entry of the secret in agenix-rules.nix. To find which secrets a host decrypts, read the entries that name it.
