package main

import (
	"fmt"
	"io"
	"strings"
	"time"

	"genixis/project/internal/backend"
	"genixis/project/internal/coord"
	"genixis/project/internal/spec"
)

// gitBackend is the worktree and branch layer of every subcommand.
var gitBackend backend.Backend = backend.NewGit()

// sessionArgs are the flags that open, add, and spawn share.
type sessionArgs struct {
	from           string
	verifiedTrunk  string // the --verified-trunk value, "" when the flag is absent: a base the caller verified against origin, so the claim fetches nothing and records no projectBase (issue #637)
	as             string
	plan           string // the --plan value, "" when the flag is absent
	planFlag       string // the value that a delegated call forwards: the flag, or the inherited plan
	headless       bool
	permissionMode string
	resume         string // the full session UUID that a headless spawn continues (issue #524)
	promptFile     string // the --prompt-file value, "" when the flag is absent: spawn reads the whole prompt from this file instead of the trailing words (issue #764)
	identity       string
	printSettings  bool
	// target and remoteDir are set when the dir argument delegates over
	// ssh. The rest of the flow runs on the remote host instead.
	target    string
	remoteDir string
}

// sessionResult is what a finished session command produced.
type sessionResult struct {
	// claim is the acquired claim: the branch and its worktree.
	claim coord.Claim
	// session names a headless background session.
	session string
	// sessionID is the id that `claude --bg` printed for a headless
	// session. `claude attach` and `claude stop` take it, and it names
	// exactly one session. A stopped session stays listed under its name
	// for about an hour. The name of a re-looped leg can name two sessions,
	// and the id is the only handle that cannot pick the wrong one
	// (issue #208).
	sessionID string
	// sessionUUID is the full session UUID of a headless session, read from
	// the session listing. `claude --resume` takes it, and it is the one
	// handle that continues a stopped session under its own id. The id that
	// `claude --bg` prints is the short form, and the harness accepts the
	// UUID alone (issue #524).
	sessionUUID string
	// warnings are the non-fatal diagnostics, for the envelope or stderr.
	warnings []spec.Warning
}

// parseSessionArgs splits flags from positionals. It mirrors the argparse
// call of the fish implementation: unknown flags and missing values are
// argument errors.
func parseSessionArgs(argv []string) (*sessionArgs, []string, *toolError) {
	args := &sessionArgs{}
	var positionals []string
	for i := 0; i < len(argv); i++ {
		arg := argv[i]
		var value string
		hasValue := false
		switch arg {
		case "--headless":
			args.headless = true
			continue
		case "--print-settings":
			args.printSettings = true
			continue
		case "--from", "--verified-trunk", "--as", "--plan", "--permission-mode", "--resume", "--prompt-file", "--identity":
			if i+1 >= len(argv) {
				return nil, nil, errArg("%s needs a value", arg)
			}
			i++
			value = argv[i]
			hasValue = true
		default:
			if strings.HasPrefix(arg, "--") {
				return nil, nil, errArg("unknown option %s", arg)
			}
			positionals = append(positionals, arg)
			continue
		}
		if !hasValue {
			continue
		}
		switch arg {
		case "--from":
			args.from = value
		case "--verified-trunk":
			args.verifiedTrunk = value
		case "--as":
			args.as = value
		case "--plan":
			args.plan = value
			args.planFlag = value
		case "--permission-mode":
			args.permissionMode = value
		case "--resume":
			args.resume = value
		case "--prompt-file":
			args.promptFile = value
		case "--identity":
			args.identity = value
		}
	}
	return args, positionals, nil
}

// cmdSession runs open, add, or spawn. add and spawn --headless are
// machine-facing: their outcome is one JSON envelope on stdout. The others
// are interactive and stay plain text.
func cmdSession(action string, argv []string, stdout, stderr io.Writer) spec.ExitCode {
	if helpFlag(argv) {
		printCommandDoc(stdout, action)
		return spec.Success
	}
	started := time.Now()
	args, positionals, err := parseSessionArgs(argv)
	if err != nil {
		return reportSession(action, false, stdout, stderr, started, nil, err)
	}
	machine := (action == "add" || (action == "spawn" && args.headless)) && !args.printSettings
	if err := validateSessionArgs(action, args, positionals); err != nil {
		return reportSession(action, machine, stdout, stderr, started, nil, err)
	}
	result, err := runSession(action, args, positionals, stdout, stderr)
	return reportSession(action, machine, stdout, stderr, started, result, err)
}

// reportSession turns the outcome of a session command into the plain-text
// or the envelope form. The machine switch and the warning print stay here.
// The envelope itself comes from emitEnvelope.
func reportSession(action string, machine bool, stdout, stderr io.Writer, started time.Time, result *sessionResult, err *toolError) spec.ExitCode {
	var warnings []spec.Warning
	var data any
	if result != nil {
		warnings = result.warnings
		if machine {
			fields := map[string]any{
				"branch":   result.claim.Branch,
				"worktree": result.claim.Worktree,
			}
			if result.session != "" {
				fields["session"] = result.session
			}
			if result.sessionID != "" {
				fields["session_id"] = result.sessionID
			}
			if result.sessionUUID != "" {
				fields["session_uuid"] = result.sessionUUID
			}
			data = fields
		}
	}
	if machine {
		return emitEnvelope(action, stdout, stderr, started, data, err, warnings)
	}
	code := spec.Success
	if err != nil {
		code = err.code
		printfDiag(stderr, "%s", err.err.Message)
	}
	for _, warning := range warnings {
		printfDiag(stderr, "%s", warning.Message)
	}
	return code
}

func validateSessionArgs(action string, args *sessionArgs, positionals []string) *toolError {
	if action != "open" && action != "add" && action != "spawn" {
		return errArg("unknown action %s", action)
	}
	if action == "add" && args.planFlag != "" {
		return errArg("add starts no session, so it takes no --plan")
	}
	if action == "add" && args.headless {
		return errArg("add starts no session, so it takes no --headless")
	}
	// a resumed session keeps its launch flags, the permission mode among
	// them (issue #524), so the resume belongs to the headless route alone.
	// The watched mode of a windowed route may never reach a session that a
	// plain leg started under a denying mode. An open window runs
	// interactive, with no session of the branch to continue.
	if args.resume != "" && action != "spawn" {
		return errArg("%s starts no headless session, so it takes no --resume", action)
	}
	if args.resume != "" && !args.headless {
		return errArg("--resume needs --headless: a resumed session keeps its launch flags, so a windowed route must not resume")
	}
	// --prompt-file (issue #764) carries a brief that a command line cannot
	// hold, for example one with a backtick. spawn alone takes it, because
	// open and add start no session from prompt words, and the file and the
	// trailing words name one prompt, so the two forms never mix.
	if args.promptFile != "" && action != "spawn" {
		return errArg("%s takes no --prompt-file; spawn alone reads its prompt from a file", action)
	}
	if args.promptFile != "" && len(positionals) > 2 {
		return errArg("--prompt-file and the prompt words name one prompt; pass one of them")
	}
	// --verified-trunk (issue #637) asserts a base that the caller verified
	// against origin with its own fetch: the dispatcher sweep does so before
	// every spawn. spawn alone takes it, because a person runs add and open
	// and fetches on their own.
	if args.verifiedTrunk != "" && action != "spawn" {
		return errArg("%s takes no --verified-trunk; spawn alone asserts a base the caller verified", action)
	}
	if args.from != "" && args.verifiedTrunk != "" {
		return errArg("--from and --verified-trunk both name a base; pass one of them")
	}
	if args.as != "" && strings.Contains(args.as, "/") {
		return errArg("--as is a directory name, so it can't contain /")
	}
	if len(positionals) > 2 && action != "spawn" {
		return errArg("too many arguments")
	}
	if (args.from != "" || args.verifiedTrunk != "" || args.as != "") && len(positionals) < 2 {
		return errArg("--from, --verified-trunk, and --as need a branch")
	}
	if action != "open" && len(positionals) < 2 {
		return errArg("%s needs a <dir> and a <branch>; run `project help %s`", action, action)
	}
	if action == "spawn" && len(positionals) < 3 && args.promptFile == "" {
		return errArg("spawn needs a prompt after the branch, or a --prompt-file")
	}
	return nil
}

// warn records a non-fatal diagnostic and prints it at once for the
// plain-text paths.
func warn(result *sessionResult, code, format string, args ...any) {
	message := fmt.Sprintf(format, args...)
	if result != nil {
		result.warnings = append(result.warnings, spec.Warning{Code: code, Message: message})
	}
}
