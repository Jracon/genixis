package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"genixis/project/internal/spec"
)

// The scratch acceptance of issue 661: open, add, and spawn give every
// checkout that they touch its .scratch directory, main/ included, with the
// .gitignore that makes the directory ignore itself (the rule of issue 660).
// The --print-settings probe stops after the claim, so these tests open no
// window and start no session.

// readScratchIgnore reads the .gitignore of the .scratch directory of one
// checkout, and fails the test when the directory holds none.
func readScratchIgnore(t *testing.T, dir string) string {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join(dir, ".scratch", ".gitignore"))
	if err != nil {
		t.Fatalf(".scratch/.gitignore of %s: %v", dir, err)
	}
	return string(raw)
}

// assertScratch asserts that one checkout holds .scratch/.gitignore with
// the single line *, and that git status shows no file of the directory:
// the scratch home of the tests holds no global ignore file, so only the
// file inside keeps the status clean.
func assertScratch(t *testing.T, dir string) {
	t.Helper()
	if got := readScratchIgnore(t, dir); got != scratchIgnore {
		t.Errorf(".scratch/.gitignore of %s = %q, want %q", dir, got, scratchIgnore)
	}
	if out := git(t, dir, "status", "--porcelain"); strings.TrimSpace(out) != "" {
		t.Errorf("git status of %s shows the scratch directory: %s", dir, out)
	}
}

func TestAddCreatesScratchInMainAndWorktree(t *testing.T) {
	s := newScratch(t)
	code, _, stderr := s.run("add", s.dir, "feat/x")
	if spec.ExitCode(code) != spec.Success {
		t.Fatalf("add exit = %d: %s", code, stderr)
	}
	assertScratch(t, s.main)
	assertScratch(t, filepath.Join(s.dir, "feat-x"))
}

func TestSpawnHealsAMissingScratch(t *testing.T) {
	s := newScratch(t)
	s.run("add", s.dir, "feat/x")
	tree := filepath.Join(s.dir, "feat-x")
	for _, dir := range []string{s.main, tree} {
		must(t, os.RemoveAll(filepath.Join(dir, ".scratch")))
	}
	// a spawn on the existing worktree heals both directories: the probe
	// stops after the claim, and the claim is the last write before it
	code, _, stderr := s.run("spawn", s.dir, "feat/x", "--headless", "--print-settings", "x")
	if spec.ExitCode(code) != spec.Success {
		t.Fatalf("spawn exit = %d: %s", code, stderr)
	}
	assertScratch(t, s.main)
	assertScratch(t, tree)
}

func TestOpenLeavesAnExistingScratchAsItIs(t *testing.T) {
	s := newScratch(t)
	s.run("add", s.dir, "feat/x")
	tree := filepath.Join(s.dir, "feat-x")
	// an existing .scratch that holds no .gitignore: the command changes
	// no file of it, so the self-ignore file of issue 660 stays the duty of
	// the writer that made the directory
	scratch := filepath.Join(tree, ".scratch")
	must(t, os.Remove(filepath.Join(scratch, ".gitignore")))
	kept := filepath.Join(scratch, "kept.md")
	must(t, os.WriteFile(kept, []byte("keep"), 0o644))

	code, _, stderr := s.run("open", s.dir, "feat/x", "--print-settings")
	if spec.ExitCode(code) != spec.Success {
		t.Fatalf("open exit = %d: %s", code, stderr)
	}
	if raw, err := os.ReadFile(kept); err != nil || string(raw) != "keep" {
		t.Errorf("the run changed %s: %q, %v", kept, raw, err)
	}
	if _, err := os.Stat(filepath.Join(scratch, ".gitignore")); !os.IsNotExist(err) {
		t.Errorf("the run wrote .scratch/.gitignore into an existing directory: %v", err)
	}
	// main/ holds its .scratch from the add, and the open run leaves it as
	// it is: the file keeps the content that the add wrote
	assertScratch(t, s.main)
}
