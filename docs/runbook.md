# runbook

Operating procedures of the repository, for the owner at a terminal, after the first successful switch of a machine. README owns the steps before that switch.

## Rebuild a Machine

A rebuild runs only when the owner asks for it.

1. Run `local-rebuild <host>` in a checkout of this repository, or `rebuild <host>` on a machine without a checkout. Each function runs nh, shows a package diff, and elevates with sudo itself (fish.nix).
2. Nix refuses a git checkout that another user owns, and root cannot build from the checkout of dev on services. When the current user does not own the checkout, `local-rebuild` reads it as a path flake, and a path flake also sees untracked files. Run it from the root of the checkout in that case.
3. When the forge does not answer within three seconds, the function prints a notice and falls back to the GitHub mirror. It redirects the themes input to its mirror at the locked revision, and adds `--refresh` so a rebuild right after a push builds that push. Workaround record, the mirror fallback (docs/adr/earlier-records-clause-scope.md). Context: the VPN or the LAN can block the forge. A mirror is the fallback for a tailnet outage and for machines that run no Tailscale. Decision: the GitHub mirror stays the fallback source of the rebuild and rehome functions. Options that lost: the forge as the only source, because one path is a single point of failure (Stance item 6, docs/design.md). Consequences: each fallback rebuild reads the mirror, and the mirror can lag behind the forge. Status: keep as a stated design. Reopen trigger: a fallback rebuild that fails on the mirror, or a rebuild right after a push that does not build that push.
4. Run `rehome <user>` for a standalone home on a machine that no system of this flake builds, and `local-rehome <user>` in a checkout. Never run a rehome on a host whose system this flake builds: it would fight the generation that the system manages.
5. Run `cln` to clean the store: it keeps five generations, the current one, and one garbage-collection root for each direnv project. Base.nix already runs an automatic collection, so add no second one (common/base.nix).

One agent-facing command list stays where it is: AGENTS.md, section COMMANDS.

## Use the Clipboard at a Terminal

1. Inside tmux, `clip` writes the tmux buffer with the `-w` flag, which also sends the text to the terminal as an OSC 52 escape. Through a session tab of a remote login, the text lands on the clipboard of the Mac that shows the window.
2. On Darwin outside tmux, `clip` runs pbcopy and `paste` runs pbpaste, and pbpaste also sees the text that an OSC 52 escape wrote.
3. On Linux outside tmux, `paste` fails: WezTerm answers no OSC 52 read. `clip` prints the OSC 52 escape when standard output is a terminal. Its name `paste` shadows the coreutils tool: write `command paste` to reach it.

## Reach the Forge over SSH

1. Check that the ssh config secret decrypted: the file `~/.ssh/genixis_config` exists.
2. Check the route: `ssh -G forgejo.local.jracon.xyz` answers `user git` and `port 222` (the transport record on issue 166).
3. Check the host key: `~/.ssh/forge_known_hosts` holds the entry under the name with the port (forge-known-hosts).
4. Open one connection and read the Forgejo greeting. One naming chain resolves the name: the router override on the LAN, the split DNS through the tailnet off the LAN (docs/adr/forge-naming-chain.md).

## Check a Forge Command with the Tea Wrapper

The tea wrapper holds the forge policy: the verbs, the ownership rule, and the trunk rules (modules/programs/cli/claude/tea-wrapper.py). The hook of an agent session enforces the same policy through its delegation.

1. Run `tea-wrapper --dry-run tea <command>` in a checkout. The wrapper prints the verdict of the policy for the command, with the reason, and runs nothing.
2. Run `tea-wrapper check-permissions -- <command>` to ask the policy for one plain command of any tool, for example `gh` or `git push`. The wrapper prints one response envelope and exits 0 for an allow and for no opinion, 2 for a wrong call, and 7 for a refusal.
3. Run `tea-wrapper tea <command>` to run a tea command through the policy. The wrapper runs tea when the policy allows it or holds no opinion, and refuses on an ask and a deny. Read the reason when the wrapper refuses. Run tea directly when the decision is yours.

## Store an SSH Key Passphrase in the Keychain on Darwin

On macOS, the ssh agent forgets each key at reboot. Its option `UseKeychain` (ssh.nix) makes ssh read the passphrase from the Keychain. Store the passphrase once for each key that has one.

1. Run `ssh-add --apple-use-keychain ~/.ssh/id_ed25519`, and enter the passphrase.
2. Repeat step 1 for each other key that has a passphrase. Use `ssh-keygen -y -P '' -f <key>` to test a key: the command fails when the key has a passphrase.
3. Check the result: `ssh -G github.com` shows `usekeychain yes`.
4. Reboot, then open one ssh connection. ssh must not ask for the passphrase.

## Read the Log of a Container and Restart It

1. Run `lgs <service>` to follow the journal of the podman unit.
2. Restart a container with `systemctl restart podman-<service>`, because each container is a systemd service of its host.
3. Quirks of each service sit in docs/containers.md. Two need the owner most often: the invidious app container restarts on a daily timer, and the vaultwarden backup lands daily under `/mnt/vaultwarden-backups`.

## Restore the Backup Set

The check of a restore reads the data as available and well-formed (docs/backups.md). No host of this repository holds the private half of the recipient key. Run the decrypt step on a machine that holds it.

1. Read the newest archive under `/mnt/backups`: the timer writes one file each day, named `backups-YYYY-MM-DD.tar.age`.
2. Copy the archive to the machine that holds the private half of the recipient key, for example `~/.ssh/genixis_backups`.
3. Decrypt the archive: `age -d -i ~/.ssh/genixis_backups backups-DATE.tar.age > backups-DATE.tar`. A decrypt that fails fails the check.
4. List the members: `tar -tf backups-DATE.tar`. A well-formed archive lists the seven members of docs/backups.md: `transcripts`, `dispatcher-state-genixis`, `dispatcher-state-minecraft-recomposed`, `memory`, `leg-state-genixis`, `leg-state-minecraft-recomposed`, and `forgejo-data`.
5. Extract the member that the loss needs: `tar -xf backups-DATE.tar MEMBER`.
6. Move the member to its source path of docs/backups.md. Then restart what reads it: the dispatcher units of the instance that owns a `dispatcher-state` member, or the forgejo container for `forgejo-data`.

## Add a Secret

1. Put the public key of a new recipient under `.ssh/agenix/` first, when the recipient is new (docs/secrets.md).
2. Add the entry to agenix-rules.nix and name the recipients: user keys or host keys.
3. Create the encrypted file with `agenix -e <path>`. Inside an ide window, the editor pane opens it.
4. Reference the file in the module of the consumer with `age.secrets.<name>.file`, and read the decrypted path through `config.age.secrets.<name>.path`.
5. Commit the encrypted file and the rule in one commit. Each named host decrypts it on its next rebuild.
6. Check the plaintext before you commit: agenix verifies the recipients, not the content, so an empty plaintext passes (the audit record on issue 218, part 2, entry 19).

## Place a New Key Half

A key swap of the two channels ends with the placement of each new private half on each machine of its channel. The identity paths of the two channels live in docs/secrets.md. A wrong host half stops the activation of every secret of the host (the incident record on issue 962). A wrong user half fails every secret of its user and stops the whole home (Security Law item 5, docs/secrets.md). Verify each half before the rebuild.

Put no copy of a private half on another machine. No host key decrypts the secrets of another host, and the copy leaves a stray half on that machine (Security Law item 2, docs/secrets.md).

1. Confirm the incoming file before any rename: run `age-keygen -y` on its path. The command prints the recipient of a private half. It fails on a file that holds a public half and on a missing file. Stop at the failure: the incoming file carries no private half, and its rename destroys the half that still decrypts.
2. Rename the incoming file over the live identity path of the machine. The host channel path is `/root/.ssh/genixis_host` on Linux and `/Users/<primary user>/.ssh/genixis_host` on Darwin. The user channel path is `~/.ssh/genixis_user` of each user.
3. Derive the public half of the placed file with `age-keygen -y` on the identity path. Compare the printed recipient with the committed pub file of the key. The pub file is `.ssh/agenix/hosts/<host>.pub` for a host half and `.ssh/agenix/users/<user>.pub` for a user half. From a checkout, run the comparison of a host half with one command: `diff (ssh root@media age-keygen -y /root/.ssh/genixis_host | psub) .ssh/agenix/hosts/media.pub`. The comparison of a user half runs at the terminal of that user: `diff (age-keygen -y ~/.ssh/genixis_user | psub) .ssh/agenix/users/dev.pub`. A derivation that fails or a diff that reports a difference names a wrong half. Recover the correct half, place it again, and repeat this step.
4. Rescue the plaintext of the secrets from `/run` before any further rebuild attempt. After a failed rebuild, the plaintext sits in the earlier generation directories: `/run/agenix.d` of the host and `/run/user/<uid>/agenix.d` of a home on Linux (docs/secrets.md). Each activation can remove the earlier generation directories, and a later rescue finds no plaintext (the incident record on issue 962).
5. Rebuild the machine (section Rebuild a Machine). A machine that holds its correct half decrypts every secret of its inventory, and its rebuild prints no age warning.

## Onboard a Machine to the Forge

1. Create one scoped token of the claude-bot login for the machine, and one push key. Token scopes are user read, repository write, and issue write, because the hook reads the login with tea whoami. A wider role is never the answer (least privilege per identity, docs/agent-context.md). These scopes rest on the record of the old docs tree and on the forge; no code of this repository states them.
2. Log the tea of the machine in with the token. Its login state is machine state, outside this repository.
3. One push key sits at `~/.ssh/claude-bot` of the machine, beside the login key. Register its public half on the claude-bot account and on no other account. Never commit it under `.ssh/authorized/`: that directory authorizes logins to machines, and the push key is no login key.
4. Add the public login key of the machine under `.ssh/authorized/<machine>.pub`, so the hosts accept it (common/ssh.nix).
5. Set the git config key `forge.humanLabels` of the clone by hand. No step of a repository writes it, and the hook asks on every label edit without it (tea-wrapper.py).
6. Commit the public key of the host under `.ssh/agenix/hosts/<host>.pub` when the host consumes system secrets (docs/secrets.md).

## Point a Standalone Clone at the Commit Hook

1. A clone of this repository that no project directory holds runs the commit-time subject check after one line: `git config core.hooksPath .forgejo/hooks`.
2. The value is relative, so git resolves it against the root of each working tree: the clone and every worktree that you add beside it run the hook copy that their own tree tracks.
3. The project tool writes the entry where the tree of the main checkout tracks the hook directory, at the clone, at the move of convert, and at every worktree claim, so a repository that tracks no hook of this forge keeps its own hooks (docs/project.md).

## Run a Produced Project

1. A produced project, for example Minecraft_Recomposed, owns its git allow rules. A move of the rules needs its own issue in that repository; this repository holds no tracking entity for it (the audit record on issue 218, part 2, entry 8).
2. Set `forge.humanLabels` by hand in each clone of a produced project, or a spawned session there stops at the label-edit prompt (the audit record on issue 218, part 2, entry 11).
3. Give the project the tools of its stack through its devshell. Allow the commands of those tools in the tracked `.claude/settings.json` of the project. State each allowed command in the AGENTS.md of the project (docs/agent-context.md).
4. Hold no env GIT_SSH_COMMAND in the `main/.claude/settings.local.json` of a repository that the dispatcher serves. A legacy agent env block there overrides the transport of a spawned leg in every shell of its session, and the first leg of the repository fails every fetch over ssh (issue 766). The spawn refuses with exit code 7 and names the file. Remove the key, then start the leg again. The identity resolution of the project tool holds the rule (docs/project.md).

## Give a Machine the Forge Name Without the Chain

A machine that cannot hold the naming chain, for example a host with no DNS path to the router, keeps a hand-edited `/etc/hosts` entry for the forge name. Workaround record, the hand-edited hosts entry (docs/adr/earlier-records-clause-scope.md). Context: a background session there runs in a process chain that holds no macOS Local Network grant, and the grant follows the code signature, which changes at each Nix build. Decision: the owner edits the hosts entry by hand on each such machine. Options that lost: the committed hosts pin, because the naming chain carries the name and the pin adds no reachability in any state (docs/adr/forge-naming-chain.md, which supersedes the committed-pin form). Consequences: the entry lives outside this repository, and declarativization stays an option of the owner. Status: keep as a stated design. Reopen trigger: a declarative path that holds the entry across Nix builds.

## Read a Go Gate Result

1. The devShell exports `CGO_ENABLED=0`, so a bare `go test` in a session of this repository needs no C compiler. The tests read the git identity of the account, so a run without this identity fails (the audit record on issue 218, part 2, entry 21).
2. Treat a green `nix flake check --impure` as the authoritative run: its check phase builds and runs the same tests in the sandbox (lib/project-package.nix).
3. CI runs the same check on every pull request. Do not retry a failed local run with changed environment variables; quote the failures as environmental and leave the run to the gate.
