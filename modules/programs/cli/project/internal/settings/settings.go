// Package settings builds the --settings JSON that starts a Claude Code
// session for `project open` and `project spawn`.
//
// The bytes are a frozen consumer contract: the forge hook, the ide window
// builder, and spawned sessions read the markers in the env object
// (PROJECT_SPAWN_SESSION, PROJECT_HEADLESS_SESSION, PROJECT_PLAN), so the
// output must stay byte-for-byte what the former fish implementation
// produced with jq. The hooks key (issue #190) is the one part that the fish
// implementation never wrote. testdata/GENERATE.md gives its jq form. The
// tests pin the bytes against golden fixtures that jq itself generated (see
// testdata/GENERATE.md). Never switch to a struct marshaller here: Go sorts
// map keys. The key order is part of the contract only by accident of
// jq. The bytes are what the tests froze, and a byte change is a
// contract change that the tests must record.
package settings

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sort"

	"genixis/project/internal/shell"
)

// EnvPair is one environment entry of a settings env object, in order.
type EnvPair struct {
	Key   string
	Value string
}

// Plan is one plan file of ~/.config/project/plans, as claude.nix writes it:
// an env object and one token file of two forms. The tokenFile form holds an
// API key: Build turns it into the apiKeyHelper of the settings bytes. The
// oauthTokenFile form holds an OAuth token: the session-start path reads the
// file and exports it into the process environment of the claude call, so the
// settings bytes of such a plan carry no token key at all (issue 995). Env
// preserves the file's key order.
type Plan struct {
	Env            []EnvPair
	TokenFile      string
	OAuthTokenFile string
}

// LoadPlanFile reads one plan file. It keeps the env keys in file order,
// which the frozen byte shape needs.
func LoadPlanFile(path string) (Plan, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return Plan{}, err
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	tok, err := dec.Token()
	if err != nil {
		return Plan{}, fmt.Errorf("%s: %w", path, err)
	}
	if delim, ok := tok.(json.Delim); !ok || delim != '{' {
		return Plan{}, fmt.Errorf("%s: not a JSON object", path)
	}
	var plan Plan
	for dec.More() {
		tok, err := dec.Token()
		if err != nil {
			return Plan{}, fmt.Errorf("%s: %w", path, err)
		}
		key, _ := tok.(string)
		switch key {
		case "env":
			tok, err := dec.Token()
			if err != nil {
				return Plan{}, fmt.Errorf("%s: env: %w", path, err)
			}
			if delim, ok := tok.(json.Delim); !ok || delim != '{' {
				return Plan{}, fmt.Errorf("%s: env is not an object", path)
			}
			for dec.More() {
				tok, err := dec.Token()
				if err != nil {
					return Plan{}, fmt.Errorf("%s: env: %w", path, err)
				}
				envKey, _ := tok.(string)
				var value json.RawMessage
				if err := dec.Decode(&value); err != nil {
					return Plan{}, fmt.Errorf("%s: env.%s: %w", path, envKey, err)
				}
				var str string
				if err := json.Unmarshal(value, &str); err != nil {
					return Plan{}, fmt.Errorf("%s: env.%s is not a string", path, envKey)
				}
				plan.Env = append(plan.Env, EnvPair{Key: envKey, Value: str})
			}
			if _, err := dec.Token(); err != nil { // closing brace of env
				return Plan{}, fmt.Errorf("%s: env: %w", path, err)
			}
		case "tokenFile":
			if err := dec.Decode(&plan.TokenFile); err != nil {
				return Plan{}, fmt.Errorf("%s: tokenFile: %w", path, err)
			}
		case "oauthTokenFile":
			if err := dec.Decode(&plan.OAuthTokenFile); err != nil {
				return Plan{}, fmt.Errorf("%s: oauthTokenFile: %w", path, err)
			}
		default:
			if err := dec.Decode(new(json.RawMessage)); err != nil {
				return Plan{}, fmt.Errorf("%s: %s: %w", path, key, err)
			}
		}
	}
	return plan, nil
}

// Settings describes one session start. Permissions is nil for `project
// open`, which passes no permission block.
type Settings struct {
	// MemoryDir is <project>/.claude/memory, the autoMemoryDirectory value.
	MemoryDir string
	// Permissions, when set, adds the per-worktree read rules and the
	// main/.git deny rules of a spawn.
	Permissions *Permissions
	// Plan, when set, merges the plan's env and apiKeyHelper.
	Plan *Plan
	// Markers are the session marker entries, in emission order: windowed
	// spawn passes PROJECT_SPAWN_SESSION only, headless spawn passes
	// PROJECT_HEADLESS_SESSION, PROJECT_SPAWN_SESSION, and the background
	// isolation switch.
	Markers []EnvPair
	// PlanName names the plan in PROJECT_PLAN. The empty string means none.
	PlanName string
}

// Permissions is the permissions object of a spawn settings file.
type Permissions struct {
	// Allow and Deny are the permission rule strings of the tracked project
	// layer of the worktree, the .claude/settings.json beside its root. The
	// session settings carry a copy, so the gate rules of the repository
	// reach the session in the settings file itself. They no longer depend
	// on the working-directory layer alone: the resumed and restarted
	// background sessions of a leg on record kept the settings file and
	// lost exactly the working-directory layer (issue 627).
	Allow []string
	Deny  []string
	// Extra holds every other key of the permissions object of the project
	// layer, in file order, with the value that the file holds. The copy
	// carries the whole object, so every key rides. The copy needs no ruling
	// on which key the harness honors in a settings file. A session that
	// lost its working-directory layer keeps them all (issue 648).
	Extra []RawKey
	// Reads are the paths the session may read: the git metadata of its own
	// worktree first, then every entry of main/.git except worktrees, in
	// list order.
	Reads []string
	// GitDir is main/.git, for the exact ls allow rule and the deny rules.
	GitDir string
}

// RawKey is one key of a permissions object beyond the allow and deny rule
// lists, with the compact JSON value that the file holds.
type RawKey struct {
	Key   string
	Value json.RawMessage
}

// ProjectRules is the permissions object of the tracked project layer of one
// worktree: the rule strings, and every other key in file order.
type ProjectRules struct {
	Allow []string
	Deny  []string
	Extra []RawKey
}

// LoadProjectRules reads the tracked project layer of one worktree, the
// .claude/settings.json beside its root, and returns its permissions object:
// the allow and deny rule strings, and every other key with the value that
// the file holds, in file order. A missing file gives empty with no error: a
// repository carries no duty to hold one, and the session then holds the
// spawn rules alone. A file that exists but holds no readable permissions
// object is an error, so the caller can warn. The session then holds the
// spawn rules alone, and the keys of the project layer ride the
// working-directory layer only.
func LoadProjectRules(tree string) (ProjectRules, error) {
	path := filepath.Join(tree, ".claude", "settings.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		if os.IsNotExist(err) {
			return ProjectRules{}, nil
		}
		return ProjectRules{}, err
	}
	var top struct {
		Permissions json.RawMessage `json:"permissions"`
	}
	if err := json.Unmarshal(raw, &top); err != nil {
		return ProjectRules{}, err
	}
	if len(top.Permissions) == 0 {
		return ProjectRules{}, nil
	}
	var rules ProjectRules
	dec := json.NewDecoder(bytes.NewReader(top.Permissions))
	tok, err := dec.Token()
	if err != nil {
		return ProjectRules{}, fmt.Errorf("%s: permissions: %w", path, err)
	}
	if tok == nil { // permissions: null reads as an object with no key
		return ProjectRules{}, nil
	}
	if delim, ok := tok.(json.Delim); !ok || delim != '{' {
		return ProjectRules{}, fmt.Errorf("%s: permissions is not a JSON object", path)
	}
	for dec.More() {
		tok, err := dec.Token()
		if err != nil {
			return ProjectRules{}, fmt.Errorf("%s: permissions: %w", path, err)
		}
		key, _ := tok.(string)
		switch key {
		case "allow":
			if err := dec.Decode(&rules.Allow); err != nil {
				return ProjectRules{}, fmt.Errorf("%s: permissions.allow: %w", path, err)
			}
		case "deny":
			if err := dec.Decode(&rules.Deny); err != nil {
				return ProjectRules{}, fmt.Errorf("%s: permissions.deny: %w", path, err)
			}
		default:
			var value json.RawMessage
			if err := dec.Decode(&value); err != nil {
				return ProjectRules{}, fmt.Errorf("%s: permissions.%s: %w", path, key, err)
			}
			rules.Extra = putKey(rules.Extra, key, compactValue(value))
		}
	}
	if _, err := dec.Token(); err != nil { // the closing brace of permissions
		return ProjectRules{}, fmt.Errorf("%s: permissions: %w", path, err)
	}
	return rules, nil
}

// putKey sets one key of the extra keys. A repeated key keeps its first
// position and takes the later value, the last-wins order that a struct
// unmarshal gives a repeated field.
func putKey(keys []RawKey, key string, value json.RawMessage) []RawKey {
	for i := range keys {
		if keys[i].Key == key {
			keys[i].Value = value
			return keys
		}
	}
	return append(keys, RawKey{Key: key, Value: value})
}

// compactValue strips the insignificant whitespace of one raw JSON value.
// The copy then emits the value in one shape, whatever whitespace the file
// holds. The value came from a decoder of valid JSON, so the compaction
// cannot fail. The raw bytes answer only in that unreachable case.
func compactValue(value json.RawMessage) json.RawMessage {
	var buf bytes.Buffer
	if err := json.Compact(&buf, value); err != nil {
		return value
	}
	return json.RawMessage(buf.Bytes())
}

// followHook is the hooks object that every settings file carries since issue
// #190: one PostToolUse hook on the tools that write files, which runs
// `project ide follow`. The verb reads the tool input from stdin and makes
// the nvim pane of the ide window of the working directory follow the file
// that the session wrote. When no ide window holds the directory, the verb
// exits 0 at once, so a session outside a window never sees a failure of the
// follow.
const followHook = `,"hooks":{"PostToolUse":[{"matcher":"Write|Edit|NotebookEdit","hooks":[{"type":"command","command":"project ide follow"}]}]}`

// Build renders the settings as the frozen bytes, without a trailing
// newline, exactly as the fish implementation's jq pipeline did.
func Build(s Settings) []byte {
	var b bytes.Buffer
	b.WriteString(`{"autoMemoryDirectory":"`)
	writeEscaped(&b, s.MemoryDir)
	b.WriteByte('"')
	if s.Permissions != nil {
		b.WriteString(`,"permissions":{"allow":[`)
		// the rules of the project layer ride first, in file order: the
		// copy puts the gate rules of the repository into the settings
		// file. That file is the one layer that every session kind on
		// record loaded. It also covers the resumed and restarted
		// background sessions that lost the working-directory layer
		// (issue 627)
		first := true
		for _, rule := range s.Permissions.Allow {
			if !first {
				b.WriteByte(',')
			}
			first = false
			b.WriteByte('"')
			writeEscaped(&b, rule)
			b.WriteByte('"')
		}
		for _, read := range s.Permissions.Reads {
			if !first {
				b.WriteByte(',')
			}
			first = false
			// each rule is one JSON string: Read(, the path, and ) or
			// /**), with the leading / of an absolute path making the
			// double slash of a session rule. The double slash serves the
			// read of the file tools, and one slash serves no absolute
			// path outside the working directories (issue 598)
			b.WriteString(`"Read(/`)
			writeEscaped(&b, read)
			b.WriteString(`)","Read(/`)
			writeEscaped(&b, read)
			b.WriteString(`/**)"`)
		}
		if !first {
			b.WriteByte(',')
		}
		b.WriteString(`"Bash(ls `)
		writeEscaped(&b, s.Permissions.GitDir)
		b.WriteString(`)"],"deny":[`)
		// the deny rules of the project layer ride first, in file order,
		// beside the deny rules of main/.git below
		first = true
		for _, rule := range s.Permissions.Deny {
			if !first {
				b.WriteByte(',')
			}
			first = false
			b.WriteByte('"')
			writeEscaped(&b, rule)
			b.WriteByte('"')
		}
		if !first {
			b.WriteByte(',')
		}
		b.WriteString(`"Edit(/`)
		writeEscaped(&b, s.Permissions.GitDir)
		b.WriteString(`)","Edit(/`)
		writeEscaped(&b, s.Permissions.GitDir)
		b.WriteString(`/**)"`)
		b.WriteByte(']')
		// every other key of the project layer rides after the rule lists,
		// in file order, with the value compact. The rule lists come first
		// because the spawn rules join them above. A project file that
		// holds no other key keeps the frozen bytes (issue 648)
		for _, extra := range s.Permissions.Extra {
			b.WriteString(`,"`)
			writeEscaped(&b, extra.Key)
			b.WriteString(`":`)
			b.Write(extra.Value)
		}
		b.WriteByte('}')
	}
	// env: the plan's keys first (file order), then the markers, then
	// PROJECT_PLAN last. A repeated key keeps its first position and takes
	// the later value, which is jq's deep-merge order
	env := orderedMerge(s.Plan, s.Markers, s.PlanName)
	b.WriteString(`,"env":{`)
	for i, pair := range env {
		if i > 0 {
			b.WriteByte(',')
		}
		b.WriteByte('"')
		writeEscaped(&b, pair.Key)
		b.WriteString(`":"`)
		writeEscaped(&b, pair.Value)
		b.WriteByte('"')
	}
	b.WriteString(`}`)
	if s.Plan != nil && s.Plan.TokenFile != "" {
		// apiKeyHelper cats the token file, so the token is in no settings
		// value and on no command line. Claude Code caches the helper result
		// (five minutes by default, re-run on expiry or auth failure). A
		// rotated token reaches a running session only then. @sh
		// single-quotes the path. A plan of the oauthTokenFile form writes no
		// helper: its token rides the process environment of the claude call,
		// which the session-start path builds (issue 995)
		b.WriteString(`,"apiKeyHelper":"cat `)
		b.WriteString(shell.Quote(s.Plan.TokenFile))
		b.WriteByte('"')
	}
	b.WriteString(followHook)
	b.WriteString(`}`)
	return b.Bytes()
}

func orderedMerge(plan *Plan, markers []EnvPair, planName string) []EnvPair {
	var env []EnvPair
	set := func(key, value string) {
		for i := range env {
			if env[i].Key == key {
				env[i].Value = value
				return
			}
		}
		env = append(env, EnvPair{Key: key, Value: value})
	}
	if plan != nil {
		for _, pair := range plan.Env {
			set(pair.Key, pair.Value)
		}
	}
	for _, pair := range markers {
		set(pair.Key, pair.Value)
	}
	set("PROJECT_PLAN", planName)
	return env
}

// writeEscaped writes the content of a JSON string with jq's escaping: only
// the mandatory escapes, no HTML escapes, UTF-8 raw. The string delimiters
// belong to the caller, because the frozen bytes embed paths inside larger
// strings (Read(//<path>)). Go's encoder would escape <, >, & and sort map
// keys, so this is hand-rolled to match the frozen bytes.
func writeEscaped(b *bytes.Buffer, s string) {
	for _, r := range s {
		switch r {
		case '"':
			b.WriteString(`\"`)
		case '\\':
			b.WriteString(`\\`)
		case '\b':
			b.WriteString(`\b`)
		case '\f':
			b.WriteString(`\f`)
		case '\n':
			b.WriteString(`\n`)
		case '\r':
			b.WriteString(`\r`)
		case '\t':
			b.WriteString(`\t`)
		default:
			if r < 0x20 {
				fmt.Fprintf(b, `\u%04x`, r)
			} else {
				b.WriteRune(r)
			}
		}
	}
}

// DiscoverReads lists the paths a spawned session may read: the git metadata
// of its own worktree first, then every entry of main/.git except worktrees,
// in directory order. The entries are captured when the session starts, so
// one that git makes later still prompts.
func DiscoverReads(treeGitDir, mainGitDir string) []string {
	entries, err := os.ReadDir(mainGitDir)
	if err != nil {
		return []string{treeGitDir}
	}
	names := make([]string, 0, len(entries))
	for _, entry := range entries {
		if entry.Name() == "worktrees" {
			continue
		}
		names = append(names, entry.Name())
	}
	sort.Strings(names)
	reads := make([]string, 0, len(names)+1)
	reads = append(reads, treeGitDir)
	for _, name := range names {
		reads = append(reads, filepath.Join(mainGitDir, name))
	}
	return reads
}

// SpawnMarkers are the marker entries of a spawn session: windowed passes
// the spawn marker only, headless passes the headless marker first, the
// spawn marker beside it, and the background isolation switch after them,
// in the frozen order.
func SpawnMarkers(headless bool) []EnvPair {
	if headless {
		return []EnvPair{
			{Key: "PROJECT_HEADLESS_SESSION", Value: "1"},
			{Key: "PROJECT_SPAWN_SESSION", Value: "1"},
			// the background isolation guard of the harness blocks Edit and
			// Write of a background session in a shared checkout until the
			// session isolates its changes, and no allow rule lifts it, so a
			// headless leg met a denial on every edit of its worktree
			// (issue 814). The guard protects the checkout that a person
			// works in, and a headless spawn holds the worktree that the
			// claim built for its branch alone, so the switch lifts the guard
			// for this session only: the harness reads CLAUDE_BG_ISOLATION
			// before every settings layer, and none sets the value worktree
			// back (the bundle of the harness names both facts). The pair
			// also rides the process environment of the headless claude
			// call, because a resumed session keeps its launch settings
			// (issue 524), so this pair alone reaches no session whose
			// recording predates it (issue 817)
			{Key: "CLAUDE_BG_ISOLATION", Value: "none"},
		}
	}
	return []EnvPair{{Key: "PROJECT_SPAWN_SESSION", Value: "1"}}
}
