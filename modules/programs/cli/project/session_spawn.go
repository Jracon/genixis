package main

import (
	"bytes"
	"fmt"
	"io"
	"os"
	"os/exec"
	"strings"
)

// spawnWindowDiag is the first line that a windowed spawn prints. It names
// the tmux session that ideBuild creates, which is sessionName of the
// project, never the raw project name. A name that holds a tmux target
// separator would name a session that no spawn created. A name that holds
// a shell byte would break the pasted attach hints (issue #382).
func spawnWindowDiag(branch, project string) string {
	return fmt.Sprintf("ide window %q in tmux session %q", branch, sessionName(project))
}

// spawnWindowed starts the session in a window of its own, where the user
// can watch the agent and answer its permission prompts.
func spawnWindowed(stderr io.Writer, result *sessionResult, project, tree, branch string, claudeArgs []string, prompt string) (*sessionResult, *toolError) {
	if os.Getenv("PROJECT_REMOTE_ARGV") != "" && ideWindow(tree) != "" {
		// a rerun after the caller's connection dropped: the window and its
		// session are still there, so keep them and let the caller attach
		// again
		printfDiag(stderr, "%s already has an ide window", tree)
		return result, nil
	}
	printfDiag(stderr, "%s", spawnWindowDiag(branch, project))
	warmDirenv(tree)
	ideArgs := append([]string{"--detach", project, tree, branch}, claudeArgs...)
	ideArgs = append(ideArgs, "--", prompt)
	if err := ideBuild(ideArgs, stderr, false); err != nil {
		return nil, err
	}
	return result, nil
}

// spawnHeadless starts the session in the background and opens the view
// window of the leg (see legview.go). A background session cannot ask for
// permission, so it waits at every prompt. The forge hook denies a forge
// command that it would ask about.
func spawnHeadless(stderr io.Writer, result *sessionResult, tree, project, branch string, claudeArgs []string, prompt string) (*sessionResult, *toolError) {
	if !commandExists("claude") {
		return nil, errUnavailable("claude is not on PATH, so the headless session cannot start")
	}
	if !argsHasPermissionMode(claudeArgs) {
		warn(result, "NO_PERMISSION_MODE", "no --permission-mode, so the session waits at every permission prompt")
	}
	// run from the worktree, and in its direnv environment when that is
	// allowed
	runArgs := append([]string{"--bg", "--name", project + ": " + branch}, claudeArgs...)
	runArgs = append(runArgs, "--", prompt)
	cmd := exec.Command("claude", runArgs...)
	switch envrcStateOf(tree) {
	case envrcAllowed:
		cmd = exec.Command("direnv", append([]string{"exec", ".", "claude"}, runArgs...)...)
	case envrcBlocked:
		printfDiag(stderr, "%s/.envrc isn't allowed, so the agent starts without its environment", tree)
	}
	cmd.Dir = tree
	// the background isolation switch rides the process environment of the
	// claude call beside the settings bytes. Both carriers reach a fresh
	// session alone: a session resumed from a recording that predates the
	// switch kept its guarded launch state on the live runs of the rebuilt
	// host (issue 823), so the dispatcher starts the legs of such recordings
	// fresh by rule, and the pair here serves the fresh start
	cmd.Env = envWith("CLAUDE_BG_ISOLATION", "none")
	// `claude --bg` prints the id of the session on its way out, and that id
	// is the one handle that attaches and stops exactly this session (issue
	// #208). The print names no stream the docs pin, so both streams land in
	// one buffer. The whole output still reaches stderr after the run, as
	// the machine contract keeps it (see docs/project.md).
	var output bytes.Buffer
	cmd.Stdout = &output
	cmd.Stderr = &output
	if err := cmd.Run(); err != nil {
		_, _ = stderr.Write(output.Bytes())
		return nil, wrapGeneral(err)
	}
	_, _ = stderr.Write(output.Bytes())
	result.session = project + ": " + branch
	result.sessionID = parseSessionID(output.String())
	if result.sessionID == "" {
		warn(result, "NO_SESSION_ID", "claude --bg printed no session id, so the view window attaches by name and the release resolves the name")
	}
	result.sessionUUID = sessionUUIDOf(result.session, result.sessionID)
	if result.sessionUUID == "" {
		warn(result, "NO_SESSION_UUID", "the session listing names no full session id, so no later leg can resume this session by uuid")
	}
	printfDiag(stderr, "session %q (claude attach %q)", result.session, legViewTarget(result.session, result.sessionID))
	// the window needs the running session, so it opens after the start:
	// one view window in the tmux session of the project. A failure here
	// never costs the leg (see legview.go)
	legViewWindow(stderr, project, tree, branch, result.session, result.sessionID)
	return result, nil
}

func argsHasPermissionMode(claudeArgs []string) bool {
	for _, arg := range claudeArgs {
		if arg == "--permission-mode" {
			return true
		}
	}
	return false
}

// envWith answers the environment of the claude call: the environment of
// this process, with the entry of the key set to the value. An inherited
// entry of the same key leaves the answer, so the answer holds each key
// once and the named pair wins.
func envWith(key, value string) []string {
	out := make([]string, 0, len(os.Environ())+1)
	prefix := key + "="
	for _, entry := range os.Environ() {
		if !strings.HasPrefix(entry, prefix) {
			out = append(out, entry)
		}
	}
	return append(out, prefix+value)
}
