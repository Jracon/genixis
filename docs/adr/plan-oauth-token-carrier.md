---
created: 2026-12-17
status: accepted
---
# The OAuth token of a plan rides the claude process environment

A record of the register, made 2026-12-17. The index of the register sits in docs/decisions.md. It extends the plan decisions of the project tool (docs/adr/project-tool-plan-tokens.md), which stays in force for the API-key form.

Made: the worker leg of issue 995, inside the brief of the issue. The session-start path and the sandbox tier are security spine, so the owner reviews the change line by line and merges (docs/adr/spine-work-by-agents.md).

## Context

The claude.ai subscription of the owner rides OAuth, not an API key. The auth error of the nested probe of 2026-12-17 on services named the unattended route of the harness itself: a setup token through the `CLAUDE_CODE_OAUTH_TOKEN` environment variable. The plan machinery of the project tool carried one token shape, the API-key form: the settings bytes of a session turn the token file into an `apiKeyHelper` that cats it. The token rule bars a token from a settings value and from store text (docs/secrets.md, Security Law item 3), so no plan form could carry the variable, and a nested session under the lapsed stored login of the host failed its authentication.

## Decision

A plan file names one token file of two forms. The `tokenFile` form keeps the `apiKeyHelper` of the settings bytes. The `oauthTokenFile` form writes no token key into the settings bytes at all: the session-start path of the project tool reads the file and exports `CLAUDE_CODE_OAUTH_TOKEN` into the process environment of the claude call, beside the background isolation switch, and the pane start script of every windowed path holds one line whose shell reads the token file itself. The token rule holds for both carriers, because a token reaches a process only through a file that the process reads: the tool reads the file for the headless call, the shell of the pane reads it for the windowed call, and the value rides the environment of the claude process alone. No settings value, no command line, no second file, and no output line holds the token. The loader refuses a plan that names neither form or both forms, and the sandbox tier binds the OAuth token file read-only into each leg unit, the way it binds the API-key token (modules/services/sandbox-tier.nix, oauthPlanToken).

## Options that lost

The OAuth token in the env object of the plan file, because the plan file is store text and the token rule bars a token from the store. The stored login of an interactive `claude auth login`, because the login of the loop host had lapsed past its renewal window and a loop host needs the unattended token. An API key in the token file of the current shape, because it bills console credits, not the subscription the owner named. The token value in the pane start script, because the script is a second file on disk that holds a copy of the value, while the script line that names the path holds none. A tmux environment entry for the windowed panes, because the value would ride the command line of the tmux client.

## Consequences

A leg under the claude plan reads its OAuth token through the bind of the tier, and a host that commits no claude_oauth.age file builds no claude plan: the minus prefix of the bind keeps every leg unit startable while the secret is absent. A rotated OAuth token reaches a headless session at its next spawn, because the tool reads the file at session start, and a windowed pane at its next restart. The shell of a windowed pane sources the start script, so the token stays in the environment of that shell after the claude process exits. The settings bytes of an OAuth plan carry no `apiKeyHelper`, and the golden fixtures pin that shape.

## Status

accepted.

## Reopens

a third token form, or a harness change that moves the OAuth credential off the process environment.
