package main

import (
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"sort"
	"strconv"
	"strings"

	"genixis/project/internal/spec"
)

// This file is the campaign store of the repository (docs/campaigns.md): the
// work graph of one campaign as one JSON file on the branch of the campaign.
// The read verbs print the graph, its mermaid view, and the findings of the
// artifact. The write verbs write the file only, and every write leaves a
// valid artifact: the caller commits the write on the campaign branch, so a
// re-plan lands as a push and the git history of the branch is the audit log.

// campaignName is the grammar of the slug of a campaign, the id of a node,
// the name of a plan, the word of a role, and the key of a budget: lowercase
// letters, digits, and hyphens, with no hyphen at an end. The ids reach the
// mermaid view, so the grammar keeps the view renderable.
var campaignName = regexp.MustCompile(`^[a-z0-9]+(-[a-z0-9]+)*$`)

// campaignSemantics holds the three semantics of an edge. after-finish: the
// target runs after the issue of the source closes. after-merge: the target
// runs after the pull request of the source merges. stacked-on: the branch
// of the target stacks on the branch of the source.
var campaignSemantics = map[string]bool{
	"after-finish": true,
	"after-merge":  true,
	"stacked-on":   true,
}

// campaignFile is the parsed campaign.json of a campaign branch.
type campaignFile struct {
	Slug  string         `json:"slug"`
	Issue int            `json:"issue,omitempty"`
	Nodes []campaignNode `json:"nodes"`
	Edges []campaignEdge `json:"edges"`
}

// campaignNode is one node of the graph: the work of one issue inside the
// campaign, with the plan, the role, and the budgets of its legs.
type campaignNode struct {
	ID      string            `json:"id"`
	Issue   int               `json:"issue"`
	Plan    string            `json:"plan,omitempty"`
	Role    string            `json:"role,omitempty"`
	Budgets map[string]string `json:"budgets,omitempty"`
}

// campaignEdge is one edge of the graph: the source blocks the target, with
// one semantics.
type campaignEdge struct {
	From      string `json:"from"`
	To        string `json:"to"`
	Semantics string `json:"semantics"`
}

// cmdCampaign implements `project campaign`: show, validate, view, new,
// add-node, and add-edge on the campaign file of the current directory.
func cmdCampaign(argv []string, stdout, stderr io.Writer) spec.ExitCode {
	if helpFlag(argv) {
		printCommandDoc(stdout, "campaign")
		return spec.Success
	}
	if len(argv) == 0 {
		return fail(stderr, spec.ArgError, "campaign needs a verb (see project help campaign)")
	}
	switch argv[0] {
	case "show":
		return campaignShow(argv[1:], stdout, stderr)
	case "validate":
		return campaignValidate(argv[1:], stdout, stderr)
	case "view":
		return campaignView(argv[1:], stdout, stderr)
	case "new":
		return campaignNew(argv[1:], stderr)
	case "add-node":
		return campaignAddNode(argv[1:], stderr)
	case "add-edge":
		return campaignAddEdge(argv[1:], stderr)
	default:
		return fail(stderr, spec.ArgError, "unknown campaign verb %s (see project help campaign)", argv[0])
	}
}

// readCampaign parses one campaign file under the strict schema: a key that
// the schema does not name is an error, because the artifact routes the loop
// and an unknown key reads as a typo of a known one.
func readCampaign(path string) (campaignFile, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return campaignFile{}, err
	}
	var file campaignFile
	dec := json.NewDecoder(strings.NewReader(string(raw)))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&file); err != nil {
		return campaignFile{}, fmt.Errorf("campaign schema: %v", err)
	}
	if dec.More() {
		return campaignFile{}, fmt.Errorf("campaign schema: content trails the JSON object")
	}
	if file.Nodes == nil {
		file.Nodes = []campaignNode{}
	}
	if file.Edges == nil {
		file.Edges = []campaignEdge{}
	}
	return file, nil
}

// writeCampaign writes one campaign file in the fixed shape: two-space
// indent, the keys in their declared order, the budgets in sorted key order,
// and one trailing newline. The shape is deterministic, so the view of a
// file never drifts between writes.
func writeCampaign(path string, file campaignFile) error {
	if file.Nodes == nil {
		file.Nodes = []campaignNode{}
	}
	if file.Edges == nil {
		file.Edges = []campaignEdge{}
	}
	data, err := json.MarshalIndent(file, "", "  ")
	if err != nil {
		return err
	}
	data = append(data, '\n')
	return os.WriteFile(path, data, 0o644)
}

// loadCampaign reads one campaign file for a verb: a missing file answers
// the not-found code, and a file that breaks the schema answers the general
// error.
func loadCampaign(path string, stderr io.Writer) (campaignFile, spec.ExitCode) {
	file, err := readCampaign(path)
	if err != nil {
		if os.IsNotExist(err) {
			return file, fail(stderr, spec.NotFound, "no campaign file %s", path)
		}
		return file, fail(stderr, spec.GeneralError, "campaign: %v", err)
	}
	return file, spec.Success
}

// campaignFindings checks the whole artifact and returns one line per
// finding: the grammar of every name, the unique ids and issues, the edges
// that name no node, the pairs that repeat, and the cycles of the graph.
func campaignFindings(file campaignFile) []string {
	var findings []string
	if !campaignName.MatchString(file.Slug) {
		findings = append(findings, fmt.Sprintf("the slug %s is no campaign slug: use lowercase letters, digits, and hyphens", file.Slug))
	}
	if file.Issue < 0 {
		findings = append(findings, "the campaign issue is no issue number")
	}
	ids := map[string]bool{}
	issues := map[int]string{}
	for _, node := range file.Nodes {
		if !campaignName.MatchString(node.ID) {
			findings = append(findings, fmt.Sprintf("the node id %s is no id: use lowercase letters, digits, and hyphens", node.ID))
		}
		if ids[node.ID] {
			findings = append(findings, fmt.Sprintf("two nodes hold the id %s", node.ID))
		}
		ids[node.ID] = true
		if node.Issue < 1 {
			findings = append(findings, fmt.Sprintf("the node %s names no issue: one node holds the work of one issue", node.ID))
		} else if other, held := issues[node.Issue]; held {
			findings = append(findings, fmt.Sprintf("the nodes %s and %s name one issue, %d", other, node.ID, node.Issue))
		} else {
			issues[node.Issue] = node.ID
		}
		if node.Plan != "" && !campaignName.MatchString(node.Plan) {
			findings = append(findings, fmt.Sprintf("the plan %s of the node %s is no plan name: use lowercase letters, digits, and hyphens", node.Plan, node.ID))
		}
		if node.Role != "" && !campaignName.MatchString(node.Role) {
			findings = append(findings, fmt.Sprintf("the role %s of the node %s is no role word: use lowercase letters, digits, and hyphens", node.Role, node.ID))
		}
		for _, name := range sortedKeys(node.Budgets) {
			if !campaignName.MatchString(name) {
				findings = append(findings, fmt.Sprintf("the budget %s of the node %s is no budget name: use lowercase letters, digits, and hyphens", name, node.ID))
			}
			if strings.TrimSpace(node.Budgets[name]) == "" {
				findings = append(findings, fmt.Sprintf("the budget %s of the node %s holds no value", name, node.ID))
			}
		}
	}
	pairs := map[string]bool{}
	for _, edge := range file.Edges {
		if !ids[edge.From] {
			findings = append(findings, fmt.Sprintf("the edge from %s to %s dangles: no node holds the id %s", edge.From, edge.To, edge.From))
		}
		if !ids[edge.To] {
			findings = append(findings, fmt.Sprintf("the edge from %s to %s dangles: no node holds the id %s", edge.From, edge.To, edge.To))
		}
		if !campaignSemantics[edge.Semantics] {
			findings = append(findings, fmt.Sprintf("the edge from %s to %s holds the semantics %s: use after-finish, after-merge, or stacked-on", edge.From, edge.To, edge.Semantics))
		}
		pair := edge.From + "\x00" + edge.To
		if pairs[pair] {
			findings = append(findings, fmt.Sprintf("two edges join %s and %s", edge.From, edge.To))
		}
		pairs[pair] = true
	}
	return append(findings, campaignCycles(file)...)
}

// sortedKeys returns the keys of a string map in sorted order, so a walk
// over budgets and a walk over graph nodes give one deterministic order.
func sortedKeys(m map[string]string) []string {
	keys := make([]string, 0, len(m))
	for key := range m {
		keys = append(keys, key)
	}
	sort.Strings(keys)
	return keys
}

// campaignCycles walks the directed graph of the edges and returns one
// finding per cycle, with the path of the cycle in it. The walk sorts the
// ids and the neighbors, so each finding names one stable path. A gray node
// sits on the walk stack. A gray neighbor is an edge that closes a cycle,
// and the stack names the path of the cycle. The walk pops each frame and
// marks each visited node black, so a cycle leaves no stale path behind.
func campaignCycles(file campaignFile) []string {
	neighbors := map[string][]string{}
	var ids []string
	seen := map[string]bool{}
	for _, node := range file.Nodes {
		if !seen[node.ID] {
			seen[node.ID] = true
			ids = append(ids, node.ID)
		}
	}
	for _, edge := range file.Edges {
		if !seen[edge.From] {
			seen[edge.From] = true
			ids = append(ids, edge.From)
		}
		neighbors[edge.From] = append(neighbors[edge.From], edge.To)
	}
	sort.Strings(ids)
	for _, list := range neighbors {
		sort.Strings(list)
	}
	const (
		white = 0
		gray  = 1
		black = 2
	)
	state := make(map[string]int)
	var stack []string
	var findings []string
	var visit func(id string)
	visit = func(id string) {
		state[id] = gray
		stack = append(stack, id)
		for _, next := range neighbors[id] {
			switch state[next] {
			case white:
				visit(next)
			case gray:
				cycle := append([]string{}, stack[slices.Index(stack, next):]...)
				findings = append(findings, "the graph holds a cycle: "+strings.Join(append(cycle, next), " -> "))
			}
		}
		stack = stack[:len(stack)-1]
		state[id] = black
	}
	for _, id := range ids {
		if state[id] != white {
			continue
		}
		visit(id)
	}
	return findings
}

// campaignPath resolves the file argument of a verb: --file names any path,
// and the default is campaign.json at the root of the repository of the
// current directory, the place that the branch of a campaign holds it.
func campaignPath(flag string, stderr io.Writer) (string, bool) {
	if flag != "" {
		return flag, true
	}
	root := gitTopLevel(cwd())
	if root == "" {
		fail(stderr, spec.NotFound, "no repository at %s: name the file with --file (see project help campaign)", cwd())
		return "", false
	}
	return filepath.Join(root, "campaign.json"), true
}

// campaignFlags holds the parsed arguments of the campaign verbs.
type campaignFlags struct {
	file      string
	slug      string
	id        string
	from      string
	to        string
	semantics string
	issue     int
	plan      string
	role      string
	budgets   []string
}

// campaignFlagVerbs names the verbs that a flag of one verb alone serves. A
// flag with no entry serves every verb: --file alone.
var campaignFlagVerbs = map[string][]string{
	"--issue":     {"new", "add-node"},
	"--id":        {"add-node"},
	"--plan":      {"add-node"},
	"--role":      {"add-node"},
	"--budget":    {"add-node"},
	"--from":      {"add-edge"},
	"--to":        {"add-edge"},
	"--semantics": {"add-edge"},
}

// parseCampaignFlags reads the argument form of one verb: the flags with
// their values, then the positional words. kind names the verb in the error
// lines, and words bounds the positional words that the verb takes. A flag
// of another verb is an argument error that names the flag and the verb, so
// no value lands in silence.
func parseCampaignFlags(kind string, argv []string, words int, stderr io.Writer) (campaignFlags, bool) {
	var flags campaignFlags
	var positional []string
	endOfOptions := false
	for i := 0; i < len(argv); i++ {
		arg := argv[i]
		if endOfOptions || !strings.HasPrefix(arg, "-") || arg == "-" {
			positional = append(positional, arg)
			continue
		}
		switch arg {
		case "--":
			endOfOptions = true
		case "--file", "--issue", "--id", "--plan", "--role", "--budget", "--from", "--to", "--semantics":
			if owners, owned := campaignFlagVerbs[arg]; owned && !slices.Contains(owners, kind) {
				fail(stderr, spec.ArgError, "campaign %s takes no %s: it is a flag of %s alone (see project help campaign)", kind, arg, strings.Join(owners, " and "))
				return flags, false
			}
			if i+1 >= len(argv) {
				fail(stderr, spec.ArgError, "campaign %s gives no value for %s (see project help campaign)", kind, arg)
				return flags, false
			}
			i++
			value := argv[i]
			switch arg {
			case "--file":
				flags.file = value
			case "--id":
				flags.id = value
			case "--plan":
				flags.plan = value
			case "--role":
				flags.role = value
			case "--from":
				flags.from = value
			case "--to":
				flags.to = value
			case "--semantics":
				flags.semantics = value
			case "--issue":
				n, err := strconv.Atoi(value)
				if err != nil || n < 0 {
					fail(stderr, spec.ArgError, "issue %s is no issue number (see project help campaign)", value)
					return flags, false
				}
				flags.issue = n
			case "--budget":
				flags.budgets = append(flags.budgets, value)
			}
		default:
			fail(stderr, spec.ArgError, "unknown option %s (see project help campaign)", arg)
			return flags, false
		}
	}
	if len(positional) > words {
		if words == 0 {
			fail(stderr, spec.ArgError, "campaign %s takes no word (see project help campaign)", kind)
		} else {
			fail(stderr, spec.ArgError, "campaign %s takes one word, not %d (see project help campaign)", kind, len(positional))
		}
		return flags, false
	}
	if words > 0 && len(positional) == 1 {
		flags.slug = positional[0]
	}
	return flags, true
}

// campaignCount words one count with its noun: 1 node, 2 nodes.
func campaignCount(n int, noun string) string {
	if n == 1 {
		return fmt.Sprintf("%d %s", n, noun)
	}
	return fmt.Sprintf("%d %ss", n, noun)
}

// campaignShow implements `project campaign show`: the head of the campaign,
// one line per node in file order, and one line per edge in file order.
func campaignShow(argv []string, stdout, stderr io.Writer) spec.ExitCode {
	flags, ok := parseCampaignFlags("show", argv, 0, stderr)
	if !ok {
		return spec.ArgError
	}
	path, ok := campaignPath(flags.file, stderr)
	if !ok {
		return spec.NotFound
	}
	file, code := loadCampaign(path, stderr)
	if code != spec.Success {
		return code
	}
	head := fmt.Sprintf("%s — %s, %s", file.Slug, campaignCount(len(file.Nodes), "node"), campaignCount(len(file.Edges), "edge"))
	if file.Issue >= 1 {
		head = fmt.Sprintf("%s — issue %d — %s, %s", file.Slug, file.Issue, campaignCount(len(file.Nodes), "node"), campaignCount(len(file.Edges), "edge"))
	}
	fmt.Fprintf(stdout, "%s\n", head)
	for _, node := range file.Nodes {
		line := fmt.Sprintf("%s  issue %d", node.ID, node.Issue)
		if node.Plan != "" {
			line += fmt.Sprintf("  plan %s", node.Plan)
		}
		if node.Role != "" {
			line += fmt.Sprintf("  role %s", node.Role)
		}
		if len(node.Budgets) > 0 {
			var parts []string
			for _, name := range sortedKeys(node.Budgets) {
				parts = append(parts, name+"="+node.Budgets[name])
			}
			line += "  budgets " + strings.Join(parts, ",")
		}
		fmt.Fprintf(stdout, "%s\n", line)
	}
	for _, edge := range file.Edges {
		fmt.Fprintf(stdout, "%s --%s--> %s\n", edge.From, edge.Semantics, edge.To)
	}
	return spec.Success
}

// campaignValidate implements `project campaign validate`: one line per
// finding on stderr, or one ok line on stdout.
func campaignValidate(argv []string, stdout, stderr io.Writer) spec.ExitCode {
	flags, ok := parseCampaignFlags("validate", argv, 0, stderr)
	if !ok {
		return spec.ArgError
	}
	path, ok := campaignPath(flags.file, stderr)
	if !ok {
		return spec.NotFound
	}
	file, code := loadCampaign(path, stderr)
	if code != spec.Success {
		return code
	}
	findings := campaignFindings(file)
	if len(findings) == 0 {
		fmt.Fprintf(stdout, "%s: %s, %s, no finding\n", file.Slug, campaignCount(len(file.Nodes), "node"), campaignCount(len(file.Edges), "edge"))
		return spec.Success
	}
	for _, finding := range findings {
		fmt.Fprintf(stderr, "project: %s\n", finding)
	}
	return spec.GeneralError
}

// campaignView implements `project campaign view`: the mermaid flowchart of
// the graph on stdout.
func campaignView(argv []string, stdout, stderr io.Writer) spec.ExitCode {
	flags, ok := parseCampaignFlags("view", argv, 0, stderr)
	if !ok {
		return spec.ArgError
	}
	path, ok := campaignPath(flags.file, stderr)
	if !ok {
		return spec.NotFound
	}
	file, code := loadCampaign(path, stderr)
	if code != spec.Success {
		return code
	}
	fmt.Fprint(stdout, campaignMermaid(file))
	return spec.Success
}

// campaignMermaid renders the mermaid flowchart of the graph: the nodes in
// sorted id order, each labeled with its issue, and the edges in sorted
// from-then-to order, each labeled with its semantics. The output is
// deterministic, so the committed view of a campaign branch regenerates
// byte for byte (docs/campaigns.md).
func campaignMermaid(file campaignFile) string {
	byID := map[string]campaignNode{}
	ids := make([]string, 0, len(file.Nodes))
	for _, node := range file.Nodes {
		if _, held := byID[node.ID]; !held {
			ids = append(ids, node.ID)
		}
		byID[node.ID] = node
	}
	sort.Strings(ids)
	edges := append([]campaignEdge(nil), file.Edges...)
	sort.Slice(edges, func(i, j int) bool {
		if edges[i].From != edges[j].From {
			return edges[i].From < edges[j].From
		}
		return edges[i].To < edges[j].To
	})
	var b strings.Builder
	b.WriteString("flowchart TD\n")
	for _, id := range ids {
		fmt.Fprintf(&b, "  %s[%q]\n", id, fmt.Sprintf("%s #%d", id, byID[id].Issue))
	}
	for _, edge := range edges {
		fmt.Fprintf(&b, "  %s -->|%s| %s\n", edge.From, edge.Semantics, edge.To)
	}
	return b.String()
}

// campaignNew implements `project campaign new <slug>`: it writes a fresh
// campaign file with no nodes and no edges.
func campaignNew(argv []string, stderr io.Writer) spec.ExitCode {
	flags, ok := parseCampaignFlags("new", argv, 1, stderr)
	if !ok {
		return spec.ArgError
	}
	if flags.slug == "" {
		return fail(stderr, spec.ArgError, "campaign new needs a slug (see project help campaign)")
	}
	if !campaignName.MatchString(flags.slug) {
		return fail(stderr, spec.ArgError, "slug %s is no campaign slug: use lowercase letters, digits, and hyphens (see project help campaign)", flags.slug)
	}
	path, ok := campaignPath(flags.file, stderr)
	if !ok {
		return spec.NotFound
	}
	if info, err := os.Stat(path); err == nil && !info.IsDir() {
		return fail(stderr, spec.GeneralError, "the campaign file %s exists", path)
	}
	file := campaignFile{Slug: flags.slug, Issue: flags.issue}
	if err := writeCampaign(path, file); err != nil {
		return fail(stderr, spec.GeneralError, "campaign: %v", err)
	}
	printfDiag(stderr, "campaign: wrote %s", path)
	return spec.Success
}

// campaignAddNode implements `project campaign add-node`: it appends one
// node, and the write only lands when the artifact holds no finding after
// the append.
func campaignAddNode(argv []string, stderr io.Writer) spec.ExitCode {
	flags, ok := parseCampaignFlags("add-node", argv, 0, stderr)
	if !ok {
		return spec.ArgError
	}
	if flags.id == "" {
		return fail(stderr, spec.ArgError, "campaign add-node needs --id (see project help campaign)")
	}
	if flags.issue < 1 {
		return fail(stderr, spec.ArgError, "campaign add-node needs --issue: one node holds the work of one issue (see project help campaign)")
	}
	node := campaignNode{ID: flags.id, Issue: flags.issue, Plan: flags.plan, Role: flags.role}
	for _, budget := range flags.budgets {
		name, value, held := strings.Cut(budget, "=")
		if !held || !campaignName.MatchString(name) || strings.TrimSpace(value) == "" {
			return fail(stderr, spec.ArgError, "budget %s is no budget: use name=value, a name of lowercase letters, digits, and hyphens, and a value (see project help campaign)", budget)
		}
		if node.Budgets == nil {
			node.Budgets = map[string]string{}
		}
		if _, held := node.Budgets[name]; held {
			return fail(stderr, spec.ArgError, "budget %s repeats: one budget name holds one value (see project help campaign)", name)
		}
		node.Budgets[name] = value
	}
	path, ok := campaignPath(flags.file, stderr)
	if !ok {
		return spec.NotFound
	}
	file, code := loadCampaign(path, stderr)
	if code != spec.Success {
		return code
	}
	file.Nodes = append(file.Nodes, node)
	if !campaignWriteValid(path, file, stderr) {
		return spec.GeneralError
	}
	printfDiag(stderr, "campaign: wrote %s", path)
	return spec.Success
}

// campaignAddEdge implements `project campaign add-edge`: it appends one
// edge, and the write only lands when the artifact holds no finding after
// the append.
func campaignAddEdge(argv []string, stderr io.Writer) spec.ExitCode {
	flags, ok := parseCampaignFlags("add-edge", argv, 0, stderr)
	if !ok {
		return spec.ArgError
	}
	if flags.from == "" || flags.to == "" {
		return fail(stderr, spec.ArgError, "campaign add-edge needs --from and --to (see project help campaign)")
	}
	if !campaignSemantics[flags.semantics] {
		return fail(stderr, spec.ArgError, "semantics %s is neither after-finish, after-merge, nor stacked-on (see project help campaign)", flags.semantics)
	}
	path, ok := campaignPath(flags.file, stderr)
	if !ok {
		return spec.NotFound
	}
	file, code := loadCampaign(path, stderr)
	if code != spec.Success {
		return code
	}
	file.Edges = append(file.Edges, campaignEdge{From: flags.from, To: flags.to, Semantics: flags.semantics})
	if !campaignWriteValid(path, file, stderr) {
		return spec.GeneralError
	}
	printfDiag(stderr, "campaign: wrote %s", path)
	return spec.Success
}

// campaignWriteValid writes the campaign file only when the artifact holds
// no finding: a refused write changes no file, so the branch never holds an
// invalid artifact through a verb.
func campaignWriteValid(path string, file campaignFile, stderr io.Writer) bool {
	findings := campaignFindings(file)
	if len(findings) > 0 {
		for _, finding := range findings {
			fmt.Fprintf(stderr, "project: %s\n", finding)
		}
		return false
	}
	if err := writeCampaign(path, file); err != nil {
		fmt.Fprintf(stderr, "project: campaign: %v\n", err)
		return false
	}
	return true
}
