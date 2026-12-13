package main

import (
	"bufio"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

// createProject asks at the terminal how a missing project directory comes
// to be: a git URL clones into main/ (the layout `project convert` makes),
// y starts an empty repo, and anything else stops.
func createProject(dir string, stderr io.Writer) *toolError {
	answer := ask(stderr, "create project %s? [git URL to clone/y/N] ", dir)
	switch strings.ToLower(answer) {
	case "y", "yes":
		mainDir := filepath.Join(dir, "main")
		if err := os.MkdirAll(mainDir, 0o755); err != nil {
			return wrapGeneral(err)
		}
		for _, args := range [][]string{
			{"init", "--quiet", "--initial-branch", "main"},
			// worktrees branch from a commit, so start with an empty one
			{"commit", "--quiet", "--allow-empty", "--message", "initial commit"},
		} {
			cmd := exec.Command("git", args...)
			cmd.Dir = mainDir
			if out, err := cmd.CombinedOutput(); err != nil {
				return wrapGeneral(fmt.Errorf("git %v: %v: %s", args, err, out))
			}
		}
		setupHooksPath(mainDir)
		return nil
	case "", "n", "no":
		return errNotFound("no project %s", dir)
	}
	mainDir := filepath.Join(dir, "main")
	cmd := exec.Command("git", "clone", answer, mainDir)
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	if err := cmd.Run(); err != nil {
		// a failed clone removes main/, but can leave the empty project
		// directory behind
		_ = os.Remove(dir)
		return wrapGeneral(err)
	}
	setupHooksPath(mainDir)
	return nil
}

// ask reads one answer line from the terminal. A non-interactive caller
// gets an empty answer, which every question treats as no.
func ask(stderr io.Writer, format string, args ...any) string {
	fmt.Fprintf(stderr, "project: "+format, args...)
	line, err := bufio.NewReader(os.Stdin).ReadString('\n')
	if err != nil && line == "" {
		return ""
	}
	return strings.TrimSpace(line)
}
