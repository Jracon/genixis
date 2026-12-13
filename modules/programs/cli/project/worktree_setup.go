package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

// envrcState is what direnv says about the .envrc of one directory.
type envrcState int

const (
	// envrcAbsent: no direnv on PATH, or no .envrc. The environment plays
	// no part in what happens next
	envrcAbsent envrcState = iota
	// envrcAllowed: an .envrc exists and direnv holds it allowed
	envrcAllowed
	// envrcBlocked: an .envrc exists that direnv holds not allowed
	envrcBlocked
)

// envrcStateOf reads the state of the .envrc of dir: the direnv existence
// check, the .envrc stat, and the allowed check, the guard the worktree
// setup and the headless spawn share. Each keeps its own act on top: the
// setup allows a worktree .envrc that matches main's, and the spawn wraps
// the claude command in direnv exec.
func envrcStateOf(dir string) envrcState {
	if !commandExists("direnv") {
		return envrcAbsent
	}
	if _, statErr := os.Stat(filepath.Join(dir, ".envrc")); statErr != nil {
		return envrcAbsent
	}
	if direnvStatusAllowed(dir) {
		return envrcAllowed
	}
	return envrcBlocked
}

// hooksPathValue points a repository at its tracked commit-msg hook: the
// one relative entry that git resolves against the root of each working
// tree, so the main checkout and every worktree run the hook copy that
// their own tree tracks, and a commit with a wrong subject fails at
// commit time (issue 657)
const hooksPathValue = ".forgejo/hooks"

// treeTracksHook reports whether the tree at dir tracks the hook
// directory. A repository that tracks no hook directory keeps the entry
// unwritten, because the entry would silence the default hooks of that
// repository in every worktree: git resolves core.hooksPath once per
// repository, and a directory that no tree holds answers no hook. A
// produced project owns its git rules and tracks no hook of this
// repository (docs/runbook.md, Run a Produced Project)
func treeTracksHook(dir string) bool {
	info, err := os.Stat(filepath.Join(dir, hooksPathValue))
	return err == nil && info.IsDir()
}

// setupHooksPath writes the hooksPath entry of the repository at mainDir,
// only where the tree of the main checkout tracks the hook directory, so
// the entry reaches no repository that owns its own git rules. A clone of
// an older revision heals at its next worktree claim, after the tree
// carries the directory
func setupHooksPath(mainDir string) {
	if !treeTracksHook(mainDir) {
		return
	}
	_ = gitBackend.ConfigSet(mainDir, "core.hooksPath", hooksPathValue)
}

// setupWorktree finishes a new worktree the way every maker of one does: an
// .envrc that matches main's is allowed, so the environment loads without a
// manual `direnv allow`, the include lists put their untracked files
// into the tree (see includes.go), and the repository points its hooks
// at the tracked hook directory.
func setupWorktree(mainDir, dir, tree string) {
	setupHooksPath(mainDir)
	// filesEqual already asks for both .envrc files: a worktree .envrc that
	// matches main's can only be the same content. The allowed state of
	// main's own .envrc carries over (a branch that edits .envrc still
	// needs a manual allow)
	if filesEqual(filepath.Join(tree, ".envrc"), filepath.Join(mainDir, ".envrc")) && envrcStateOf(mainDir) == envrcAllowed {
		_ = exec.Command("direnv", "allow", tree).Run()
	}
	materialize(mainDir, tree, readIncludeLists(mainDir, dir))
}

// direnvStatusAllowed is the check of the fish implementation: direnv
// status, run in dir, must say that the RC there is allowed.
func direnvStatusAllowed(dir string) bool {
	cmd := exec.Command("direnv", "status")
	cmd.Dir = dir
	out, err := cmd.Output()
	if err != nil {
		return false
	}
	return strings.Contains(string(out), "Found RC allowed 0")
}

func filesEqual(a, b string) bool {
	rawA, errA := os.ReadFile(a)
	rawB, errB := os.ReadFile(b)
	return errA == nil && errB == nil && string(rawA) == string(rawB)
}
