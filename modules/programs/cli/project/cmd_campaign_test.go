package main

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"genixis/project/internal/spec"
)

// The tests of this file drive the campaign store (docs/campaigns.md)
// through run() in process, from inside a scratch repository: the write
// verbs lay the file of the format, the read verbs print the graph and its
// view, and every refusal names its rule and changes no file. The store
// rides one JSON file, so no forge and no git plumbing takes part.

// campaignScratch is a scratch that works inside its repository, so the
// default file argument of the verbs resolves to its root.
func campaignScratch(t *testing.T) *scratch {
	t.Helper()
	s := newScratch(t)
	restore := chdir(t, s.main)
	t.Cleanup(restore)
	return s
}

// campaignPathOf joins the default campaign file of the scratch.
func campaignPathOf(s *scratch) string {
	return filepath.Join(s.main, "campaign.json")
}

// campaignRaw reads the whole campaign file of the scratch, for the byte
// comparisons of the refused writes.
func campaignRaw(t *testing.T, s *scratch) string {
	t.Helper()
	raw, err := os.ReadFile(campaignPathOf(s))
	must(t, err)
	return string(raw)
}

// campaignAudit lays one campaign of two nodes and one edge, the shape the
// refusal tests start from.
func campaignAudit(t *testing.T, s *scratch) {
	t.Helper()
	for _, argv := range [][]string{
		{"campaign", "new", "audit"},
		{"campaign", "add-node", "--id", "store", "--issue", "43"},
		{"campaign", "add-node", "--id", "gate", "--issue", "44"},
		{"campaign", "add-edge", "--from", "store", "--to", "gate", "--semantics", "after-finish"},
	} {
		code, _, stderr := s.run(argv...)
		if spec.ExitCode(code) != spec.Success {
			t.Fatalf("%v exit = %d: %s", argv[1:], code, stderr)
		}
	}
}

// One full round of the store: new writes the fixed JSON shape, add-node
// and add-edge append in write order, show prints the head, the nodes in
// file order, and the edges in file order, validate prints the ok line, and
// view prints the sorted mermaid view.
func TestCampaignRoundTrip(t *testing.T) {
	s := campaignScratch(t)

	code, _, stderr := s.run("campaign", "new", "audit", "--issue", "42")
	if spec.ExitCode(code) != spec.Success {
		t.Fatalf("new exit = %d: %s", code, stderr)
	}
	if got := campaignRaw(t, s); got != "{\n  \"slug\": \"audit\",\n  \"issue\": 42,\n  \"nodes\": [],\n  \"edges\": []\n}\n" {
		t.Errorf("the fresh file holds no fixed shape:\n%s", got)
	}

	for _, argv := range [][]string{
		{"campaign", "add-node", "--id", "store", "--issue", "43"},
		{"campaign", "add-node", "--id", "gate", "--issue", "44", "--plan", "deep", "--role", "planner",
			"--budget", "rounds=3", "--budget", "days=2"},
		{"campaign", "add-edge", "--from", "store", "--to", "gate", "--semantics", "after-merge"},
	} {
		code, _, stderr = s.run(argv...)
		if spec.ExitCode(code) != spec.Success {
			t.Fatalf("%v exit = %d: %s", argv[2:], code, stderr)
		}
	}
	wantFile := `{
  "slug": "audit",
  "issue": 42,
  "nodes": [
    {
      "id": "store",
      "issue": 43
    },
    {
      "id": "gate",
      "issue": 44,
      "plan": "deep",
      "role": "planner",
      "budgets": {
        "days": "2",
        "rounds": "3"
      }
    }
  ],
  "edges": [
    {
      "from": "store",
      "to": "gate",
      "semantics": "after-merge"
    }
  ]
}
`
	if got := campaignRaw(t, s); got != wantFile {
		t.Errorf("the written file holds no deterministic shape:\n%s", got)
	}

	code, stdout, stderr := s.run("campaign", "show")
	if spec.ExitCode(code) != spec.Success {
		t.Fatalf("show exit = %d: %s", code, stderr)
	}
	for _, line := range []string{
		"audit — issue 42 — 2 nodes, 1 edge",
		"store  issue 43",
		"gate  issue 44  plan deep  role planner  budgets days=2,rounds=3",
		"store --after-merge--> gate",
	} {
		if !strings.Contains(stdout, line) {
			t.Errorf("show output misses %q:\n%s", line, stdout)
		}
	}
	if strings.Index(stdout, "store  issue") > strings.Index(stdout, "gate  issue") {
		t.Errorf("show prints the nodes in no file order:\n%s", stdout)
	}

	code, stdout, stderr = s.run("campaign", "validate")
	if spec.ExitCode(code) != spec.Success {
		t.Fatalf("validate exit = %d: %s", code, stderr)
	}
	if !strings.Contains(stdout, "audit: 2 nodes, 1 edge, no finding") {
		t.Errorf("validate ok line = %q", stdout)
	}

	code, stdout, stderr = s.run("campaign", "view")
	if spec.ExitCode(code) != spec.Success {
		t.Fatalf("view exit = %d: %s", code, stderr)
	}
	wantView := "flowchart TD\n" +
		"  gate[\"gate #44\"]\n" +
		"  store[\"store #43\"]\n" +
		"  store -->|after-merge| gate\n"
	if stdout != wantView {
		t.Errorf("view output = %q, want %q", stdout, wantView)
	}
	code, again, _ := s.run("campaign", "view")
	if spec.ExitCode(code) != spec.Success || again != stdout {
		t.Errorf("view is not deterministic: %q", again)
	}
}

// Every refusal of a write verb names its finding and changes no file: the
// duplicate id, the repeated issue, the dangling edge, the edge that closes
// a cycle, and the pair that repeats all stay out of the artifact.
func TestCampaignWritesRefuseAnInvalidArtifact(t *testing.T) {
	s := campaignScratch(t)
	campaignAudit(t, s)
	before := campaignRaw(t, s)

	for _, argv := range [][]string{
		{"campaign", "add-node", "--id", "store", "--issue", "45"},
		{"campaign", "add-node", "--id", "room", "--issue", "43"},
		{"campaign", "add-edge", "--from", "ghost", "--to", "gate", "--semantics", "after-finish"},
		{"campaign", "add-edge", "--from", "gate", "--to", "store", "--semantics", "after-merge"},
		{"campaign", "add-edge", "--from", "store", "--to", "gate", "--semantics", "after-merge"},
	} {
		code, _, stderr := s.run(argv...)
		if spec.ExitCode(code) != spec.GeneralError {
			t.Errorf("%v exit = %d, want %d: %s", argv[1:], code, spec.GeneralError, stderr)
		}
	}
	_, _, stderr := s.run("campaign", "add-node", "--id", "store", "--issue", "45")
	if !strings.Contains(stderr, "two nodes hold the id store") {
		t.Errorf("the duplicate id names no finding: %q", stderr)
	}
	_, _, stderr = s.run("campaign", "add-node", "--id", "room", "--issue", "43")
	if !strings.Contains(stderr, "the nodes store and room name one issue, 43") {
		t.Errorf("the repeated issue names no finding: %q", stderr)
	}
	_, _, stderr = s.run("campaign", "add-edge", "--from", "ghost", "--to", "gate", "--semantics", "after-finish")
	if !strings.Contains(stderr, "no node holds the id ghost") {
		t.Errorf("the dangling edge names no finding: %q", stderr)
	}
	_, _, stderr = s.run("campaign", "add-edge", "--from", "gate", "--to", "store", "--semantics", "after-merge")
	if !strings.Contains(stderr, "the graph holds a cycle: gate -> store -> gate") {
		t.Errorf("the cycle names no path: %q", stderr)
	}
	_, _, stderr = s.run("campaign", "add-edge", "--from", "store", "--to", "gate", "--semantics", "after-merge")
	if !strings.Contains(stderr, "two edges join store and gate") {
		t.Errorf("the repeated pair names no finding: %q", stderr)
	}
	if got := campaignRaw(t, s); got != before {
		t.Errorf("a refused write changed the file:\n%s", got)
	}

	// a repeated new is a general error, not an argument error
	code, _, stderr := s.run("campaign", "new", "again")
	if spec.ExitCode(code) != spec.GeneralError || !strings.Contains(stderr, "the campaign file") {
		t.Errorf("repeated new exit = %d, stderr = %q", code, stderr)
	}
}

// The cycle walk names each true cycle of the graph and no false path. A
// node that only reaches into a cycle holds no cycle of its own, and a
// second cycle names its own path beside the first.
func TestCampaignCyclesNameTruePathsOnly(t *testing.T) {
	s := campaignScratch(t)
	base := `{
  "slug": "audit",
  "nodes": [
    {"id": "a", "issue": 1},
    {"id": "b", "issue": 2},
    {"id": "c", "issue": 3},
    {"id": "d", "issue": 4}
  ],
  "edges": [%s]
}
`
	// a node that only reaches into the cycle names no cycle of its own
	one := `{"from": "a", "to": "b", "semantics": "after-finish"}, {"from": "b", "to": "c", "semantics": "after-finish"}, {"from": "c", "to": "a", "semantics": "after-finish"}, {"from": "d", "to": "b", "semantics": "after-finish"}`
	must(t, os.WriteFile(campaignPathOf(s), []byte(fmt.Sprintf(base, one)), 0o644))
	code, _, stderr := s.run("campaign", "validate")
	if spec.ExitCode(code) != spec.GeneralError {
		t.Fatalf("validate of one cycle exit = %d: %s", code, stderr)
	}
	if !strings.Contains(stderr, "the graph holds a cycle: a -> b -> c -> a") {
		t.Errorf("validate names no cycle of the graph: %q", stderr)
	}
	if got := strings.Count(stderr, "the graph holds a cycle"); got != 1 {
		t.Errorf("validate names %d cycles, want 1: %q", got, stderr)
	}
	if strings.Contains(stderr, "c -> d") {
		t.Errorf("validate names a false cycle path through d: %q", stderr)
	}

	// the walk goes on after one cycle, and the second cycle keeps its own path
	two := `{"from": "a", "to": "b", "semantics": "after-finish"}, {"from": "b", "to": "c", "semantics": "after-finish"}, {"from": "c", "to": "a", "semantics": "after-finish"}, {"from": "b", "to": "d", "semantics": "after-finish"}, {"from": "d", "to": "b", "semantics": "after-finish"}`
	must(t, os.WriteFile(campaignPathOf(s), []byte(fmt.Sprintf(base, two)), 0o644))
	code, _, stderr = s.run("campaign", "validate")
	if spec.ExitCode(code) != spec.GeneralError {
		t.Fatalf("validate of two cycles exit = %d: %s", code, stderr)
	}
	if !strings.Contains(stderr, "the graph holds a cycle: a -> b -> c -> a") {
		t.Errorf("validate names no first cycle: %q", stderr)
	}
	if !strings.Contains(stderr, "the graph holds a cycle: b -> d -> b") {
		t.Errorf("validate names no second cycle: %q", stderr)
	}
	if got := strings.Count(stderr, "the graph holds a cycle"); got != 2 {
		t.Errorf("validate names %d cycles, want 2: %q", got, stderr)
	}
}

// The format, not the tool, is the contract: a hand-written valid file reads
// through every read verb, and each broken hand edit meets its finding at
// the validate verb.
func TestCampaignValidateFindsHandEdits(t *testing.T) {
	s := campaignScratch(t)
	good := `{
  "slug": "audit",
  "nodes": [
    {"id": "a", "issue": 1},
    {"id": "b", "issue": 2}
  ],
  "edges": [
    {"from": "a", "to": "b", "semantics": "stacked-on"}
  ]
}
`
	must(t, os.WriteFile(campaignPathOf(s), []byte(good), 0o644))
	code, stdout, stderr := s.run("campaign", "show")
	if spec.ExitCode(code) != spec.Success || !strings.Contains(stdout, "a --stacked-on--> b") {
		t.Errorf("show of a hand-written file exit = %d, stdout = %q, stderr = %q", code, stdout, stderr)
	}
	code, _, _ = s.run("campaign", "validate")
	if spec.ExitCode(code) != spec.Success {
		t.Errorf("validate of a hand-written file failed")
	}

	cases := []struct {
		text string
		want string
	}{
		{`{"slug": "audit", "nope": 1}`, "campaign schema"},
		{`{"slug": "audit"} {"slug": "b"}`, "content trails"},
		{`{"slug": "Bad_Slug"}`, "is no campaign slug"},
		{`{"slug": "a", "nodes": [{"id": "x", "issue": 1}, {"id": "x", "issue": 2}]}`, "two nodes hold the id x"},
		{`{"slug": "a", "nodes": [{"id": "x", "issue": 1}, {"id": "y", "issue": 1}]}`, "the nodes x and y name one issue, 1"},
		{`{"slug": "a", "nodes": [{"id": "x", "issue": 0}]}`, "names no issue"},
		{`{"slug": "a", "nodes": [], "edges": [{"from": "x", "to": "y", "semantics": "after-finish"}]}`, "no node holds the id x"},
		{`{"slug": "a", "nodes": [{"id": "x", "issue": 1}], "edges": [{"from": "x", "to": "x", "semantics": "after-finish"}]}`, "the graph holds a cycle: x -> x"},
		{`{"slug": "a", "nodes": [{"id": "x", "issue": 1}], "edges": [{"from": "x", "to": "x", "semantics": "soon"}]}`, "use after-finish, after-merge, or stacked-on"},
		{`{"slug": "a", "nodes": [{"id": "x", "issue": 1, "budgets": {"ok": "1", "bad key": "2"}}]}`, "is no budget name"},
	}
	for _, broken := range cases {
		must(t, os.WriteFile(campaignPathOf(s), []byte(broken.text), 0o644))
		code, _, stderr := s.run("campaign", "validate")
		if spec.ExitCode(code) != spec.GeneralError || !strings.Contains(stderr, broken.want) {
			t.Errorf("validate of %s exit = %d, stderr = %q, want the finding %q", broken.text, code, stderr, broken.want)
		}
	}
}

// The argument rules of the verbs: the verb list, the slug grammar, the
// flags of other verbs, the budget shape, the word bound of the read verbs,
// and the missing file outside a repository and inside one.
func TestCampaignArgumentRules(t *testing.T) {
	s := campaignScratch(t)
	s.run("campaign", "new", "audit")
	s.run("campaign", "add-node", "--id", "store", "--issue", "43")

	for _, argv := range [][]string{
		{"campaign"},
		{"campaign", "frobnicate"},
		{"campaign", "new"},
		{"campaign", "new", "Bad_Slug"},
		{"campaign", "new", "again", "--issue", "soon"},
		{"campaign", "show", "extra"},
		{"campaign", "add-node", "--issue", "44"},
		{"campaign", "add-node", "--id", "gate"},
		{"campaign", "add-node", "--id", "gate", "--issue", "44", "--budget", "novalue"},
		{"campaign", "add-node", "--id", "gate", "--issue", "44", "--budget", "rounds=3", "--budget", "rounds=4"},
		{"campaign", "add-node", "--id", "gate", "--issue", "44", "--from", "store"},
		{"campaign", "add-edge", "--to", "store", "--semantics", "after-finish"},
		{"campaign", "add-edge", "--from", "store", "--to", "store", "--semantics", "soon"},
		{"campaign", "add-edge", "--from", "store", "--to", "store", "--semantics", "after-finish", "--plan", "deep"},
	} {
		code, _, stderr := s.run(argv...)
		if spec.ExitCode(code) != spec.ArgError {
			t.Errorf("%v exit = %d, want %d: %s", argv[1:], code, spec.ArgError, stderr)
		}
		if !strings.Contains(stderr, "project help campaign") {
			t.Errorf("%v stderr names no help screen: %q", argv[1:], stderr)
		}
	}

	// the flags of another verb name the verb that owns them
	_, _, stderr := s.run("campaign", "add-edge", "--from", "store", "--to", "store", "--semantics", "after-finish", "--plan", "deep")
	if !strings.Contains(stderr, "--plan") || !strings.Contains(stderr, "add-node") {
		t.Errorf("a flag of another verb names no owner: %q", stderr)
	}

	// a missing file inside a repository answers not found
	code, _, stderr := s.run("campaign", "show", "--file", filepath.Join(s.main, "no-such.json"))
	if spec.ExitCode(code) != spec.NotFound || !strings.Contains(stderr, "no campaign file") {
		t.Errorf("missing file exit = %d, stderr = %q", code, stderr)
	}

	// outside a repository the default path resolves to nothing
	restore := chdir(t, s.home)
	code, _, stderr = s.run("campaign", "show")
	restore()
	if spec.ExitCode(code) != spec.NotFound || !strings.Contains(stderr, "no repository") {
		t.Errorf("outside a repository exit = %d, stderr = %q", code, stderr)
	}

	// an explicit file outside a repository still works
	path := filepath.Join(s.home, "camp.json")
	code, _, stderr = s.run("campaign", "new", "away", "--file", path)
	if spec.ExitCode(code) != spec.Success {
		t.Errorf("new with --file outside a repository exit = %d: %s", code, stderr)
	}
	if raw, err := os.ReadFile(path); err != nil || !strings.Contains(string(raw), "\"slug\": \"away\"") {
		t.Errorf("the file that --file named holds no campaign: %v", err)
	}
}
