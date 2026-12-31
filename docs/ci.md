# ci

CI of the forge: the workflows, the runner, and the templates.

## Workflows and Runner

1. A pull request gate runs on every pull request, and the step inventory below names what it runs (.forgejo/workflows/ci.yaml).
2. Commit subject check holds the Conventional Commits rule on every pull request (.forgejo/workflows/check-commit-subjects.yaml).
3. Twice-monthly input update bumps the flake inputs, gates the result, builds the servers, and commits the lock (.forgejo/workflows/update-flake.yaml).
4. Issue template and pull request template carry the structure of each entity (.forgejo/).
5. One runner serves one repository (issue #983). The owner creates the runner row of each repository through the forge UI. The forge shows the uuid and the runner token of the new row. It shows the runner token one time only. The instance `genixis_flake_update_runner` on the host `services` carries the label `native:host` and the runner token of the runner row of `jracon/genixis`. The instance `minecraft_recomposed_runner` beside it carries the same label and the runner token of the runner row of `jracon/Minecraft_Recomposed`. The scope of a runner row binds its runner to the jobs of one repository. The dispatch of the forge filters the scope before the label, so the label never carries a job of one repository to the runner of another. A waiting job of a repository with no runner waits forever, because no label match replaces a missing scope. Each runner holds capacity one. Each unit carries MemoryHigh 5G and MemoryMax 6G, on the measured gate peak of 3.8G. The bound holds the concurrency of one gate per project inside the memory wall of the host (docs/services.md, the spawn-storm section). The label runs each job directly on the host through the sandboxed nix-daemon, and the runner needs no Podman access. A bare tool of a job goes into its hostPackages. A check tool comes from the flake of the checkout, so a red check reproduces on the exact pull request revision.
6. The pull request gate also runs a reports job, on the daily schedule and on a manual dispatch of the workflow, never on a pull request (.forgejo/workflows/ci.yaml).
7. The workflows read FORGEJO_TOKEN, and no stored secret backs it. No secret of that name exists at any level of the forge, and the runner config injects no secret beyond its runner token (modules/virtualisation/oci-containers/forgejo/forgejo.nix). The token is the automatic per-run token of the forge: minted for each job, expired with the run, authenticating as forgejo-actions. The proven scope is repository read, through the checkout of each workflow. The token can also write to the repository while no protection rule stands on the branch. The dispatch run of 2026-11-17 landed a lock commit with it (issue #474). The input update pushes with the GENIXIS_BOT_TOKEN secret instead, so a protection rule on main gates the landing (section Input Update, item 4). The permission set follows the run actor and the repository Actions settings. The token is not the runner token of the secret inventory (docs/secrets.md).
8. Ruling on pull request authors (issue #374): a same-repository pull request runs the workflows from its own content, and each job runs directly on the host `services`. That is accepted. The forge serves a curated set of accounts. Registration stays closed, and the forge is reachable on the LAN and the tailnet only. Every pull request author is a trusted account. The accepted bound is account curation: a new account, open registration, or an outside fork reopens the ruling.

## Structure View of the Runner Wiring

This section is the structure view of the runner wiring of `modules/virtualisation/oci-containers/forgejo/forgejo.nix`, under the criterion of docs/design.md (Layering and Trust, item 4). It states what runs when, and what relies on what else. Each claim names the file that backs it. A change that adds, removes, or re-routes an event or a dependency updates this view in the same pull request.

### What runs when

The module of the forgejo group declares both daemons beside the forgejo container, and the host `services` loads it (flake.nix, the services host entry). The `services.forgejo-runner.instances` entries of the module generate one daemon unit per instance (modules/virtualisation/oci-containers/forgejo/forgejo.nix, instances). Each daemon starts at boot and restarts ten seconds after a failure (the forgejo-runner module of NixOS, `wantedBy`, `Restart`, and `RestartSec`).

Each declaration pairs one daemon with the runner row of one repository, and the table names each pair (modules/virtualisation/oci-containers/forgejo/forgejo.nix, runnerSettings and age.secrets).

| Instance | Unit | Repository | uuid of the runner row | Encrypted token file |
| --- | --- | --- | --- | --- |
| `genixis_flake_update_runner` | `forgejo-runner-genixis_flake_update_runner.service` | `jracon/genixis` | `382455b1-b41d-4a71-8104-66c5136e90ab` | `genixis_runner_token.age` |
| `minecraft_recomposed_runner` | `forgejo-runner-minecraft_recomposed_runner.service` | `jracon/Minecraft_Recomposed` | `93a52f75-2866-4752-aa53-71dca95b347f` | `minecraft_recomposed_runner_token.age` |

The Repository column rests on Workflows and Runner item 5, and no module of the tree holds the repository pairing.

Each daemon connects to the forge at the URL `https://forgejo.local.jracon.xyz` and asks it for jobs (modules/virtualisation/oci-containers/forgejo/forgejo.nix, server.connections.default.url). The name of the URL resolves through the naming chain (docs/services.md, Naming Chain of the Forge), and caddy routes it to the web port of the forgejo container (modules/virtualisation/oci-containers/caddy/Caddyfile, @forgejo).

One job reaches its runner through this chain:

1. A job of a workflow of one repository declares the label `native` in its `runs-on` entry (.forgejo/workflows/ci.yaml, gate). The label list of the actionlint config pins the same name, so the workflow structure check of the gate accepts it (lib/actionlint.yaml).
2. The forge offers the queued job to the runners of its repository alone, because the scope of the runner row filters before the label (Workflows and Runner, item 5).
3. Each daemon claims the job through the label `native` of its settings (modules/virtualisation/oci-containers/forgejo/forgejo.nix, runnerSettings). Each daemon holds a capacity of one, so the jobs of its repository run one at a time (Workflows and Runner, item 5).
4. The `host` part of the label `native:host` runs each claimed job directly on the host through the sandboxed nix-daemon (Workflows and Runner, item 5).

Jobs of this repository claim its runner: `gate` and `reports` (.forgejo/workflows/ci.yaml), `check-commit-subjects` (.forgejo/workflows/check-commit-subjects.yaml), and `update-flake` (.forgejo/workflows/update-flake.yaml). The workflows of `jracon/Minecraft_Recomposed` claim the second daemon, and they live outside this tree.

### What relies on what else

| Part | What it holds | Consumers |
| --- | --- | --- |
| `runnerSettings` | the uuid of the runner row, the URL of the forge, the label `native:host`, the capacity of one | both instance entries (forgejo.nix, instances) |
| `age.secrets.<name>` | the encrypted runner token of each runner row | the `token_url` entry of each instance (docs/secrets.md, the consumer list) |
| `agenix-rules.nix` | the host `services` as the only recipient of each encrypted token file | the agenix CLI on the encrypt path (agenix-rules.nix) |
| `runnerHostPackages` | the bare tools of a claimed job, for example nix, git, and python3 | each claimed job (Workflows and Runner, item 5) |
| `runnerUnitConfig` | the memory bound of each daemon and the read-only mount of `/etc/nixos` | both daemon units (forgejo.nix, systemd.services) |

A check tool comes from the flake of the checkout, so a red check reproduces on the revision of its own pull request (.forgejo/workflows/ci.yaml, the gate steps).

The consumer list of the secrets topology names the token path of each daemon (docs/secrets.md, Structure View of the Secrets Topology). The memory bound holds one gate at a time inside the memory wall of the host (Workflows and Runner, item 5).

Each daemon unit sits outside the user slice, so the slice cap of the spawn-storm layers bounds no daemon (forgejo.nix, docs/services.md). The shared unit config lands only on the units that an override line names (forgejo.nix). A third instance without its line runs with no memory bound, and `/etc/nixos` stays visible to its jobs (forgejo.nix, runnerUnitConfig).

The read-only mount of `/etc/nixos` hides the machine config of the host from each job (modules/virtualisation/oci-containers/forgejo/forgejo.nix, runnerUnitConfig). The `--impure` evaluation of every host of the gate then loads the dummy configuration instead of the config of `services` (common/dummy-configuration.nix).

## Pull Request Gate

The gate job runs on the native runner and checks out with the token of the forge. Each numbered item below names one step of the job, in the order of the workflow. Each item follows the full rule set of the `technical-english` skill, and the word limits of that set bind each sentence. The ruling record sits in docs/adr/gate-list-holds-full-rule-set.md. A check that holds no step of its own gates through the `Check flake` step alone. A pull request of the same repository runs the workflow from the pull request content, so a workflow change gates itself.

Each check derivation lives in lib/checks.nix, so the `Check flake` step builds it too. Each check names its posture: it gates pull requests when it is deterministic and cheap, and it reports on the reports job when it is noisy or expensive (issue #350, decision D8). A report check writes its report to its output, and it never fails its derivation.

1. `Checkout repository`: the actions/checkout step.
2. `Check formatting`: `nix fmt -- --ci` checks the formatting of the .nix files.
3. `Check flake`: `nix flake check --impure` builds the checks of the local system. Its project check runs `gofmt` and the go tests of the project tool in its check phase (lib/project-package.nix).
4. `Evaluate Darwin and Home Manager configurations`: evaluates the Darwin derivation and the two home derivations, because the flake check skips them. The step runs the same evaluation lines as the input update, and it builds nothing.
5. `Check documentation rules`: sweeps the flake source. A cited docs path must resolve. Every file of docs must be listed in AGENTS.md. Every record file of docs/adr/ must be named in the register index of docs/decisions.md. One index line names the record, and the line starts with its created day and its slug. The slug names the record file, because no index line carries a path pointer.

    Every README under modules must be listed there too. The listing keeps the deep homes of subsumed products named (docs/adr/deep-homes-of-subsumed-products.md).

    The step also holds the two writing rules of the gate (docs/adr/gate-writing-rules.md). A citation carries no line number, and each sub-list item is lettered. The writing rules exempt the register surfaces: the index of docs/decisions.md and the record files of docs/adr/.

    When its supersession record lands, a rejected entry that an amendment overturns leaves the rejected list (docs/adr/overturned-entry-leaves-rejected-list.md). The index lines and the record files are append-only. The record files are exempt as sources of citations, because each record names historical paths.
6. `Test the forge hook`: runs the harness of the forge hook and the tea wrapper with the python3 of the runner (modules/programs/cli/claude/forge-hook-test.py).
7. `Test the dispatcher`: runs the harness of the dispatcher with the python3 of the runner (modules/services/dispatcher/dispatcher-test.py).
8. `Lint the Nix files`: deadnix and statix gate the flake source. An unused let binding fails the run. Module argument names stay out of the check, because a module declares its interface through them.
9. `Vet the Go module`: go vet gates the project tool. Its derivation needs no network, because the module imports nothing outside the Go standard library.
10. `Staticcheck the Go module`: staticcheck gates the project tool, with the same properties as go vet.
11. `Lint the Python harnesses`: ruff gates the python files of the forge hook, the dispatcher, and the sandbox probe. The invocation pins the rule set to E4, E7, E9, F, and the pydocstyle group D. The pydocstyle group D is the docstring gate of the corpus (issue 710).

    Each ignored rule of the group names its reason beside the row in lib/checks.nix, the pattern of lib/yamllint.yaml. D203 and D213 pin the twin choice of two rule pairs that contradict each other. D205 keeps the wrapped summary paragraph of the corpus in one block. D401 keeps the plain prose dialect that the imperative mood would rewrite. Issue 676 records that standard.

    A new ruff release carries new opinion rules, and a rule upgrade must not redden the gate on its own. A probe fixture inside the check proves that the group flags a module without a docstring.
12. `Lint the nvim lua files`: luacheck gates the lua tree of neovim. The check declares `vim` as a global, because the tree reads the api of neovim through it. The check carries the line limit of 120 characters.
13. `Scan the tree for secrets`: gitleaks gates the flake source. The empty-plaintext check flags an agenix file that decrypts to nothing. Agenix verifies the recipients, not the content (docs/secrets.md, Security Law item 1, docs/runbook.md). The check calibrates its reference sizes itself. It encrypts an empty plaintext inside the derivation.
14. `Gate the port claims`: the port-claims check derives the published ports of each host from the evaluated tree. When two services claim one host port with one protocol, the check fails. Two claimants cannot both bind it. It reads the ports of every container, the default ports of the native syncthing, and the port of tailscale. A container with host networking publishes its ports directly, so the check cannot see it. Jellyfin is the one today.

    The check landed with the fix of the syncthing pair, so no gate run held the defect (issue 370).
15. `Gate the playlist generator fixture`: the playlist-fixture check runs playlist_generator.sh of the media-servers group against a fixture tree. The sandbox of a derivation cannot write /mnt, so the fixture rewrites the deployed playlist prefix of one copy to that tree.

    The fixture covers the cases below:

    a. a relative manifests directory and an absolute manifests directory

    b. a relative manifest file

    c. the call without an argument

    d. the PLAYLIST_DIRECTORY override of the playlists root, with the log line that names the root

    e. a two-entry manifest that one run writes and a rerun replaces

    f. the skip branches of a no-match line and of a double-match line

    g. a library path with an XML special character

    h. the empty-directory exit

    The check landed with the fix of the relative manifests directory, so no gate run held the defect (issue 401).
16. `Gate the backup script fixtures`: the backup-scripts-fixture check runs the unit scripts of the backups timer and of the vaultwarden backup against a fixture landing. The fixture rewrites the deployed paths of each copy to the fixture tree, because the sandbox of a derivation cannot write /mnt. One run of each unit goes through a stubbed `age` that fails at once. The failing run exits nonzero and leaves no unencrypted tar under the landing. It also sweeps the stray tar and the stray `.part` of an earlier failed run. The old encrypted archives stay.

    The second run goes through the real `age` with a generated key pair. It lands the archive of the day under its final name. The check decrypts that archive and lists every member of the backup set: transcripts, dispatcher-state-genixis, dispatcher-state-minecraft-recomposed, memory, leg-state-genixis, leg-state-minecraft-recomposed, forgejo-data.

    The check derives the dispatcher members from `lib/dispatcher-instances.nix` (issue 761). The members of a new instance join the fixture with no edit of the check. Each dispatcher-state path comes from the `DISPATCHER_STATE_DIR` entry of the evaluated poll unit of its instance. A drift of the state directory scheme in the dispatcher module fails the rewrite guard (issue 878). A drift of the member paths in the backup module fails the same guard.

    The check landed with the streaming shape of the two units, so no gate run held the plaintext leak (issue 528).
17. The clean-fixture check holds no step of its own. It gates through the `Check flake` step alone. The check runs clean.sh of the media-servers group against a fixture tree in a dry run and a wet run. The script needs no store-forced adaptation, so the fixture runs the repository file itself, which the installed media-clean command copies verbatim.

    The fixture covers the probe surface of the ingestion pull:

    a. a dry run lists each candidate file once and logs it once

    b. the wet run deletes the stray files and keeps the videos, the sidecars, the thumbs, and the posters

    c. a season without a video and a folder without a video keep their files

    d. a missing season poster draws its warning

    It also holds the edges of the deduplication. A directory is never a removal candidate. The season number pads to two digits without grep and awk, also under a leading zero.

    A movie folder with a bracket group in its video name keeps its sidecar, its thumb, and its subtitle through the wet run. The family match of the bracket entry stays pinned. The check landed with the deduplication, so no gate run held the double listing (issue 397). The bracket edge landed with the exact comparison of the keep helper, so no gate run held the sidecar loss (issue 414).
18. `Check the bash scripts`: shfmt and shellcheck gate the four scripts of the media-servers group, the commit subject script of the forge, and its commit-msg hook. The shfmt check compares the formatted form of a script with the file. A drift fixture inside the check proves that the comparison fails on a misformatted input. The pass cannot silently stop the detection of drift.

    The shellcheck check runs at its default severity, and the invocation in lib/checks.nix is the pinned configuration. A script carries a directive for its own exception, as clean.sh does for SC2053.

    Three of the four media-servers scripts and the commit subject script run under `set -euo pipefail`. A failing command fails the run. The daily timer that runs the playlist generator reports the failure. The commit-msg hook holds no set line: pipefail is no POSIX option, and the shebang of the hook names /bin/sh.

    path_generator.sh holds no header, because `set -u` would break its two-argument call. The script reads its third argument unconditionally at the top. A call without that argument dies on the unbound variable.
19. `Check the lua formatting`: the stylua check gates the lua tree of neovim, which luacheck already lints. The settings live in .stylua.toml at the root, pinned to the conventions of the tree. The conventions are space indent, two wide, a line width of 120, and double quotes. A drift fixture inside the check proves that the comparison fails on a misformatted input.
20. `Check the python formatting`: the ruff-format check gates the same python files as item 11 with ruff format in check mode. The format pass and the lint pass come from one tool. The defaults of ruff format apply, and the flake lock pins the ruff release. A drift fixture inside the check proves that the check mode fails on a misformatted input.
21. `Type-check the python harnesses`: the basedpyright check gates the same corpus as item 11 and item 20. The checking level is standard, and the level and the python version live in lib/pyrightconfig.json, pinned, the pattern of lib/statix.toml. The dispatcher modules import each other by bare names. The config also names their import root. A run outside their directory resolves the imports from that root. The devShell and the nvim language server carry the same checker, so the editor and the gate use one tool (docs/cli.md). A finding shows in both.
22. `Check the yaml files`: yamllint and prettier gate the three workflows of the forge, the docs index, and the one deployed service config. The rules of yamllint live in lib/yamllint.yaml. The key check of its truthy rule is off, because the workflows name their event keys on and off. The rule reads the keys as booleans.

    The prettier check compares the formatted form of a file with the file. Its settings live in .prettierrc.yaml at the root. A drift fixture inside the check proves that the comparison fails on a misformatted input.

    The qmd index of a checkout stays outside the row, and the ruling on tool config files is open (issue 426).
23. `Check the workflow structure`: the actionlint check gates the three workflow files of the forge, the same files as item 22. The check validates their action and expression structure. The runner label lives in lib/actionlint.yaml, pinned, the pattern of lib/yamllint.yaml. The invocation in lib/checks.nix is the rest of the pinned configuration. The ignore flag passes the forgejo event context, which the github schema of actionlint does not know. The empty shellcheck and pyflakes values keep the row structural, so the shellcode of the run blocks stays outside it.
24. `Check the Caddyfile`: the caddy check gates the reverse proxy file with caddy fmt in compare form and with caddy validate. Caddy validate loads the file as a caddy config. The tool is the plugin build of flake.nix. The file names the cloudflare dns module, and stock caddy refuses the file at parse time. The deployed image caddybuilds/caddy-cloudflare carries the same module, and the plugin pin of the build mirrors it.

    Validate provisions the dns provider and checks the token shape alone, with no network. The check hands it a placeholder that the tree builds at runtime, because the secrets check flags every token-shaped literal. A drift fixture inside the check proves that the compare fails on a misformatted input.
25. `Gate the commit subject fixture`: the commit-subjects-fixture check builds one fixture repository per case. It seeds the case commits on a topic branch and runs the subject script over `main..HEAD`. The `main` in the range is a branch of the fixture repository, so the range holds only the case commits.

    One case per rule:

    a. a subject of seventy-three characters fails

    b. a subject of seventy-two characters passes

    c. a subject outside the pattern fails

    d. a subject with a trailing period fails

    Each failing case asserts the message of its rule, so a walk that lost its teeth cannot pass (issue 439). Three guard cases join them. A commit with no subject at the head of the range fails, and a range with no commit passes (issue 442).

    A commit with no subject on the base side of a range with several commits fails (issue 445). The base-side case seeds two commits, an empty subject on the base side and a valid subject at the head.

    The subject mode of the commit-time layer holds the same teeth. It holds one case per rule, with the message of its rule, and two guards. The merge word passes, because git writes the subject of a merge commit itself. A subject that only starts with the letters of Merge stays a normal subject (issue 657).

    The merge-word pass belongs to the subject mode alone. The range walk reads no merge commit through its `--no-merges` read, so the walk holds no pass. One range-mode guard case fails a one-parent commit whose subject starts with the word Merge.

    One end-to-end case runs the tracked hook itself. A fixture checkout points `core.hooksPath` at the tracked directory. The checkout rejects a wrong subject at commit time, with the message of the script. The catch-up merge form of the factory skill and a default merge subject pass through it.
26. `Find the dead python code`: the vulture check gates the same corpus as item 11 and item 20. Vulture reads the corpus in one pass, so it names a module-level function or class that no file reaches. The file-local ruff rules cannot see it.

    The minimum confidence of the invocation and the whitelist file lib/vulture-whitelist.py are the pinned configuration. Each entry of the whitelist names its reason in one line. The pass landed with the rename of one unused binding of the sweep lock, so no gate run held it (issue 434).

    Staticcheck covers the go module through its unused analysis (item 10). Deadnix covers the unused let bindings of the nix files (item 8). The ruling on the rows without a cross-file tool is open (issue 434). Those rows are the four scripts of the media servers, the nvim lua tree, and the nix modules and attributes outside a let binding.
27. The host-toplevels check holds no step of its own. It gates through the `Check flake` step alone, the pattern of item 17. The check forces the toplevel derivation of each NixOS host of the flake. The toplevel derivation is the value that a rebuild evaluates. The unit generation of the module system thus runs in the gate. The forcing reads each timer value twice: at the warnings of the systemd module and at the unit files.

    An import that points at no file fails the gate before the first rebuild of a host finds it. A failed assertion of a host fails the gate the same way. The flake check forces no toplevel of a host. The timer import of the backup set rode that hole onto main (issue 527). Only the first rebuild of `services` would have found it.

    The fixture proves the teeth, the drift fixture pattern of the format rows. The fixture module holds the defect shape: a let import behind a timer value. It fails the forcing on a target that throws. It passes on the clean target, the shared timer shape that the defect meant.

    The throwing target stands for the missing file of the defect. The error of a missing path of the flake source is not catchable in restricted eval. Such an import in a host kills the check evaluation itself, and the gate reddens the same way.

    The probe evaluates the standard module list of NixOS with the install dummy of the repository on top. It reads no machine-local file, and its outcome is deterministic.
28. `Sweep the tree for misspellings`: the typos check gates the flake source with the builtin dictionary and the dialect data of typos. The check runs under the locale en-us. A typo in the docs tree or in a comment thus fails the gate. The British spellings fail it through the ruling of issue 822, with no hand-grown dictionary of forbidden tokens (issue 859).

    The locale, the hidden posture, the exclude list, and the exceptions live in typos.toml at the root, pinned, the pattern of .stylua.toml. The tool searches the parents of each scanned file for typos.toml. One config file thus serves the gate and a hand run inside a checkout.

    The hidden posture sweeps the hidden tree that carries prose. That tree holds the workflows, the scripts, and the issue templates of .forgejo, and the command allowlist of .claude. The exclude list holds the files that carry no prose: the lock, the encrypted files, and the object store of a hand run.

    Each exception of the config names its cause in one line. Calibre is the ebook service of the Caddy hosts. ADN is the streaming service of the recyclarr configuration.

    The ignore regex passes the spans below:

    a. the quoted nvim ex command

    b. the NixOS option that upstream spells British

    c. the probe rows of the check itself

    d. the one quoted fixture of a deliberate misspelling in the identity test

    A misspelling outside quotes stays a finding.

    Two probe fixtures inside the check prove the teeth, the drift fixture pattern of the format rows. The hidden British row fails through the locale and the hidden posture. The misspelling fails through the builtin dictionary.
29. The dispatcher-citations check holds no step of its own. It gates through the `Check flake` step alone, the pattern of item 17. The check reads the dispatcher reference (modules/services/dispatcher/README.md) and each live citation surface outside it (issue 587). The inventory of the issue found two surfaces.

    The dispatcher code (modules/services/dispatcher/dispatcher.py) is the first surface. Its comment block cites one item of the Machine decisions list across a line end. Its prompt-builder docstring cites another item. The check file itself (lib/checks.nix) is the second surface, and its comments cite the history of the row by number.

    The check resolves each citation that names a numbered item of the lists of the reference. `rule N` names an item of the Dispatcher rules list. `machine decision N` names an item of the Machine decisions list. Each cited number must name an existing item. Each of the two lists must number its items from one, with no gap and no duplicate. A citation resolves against the source number, not against a rendered one.

    The sweep joins each wrapped line with the next one, because a citation can break at a line end of the reference. A blank line, an item start, and a heading end the join.

    A surface joins under its own grammar. A blank line ends the join. A comment line joins the comment line above it, with its marker stripped. A citation that wraps inside one comment block still resolves. A change between comment and plain text ends the join. The join cannot mint a citation that spans a comment boundary.

    The sweep is case-insensitive, because a citation at a sentence head carries a capital. The manual sweep of the review of pull request #574 missed the capitalized citation (issue 575). The row catches the citation that a removal or a renumbering strands past the end of its list.

    Three drift fixtures inside the check prove the teeth. A copy of the reference loses every item of the Machine decisions list from 29 up. The copy strands the citations of item 29.

    A copy of the dispatcher code holds a wrapped citation that names a number past the end of the list. It strands the citation of the comment block. A third copy does the same for the plain-text scan through its docstring citation. The check fails on each copy.

    An insertion above a citation can shift it onto another item inside the range of its list. The citation still names the wrong item, and that class stays with review. A citation on a file that the surface list of the row does not name stays with review too. The sweep of the whole tree stays out, because the citation words also match the prose of the append-only records. That trade has no ruling (issues 577 and 587).
30. The leg-units check holds no step of its own. It gates through the `Check flake` step alone, the pattern of item 17. The check binds the two sides of the unit contract of the sandbox tier (issue 607). The tier module authors the leg template pairs and the polkit delegation, one pair per dispatcher instance of `lib/dispatcher-instances.nix`. The dispatcher starts and stops their instances on the system manager. The two sides live in different languages, so no import binds the shape.

    The check reads the evaluated unit files and the evaluated polkit rules of the `services` host. When a guard clause is missing, the check fails. A drift of the tier side thus reddens the gate before a rebuild ships it.

    The guards name the user, the forking service with the cgroup exit type, and the deny entry. They also name one address prefix of each allow entry. The transient-unit property path of `systemd-run` parses address prefixes only. A symbolic token of the unit-file grammar is valid in a unit file. Such a token killed the first tier spawn of 2026-11-21 on the token `localhost`, before its unit existed.

    The guards also name the read-only agenix token bind under `/run/user`. The plan token of a leg is an agenix symlink, and the plans bind carries the symlink alone. `ProtectHome=tmpfs` hides its target, so a tier without the bind kills the plan check of every spawn inside the unit. That kill was the `GENERAL_ERROR` of the first tier run after the rebuild of 2026-11-21.

    The guards also name the read-only known-hosts pin of the forge transport (issue 805). `DISPATCHER_KNOWN_HOSTS` names the pin in the evaluated environment of the dispatcher units, expanded from `%h`. The pin must equal one read-only bind of the leg unit and one `home.file` entry of the home of dev. `ProtectHome=tmpfs` hides every home path that no bind names. `StrictHostKeyChecking=yes` ends every fetch of a leg whose unit carries no pin. A change of either side thus reddens the gate.

    The guards also name the read-only bind of the dispatcher state directory (issue 1069). `DISPATCHER_STATE_DIR` names the directory in the evaluated environment of the poll unit of the instance, expanded from `%h`. The read-only set of the leg unit must name that directory and no other path of the state home. No writable set names a path of the state home. The wake label rule of the tea wrapper reads `inflight.json` there, and it denies the write of every leg when the read fails.

    The guards also name the request executor of the spawn and the append output paths of the spawn streams. The guards also name the start sitter of issue 893. The first `ExecStartPre` line must background one bounded sleep before the mount lines. The empty-cgroup handling of systemd 262 fires the stop path inside the control handoff of a unit with the cgroup exit type. A start job then answers done over a unit that ran nothing.

    The guards also name the overlay mounts of issue 827. They name the capability bound and the `@mount` filter entry that the privileged mount lines need. They name the `ExecStartPre` line that mounts the copy-on-write layer over the project root. The upperdir of that layer sits in the layer tree of its own root, beside the cache carve-out. They name the bind that rebinds the leg state over the overlay. The shared state of the dispatcher and the leg stays writable through the view.

    The layer bind of issue 866 guards the layer tree beside the carve-out. Each writable directive must name the per-leg layer directory. Each entry that names the layer tree must end at the token `%i`. The caches of the carve-out stay shared between the legs. A bind of the whole tree hands every leg the layer of every other leg.

    The cache bound of issue 867 guards the carve-out itself: the whole-tree bind carried every cache of every leg into every unit. Each writable set must name each cache of the enumeration and no path outside it, and the guard reads each writable directive alone (issue 938). The read-only set names the model cache of qmd, which the query tools of a leg read and no tool writes.

    Both units of a pair must carry one finite `MemoryHigh` bound and one finite `MemoryMax` bound each (issue 672). The units run on the system manager, and the user-slice cap of the spawn-storm layers bounds no leg.

    The agent unit must carry the deny entry with no allow entry. Both access lists default to empty, and the agent answers no network address. The agent unit must also bind the leg state through a `BindPaths` line that names `/.claude-legs/`. `ProtectHome=tmpfs` hides the leg-state tree, and the agent socket of the leg lives in that tree.

    The rules guards name the action, the subject, the unit lookup, and the template name regex. They also name the verb lookup, with the start-and-stop-only gate. SetUnitProperties rides the same polkit action with the verb set-property. A grant without the verb gate would let a dev process rewrite the bounds of a running leg.

    The check runs every fixture of the pairGate block of `lib/checks.nix` over every generated pair. When the tier drops a pair of the list, the attribute lookup of the unit files fails the evaluation. The fixtures hold these defect shapes:

    a. a symbolic allow token

    b. a tokenless bind

    c. a rules file without the verb gate

    d. a rules file that names every unit

    e. a leg unit without its `MemoryMax` bound

    f. a leg unit with `MemoryMax` at infinity (the live state of the incident of issue 672)

    g. a leg unit whose overlay mounts are gone

    h. a leg unit whose layer tree sits back in the cache carve-out (issue 866)

    i. a leg unit that binds the whole layer tree instead of the layer of its own leg (issue 866)

    j. a leg unit that binds the whole cache tree again (issue 867)

    k. a leg unit without one named cache of the carve-out (issue 867)

    l. a leg unit that binds no model cache of qmd (issue 867)

    m. a leg unit that drops one named cache from `ReadWritePaths` alone (issue 938)

    n. a leg unit that binds no known-hosts pin (issue 805)

    o. a leg unit that carries the Service-section X- lines back after the bisection of issue 886

    p. a leg unit without its start sitter (issue 893)

    q. a leg unit that binds no dispatcher state directory (issue 1069)

    r. a leg unit that binds the whole state home (issue 1069)
31. The dispatcher-sources check holds no step of its own. It gates through the `Check flake` step alone, the pattern of item 17. The check binds the dispatcher package to its copy block (issue 811, the reviewer finding of pull request 810).

    The package ships through one runCommand that copies each python module of `modules/services/dispatcher/` by name into its store path. The file list of that block is maintained by hand. A module that lacks its cp line thus reaches no store path. The other checks read the source tree, and the deployed units alone break, at import time, on the host that rebuilds.

    The check reads the deployed command of the dispatcher-poll unit of the first entry of the instance list. That read is the evaluated-tree read of item 30. The command names dispatcher.py inside the built path.

    The expected file set is the import closure of dispatcher.py over the source directory. The comparison is set equality in both directions, so the store path of the program holds the program alone. A missing cp line reddens the gate as a file that the store path misses. A cp line for a module outside the closure reddens it as a stranger.

    The harness files of the directory stay outside the closure by construction, because no module of the program imports them. The check thus carries no exclusion list that a new harness file could strand. The harness files are dispatcher-test.py, sandbox-probe.py, and leg-run.py. leg-run.py ships through its own store path of the sandbox tier.

    Three fixtures inside the check prove the teeth, the drift fixture pattern of the format rows. The listing of the built path minus one file yields the missing finding. The listing plus one stranger yields the stranger finding. A fixture tree of three files closes over the two files that its imports reach.

    The walk reads no syntax tree, so an import line inside a docstring counts as an import. That over-approximation can only add a file, which reddens the gate as a missing file.
32. The dispatcher-instances check holds no step of its own. It gates through the `Check flake` step alone, the pattern of item 17. The check holds the shape of the dispatcher instance list (issue 765). The list of `lib/dispatcher-instances.nix` is the one source of the instances. Each consumer folds it into attribute sets, so two entries that share a unit-name suffix or a projectDir collapse into one silently. The prose rules of the comment block of the list gated nothing.

    The check reads the list through the same import that the consumers read. It renders the list to JSON at definition time and validates it at build time. The gate thus holds no second copy of the shape.

    When two entries share one name, one projectDir, one repository, or one port, the check fails. When an entry carries the legacy field that the migration of issue 762 removed, it fails. When a projectDir holds a character outside letters, digits, and underscore, it fails. That charset serves the polkit grant of the tier and the project segment that dispatcher.py computes. Each finding names the entries and the rule.

    The port axis sits in this row, because the port-claims check of item 14 reads the evaluated container and service ports alone. The dispatcher receiver binds the podman bridge behind an interface-scoped rule.

    Six fixtures inside the check prove the teeth, the drift fixture pattern of the format rows. One fixture per rule is built from the first entry of the list. A rule of two entries gets a second entry beside the first. Each fixture asserts its finding.

    The check landed with the gate, so no gate run held a malformed entry.
33. The wezterm-lua check holds no step of its own. It gates through the `Check flake` step alone, the pattern of item 17. The check parses the evaluated lua of the wezterm config (issue 942).

    The lua of the module rides inside a nix indented string. The file holds nix-escaped bytes where the evaluated lua reads other bytes. Every other row reads the raw file, for two reasons. The copy test of the project tool pins substrings of the nix source. The luacheck row of item 12 and the stylua row of item 19 cover the lua tree of the editor alone.

    A syntax error inside the embedded lua can leave every pinned substring unchanged. Such an error passed every automated check of the repository. It surfaced only in the live GUI at reload. Pull request #941 disclosed the gap under its risk section.

    The check reads the evaluated `extraConfig` of the wezterm module from the darwin configuration. The darwin host loads the gui module set on every machine. Each NixOS host and each standalone home loads it behind the machine-local read of `lib/read-local.nix`. The darwin tree is therefore the deterministic source. The evaluation step of item 4 reads the same configuration on every pull request.

    The materialized copy of the string carries the bytes that the GUI reads. The probe is the luajit `loadfile` call. It compiles the chunk and runs nothing, so the row gates the parse alone. The probe is not the parser that the GUI runs. The GUI process of wezterm embeds Lua 5.4, and luajit holds the 5.1 dialect. A byte scan of the binary of the wezterm package of nixpkgs names that fact.

    The grammar of the config sits in the core that the two dialects share. A construct of the 5.4 dialect that luajit rejects reddens the gate in the fail-safe direction. The gate refuses a config that the GUI would run.

    A drift fixture inside the check proves the teeth, the pattern of the format rows. The fixture rewrites a copy of the materialized lua. It removes one closing bracket of the long string separator of the pane script of the new-tab key. That bracket is the last long-string closer of the file. The broken copy therefore ends inside an unfinished long string, and it fails the probe. The break changes no pinned substring of the copy test.
34. The readiness-parsers check holds no step of its own. It gates through the `Check flake` step alone, the pattern of item 17. The check binds the two parsers of the Readiness lines (issue 1016). The wrapper holds a copy of the parser of the readiness gate of the dispatcher, because the store ships each file apart, so no import binds the two.

    The copy is a functional twin under the drift-free prose standard, and a twin takes a gate check. The check loads the parser of the gate and the copy of the wrapper, and it reads one fixture set through each. Both parsers must give the report that the gate rules expect on every fixture, so the row proves that the two parsers agree and that neither parser drifted from the rules of the gate.

    The fixture set holds one body per rule of the parser:

    a. a ready body

    b. a seeded section

    c. a seeded word as the whole answer of one class

    d. an empty line in front of a filled line

    e. an answer that states its own lack

    f. a not-applicable that names no answerer

    g. a body with no Readiness lines

    h. a seeded line above an answered line of its class

    i. a line in lower case with a space before the colon

    j. an answer that holds the words no answer inside longer prose

    A drift fixture inside the check proves the teeth, the pattern of the format rows. A mutated copy of the wrapper parser that lost the seeded-word rule must fail the comparison.

35. The campaign check holds no step of its own. It gates through the `Check flake` step alone, the pattern of item 17. The check gates the campaign store (issue 1006). A campaign branch holds campaign.json at its root beside its generated view campaign.mmd. The check validates the file, and it fails when the committed view disagrees with the data.

    The check runs on whatever branch runs the gate. The default branch holds no campaign file. The row then runs its own fixture pair, and the row keeps its teeth on every branch. The built project binary answers both verbs, so the row gates the code that ships, not a second implementation.

    Three drift fixtures inside the check prove the teeth, the drift fixture pattern of the format rows:

    a. a cycle must fail the validate verb

    b. a dangling edge must fail it

    c. a view with one changed label must fail the comparison

## Scheduled Reports

The reports job runs on the daily schedule and on a manual dispatch of the workflow, and never on a pull request. Each report check is noisy or expensive, so it never fails the gate; it becomes a gate when it proves stable (issue #350, decision D8). A report names a finding, and a finding that a pass confirms becomes a tracker issue.

1. `Report Go vulnerabilities`: govulncheck reads the vulnerability database over the network, so it runs outside a derivation, through the govulncheck package of the flake. New vulnerabilities arrive out of band, and that noise keeps it off the gate.
2. `Report the age of the flake inputs`: names each input of the lock with its lock date and its age in days, oldest first, so an input whose update stopped stays visible. The report never fails the run, because an age is a signal, not a failure.
3. `Scan the pinned container images for CVEs`: trivy scans each image that carries a digest or a version tag, and the scan never fails the run, because the findings arrive out of band and the database comes over the network. The pinned-images check derives the scan set from the image lines of the container tree, so one definition of pinned serves the scan, and the pinning work itself rides item C3 of issue #350.
4. `Report duplicate sentences of the documentation tree`: the doc-duplicates check names each sentence of twelve words or more that two files of the tree hold word for word, because one fact lives in one home (the `drift-free-prose` skill). The report never fails the run: a repetition needs a reader to judge whether an exception applies, and docs/decisions.md stays exempt, because its register text moves by record. The index is append-only, and an overturned entry leaves the rejected list when its supersession record lands (docs/adr/overturned-entry-leaves-rejected-list.md).
5. `Report the performance baseline`: the standing regression report of the audit. The protocol fixes the host, the commands, and the repetition: the runner of this repository on the host `services` runs each command of the baseline file three times and prints the median beside the recorded baseline. The baseline file `.forgejo/perf-baseline.json` is the one home of the numbers; it names its host, its date, and its method. A fresh baseline is taken by hand, on the same host, and committed. The report never fails the run: a reader judges the drift against the method error that the baseline names.
6. `Report the shape of the code surfaces`: the code-shape check names, for each of the five code surfaces, the five largest files with their line counts, the net line delta against the committed state, and the one-caller candidates of the earn test (docs/design.md, Necessity Test 2, issue 713). A candidate holds exactly one reference outside its own definition: python counts references in its syntax tree, and go, nix, shell, and lua count identifier occurrences with each definition subtracted, so the counts are approximations that a reader judges, and the shell surface holds no module system. The state file `.forgejo/code-shape-state.json` holds the numbers of the previous report output, the pattern of `.forgejo/perf-baseline.json`: the delta names the growth since that state, a refresh builds the state output with `nix build .#checks.x86_64-linux.code-shape^state --no-link --print-out-paths` and copies the answer over the file, and a person commits the refresh. The report never fails the run and reads no network, because a candidate needs a reader to judge whether a second consumer is planned (issue 713).
7. `Report the drift between the permission rules and the command inventory`: the permission-drift check names each Bash rule of the project layer and of the user layer that no row of the command inventory names, and each row that names no live Bash rule of the layer that it cites, so the naming law of the inventory gains a standing signal beside review (docs/agent-context.md, Run and Change the Rules). The report reads the two settings files, `.claude/settings.json` and `modules/programs/cli/claude.nix`, and the table of the inventory, and a row names a rule when the row cites the layer of the rule, and the head of the rule, the text before its first wildcard, and the head of one form of the row, the text before its first placeholder, are equal, or one holds the other as a prefix. The Read and Edit rule forms stay outside, because their naming lives in the prose and in the Read Rule Matrix, and the hook layer stays outside, because the report covers the Bash rules of the settings files. The report never fails the run and reads no network, because a finding needs a reader to judge whether the row, the rule, or the match must move (issue 715). Two drift fixtures inside the check prove both directions, the fixture pattern of the format rows: a settings copy that holds a rule that no row names yields its finding, and an inventory copy that holds a row that cites a layer for a form that no rule matches yields its finding.

## Commit Subject Check

One script holds the subject walk (.forgejo/scripts/check-commit-subjects.sh). The script takes one commit range, or one subject behind the argument `--subject`. The range walk reads each new subject from the base to the head commit. A range with no commit passes. A commit with no subject fails the pattern check, at the head of the range and on the base side of a range with several commits. The walk proves the range readable before it reads, and it reads the subjects through process substitution: command substitution strips each trailing newline of the captured text, so the last-listed subject would lose an empty line, and a commit with no subject there would pass (issue 445). It fails on a subject over seventy-two characters, on a subject outside the Conventional Commits pattern, and on a trailing period. The subject mode applies the same three rules to one subject, and it alone holds the merge-word pass: a subject that starts with the word Merge passes, because git writes the subject of a merge commit itself and the commit-time walk reads every commit. The range walk reads no merge commit through its `--no-merges` read, so it holds no pass, and it rejects the subject of a plain commit that starts with the word Merge (issue 657). Three layers call the same file, so no second walk can drift (docs/agent-context.md, Trust criteria item 5). The forge layer: the subjects job calls the script with the base sha and the head sha of the pull request (check-commit-subjects.yaml). The local layer: the worker gate of a leg calls the script with `origin/main..HEAD` before the push (AGENTS.md, TOOLS). A fetch of the clone moves `origin/main` to the state of the forge. The local `main` can sit behind that state, so the range of the gate names the fetched ref. The commit-time layer: the repository tracks a commit-msg hook (.forgejo/hooks/commit-msg) that reads the first line of the message file and calls the script in its subject mode, and the wiring of the checkout points `core.hooksPath` at the tracked directory (docs/project.md). A clone that no project directory holds takes the entry by hand (docs/runbook.md). The hook sees the message file before git strips the comment lines, and the first line is the subject. A wrong subject fails at the moment of the commit, before a push and before a pull request exists, in a harness session and at a terminal. The user-layer deny of the bypassed commit hooks keeps an agent session from skipping the hook (modules/programs/cli/claude.nix). A wrong subject caught before the push is cheap to fix: the leg rewords the local commit, and no park follows. A wrong subject in a pushed commit stays wrong, because the rules of this repository forbid a force push.

## Input Update

1. A schedule runs at midnight on the first and the fifteenth day of each month, and a manual dispatch starts it too.
2. After `nix flake update`, the gate runs again, then the Darwin derivation and the two home derivations are evaluated, because the flake check skips them.
3. Toplevels of `media` and `services` are built, so a broken update never commits. Its desktop build is skipped, because it would compile a kernel without the CachyOS binary cache.
4. With a diff, the bot commits `chore: update flake inputs` and pushes main through a credential helper. The push authenticates as genixis-bot, through the Actions secret GENIXIS_BOT_TOKEN. The owner creates the genixis-bot login on the forge and adds the secret. The secret holds a genixis-bot token with write scope on this repository and read scope on the user, which the identity read needs. The automatic job token cannot carry the push: it authenticates as the internal forgejo-actions account, which holds no database row. The branch protection faults while it loads that account, with the push whitelist on or off, and the forge answers an internal error (issue #474). The push whitelist of main names genixis-bot, so the push passes protection and lands without a pull request. The unprotected file patterns of main no longer decide the landing. The commit carries the login and the email of the genixis-bot account. The step reads both from the forge API through the token, so the workflow holds no copy of the identity. The step fails when the API answer holds no login or no email, so an incomplete account stops the run before the commit. The read fails the run on an error answer too, and the step prints the status and the body of the answer, so a wrong secret or a missing token scope names its cause in the log. The step stages flake.lock alone, so the update stays a lock-only commit. The push is plain, never a force push: a main that moved during the run rejects it, the run fails, and the next run retries. Each workflow reaches only the origin, and none names the mirror.

The gate and the update workflow name each user and the Darwin configuration in their evaluation steps. The update workflow names each host that it builds in its build step. When you add a user or a Darwin configuration, add it to both evaluation steps. When you add a host, add it to the build step of the update workflow.

## Protection Rule of main

The protection rule of `main` is forge state, so the repository holds no copy of it. This section records the rule that the owner sets (issue 1051). The agent login holds no admin right, so the owner sets each item by hand.

1. Required approvals: 1. The approvals whitelist names `jracon` only.
2. The merge whitelist names `jracon`.
3. The push whitelist names `genixis-bot`, for the input update (section Input Update, item 4).
4. Dismiss stale approvals, and block on rejected reviews.
5. No protected file pattern matches `flake.lock`.

A direct push of a whitelisted login passes before any approval check in Forgejo v17 (`routers/private/hook_pre_receive.go`, branch `v17.0/forgejo` on codeberg.org). The input update keeps its landing for that reason. docs/secrets.md, section Forge Logins, lists each login that the rule names.

## Templates

1. Issue template asks for the summary, the problem, the goal, the scope, the test steps, the size, the alternatives, the acceptance criteria, and the relations (.forgejo/ISSUE_TEMPLATE/issue.md).
2. Pull request template asks for the summary, then the owner brief: what changed, what the change removes, why, the alternatives rejected, where the risk sits, the machine decisions, the spine files, the test evidence, and the issues (.forgejo/PULL_REQUEST_TEMPLATE.md). Its template keeps the attribution line on a pull request that an agent wrote (docs/adr/attribution-lines.md).
3. Templates are read from the default branch, so a new template starts to work only after its pull request merges.

## Gate Rules

1. Local gate and forge gate hold the same trunk rules, and the forge answers last (two enforcement layers, docs/agent-context.md).
2. One flake check carries the go tests, so a pull request that cannot run the tests locally still gets the authoritative run from the runner (docs/runbook.md holds the environment note).
3. Harnesses of the hook and the dispatcher run in CI on every pull request, so a leg without a python3 of its own still covers them. A leg can lack python3, and the lack is intermittent (issue 225). Probe `python3 --version` before you leave a harness run to CI.
4. A change to a gate carries its tests and its documents in the same commit.
5. Every pull request of the loop carries a brief: what changed, why, which alternatives were rejected, and where the risk sits. A reviewer challenges the brief, and its risk statements rank the attention of the owner.

## Purpose of the Gate

Purpose of the topic: every pull request passes one gate before the owner sees it, and the locked inputs of main never break a build. Gate rules above state the criteria.

## Use the Gate and the Templates

Read a red gate: the dispatcher turns it into a nudge leg on the branch (docs/services.md).

Change the gate: edit the workflow, and the pull request that carries it runs the changed workflow itself.

Write an entity: start from the template of the forge. Pull request body follows the template sections; the owner brief of the factory skill fills them. The `forgejo` skill states the form of each body and each comment: its section The form of forge content.
