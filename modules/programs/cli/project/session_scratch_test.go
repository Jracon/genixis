package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"genixis/project/internal/spec"
)

// The scratch acceptance of issues 661 and 660: open, add, and spawn give
// every checkout that they touch its .scratch directory, main/ included,
// with the .gitignore that makes the directory ignore itself, and the
// ask-side stdin writer gives the directory the same file when it holds
// none. The --print-settings probe stops after the claim, so these tests
// open no window and start no session.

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

// runLmkStdin runs one lmk with piped stdin in s.main: the fake claude call
// records its arguments and succeeds, so a test of the scratch writers needs
// no pane and no real call.
func runLmkStdin(t *testing.T, s *scratch, body string) {
	t.Helper()
	defer chdir(t, s.main)()
	sawFile := filepath.Join(t.TempDir(), "args")
	s.fakeBin(t, "claude", "#!/bin/sh\nprintf '%s\\n' \"$*\" > "+sawFile+"\n")
	var stdout, stderr strings.Builder
	if code := cmdLmk([]string{"what", "changed"}, strings.NewReader(body), &stdout, &stderr); spec.ExitCode(code) != spec.Success {
		t.Fatalf("lmk exit = %d, stderr = %q", code, stderr.String())
	}
}

// Piped stdin makes the directory when no .scratch exists, and the bundle
// lands beside the self-ignore file: the writer of issue 660 needs no
// checkout run before it.
func TestLmkStdinSeedsScratchIgnore(t *testing.T) {
	s := newScratch(t)
	runLmkStdin(t, s, "body\n")
	assertScratch(t, s.main)
}

// A .scratch that a hand made, with no .gitignore, gains the file at the
// next stdin bundle, and the run keeps the files that the directory held.
func TestLmkStdinHealsAScratchWithoutIgnore(t *testing.T) {
	s := newScratch(t)
	scratch := filepath.Join(s.main, ".scratch")
	must(t, os.MkdirAll(scratch, 0o755))
	kept := filepath.Join(scratch, "kept.md")
	must(t, os.WriteFile(kept, []byte("keep"), 0o644))

	runLmkStdin(t, s, "body\n")
	assertScratch(t, s.main)
	if raw, err := os.ReadFile(kept); err != nil || string(raw) != "keep" {
		t.Errorf("the run changed %s: %q, %v", kept, raw, err)
	}
}

// A .gitignore that exists keeps its content: the heal writes only a file
// that does not exist.
func TestLmkStdinKeepsAnExistingScratchIgnore(t *testing.T) {
	s := newScratch(t)
	scratch := filepath.Join(s.main, ".scratch")
	must(t, os.MkdirAll(scratch, 0o755))
	must(t, os.WriteFile(filepath.Join(scratch, ".gitignore"), []byte("custom\n"), 0o644))

	runLmkStdin(t, s, "body\n")
	if got := readScratchIgnore(t, s.main); got != "custom\n" {
		t.Errorf(".scratch/.gitignore = %q, want the custom line that stood", got)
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
