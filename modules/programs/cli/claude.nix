{
  config,
  lib,
  pkgs,
  ...
}:

let
  # merged into ~/.claude/settings.json on each switch: routine read-only commands and local git writes
  # that every project needs, the bare qmd index commands of a fresh checkout, the compile probe, the
  # soft reset repair of the loop legs, the tier env probe of the loop legs, actions that no agent may
  # take, and the forge hook; projects add their own build, push and forge rules
  permissions = pkgs.writeText "claude-permissions.json" (
    builtins.toJSON {
      allow = [
        "Bash(ast-grep run *)"
        "Bash(fd *)"
        "Bash(fd)"
        "Bash(gh issue list*)"
        "Bash(gh issue view *)"
        "Bash(gh pr checks *)"
        "Bash(gh pr diff *)"
        "Bash(gh pr list*)"
        "Bash(gh pr view *)"
        "Bash(git add *)"
        "Bash(git branch --list*)"
        "Bash(git branch --show-current)"
        "Bash(git check-ignore *)"
        "Bash(git commit *)"
        "Bash(git config --get*)"
        "Bash(git config branch.*.projectBase)"
        "Bash(git diff*)"
        "Bash(git fetch*)"
        "Bash(git log*)"
        "Bash(git ls-files*)"
        "Bash(git ls-remote*)"
        "Bash(git ls-tree*)"
        "Bash(git merge --no-ff *)"
        "Bash(git merge-base *)"
        "Bash(git mv *)"
        "Bash(git pull --ff-only*)"
        "Bash(git remote -v)"
        "Bash(git reset --soft *)"
        "Bash(git rev-list *)"
        "Bash(git rev-parse *)"
        "Bash(git show*)"
        "Bash(git status*)"
        "Bash(git switch *)"
        "Bash(git worktree list)"
        "Bash(hostname)"

        # the session verbs of hunk, for the review of a live diff session; the destructive
        # verbs (comment rm, comment clear, daemon restart, feedback) and the TUI verbs (diff,
        # show) hold no rule, so each call of them stops at a prompt (issue 510)
        "Bash(hunk session comment add*)"
        "Bash(hunk session comment apply*)"
        "Bash(hunk session comment list*)"
        "Bash(hunk session context*)"
        "Bash(hunk session get*)"
        "Bash(hunk session highlight add*)"
        "Bash(hunk session highlight clear*)"
        "Bash(hunk session list*)"
        "Bash(hunk session navigate*)"
        "Bash(hunk session reload*)"
        "Bash(hunk session review*)"
        "Bash(jq *)"
        "Bash(mkdocs serve*)"
        # the env probe of the tier: the rule names one variable (issue 803).
        # The tier sets that variable to a cache path, so the rule reads no
        # token, and the bound of issue 509 holds. A project layer holds the
        # rule for each other variable.
        "Bash(printenv CARGO_HOME)"
        "Bash(project add *)"
        # the campaign verbs of the planner legs (issue 1006, stage 3): the
        # write verbs append to the campaign file alone, every write leaves a
        # valid artifact, and the caller commits the change, so no verb
        # discards content. The rules sit in this layer because each
        # dispatcher instance serves the campaign branches of its own
        # repository (lib/dispatcher-instances.nix), and the spawn of a leg
        # copies this layer into its config.
        "Bash(project campaign add-edge *)"
        "Bash(project campaign add-node *)"
        "Bash(project campaign view*)"
        "Bash(project clean*)"
        "Bash(project close*)"
        "Bash(project spawn *)"
        "Bash(python3 -m py_compile *)"
        "Bash(qmd --help)"
        "Bash(qmd collection list)"
        "Bash(qmd doctor)"
        "Bash(qmd embed)"
        "Bash(qmd get *)"
        "Bash(qmd multi-get *)"
        "Bash(qmd query *)"
        "Bash(qmd search *)"
        "Bash(qmd status)"
        # qmd trust approves the checked-in config of the current tree, and an approved config can run
        # code and read paths outside the project; a rule for the bare form covers each tree of every
        # project, so the approval stays with the owner of the host and each call stops at a prompt (issue 540)
        "Bash(qmd trust list)"
        "Bash(qmd update)"
        "Bash(qmd vsearch *)"
        "Bash(rg *)"
        "Bash(semble find-related *)"
        "Bash(semble search *)"
        "Bash(tea comments list*)"
        "Bash(tea comments ls*)"
        "Bash(tea issues create --repo jracon/genixis --description-file .scratch/*)"
        "Bash(tea issues list*)"
        "Bash(tea pulls list*)"
        "Bash(uname *)"
        "Bash(which *)"
        "Bash(zat *)"

        # the machine context of a session: the settings file that governs the session; the
        # settings file itself carries no secret, the token stays in apiKeyHelper. The skills
        # home reads through the working-directory entry below, not through a grant: the probes
        # of 2026-11-20 saw an exact-file grant serve a file-tool read and a glob grant not
        # serve it, so the entry carries the skills (issue 585). The store also reads through
        # the entry list alone: the entry serves every read of the tree, the one-slash Read
        # form serves no read in any layer, and the Read Rule Matrix of docs/agent-context.md
        # bound both claims, so the store grant left the tree (issue 598)
        "Read(~/.claude/settings.json)"
      ];
      deny = [
        # these flags make an allowed search tool run other programs or write files; --exec* also
        # covers fd --exec-batch, and --custom-languages allow|trust loads native libraries
        "Bash(ast-grep * --custom-languages*)"
        "Bash(ast-grep * --interactive*)"
        "Bash(ast-grep * --update-all*)"
        "Bash(ast-grep * -i*)"
        "Bash(ast-grep * -U*)"
        "Bash(fd * --exec*)"
        "Bash(fd * -X *)"
        "Bash(fd * -x *)"
        "Bash(fd --exec*)"
        "Bash(fd -X *)"
        "Bash(fd -x *)"
        "Bash(rg * --pre*)"
        "Bash(rg --pre*)"

        # these run any code; with --impure, an expression also reads any file and uses the network
        "Bash(direnv exec *)"
        "Bash(nix eval *--apply*)"
        "Bash(nix eval *--expr*)"
        "Bash(nix repl*)"

        "Bash(gh pr merge*)"
        "Bash(git -C *)"
        "Bash(git commit * --no-veri*)"
        "Bash(git commit * -n *)"
        "Bash(git commit * -n)"
        "Bash(git commit --no-veri*)"
        "Bash(git commit -n *)"
        "Bash(git push * --force*)"
        "Bash(git push * --m*)"
        "Bash(git push * --no-veri*)"
        "Bash(git push * -f*)"
        "Bash(git push --force*)"
        "Bash(git push --m*)"
        "Bash(git push --no-veri*)"
        "Bash(git push -f*)"
        # these flags change what an allowed git command does (issues 807, 870,
        # and 873). --hard behind the soft reset prefix runs a hard reset,
        # because git reads the reset type from the last mode flag of the line.
        # --discard-changes behind the switch prefix throws the local changes
        # away, and its aliases -f and --force reach the same mode. -C and
        # --force-create reset an existing branch to its start point. --orphan
        # removes the tracked files of the worktree. -f behind git mv replaces
        # the target file. --output behind git diff writes a file. --extcmd and
        # -x behind git difftool run a named command. --no-verify behind the
        # commit and push prefixes skips the hooks, and --mirror behind the push
        # prefix force-updates and deletes remote refs. Git resolves each unique
        # prefix of a long option on its parse-options commands. Probes ran the
        # hard reset through --h, the mirror through --m, and the verify skip
        # through --no-veri. Each long-flag rule starts at the shortest prefix
        # that git resolves. The prefixes are --h, --di, --force, --or, --f
        # of git mv, --no-veri of git commit and git push, and --m of git push
        # (issues 871 and 873).
        # Each shorter spelling stays ambiguous, so git rejects it.
        # The force rule of git push names the full word, because the lease and
        # includes variants keep each shorter spelling ambiguous. The diff and
        # difftool parsers resolve no abbreviation, so their rules name the full
        # flag. The rules match the command text, so a deny can also stop an
        # argument that carries the guarded prefix. A bundled short flag such as
        # -qf escapes the token shape: docs/agent-context.md records the
        # accepted residue with its review trigger (issue 881).
        # The end-anchored rule of -n closes the final position of git commit
        # (issue 976). The rule text stops at the flag token, so the rule denies
        # each command text that ends with the flag. A bundle such as -aqn does
        # not end with the token, so the rule closes no bundle.
        "Bash(git diff * --output*)"
        "Bash(git diff --output*)"
        "Bash(git difftool * --extcmd*)"
        "Bash(git difftool * -x*)"
        "Bash(git difftool --extcmd*)"
        "Bash(git difftool -x*)"
        "Bash(git mv * --f*)"
        "Bash(git mv * -f*)"
        "Bash(git mv --f*)"
        "Bash(git mv -f*)"
        "Bash(git reset --soft * --h*)"
        "Bash(git reset --soft --h*)"
        "Bash(git switch * --di*)"
        "Bash(git switch * --force*)"
        "Bash(git switch * --or*)"
        "Bash(git switch * -C*)"
        "Bash(git switch * -f*)"
        "Bash(git switch --di*)"
        "Bash(git switch --force*)"
        "Bash(git switch --or*)"
        "Bash(git switch -C*)"
        "Bash(git switch -f*)"
        "Bash(project discard*)"
        # the hook denies the comment delete, and a crashed or timed-out hook gives no
        # answer, so the permission rules decide. A project allow that covers one alias
        # then runs the delete. These rules back the hook deny, one rule per form, so the
        # deny stays in force under no answer (issue 1015, Trust criterion 13e)
        "Bash(tea c delete*)"
        "Bash(tea c rm*)"
        "Bash(tea comment delete*)"
        "Bash(tea comment rm*)"
        "Bash(tea comments delete*)"
        "Bash(tea comments rm*)"
        "Edit(**/.env)"
        "Read(**/.env)"

        # the ruled bound of issue 614, owner words of 2026-11-27: a background session in
        # auto mode served a Write under the skills home with no prompt (issue 604), and the
        # home is flake-built instruction text that persists across sessions and hosts, so the
        # file tools write nowhere under it. Only the Edit entry holds the bound. The rule
        # check matches each file-tool call against the Edit rules alone, so the Write entry
        # matched no call. The harness printed the never-matches warning of the Write entry
        # at each headless start, so the entry left the list (issue 794). Reads stay open
        # through the working-directory entry of issue 585. The probe of 2026-12-02 stopped
        # the Write tool in each path form and the exact-allowed rm shape, and a redirect
        # write stays unprobed
        "Edit(~/.claude/skills/**)"
      ];

      # the store tree and the skills home are also allowed working directories. The
      # outside-directory read block of Claude Code stops a recognized file-reading command that
      # names a path outside the working directories, before any allow rule, and no rule shape
      # lifts the block. An entry of a repository settings file does not count for the block, so
      # the user layer carries each entry, for the named tree alone (issue 437). The store holds
      # what this flake installs and no secret of the user, the deny rules still close the exec
      # flags of rg and fd over it, and the store needs no Read grant: the entry serves every
      # read of the tree, and the Read Rule Matrix of docs/agent-context.md shows the one-slash
      # form dead in every layer, so the grant left the tree (issue 598). The skills home entry
      # is the ruled route of issue 585: the home is flake-built and holds instruction text
      # only, the glob Read grant did not serve the file tool in the build of 2026-11-20, and
      # the entry did, so each session reads the reference text of a skill with no prompt.
      additionalDirectories = [
        "/nix/store"
        "${config.home.homeDirectory}/.claude/skills"
      ];

      # the hook answers allow, deny, or ask for tea, gh, git push, and git commit commands, by the
      # working repository; the policy itself lives in the tea wrapper, and the hook command passes the
      # store path of the wrapper as its first argument, because the store holds the two files apart
      hooks.PreToolUse = [
        {
          hooks = [
            {
              command = "${lib.getExe pkgs.python3} ${./claude/forge-hook.py} ${./claude/tea-wrapper.py}";
              type = "command";
            }
          ];
          matcher = "Bash";
        }
      ];
    }
  );

  tools = lib.mapAttrsToList (
    name: tool: "- `${name}`: ${tool.description}"
  ) config.genixis.claude.tools;

  # the JSON body of one plan file: the env object with the endpoint and the
  # three model slots, plus the token file of the one form that the plan
  # names. Each plan names exactly one of the two forms, and the writer
  # asserts that at build time: the loader of the project tool refuses a plan
  # that names neither form or both (issue 995)
  planJSON =
    name: plan:
    assert lib.assertMsg (
      (plan.tokenFile != null) != (plan.oauthTokenFile != null)
    ) "the plan ${name} must name exactly one of tokenFile and oauthTokenFile";
    builtins.toJSON (
      {
        env = {
          ANTHROPIC_BASE_URL = plan.baseUrl;
          ANTHROPIC_DEFAULT_HAIKU_MODEL = plan.models.haiku;
          ANTHROPIC_DEFAULT_OPUS_MODEL = plan.models.opus;
          ANTHROPIC_DEFAULT_SONNET_MODEL = plan.models.sonnet;
        }
        // plan.extraEnv;
      }
      // (lib.optionalAttrs (plan.tokenFile != null) { inherit (plan) tokenFile; })
      // (lib.optionalAttrs (plan.oauthTokenFile != null) { inherit (plan) oauthTokenFile; })
    );
in
{
  config = {
    # the token of a plan is an agenix secret of the user, decrypted with the ~/.ssh/genixis_user key of that
    # user (see ssh.nix); a secret that agenix can't decrypt fails every secret of the user, so a plan is on
    # for every user exactly when its encrypted token is committed (`agenix -e` creates the file). The zai
    # token holds an API key, the claude token an OAuth setup token of the claude.ai subscription
    # (issue 995)
    age.secrets =
      (lib.optionalAttrs (builtins.pathExists ./claude/zai_token.age) {
        zai_token = {
          file = ./claude/zai_token.age;
          path = "${config.xdg.configHome}/project/plans/zai.token";
        };
      })
      // (lib.optionalAttrs (builtins.pathExists ./claude/claude_oauth.age) {
        claude_oauth = {
          file = ./claude/claude_oauth.age;
          path = "${config.xdg.configHome}/project/plans/claude.oauth";
        };
      });

    genixis.claude.plans =
      (lib.optionalAttrs (builtins.pathExists ./claude/zai_token.age) {
        # the models of the manual setup on https://docs.z.ai/devpack/tool/claude, with its 1M-token context
        zai = {
          baseUrl = "https://api.z.ai/api/anthropic";
          extraEnv = {
            API_TIMEOUT_MS = "3000000";
            CLAUDE_CODE_AUTO_COMPACT_WINDOW = "1000000";
            # api.z.ai does not pass the server-side safety check of auto mode through, so auto mode
            # would ask about each Bash call that no allow rule covers; this keeps the built-in
            # classifier of auto mode on (issue 436)
            CLAUDE_CODE_AUTO_MODE_SERVER = "0";
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC = "1";
          };
          models = {
            haiku = "glm-5.3-flash[1m]";
            opus = "glm-5.4[1m]";
            sonnet = "glm-5.4[1m]";
          };
          tokenFile = config.age.secrets.zai_token.path;
        };
      })
      // (lib.optionalAttrs (builtins.pathExists ./claude/claude_oauth.age) {
        # the claude.ai subscription of the owner, through the OAuth setup token of `claude setup-token`
        # (issue 995): the sandbox tier derives its proxy entry for api.anthropic.com from the base URL.
        # The owner chose Sonnet with the 1M-token context for every session under this plan (issue 1066).
        # Without ANTHROPIC_DEFAULT_MODEL the harness picks the model from the login state of the
        # config directory, and a leg has no saved login. The variable and the sonnet slot name the same model.
        claude = {
          baseUrl = "https://api.anthropic.com";
          extraEnv.ANTHROPIC_DEFAULT_MODEL = "claude-sonnet-5-6[1m]";
          models = {
            haiku = "claude-haiku-5-6";
            opus = "claude-opus-5-6";
            sonnet = "claude-sonnet-5-6[1m]";
          };
          oauthTokenFile = config.age.secrets.claude_oauth.path;
        };
      });

    # the tea wrapper: the forge policy as one command for a person at a terminal. The hook delegates
    # to the same file, so both consumers share one policy home (issue 556). The command shadows no tea.
    genixis.claude.tools.tea-wrapper = {
      description = "Answers the forge policy of the working repository for one command, and runs a tea command through it, so a person at a terminal sees the verdict that the hook gives a session; it replaces no tool.";
      package = pkgs.writeShellScriptBin "tea-wrapper" ''
        exec ${lib.getExe pkgs.python3} ${./claude/tea-wrapper.py} "$@"
      '';
    };

    # user-level Claude Code context: it tells agents in any project about the tools of this machine
    home = {
      # Claude Code rewrites settings.json itself (for example on "always allow"), so the file stays mutable: each
      # switch adds the rules above and removes only the rules that the previous switch added and Nix no longer lists
      activation.claudePermissions = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
        settings="$HOME/.claude/settings.json"
        state="$HOME/.claude/.genixis-permissions.json"
        run mkdir -p "$HOME/.claude"
        [ -f "$settings" ] || run sh -c 'echo "{}" > "$1"' sh "$settings"
        [ -f "$state" ] || run sh -c 'echo "{\"allow\": [], \"deny\": [], \"additionalDirectories\": []}" > "$1"' sh "$state"
        if [ -z "''${DRY_RUN:-}" ]; then
          merged="$(${lib.getExe pkgs.jq} \
            --slurpfile new ${permissions} \
            --slurpfile old "$state" \
            'reduce ("allow", "deny", "additionalDirectories") as $k (.;
              .permissions[$k] = (((.permissions[$k] // []) - ($old[0][$k] // [])) + $new[0][$k] | unique))
             | .hooks.PreToolUse = (
                 ((.hooks.PreToolUse // []) - ($old[0].hooks.PreToolUse // [])) + $new[0].hooks.PreToolUse | unique)' \
            "$settings")"
          printf '%s\n' "$merged" > "$settings"
          cp ${permissions} "$state"
          chmod u+w "$state"
        fi
      '';

      file = {
        ".claude/CLAUDE.md".text = ''
          ${lib.removeSuffix "\n" (builtins.readFile ./claude/CLAUDE.md)}

          # Installed tools

          Prefer these to the older equivalents.

          ${lib.concatStringsSep "\n" tools}
        '';
        ".claude/skills/adr/SKILL.md".source = ./claude/skills/adr/SKILL.md;
        ".claude/skills/diataxis/SKILL.md".source = ./claude/skills/diataxis/SKILL.md;
        ".claude/skills/drift-free-prose/SKILL.md".source = ./claude/skills/drift-free-prose/SKILL.md;
        ".claude/skills/factory/SKILL.md".source = ./claude/skills/factory/SKILL.md;
        ".claude/skills/forgejo/SKILL.md".source = ./claude/skills/forgejo/SKILL.md;
        # the deep rules of the forge hook: the skill loads its short core, and
        # a session reads this file only when a command needs the depth
        ".claude/skills/forgejo/reference.md".source = ./claude/skills/forgejo/reference.md;
        ".claude/skills/project/SKILL.md".source = ./claude/skills/project/SKILL.md;
        ".claude/skills/reader-first-docs/SKILL.md".source = ./claude/skills/reader-first-docs/SKILL.md;
        ".claude/skills/search/SKILL.md".source = ./claude/skills/search/SKILL.md;
        ".claude/skills/semantic-diff/SKILL.md".source = ./claude/skills/semantic-diff/SKILL.md;
        ".claude/skills/technical-english/SKILL.md".source = ./claude/skills/technical-english/SKILL.md;
      };

      # no automatic session recaps; the variable beats awaySummaryEnabled in every settings file and /config,
      # and unlike ~/.claude/settings.json (which Claude Code rewrites itself) it can be declared here
      sessionVariables.CLAUDE_CODE_ENABLE_AWAY_SUMMARY = "0";

      packages = lib.concatMap (tool: lib.optional (tool.package != null) tool.package) (
        lib.attrValues config.genixis.claude.tools
      );
    };

    # `project open|spawn --plan <name>` reads these; the token stays in its file. The tokenFile form
    # reaches Claude Code through apiKeyHelper of the settings bytes, the oauthTokenFile form through
    # the process environment of the claude call (issue 995), so the token never shows in a settings
    # value or on a command line
    xdg.configFile = lib.mapAttrs' (
      name: plan:
      lib.nameValuePair "project/plans/${name}.json" {
        text = planJSON name plan;
      }
    ) config.genixis.claude.plans;
  };

  options.genixis.claude = {
    plans = lib.mkOption {
      default = { };
      description = "Anthropic-compatible endpoints that `project open --plan <name>` and `project spawn --plan <name>` start a Claude Code session against, by plan name. With a plan, the prompts and the code of the session go to the third party that runs the endpoint, not to Anthropic.";
      type = lib.types.attrsOf (
        lib.types.submodule {
          options = {
            baseUrl = lib.mkOption {
              description = "The endpoint, as ANTHROPIC_BASE_URL.";
              type = lib.types.str;
            };

            extraEnv = lib.mkOption {
              default = { };
              description = "More environment variables for the session. Never put a token here: the file is in the Nix store.";
              type = lib.types.attrsOf lib.types.str;
            };

            models = {
              haiku = lib.mkOption {
                description = "The model for the haiku tier, as ANTHROPIC_DEFAULT_HAIKU_MODEL.";
                type = lib.types.str;
              };

              opus = lib.mkOption {
                description = "The model for the opus tier, as ANTHROPIC_DEFAULT_OPUS_MODEL.";
                type = lib.types.str;
              };

              sonnet = lib.mkOption {
                description = "The model for the sonnet tier, as ANTHROPIC_DEFAULT_SONNET_MODEL.";
                type = lib.types.str;
              };
            };

            tokenFile = lib.mkOption {
              default = null;
              description = "The path of a file that holds the API key of the endpoint, for example an agenix secret. The session reads it through apiKeyHelper, which caches its result (five minutes by default, re-run on expiry or auth failure), so a rotated token reaches a running session only then. A plan names exactly one of this option and oauthTokenFile.";
              type = lib.types.nullOr lib.types.str;
            };

            oauthTokenFile = lib.mkOption {
              default = null;
              description = "The path of a file that holds an OAuth token of the endpoint, for example an agenix secret of a setup token of `claude setup-token`. The session-start call of the project tool reads the file and exports CLAUDE_CODE_OAUTH_TOKEN into the process environment of the claude call, so no settings value and no command line carries the token. A plan names exactly one of this option and tokenFile.";
              type = lib.types.nullOr lib.types.str;
            };
          };
        }
      );
    };

    # modules that install a general-purpose tool declare it here, next to the install, so the list in
    # ~/.claude/CLAUDE.md always matches what is installed
    tools = lib.mkOption {
      default = { };
      description = "General-purpose tools to document for agents, by command name.";
      type = lib.types.attrsOf (
        lib.types.submodule {
          options = {
            description = lib.mkOption {
              description = "One sentence for ~/.claude/CLAUDE.md: what the tool does and which tool it replaces. Put no command form and no setup step in the sentence; the skill of the tool holds the procedure (see docs/agent-context.md). Write it from the documentation of the tool, its --help or its upstream documentation, not from memory.";
              type = lib.types.str;
            };

            package = lib.mkOption {
              default = null;
              description = "A package to install. Leave it null when a programs.<name> module installs the tool.";
              type = lib.types.nullOr lib.types.package;
            };
          };
        }
      );
    };
  };
}
