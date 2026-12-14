---
created: 2026-12-13
status: accepted
---
# The scratch self-ignore replaces the global ignore entry

A record of the register, made 2026-12-13. The index of the register sits in docs/decisions.md.

Made: the owner, 2026-12-13, issue 660, the typed answer of the windowed run on the global entry decision.

## Context

each checkout carries a throwaway `.scratch/` directory, and the module `modules/programs/cli/git.nix` wrote the name into the global git ignore file of each machine and pointed `core.excludesFile` at it, the choice that the comment of the module recorded over a per-clone exclude. A checkout on a machine without this Home Manager config showed the files of the directory in `git status`, and the editor search of a repository read only its own ignore files, while the repository works toward less machine-specific config (issue 660). Issue 661 landed the other half of the rule: the checkout makers write `.scratch/.gitignore` with the single line `*` into each checkout that they touch.

## Decision

the global ignore entry goes. The module writes no ignore file and no `core.excludesFile` setting, and the `.gitignore` inside each `.scratch/` directory is the only rule that keeps the directory out of git. The checkout makers write the file at creation (issue 661), the ask-side stdin writers of the project tool write it when it does not exist (issue 660), and the project skill instructs an agent that makes the directory to write the file before the first other file.

## Options that lost

the global entry stays as a net for old checkouts, the second answer of the windowed ask, because the machine-specific rule survives a writer that lands no ignore file, but each machine keeps a rule that no checkout carries and the goal of issue 660 names the self-contained rule. A `.scratch/` entry in the `.gitignore` of each project (issue 660, alternatives considered 2), because each new project needs the entry and a missed entry commits scratch files.

## Consequences

a checkout made before issue 661, or a `.scratch/` directory made by hand with no `.gitignore`, shows its files in `git status` until a writer heals it: `project open` heals the checkout at its next claim, and ask, btw, and lmk heal the directory at the next piped-stdin bundle. The editor search of a repository with no `.scratch/` entry hides the directory also, because ripgrep reads the nested `.gitignore`. The `.scratch/` entry of the `.gitignore` of this repository stays, by the scope answer of the windowed run, until its own change.

## Status

accepted.

## Reopens

a shipped writer creates files under `.scratch/` with no self-ignore file of its own, or the owner wants an ignore rule of the machine back.
