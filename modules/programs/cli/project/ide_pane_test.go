package main

import (
	"os"
	"path/filepath"
	"testing"
)

// The input files of the claude start script hold the settings and the
// prompt, so they carry mode 0600, and a file of an earlier start with a
// wider mode gives its place to a fresh file (issue 1026).
func TestWritePrivateModeAndReplacement(t *testing.T) {
	path := filepath.Join(t.TempDir(), "claude-prompt.txt")
	if err := os.WriteFile(path, []byte("old"), 0o644); err != nil {
		t.Fatal(err)
	}
	text := "it's | \"quoted\" `tick` $x\n\n"
	if err := writePrivate(path, text); err != nil {
		t.Fatal(err)
	}
	info, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	if info.Mode().Perm() != 0o600 {
		t.Errorf("mode = %v, want 0600", info.Mode().Perm())
	}
	got, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if string(got) != text {
		t.Errorf("content = %q, want %q", got, text)
	}
}
