package main

import (
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"

	"genixis/project/internal/coord"
	"genixis/project/internal/identity"
	"genixis/project/internal/settings"
	"genixis/project/internal/spec"
)

// runSession is the shared flow of open, add, and spawn: resolve the
// project, acquire the claim on the branch (the worktree), set the identity
// of the leg, and hand over to the action-specific ending.
func runSession(action string, args *sessionArgs, positionals []string, stdout, stderr io.Writer) (*sessionResult, *toolError) {
	result := &sessionResult{}
	// a spawn without --plan inherits the plan of the session that runs it,
	// which PROJECT_PLAN in the environment names. The --plan none value
	// starts no plan, and the empty PROJECT_PLAN it writes stops a child of
	// that session from inheriting one
	if args.plan == "" && action == "spawn" && os.Getenv("PROJECT_PLAN") != "" {
		args.plan = os.Getenv("PROJECT_PLAN")
		args.planFlag = args.plan
	}

	// scp-style delegation: user@host:<dir> runs on that host over ssh.
	// Only open and spawn delegate. The remote form needs an existing
	// project, because the questions below have no terminal to answer them.
	if len(positionals) > 0 {
		if hostPart, dir, ok := delegationForm(positionals[0]); ok {
			if !strings.Contains(hostPart, "@") {
				return nil, errArg("%s names a host but no user; write user@%s", hostPart, positionals[0])
			}
			if action == "add" {
				return nil, errArg("the user@host: form works with open and spawn only")
			}
			if dir == "" || dir == "." {
				return nil, errArg("%s names no project after the host", positionals[0])
			}
			args.target = hostPart
			args.remoteDir = dir
			if err := delegate(action, args, positionals); err != nil {
				return nil, asToolError(err)
			}
			return result, nil
		}
	}

	// the memory gate (issue 267): a spawn starts a session that fills host
	// memory, and a spawn refused here leaves no worktree behind. The gate
	// sits after the delegation, so a delegated spawn reads the memory of the
	// host that runs the session. A --print-settings probe, which starts
	// nothing, passes without a read.
	if action == "spawn" && !args.printSettings {
		if err := memoryGate("spawn"); err != nil {
			return nil, err
		}
	}

	// plan resolution: the empty value means no plan. The value none is
	// reserved and starts no plan, so a plan file named none is not
	// reachable
	planName := ""
	var plan *settings.Plan
	if args.plan != "" && args.plan != "none" {
		planName = args.plan
		loaded, err := loadPlan(planName)
		if err != nil {
			return nil, err
		}
		plan = loaded
	}

	dirArgValue := ""
	if len(positionals) > 0 {
		dirArgValue = positionals[0]
	}
	branch := ""
	if len(positionals) > 1 {
		branch = positionals[1]
	}
	prompt := ""
	if args.promptFile != "" {
		// the file is read before any worktree work, so a missing file
		// leaves no claim behind, and a trailing newline of the file is
		// no part of the brief (issue #764)
		raw, readErr := os.ReadFile(args.promptFile)
		if readErr != nil {
			if os.IsNotExist(readErr) {
				return nil, errNotFound("--prompt-file %s doesn't exist", args.promptFile)
			}
			return nil, wrapGeneral(readErr)
		}
		prompt = strings.TrimRight(string(raw), "\r\n")
		if strings.TrimSpace(prompt) == "" {
			return nil, errArg("--prompt-file %s holds no prompt", args.promptFile)
		}
	} else if len(positionals) > 2 {
		prompt = strings.Join(positionals[2:], " ")
	}

	dir, err := dirArg(dirArgValue)
	if err != nil {
		return nil, wrapGeneral(err)
	}
	here := gitTopLevel(cwd())

	// pointed at one of a project's checkouts (for example `project open`
	// inside one): open that one
	if info, statErr := os.Stat(dir); statErr == nil && info.IsDir() &&
		isProjectDir(filepath.Dir(dir)) && !isProjectDir(dir) {
		if filepath.Base(dir) != "main" && branch == "" {
			branch = gitBackend.CurrentBranch(dir)
		}
		dir = filepath.Dir(dir)
	}
	mainDir := filepath.Join(dir, "main")

	if _, statErr := os.Stat(dir); os.IsNotExist(statErr) {
		// a delegated call cannot answer the question below: its ssh has no
		// terminal to read
		if os.Getenv("PROJECT_REMOTE_ARGV") != "" {
			return nil, errNotFound("%s doesn't exist here; ssh in and create it, then delegate", dir)
		}
		if err := createProject(dir, stderr); err != nil {
			return nil, err
		}
	} else if !isProjectDir(dir) {
		if _, gitErr := os.Stat(filepath.Join(dir, ".git")); gitErr != nil {
			return nil, errNotFound("%s is not a project (no main/ checkout)", dir)
		}
		// a delegated call cannot answer the question below, and a plain
		// repo would end in an ide window that attaches, which has no
		// terminal to attach to
		if os.Getenv("PROJECT_REMOTE_ARGV") != "" {
			return nil, errNotFound("%s is a plain repo here; ssh in and convert it, then delegate", dir)
		}
		// a plain repo: offer to convert it, unless that was declined for
		// good
		if gitBackend.ConfigGet(dir, "project.convert") != "false" {
			answer := ask(stderr, "%s is a plain repo; convert it to a project? [y/N/never] ", dir)
			switch strings.ToLower(answer) {
			case "y", "yes":
				if code := cmdConvert([]string{dir}, stdout, stderr); code != spec.Success {
					return nil, errGeneral("convert failed")
				}
			case "never":
				if err := gitBackend.ConfigSet(dir, "project.convert", "false"); err != nil {
					return nil, wrapGeneral(err)
				}
				printfDiag(stderr, "won't ask again; undo with `git -C %s config --unset project.convert`", dir)
			}
		}
		// still plain: open it as it is, but branches need the project
		// layout
		if !isProjectDir(dir) {
			if branch != "" {
				return nil, errNotFound("%s is a plain repo, so it can't open branches as worktrees", dir)
			}
			if args.plan != "" {
				return nil, errArg("%s is a plain repo, so it can't start a session with --plan", dir)
			}
			if err := ideBuild([]string{dir}, stderr, false, ""); err != nil {
				return nil, err
			}
			return result, nil
		}
	}

	project := filepath.Base(dir)
	// one Claude memory for the whole project, shared by main and its
	// worktrees and kept after close (transcripts stay per path in ~/.claude)
	if err := os.MkdirAll(filepath.Join(dir, ".claude", "memory"), 0o755); err != nil {
		return nil, wrapGeneral(err)
	}
	memoryDir := filepath.Join(dir, ".claude", "memory")
	// every checkout that a session command touches starts with its
	// .scratch, main/ here and the worktree of the claim below (issue 661)
	ensureScratch(mainDir)

	// --print-settings prints the settings value on stdout and stops before
	// any session starts: every path below builds its settings and then asks
	// this one question
	settingsExit := func(claudeArgs []string) bool {
		if !args.printSettings {
			return false
		}
		fmt.Fprintln(stdout, claudeArgs[1])
		return true
	}

	if branch == "" {
		// catch up with upstream without holding up the window:
		// fast-forward only, so local work is safe
		pullBehind(mainDir)
		warmDirenv(mainDir)
		claudeArgs := []string{"--settings", string(settings.Build(sessionSettings(memoryDir, nil, plan, nil, planName)))}
		if settingsExit(claudeArgs) {
			return result, nil
		}
		if err := ideOpen(stderr, project, dir, planName, mainDir, append([]string{"main"}, claudeArgs...), planOAuthTokenFile(plan)); err != nil {
			return nil, asToolError(err)
		}
		return result, nil
	}

	// the claim: an existing worktree of the branch wins. Else the path is
	// <dir>/<name>, the branch with / as -, unless --as names one
	worktrees, err := gitBackend.Worktrees(mainDir)
	if err != nil {
		return nil, wrapGeneral(err)
	}
	tree := worktreeOfBranch(worktrees, branch, "")
	if tree == "" {
		name := args.as
		if name == "" {
			name = strings.ReplaceAll(branch, "/", "-")
		}
		tree = filepath.Join(dir, name)
	}

	// the identity of the leg, resolved before anything is claimed. A
	// repository whose settings resolve an ssh command beside the one that
	// the environment already holds refuses here. The refusal leaves no
	// worktree behind (issue 766). The refusal is a permission denial,
	// because only the owner can remove the legacy env block of the served
	// repository. A retry would hit the same conflict.
	legIdentity, idErr := identity.Resolve(gitBackend, mainDir, args.identity)
	if idErr != nil {
		var conflict *identity.TransportConflictError
		if errors.As(idErr, &conflict) {
			return nil, errPermission("%s", idErr)
		}
		return nil, wrapGeneral(idErr)
	}

	if _, statErr := os.Stat(tree); os.IsNotExist(statErr) {
		claim, acqErr := acquireClaim(action, dir, mainDir, tree, branch, args, here, result)
		if acqErr != nil {
			return nil, acqErr
		}
		result.claim = claim
	} else if action == "open" {
		// catch up with upstream without holding up the window
		pullBehind(tree)
	}
	result.claim = coord.Claim{Branch: branch, Worktree: tree}
	// the worktree of the claim starts with its .scratch, made or opened
	// (issue 661)
	ensureScratch(tree)

	// the identity is also applied to a worktree that already exists. Git
	// then applies it to every process in the worktree, not only to the
	// shells that the agent session starts
	if err := identity.Apply(gitBackend, mainDir, tree, legIdentity); err != nil {
		return nil, wrapGeneral(err)
	}

	if action == "add" {
		return result, nil
	}

	// main/.git is outside the worktree, so the agent's reads of its own
	// git metadata would prompt. Allow every entry there (as found now) but
	// other worktrees' metadata, and deny edits
	gitDir, err := runCmd(tree, nil, "git", "rev-parse", "--absolute-git-dir")
	if err != nil {
		return nil, wrapGeneral(err)
	}
	mainGit := filepath.Join(mainDir, ".git")
	reads := settings.DiscoverReads(gitDir, mainGit)

	if action == "spawn" {
		spawnSettings := sessionSettings(memoryDir,
			treePermissions(tree, reads, mainGit, result),
			plan, settings.SpawnMarkers(args.headless), planName)
		claudeArgs := []string{"--settings", string(settings.Build(spawnSettings))}
		if settingsExit(claudeArgs) {
			return result, nil
		}
		if args.permissionMode != "" {
			claudeArgs = append(claudeArgs, "--permission-mode", args.permissionMode)
		}
		if args.resume != "" {
			// claude --resume <uuid> --bg continues the session under its own
			// id. It can also start a copy under a new id with one note line
			// (harness build 2.1.257 or newer). The session keeps its launch
			// flags, so the settings and the mode ride along as they were
			// (issue #524). The kept launch state holds the isolation switch
			// with them: neither the settings pair nor the process pair of
			// this call reached a session whose recording predates the switch
			// on the runs of record (issue 823), so the dispatcher resumes
			// only recordings whose session started under the switch
			claudeArgs = append(claudeArgs, "--resume", args.resume)
		}
		if !args.headless {
			return spawnWindowed(stderr, result, project, tree, branch, claudeArgs, prompt, planOAuthTokenFile(plan))
		}
		return spawnHeadless(stderr, result, tree, project, branch, claudeArgs, prompt, planOAuthTokenFile(plan))
	}

	// open with a branch: the session settings carry the same permission
	// rules as a spawn, but no session markers
	openSettings := sessionSettings(memoryDir,
		treePermissions(tree, reads, mainGit, result),
		plan, nil, planName)
	claudeArgs := []string{"--settings", string(settings.Build(openSettings))}
	if settingsExit(claudeArgs) {
		return result, nil
	}
	warmDirenv(tree)
	if err := ideOpen(stderr, project, dir, planName, tree, append([]string{branch}, claudeArgs...), planOAuthTokenFile(plan)); err != nil {
		return nil, asToolError(err)
	}
	return result, nil
}

// planOAuthTokenFile names the OAuth token file of a plan, and the empty
// string under no plan and under the tokenFile form. It is the one value of
// a plan that the settings bytes never carry: the session-start paths read
// the file and export its content into the environment of the claude call
// (issue 995).
func planOAuthTokenFile(plan *settings.Plan) string {
	if plan == nil {
		return ""
	}
	return plan.OAuthTokenFile
}

// asToolError passes a toolError through and classifies anything else as a
// general failure.
func asToolError(err error) *toolError {
	if toolErr, ok := err.(*toolError); ok {
		return toolErr
	}
	return wrapGeneral(err)
}
