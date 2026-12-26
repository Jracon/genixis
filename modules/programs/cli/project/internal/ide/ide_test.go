package ide

import (
	"bytes"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

// The fixtures of this directory are fish's own output (see GENERATE.md and
// generate.fish). The tests here freeze the pure parts of the ide window
// builder against them: a window keeps its socket and its start script for
// its whole life, so these values are a consumer contract, not an
// implementation detail.
//
// The settings bytes in the samples are escape input, not builder output.
// These files freeze what fish wrote, and only generate.fish regenerates
// them, so a key that settings.Build adds later (the ide follow hook of
// issue #190) is absent here on purpose. The tests of internal/settings pin
// the bytes of the builder.

// FishEscape must return byte for byte what fish's `string escape --`
// returns, over the whole golden table: the raw, the quoted, and the
// backslash forms, the named and the caret control escapes, and the control
// characters that pass through raw.
func TestFishEscapeMatchesFishGoldens(t *testing.T) {
	raw, err := os.ReadFile(filepath.Join("testdata", "escape-cases.json"))
	if err != nil {
		t.Fatal(err)
	}
	var cases []string
	if err := json.Unmarshal(raw, &cases); err != nil {
		t.Fatal(err)
	}
	golden, err := os.ReadFile(filepath.Join("testdata", "escape-golden.txt"))
	if err != nil {
		t.Fatal(err)
	}
	lines := strings.Split(strings.TrimSuffix(string(golden), "\n"), "\n")
	if len(lines) != len(cases) {
		t.Fatalf("%d cases but %d golden lines", len(cases), len(lines))
	}
	for i, input := range cases {
		if got := FishEscape(input); got != lines[i] {
			t.Errorf("FishEscape(%q) = %q, fish gave %q", input, got, lines[i])
		}
	}
}

// The claude start script is what the agent pane sources: its bytes are the
// frozen form of the fish implementation of __ide_claude.
func TestClaudeStartScriptMatchesFishGolden(t *testing.T) {
	golden, err := os.ReadFile(filepath.Join("testdata", "claude-start.txt"))
	if err != nil {
		t.Fatal(err)
	}
	sock := "/var/folders/5w/l20byfk56ql0pzm2klvb9xjr0000gn/T//nvim-ide-96324-80.sock"
	args := []string{
		"--continue",
		"--settings", `{"autoMemoryDirectory":"/home/dev/proj/.claude/memory","env":{"ANTHROPIC_BASE_URL":"https://api.z.ai/api/anthropic","PROJECT_PLAN":"zai"},"apiKeyHelper":"cat '/run/agenix/zai_token'"}`,
		"--permission-mode", "acceptEdits",
		"--", `do the work on issue 74 (it's "phase 3")`,
	}
	got := ClaudeStartScript(ClaudeScript(sock), args, "", ClaudeInputs{})
	if !bytes.Equal(got, golden) {
		t.Errorf("start script bytes differ\n got: %q\nwant: %q", got, golden)
	}
	if source := ClaudePaneSource(ClaudeScript(sock)); source != " source "+ClaudeScript(sock) {
		t.Errorf("pane source = %q", source)
	}
}

// The OAuth export line of a plan sits between the removal line and the
// claude line: the shell of the pane reads the token file itself, so the
// script holds the fish-escaped path only, and the empty token file of the
// other plan forms writes no line (issue 995). The fish implementation never
// wrote this line, so no golden file of fish output exists for it: this test
// is the byte pin, the way the hooks key of the settings bytes has its own
// (issue #190).
func TestClaudeStartScriptOAuthExport(t *testing.T) {
	sock := "/tmp/nvim-ide-42-0.sock"
	got := ClaudeStartScript(ClaudeScript(sock), []string{"--continue"}, "/run/agenix/claude oauth", ClaudeInputs{})
	want := "command rm -f " + ClaudeScript(sock) + "\n" +
		"set -x CLAUDE_CODE_OAUTH_TOKEN (cat '/run/agenix/claude oauth')\n" +
		"claude --continue\n"
	if string(got) != want {
		t.Errorf("oauth export script\n got: %q\nwant: %q", got, want)
	}
	plain := ClaudeStartScript(ClaudeScript(sock), []string{"--continue"}, "", ClaudeInputs{})
	if strings.Contains(string(plain), "CLAUDE_CODE_OAUTH_TOKEN") {
		t.Errorf("the no-oauth script carries the export: %q", plain)
	}
}

// the prompt that carries every character that the fish grammar treats as
// syntax, a leading dash line, and two trailing newlines (issue 1026)
const specialPrompt = "line one | pipe; semi && amp\n" +
	"it's \"double\" `tick` $dollar $(cmd) \\back\\slash \\n *glob* ~tilde (paren) {brace} #hash\n" +
	"-leading dash line\n\n"

func TestSplitClaudeArgs(t *testing.T) {
	settings, hasSettings, prompt, hasPrompt := SplitClaudeArgs([]string{"--session-id", "u", "--settings", "{}", "--permission-mode", "plan", "--", specialPrompt})
	if !hasSettings || settings != "{}" || !hasPrompt || prompt != specialPrompt {
		t.Errorf("got %q %v %q %v", settings, hasSettings, prompt, hasPrompt)
	}
	// a --settings after the -- is part of the prompt, and a bare -- has none
	settings, hasSettings, prompt, hasPrompt = SplitClaudeArgs([]string{"--continue", "--", "--settings"})
	if hasSettings || settings != "" || !hasPrompt || prompt != "--settings" {
		t.Errorf("after the dashes: %q %v %q %v", settings, hasSettings, prompt, hasPrompt)
	}
	if _, has, _, hasPrompt := SplitClaudeArgs([]string{"--continue", "--"}); has || hasPrompt {
		t.Errorf("a bare -- holds a value")
	}
}

// The script of a spawn holds no byte of the settings JSON and no byte of the
// prompt: the claude line carries the settings path and the variable.
func TestClaudeStartScriptWithInputFiles(t *testing.T) {
	start := "/tmp/nvim-ide-42-0-claude.fish"
	files := ClaudeInputFiles(start)
	if files.Settings != "/tmp/nvim-ide-42-0-claude-settings.json" || files.Prompt != "/tmp/nvim-ide-42-0-claude-prompt.txt" {
		t.Fatalf("input files = %+v", files)
	}
	settings := `{"env":{"PROJECT_PLAN":"zai"},"apiKeyHelper":"cat '/run/agenix/zai_token'"}`
	args := []string{"--session-id", "u", "--settings", settings, "--", specialPrompt}
	got := string(ClaudeStartScript(start, args, "", files))
	want := "command rm -f " + start + "\n" +
		"set -l claude_prompt (string collect -N < " + files.Prompt + ")\n" +
		"command rm -f " + files.Prompt + "\n" +
		"claude --session-id u --settings " + files.Settings + " -- $claude_prompt\n" +
		"command rm -f " + files.Settings + "\n"
	if got != want {
		t.Errorf("script\n got: %q\nwant: %q", got, want)
	}
	for _, leak := range []string{"PROJECT_PLAN", "apiKeyHelper", "line one", "dollar", "-leading"} {
		if strings.Contains(got, leak) {
			t.Errorf("the script holds %q", leak)
		}
	}
}

// Fish itself runs the script with a fake claude and compares the argument
// byte for byte with the prompt, then looks for the files (issue 1026).
func TestClaudeStartScriptRunsInFish(t *testing.T) {
	fish, err := exec.LookPath("fish")
	if err != nil {
		t.Skip("fish is not on PATH")
	}
	settings := `{"env":{"PROJECT_PLAN":"zai"},"x":"it's | $y"}`
	cases := map[string]struct {
		claude string
		prompt string
	}{
		"special prompt": {"exit 0", specialPrompt},
		"claude fails":   {"exit 3", specialPrompt},
		"claude is 127":  {"exit 127", specialPrompt},
		"one char":       {"exit 0", "x"},
	}
	for name, c := range cases {
		t.Run(name, func(t *testing.T) {
			dir := t.TempDir()
			bin := filepath.Join(dir, "bin")
			if err := os.Mkdir(bin, 0o755); err != nil {
				t.Fatal(err)
			}
			out := filepath.Join(dir, "argv-last")
			seenSettings := filepath.Join(dir, "settings-seen")
			{
				// records the last argument and the settings file that --settings names
				fake := "#!/bin/sh\n" +
					"for a; do if [ \"$prev\" = --settings ]; then cat \"$a\" > '" + seenSettings + "'; fi; prev=$a; last=$a; done\n" +
					"printf '%s' \"$last\" > '" + out + "'\n" + c.claude + "\n"
				if err := os.WriteFile(filepath.Join(bin, "claude"), []byte(fake), 0o755); err != nil {
					t.Fatal(err)
				}
			}
			start := filepath.Join(dir, "nvim-ide-1-2-claude.fish")
			files := ClaudeInputFiles(start)
			for path, text := range map[string]string{files.Settings: settings, files.Prompt: c.prompt} {
				if err := os.WriteFile(path, []byte(text), 0o600); err != nil {
					t.Fatal(err)
				}
			}
			script := ClaudeStartScript(start, []string{"--settings", settings, "--", c.prompt}, "", files)
			if err := os.WriteFile(start, script, 0o644); err != nil {
				t.Fatal(err)
			}
			cmd := exec.Command(fish, "--no-config", "-c", "source "+FishEscape(start))
			cmd.Env = append(os.Environ(), "PATH="+bin+":"+os.Getenv("PATH"))
			_ = cmd.Run()
			{
				got, err := os.ReadFile(out)
				if err != nil {
					t.Fatal(err)
				}
				if string(got) != c.prompt {
					t.Errorf("claude argument\n got: %q\nwant: %q", got, c.prompt)
				}
				if seen, _ := os.ReadFile(seenSettings); string(seen) != settings {
					t.Errorf("settings seen by claude = %q", seen)
				}
			}
			for _, path := range []string{files.Settings, files.Prompt, start} {
				if _, err := os.Stat(path); err == nil {
					t.Errorf("%s is left behind", path)
				}
			}
		})
	}
}

// The socket of an editor pane: the TMPDIR value as it stands (a trailing
// slash gives the double slash of the frozen form), the % of the pane id
// gone, and /tmp only when TMPDIR is unset.
func TestSocketPath(t *testing.T) {
	t.Setenv("TMPDIR", "/var/folders/5w/T/")
	if got := SocketPath("96324-%81"); got != "/var/folders/5w/T//nvim-ide-96324-81.sock" {
		t.Errorf("SocketPath = %q", got)
	}
	t.Setenv("TMPDIR", "")
	if got := SocketPath("42-%0"); got != "/nvim-ide-42-0.sock" {
		t.Errorf("SocketPath with empty TMPDIR = %q", got)
	}
	if err := os.Unsetenv("TMPDIR"); err != nil {
		t.Fatal(err)
	}
	if got := TmpDir(); got != "/tmp" {
		t.Errorf("TmpDir without TMPDIR = %q", got)
	}
	if got := SessionFile("/tmp/nvim-ide-1-2.sock"); got != "/tmp/nvim-ide-1-2.vim" {
		t.Errorf("SessionFile = %q", got)
	}
	if got := ClaudeScript("/tmp/nvim-ide-1-2.sock"); got != "/tmp/nvim-ide-1-2-claude.fish" {
		t.Errorf("ClaudeScript = %q", got)
	}
	// a path that is not a socket name passes through unchanged
	if got := SessionFile("/tmp/other.txt"); got != "/tmp/other.txt" {
		t.Errorf("SessionFile of a non-socket = %q", got)
	}
}

// The layout proportions of an ide window, with every clamp: claude 30% of
// the width with at least 40 columns, the shell 20% of the height with at
// least 6 rows, and the editor pane above the shell takes the rest of the
// width.
func TestLayoutSizes(t *testing.T) {
	for _, table := range []struct {
		width, height int
		agent, shell  int
	}{
		{200, 50, 60, 10},
		{300, 80, 90, 16},
		{1000, 200, 300, 40},
		{100, 24, 40, 6},
		{160, 10, 48, 6},
		{80, 30, 40, 6},
		{24, 6, 40, 6},
	} {
		agent, shell := LayoutSizes(table.width, table.height)
		if agent != table.agent || shell != table.shell {
			t.Errorf("LayoutSizes(%d, %d) = (%d, %d), want (%d, %d)",
				table.width, table.height, agent, shell, table.agent, table.shell)
		}
	}
}

// The @ide_* option writes of a finished window, as tmux argument vectors
// in emission order: the tmux hooks and the yazi openers read these options
// on any build. @ide_spawn (issue 356, L9) lands after the six options of
// the fish implementation, so their order stays the frozen one.
func TestOptionWrites(t *testing.T) {
	got := OptionWrites("%81", "%82", "/Users/dev/proj", "zai", "1", "%83", "/tmp/nvim-ide-96324-81.sock")
	want := [][]string{
		{"set-option", "-w", "-t", "%81", "@ide_agent", "%82"},
		{"set-option", "-w", "-t", "%81", "@ide_dir", "/Users/dev/proj"},
		{"set-option", "-w", "-t", "%81", "@ide_editor", "%81"},
		{"set-option", "-w", "-t", "%81", "@ide_plan", "zai"},
		{"set-option", "-w", "-t", "%81", "@ide_shell", "%83"},
		{"set-option", "-w", "-t", "%81", "@ide_sock", "/tmp/nvim-ide-96324-81.sock"},
		{"set-option", "-w", "-t", "%81", "@ide_spawn", "1"},
	}
	if len(got) != len(want) {
		t.Fatalf("%d writes, want %d", len(got), len(want))
	}
	for i := range want {
		if strings.Join(got[i], " ") != strings.Join(want[i], " ") {
			t.Errorf("write %d = %v, want %v", i, got[i], want[i])
		}
	}
}

// The plan name comes out of the settings JSON the way jq read it: absent
// when the key is missing or the bytes are not JSON.
func TestExtractPlan(t *testing.T) {
	for _, table := range []struct {
		json string
		want string
	}{
		{`{"env":{"PROJECT_PLAN":"zai"}}`, "zai"},
		{`{"env":{"PROJECT_PLAN":""}}`, ""},
		{`{"env":{}}`, ""},
		{`{"autoMemoryDirectory":"/x"}`, ""},
		{`not json`, ""},
	} {
		if got := ExtractPlan(table.json); got != table.want {
			t.Errorf("ExtractPlan(%q) = %q, want %q", table.json, got, table.want)
		}
	}
}

// The spawn marker comes out of the settings JSON the same way the plan
// does: "1" for the settings of a windowed spawn, "" for the settings of
// `project open`, and "" for bytes that are not JSON.
func TestExtractSpawn(t *testing.T) {
	for _, table := range []struct {
		json string
		want string
	}{
		{`{"env":{"PROJECT_SPAWN_SESSION":"1"}}`, "1"},
		{`{"env":{"PROJECT_SPAWN_SESSION":""}}`, ""},
		{`{"env":{}}`, ""},
		{`{"autoMemoryDirectory":"/x"}`, ""},
		{`not json`, ""},
	} {
		if got := ExtractSpawn(table.json); got != table.want {
			t.Errorf("ExtractSpawn(%q) = %q, want %q", table.json, got, table.want)
		}
	}
}

// The session id of the claude pane of an ide window (issue 356, L9): a
// format-valid UUID in the 8-4-4-4-12 lowercase-hex form, deterministic for
// one socket, and distinct between sockets, so a replan resumes exactly the
// conversation of the pane.
func TestSessionUUID(t *testing.T) {
	id := SessionUUID("/tmp/nvim-ide-96324-81.sock")
	parts := strings.Split(id, "-")
	if len(parts) != 5 || len(parts[0]) != 8 || len(parts[1]) != 4 ||
		len(parts[2]) != 4 || len(parts[3]) != 4 || len(parts[4]) != 12 {
		t.Fatalf("SessionUUID = %q, want 8-4-4-4-12 hex", id)
	}
	if strings.ToLower(id) != id {
		t.Errorf("SessionUUID = %q, want lowercase hex", id)
	}
	if version := parts[2][0]; version != '5' {
		t.Errorf("version nibble = %q, want 5", version)
	}
	variant := parts[3][0]
	if variant < '8' || variant > 'b' {
		t.Errorf("variant nibble = %q, want 8 through b", variant)
	}
	if SessionUUID("/tmp/nvim-ide-96324-81.sock") != id {
		t.Errorf("SessionUUID of one socket changed between calls")
	}
	if other := SessionUUID("/tmp/nvim-ide-96324-82.sock"); other == id {
		t.Errorf("two sockets share one session id")
	}
}

// ManglePath is the harness's project-directory name of a path: every
// non-alphanumeric character becomes one hyphen, a run of them included,
// and an alphanumeric path stays itself. convert moves the Claude state of
// a converted repository under the same name, so one function serves both
// readers.
func TestManglePath(t *testing.T) {
	for _, table := range []struct{ in, want string }{
		{"/home/dev/proj/ai-issue-1", "-home-dev-proj-ai-issue-1"},
		{"plainrepo", "plainrepo"},
		{"a_b.c/d:e", "a-b-c-d-e"},
		{"runs///to//one", "runs---to--one"},
		{"", ""},
	} {
		if got := ManglePath(table.in); got != table.want {
			t.Errorf("ManglePath(%q) = %q, want %q", table.in, got, table.want)
		}
	}
}

// TranscriptExists mirrors the transcript layout of the harness: the project
// directory of a working directory is ManglePath of its path, and the file
// is the session id with .jsonl. A miss, an empty argument, and an
// over-long name answer false, and the caller falls back to --continue.
func TestTranscriptExists(t *testing.T) {
	home := t.TempDir()
	t.Setenv("HOME", home)
	dir := "/home/dev/proj/ai-issue-1"
	project := filepath.Join(home, ".claude", "projects", "-home-dev-proj-ai-issue-1")
	if err := os.MkdirAll(project, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(project, "id-1.jsonl"), []byte("{}\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	for _, table := range []struct {
		dir  string
		id   string
		want bool
	}{
		{dir, "id-1", true},
		{dir, "id-2", false},
		{"/home/dev/proj/other", "id-1", false},
		{"", "id-1", false},
		{dir, "", false},
		{"/home/dev/proj/ai_issue-2", "id-1", false}, // the underscore encodes as a hyphen, no transcript there
		{strings.Repeat("d", 201), "id-1", false},    // over the 200-character limit of the harness
	} {
		if got := TranscriptExists(table.dir, table.id); got != table.want {
			t.Errorf("TranscriptExists(%q, %q) = %v, want %v", table.dir, table.id, got, table.want)
		}
	}
}
