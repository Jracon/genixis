package settings

import (
	"bytes"
	"os"
	"path/filepath"
	"testing"
)

const (
	fixtureDir    = "/home/dev/proj"
	fixtureMain   = "/home/dev/proj/main"
	fixtureTree   = "/home/dev/proj/feat-x"
	fixtureGitDir = "/home/dev/proj/main/.git/worktrees/feat-x"
)

var fixtureReads = []string{
	fixtureGitDir,
	fixtureMain + "/.git/HEAD",
	fixtureMain + "/.git/config",
	fixtureMain + "/.git/description",
	fixtureMain + "/.git/hooks",
	fixtureMain + "/.git/info",
	fixtureMain + "/.git/objects",
	fixtureMain + "/.git/packed-refs",
	fixtureMain + "/.git/refs",
}

var zaiPlan = &Plan{
	Env: []EnvPair{
		{Key: "ANTHROPIC_BASE_URL", Value: "https://api.z.ai/api/anthropic"},
		{Key: "ANTHROPIC_DEFAULT_HAIKU_MODEL", Value: "glm-4.6"},
		{Key: "ANTHROPIC_DEFAULT_OPUS_MODEL", Value: "glm-4.6"},
		{Key: "ANTHROPIC_DEFAULT_SONNET_MODEL", Value: "glm-4.6"},
	},
	TokenFile: "/run/agenix/zai_token",
}

func golden(t *testing.T, name string) []byte {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join("testdata", name))
	if err != nil {
		t.Fatalf("read golden fixture: %v", err)
	}
	return bytes.TrimRight(raw, "\n")
}

func windowed() []EnvPair { return SpawnMarkers(false) }
func headless() []EnvPair { return SpawnMarkers(true) }

// The four spawn shapes and the two open shapes, byte for byte.
func TestBuildMatchesFrozenBytes(t *testing.T) {
	cases := []struct {
		name string
		in   Settings
	}{
		{"open.json", Settings{MemoryDir: fixtureDir + "/.claude/memory", PlanName: ""}},
		{"open-plan.json", Settings{MemoryDir: fixtureDir + "/.claude/memory", Plan: zaiPlan, PlanName: "zai"}},
		{"spawn-windowed.json", Settings{
			MemoryDir:   fixtureDir + "/.claude/memory",
			Permissions: &Permissions{Reads: fixtureReads, GitDir: fixtureMain + "/.git"},
			Markers:     windowed(),
			PlanName:    "",
		}},
		{"spawn-headless.json", Settings{
			MemoryDir:   fixtureDir + "/.claude/memory",
			Permissions: &Permissions{Reads: fixtureReads, GitDir: fixtureMain + "/.git"},
			Markers:     headless(),
			PlanName:    "",
		}},
		{"spawn-windowed-plan.json", Settings{
			MemoryDir:   fixtureDir + "/.claude/memory",
			Permissions: &Permissions{Reads: fixtureReads, GitDir: fixtureMain + "/.git"},
			Plan:        zaiPlan,
			Markers:     windowed(),
			PlanName:    "zai",
		}},
		{"spawn-headless-plan.json", Settings{
			MemoryDir:   fixtureDir + "/.claude/memory",
			Permissions: &Permissions{Reads: fixtureReads, GitDir: fixtureMain + "/.git"},
			Plan:        zaiPlan,
			Markers:     headless(),
			PlanName:    "zai",
		}},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			got := Build(tc.in)
			want := golden(t, tc.name)
			if !bytes.Equal(got, want) {
				t.Errorf("settings bytes drifted from the frozen contract\n got: %s\nwant: %s", got, want)
			}
		})
	}
}

// The hooks key of issue #190 is part of the frozen bytes: one PostToolUse
// hook on the tools that write files, which runs `project ide follow`. The
// golden shapes pin it in place. This test pins its value and its place as
// the last key once, in plain sight.
func TestFollowHookBytes(t *testing.T) {
	want := `,"hooks":{"PostToolUse":[{"matcher":"Write|Edit|NotebookEdit","hooks":[{"type":"command","command":"project ide follow"}]}]}`
	if followHook != want {
		t.Errorf("follow hook bytes drifted\n got: %s\nwant: %s", followHook, want)
	}
	if got := Build(Settings{MemoryDir: "/m", PlanName: ""}); !bytes.HasSuffix(got, []byte(want+"}")) {
		t.Errorf("the follow hook is not the last key: %s", got)
	}
}

// The marker order is part of the frozen bytes: headless first, spawn beside
// it, the background isolation switch after them, plan name last.
func TestMarkerOrder(t *testing.T) {
	markers := headless()
	if len(markers) != 3 || markers[0].Key != "PROJECT_HEADLESS_SESSION" || markers[1].Key != "PROJECT_SPAWN_SESSION" ||
		markers[2].Key != "CLAUDE_BG_ISOLATION" || markers[2].Value != "none" {
		t.Errorf("headless markers out of order: %v", markers)
	}
	markers = windowed()
	if len(markers) != 1 || markers[0].Key != "PROJECT_SPAWN_SESSION" {
		t.Errorf("windowed markers wrong: %v", markers)
	}
}

// A path with jq-relevant characters must come out exactly as jq writes it.
func TestJqStringEscapes(t *testing.T) {
	got := Build(Settings{MemoryDir: "a\tb\nc<d>e&f\"ü\\g", PlanName: ""})
	want := `{"autoMemoryDirectory":"a\tb\nc<d>e&f\"ü\\g","env":{"PROJECT_PLAN":""},"hooks":{"PostToolUse":[{"matcher":"Write|Edit|NotebookEdit","hooks":[{"type":"command","command":"project ide follow"}]}]}}`
	if string(got) != want {
		t.Errorf("escaping drift\n got: %s\nwant: %s", got, want)
	}
}

// @sh always single-quotes and escapes an embedded quote the POSIX way.
func TestShQuoting(t *testing.T) {
	plan := &Plan{TokenFile: "/run/it's token"}
	got := Build(Settings{MemoryDir: "/m", Plan: plan, PlanName: ""})
	want := `{"autoMemoryDirectory":"/m","env":{"PROJECT_PLAN":""},"apiKeyHelper":"cat '/run/it'\''s token'","hooks":{"PostToolUse":[{"matcher":"Write|Edit|NotebookEdit","hooks":[{"type":"command","command":"project ide follow"}]}]}}`
	if string(got) != want {
		t.Errorf("@sh drift\n got: %s\nwant: %s", got, want)
	}
}

// A plan env key that repeats a marker keeps its first position and takes
// the marker's value, which is jq's deep-merge behaviour.
func TestRepeatedEnvKeyTakesLaterValueInPlace(t *testing.T) {
	plan := &Plan{
		Env: []EnvPair{
			{Key: "PROJECT_PLAN", Value: "stale"},
			{Key: "A", Value: "1"},
		},
		TokenFile: "/run/tok",
	}
	got := Build(Settings{MemoryDir: "/m", Plan: plan, PlanName: "zai"})
	want := `{"autoMemoryDirectory":"/m","env":{"PROJECT_PLAN":"zai","A":"1"},"apiKeyHelper":"cat '/run/tok'","hooks":{"PostToolUse":[{"matcher":"Write|Edit|NotebookEdit","hooks":[{"type":"command","command":"project ide follow"}]}]}}`
	if string(got) != want {
		t.Errorf("merge drift\n got: %s\nwant: %s", got, want)
	}
}

// The rules of the tracked project layer ride the permissions block first,
// in file order, beside the spawn rules (issue 627): the copy puts the gate
// rules of the repository into the settings file, the one layer that every
// session kind on record loaded, also the resumed and restarted background
// sessions that lost the working-directory layer.
func TestProjectRulesRideThePermissionsBlock(t *testing.T) {
	got := Build(Settings{
		MemoryDir: "/m",
		Permissions: &Permissions{
			Allow:  []string{"Bash(nix fmt -- --ci)", "Write"},
			Deny:   []string{"Bash(rm *)"},
			Reads:  []string{fixtureGitDir},
			GitDir: fixtureMain + "/.git",
		},
		PlanName: "",
	})
	want := `{"autoMemoryDirectory":"/m","permissions":{"allow":["Bash(nix fmt -- --ci)","Write",` +
		`"Read(/` + fixtureGitDir + `)","Read(/` + fixtureGitDir + `/**)",` +
		`"Bash(ls ` + fixtureMain + `/.git)"],` +
		`"deny":["Bash(rm *)",` +
		`"Edit(/` + fixtureMain + `/.git)","Edit(/` + fixtureMain + `/.git/**)"]},` +
		`"env":{"PROJECT_PLAN":""},` +
		`"hooks":{"PostToolUse":[{"matcher":"Write|Edit|NotebookEdit","hooks":[{"type":"command","command":"project ide follow"}]}]}}`
	if string(got) != want {
		t.Errorf("project rules drift\n got: %s\nwant: %s", got, want)
	}
}

// LoadProjectRules returns the rule strings of the tracked project layer of
// one worktree: a missing file is no error, a readable file keeps its order,
// and a file that holds no rule set is one error.
func TestLoadProjectRules(t *testing.T) {
	empty := t.TempDir()
	allow, deny, err := LoadProjectRules(empty)
	if err != nil || allow != nil || deny != nil {
		t.Errorf("missing project file = %v, %v, %v, want empty with no error", allow, deny, err)
	}
	tree := filepath.Join(t.TempDir(), "feat-x")
	must := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	must(os.MkdirAll(filepath.Join(tree, ".claude"), 0o755))
	path := filepath.Join(tree, ".claude", "settings.json")
	must(os.WriteFile(path, []byte(`{"permissions":{"allow":["Bash(nix fmt -- --ci)","Write"],"deny":["Bash(rm *)"]}}`), 0o644))
	allow, deny, err = LoadProjectRules(tree)
	if err != nil {
		t.Fatal(err)
	}
	if len(allow) != 2 || allow[0] != "Bash(nix fmt -- --ci)" || allow[1] != "Write" {
		t.Errorf("allow = %v, want the project rules in file order", allow)
	}
	if len(deny) != 1 || deny[0] != "Bash(rm *)" {
		t.Errorf("deny = %v, want the project deny rules in file order", deny)
	}
	must(os.WriteFile(path, []byte("{not json"), 0o644))
	if _, _, err := LoadProjectRules(tree); err == nil {
		t.Errorf("an unreadable project file must be one error")
	}
}

// DiscoverReads puts the worktree's own git dir first and skips worktrees/.
func TestDiscoverReads(t *testing.T) {
	main := t.TempDir()
	for _, name := range []string{"HEAD", "refs", "objects", "worktrees", "config"} {
		if err := os.MkdirAll(filepath.Join(main, name), 0o755); err != nil {
			t.Fatal(err)
		}
	}
	reads := DiscoverReads(filepath.Join(main, "worktrees", "feat-x"), main)
	want := []string{
		filepath.Join(main, "worktrees", "feat-x"),
		filepath.Join(main, "HEAD"),
		filepath.Join(main, "config"),
		filepath.Join(main, "objects"),
		filepath.Join(main, "refs"),
	}
	if len(reads) != len(want) {
		t.Fatalf("got %d reads, want %d: %v", len(reads), len(want), reads)
	}
	for i := range want {
		if reads[i] != want[i] {
			t.Errorf("reads[%d] = %s, want %s", i, reads[i], want[i])
		}
	}
}

// A plan file keeps its env key order through LoadPlanFile.
func TestLoadPlanFileKeepsOrder(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "zai.json")
	body := `{"env":{"B":"2","A":"1"},"tokenFile":"/run/tok"}`
	if err := os.WriteFile(path, []byte(body), 0o644); err != nil {
		t.Fatal(err)
	}
	plan, err := LoadPlanFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if plan.TokenFile != "/run/tok" || len(plan.Env) != 2 || plan.Env[0].Key != "B" || plan.Env[1].Key != "A" {
		t.Errorf("plan = %+v", plan)
	}
}
