package settings

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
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

// claudePlan is the plan of the claude.ai subscription: the same env shape
// with the model slots on claude model names, and the OAuth token file in
// the place of the API-key token file (issue 995).
var claudePlan = &Plan{
	Env: []EnvPair{
		{Key: "ANTHROPIC_BASE_URL", Value: "https://api.anthropic.com"},
		{Key: "ANTHROPIC_DEFAULT_HAIKU_MODEL", Value: "claude-haiku-5-5"},
		{Key: "ANTHROPIC_DEFAULT_OPUS_MODEL", Value: "claude-opus-5-5"},
		{Key: "ANTHROPIC_DEFAULT_SONNET_MODEL", Value: "claude-sonnet-5-5"},
	},
	OAuthTokenFile: "/run/agenix/claude_oauth",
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
		{"spawn-headless-plan-oauth.json", Settings{
			MemoryDir:   fixtureDir + "/.claude/memory",
			Permissions: &Permissions{Reads: fixtureReads, GitDir: fixtureMain + "/.git"},
			Plan:        claudePlan,
			Markers:     headless(),
			PlanName:    "claude",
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

// A plan of the OAuth form writes no apiKeyHelper: its token rides the
// process environment of the claude call, which the session-start path
// builds, so the settings bytes of such a plan hold no token key at all
// (issue 995). The golden case above pins the whole bytes; this test pins
// the one property in plain sight.
func TestOAuthPlanWritesNoApiKeyHelper(t *testing.T) {
	got := Build(Settings{MemoryDir: "/m", Plan: claudePlan, PlanName: "claude"})
	if strings.Contains(string(got), "apiKeyHelper") {
		t.Errorf("the settings of an OAuth plan carry an apiKeyHelper: %s", got)
	}
	if !strings.Contains(string(got), `"PROJECT_PLAN":"claude"`) {
		t.Errorf("the settings of an OAuth plan name no plan: %s", got)
	}
}

// A plan env key that repeats a marker keeps its first position and takes
// the marker's value, which is jq's deep-merge behavior.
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

// LoadProjectRules returns the permissions object of the tracked project
// layer of one worktree. A missing file is no error, a readable file keeps
// its key order, and a value comes back compact. A null permissions object
// reads as no key. A file that holds no readable permissions object is one
// error.
func TestLoadProjectRules(t *testing.T) {
	empty := t.TempDir()
	rules, err := LoadProjectRules(empty)
	if err != nil || rules.Allow != nil || rules.Deny != nil || rules.Extra != nil {
		t.Errorf("missing project file = %+v, %v, want empty with no error", rules, err)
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
	must(os.WriteFile(path, []byte(`{"permissions":{
		"allow": ["Bash(nix fmt -- --ci)", "Write"],
		"defaultMode": "acceptEdits",
		"additionalDirectories": [ "/nix/store" , "/run/agenix" ],
		"deny": ["Bash(rm *)"],
		"disableBypassPermissionsMode": true}}`), 0o644))
	rules, err = LoadProjectRules(tree)
	if err != nil {
		t.Fatal(err)
	}
	if len(rules.Allow) != 2 || rules.Allow[0] != "Bash(nix fmt -- --ci)" || rules.Allow[1] != "Write" {
		t.Errorf("allow = %v, want the project rules in file order", rules.Allow)
	}
	if len(rules.Deny) != 1 || rules.Deny[0] != "Bash(rm *)" {
		t.Errorf("deny = %v, want the project deny rules in file order", rules.Deny)
	}
	want := []RawKey{
		{Key: "defaultMode", Value: json.RawMessage(`"acceptEdits"`)},
		{Key: "additionalDirectories", Value: json.RawMessage(`["/nix/store","/run/agenix"]`)},
		{Key: "disableBypassPermissionsMode", Value: json.RawMessage(`true`)},
	}
	if len(rules.Extra) != len(want) {
		t.Fatalf("extra = %v, want %v", rules.Extra, want)
	}
	for i, key := range want {
		if rules.Extra[i].Key != key.Key || string(rules.Extra[i].Value) != string(key.Value) {
			t.Errorf("extra[%d] = %s: %s, want %s: %s", i, rules.Extra[i].Key, rules.Extra[i].Value, key.Key, key.Value)
		}
	}
	must(os.WriteFile(path, []byte(`{"permissions":null}`), 0o644))
	if rules, err = LoadProjectRules(tree); err != nil || rules.Allow != nil || rules.Deny != nil || rules.Extra != nil {
		t.Errorf("null permissions object = %+v, %v, want empty with no error", rules, err)
	}
	must(os.WriteFile(path, []byte(`{"permissions":[]}`), 0o644))
	if _, err := LoadProjectRules(tree); err == nil {
		t.Errorf("a permissions value that is no object must be one error")
	}
	must(os.WriteFile(path, []byte("{not json"), 0o644))
	if _, err := LoadProjectRules(tree); err == nil {
		t.Errorf("an unreadable project file must be one error")
	}
}

// The copy carries every key of the permissions object of the project
// layer, not the rule lists alone (issue 648). A key beside allow and deny
// rides into the settings bytes after the rule lists and the spawn rules,
// in file order. A session that lost its working-directory layer keeps
// every permissions key that the file holds.
func TestProjectPermissionsObjectRidesTheCopy(t *testing.T) {
	tree := filepath.Join(t.TempDir(), "feat-x")
	must := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	must(os.MkdirAll(filepath.Join(tree, ".claude"), 0o755))
	must(os.WriteFile(filepath.Join(tree, ".claude", "settings.json"), []byte(
		`{"permissions":{"allow":["Write"],"defaultMode":"acceptEdits","additionalDirectories":["/nix/store","/run/agenix"],"deny":["Bash(rm *)"],"disableBypassPermissionsMode":true}}`), 0o644))
	rules, err := LoadProjectRules(tree)
	if err != nil {
		t.Fatal(err)
	}
	got := Build(Settings{
		MemoryDir: "/m",
		Permissions: &Permissions{
			Allow:  rules.Allow,
			Deny:   rules.Deny,
			Extra:  rules.Extra,
			Reads:  []string{fixtureGitDir},
			GitDir: fixtureMain + "/.git",
		},
		PlanName: "",
	})
	want := `{"autoMemoryDirectory":"/m","permissions":{"allow":["Write",` +
		`"Read(/` + fixtureGitDir + `)","Read(/` + fixtureGitDir + `/**)",` +
		`"Bash(ls ` + fixtureMain + `/.git)"],` +
		`"deny":["Bash(rm *)",` +
		`"Edit(/` + fixtureMain + `/.git)","Edit(/` + fixtureMain + `/.git/**)"],` +
		`"defaultMode":"acceptEdits",` +
		`"additionalDirectories":["/nix/store","/run/agenix"],` +
		`"disableBypassPermissionsMode":true},` +
		`"env":{"PROJECT_PLAN":""},` +
		`"hooks":{"PostToolUse":[{"matcher":"Write|Edit|NotebookEdit","hooks":[{"type":"command","command":"project ide follow"}]}]}}`
	if string(got) != want {
		t.Errorf("copy shape drift\n got: %s\nwant: %s", got, want)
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

// A plan file keeps its env key order through LoadPlanFile, and the
// oauthTokenFile key reads beside tokenFile.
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
	if plan.TokenFile != "/run/tok" || plan.OAuthTokenFile != "" || len(plan.Env) != 2 ||
		plan.Env[0].Key != "B" || plan.Env[1].Key != "A" {
		t.Errorf("plan = %+v", plan)
	}
	path = filepath.Join(dir, "claude.json")
	body = `{"env":{"A":"1"},"oauthTokenFile":"/run/agenix/claude_oauth"}`
	if err := os.WriteFile(path, []byte(body), 0o644); err != nil {
		t.Fatal(err)
	}
	plan, err = LoadPlanFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if plan.TokenFile != "" || plan.OAuthTokenFile != "/run/agenix/claude_oauth" || len(plan.Env) != 1 {
		t.Errorf("plan = %+v", plan)
	}
}
