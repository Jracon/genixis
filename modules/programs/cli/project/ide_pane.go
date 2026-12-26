package main

import (
	"os"
	"strconv"
	"strings"

	"genixis/project/internal/ide"
)

// claudePaneStart starts claude in the agent pane of an ide window: the
// builder starts a fresh pane with it, and the replan of `project open`
// restarts the pane under other settings with it. Typed-ahead input waits in
// the tty's line buffer until fish starts, and macOS drops what passes about
// 1 KiB (the Enter with it). A long claude command therefore goes through a
// script that removes itself. The leading space of the source line keeps it
// out of the fish history. The script bytes are frozen in internal/ide.
// oauthTokenFile, under a plan of the OAuth form, reaches the script, whose
// shell reads the file and exports the token into the environment of the
// claude process (issue 995).
//
// The settings JSON and the prompt reach the script through two files of mode
// 0600 beside it, never as script text, so no layer of escaping parses them
// (issue 1026). This function runs on the host that runs the session, so a
// delegated spawn puts the files there. A failure before the script runs
// removes the files again.
func claudePaneStart(pane, sock string, args []string, oauthTokenFile string) *toolError {
	start := ide.ClaudeScript(sock)
	names := ide.ClaudeInputFiles(start)
	var files ide.ClaudeInputs
	settings, hasSettings, prompt, hasPrompt := ide.SplitClaudeArgs(args)
	cleanup := func() {
		_ = os.Remove(names.Settings)
		_ = os.Remove(names.Prompt)
	}
	if hasSettings {
		if err := writePrivate(names.Settings, settings); err != nil {
			return wrapGeneral(err)
		}
		files.Settings = names.Settings
	}
	// an empty prompt stays an argument: the script would pass no argument
	// for an empty file
	if hasPrompt && prompt != "" {
		if err := writePrivate(names.Prompt, prompt); err != nil {
			cleanup()
			return wrapGeneral(err)
		}
		files.Prompt = names.Prompt
	}
	if err := os.WriteFile(start, ide.ClaudeStartScript(start, args, oauthTokenFile, files), 0o644); err != nil {
		cleanup()
		return wrapGeneral(err)
	}
	if _, err := tmux("send-keys", "-t", pane, ide.ClaudePaneSource(start), "Enter"); err != nil {
		cleanup()
		return wrapGeneral(err)
	}
	return nil
}

// writePrivate writes a file of mode 0600 that no earlier file holds the
// place of: a file of the same name from an earlier start is removed first,
// and the create fails when another file wins the name in between.
func writePrivate(path, text string) error {
	_ = os.Remove(path)
	f, err := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o600)
	if err != nil {
		return err
	}
	if _, err := f.WriteString(text); err != nil {
		_ = f.Close()
		_ = os.Remove(path)
		return err
	}
	if err := f.Close(); err != nil {
		_ = os.Remove(path)
		return err
	}
	return nil
}

// ideLayout re-proportions the panes of an ide window to its window size,
// from the @ide_* options: claude 30% of the width (at least 40), the shell
// 20% of the height (at least 6). The editor pane above the shell takes the
// rest of the width, and the file tree inside nvim takes its share of the
// editor. The client-attached and client-resized hooks run it too, through
// the PATH command of the same name.
func ideLayout(editor string) {
	agent := tmuxWindowOption(editor, "@ide_agent")
	shell := tmuxWindowOption(editor, "@ide_shell")
	if agent == "" || shell == "" {
		return
	}
	fields := strings.Fields(tmuxDisplay(editor, "#{window_width} #{window_height}"))
	if len(fields) != 2 {
		return
	}
	width, errWidth := strconv.Atoi(fields[0])
	height, errHeight := strconv.Atoi(fields[1])
	if errWidth != nil || errHeight != nil {
		return
	}
	agentWidth, shellHeight := ide.LayoutSizes(width, height)
	_, _ = tmux("resize-pane", "-t", agent, "-x", strconv.Itoa(agentWidth))
	_, _ = tmux("resize-pane", "-t", shell, "-y", strconv.Itoa(shellHeight))
}

// settingsValueFromArgs reads the --settings value of the claude arguments,
// up to the -- that ends the options, or "" when the option is absent.
func settingsValueFromArgs(args []string) string {
	take := false
	for _, arg := range args {
		if arg == "--" {
			break
		}
		if take {
			return arg
		}
		if arg == "--settings" {
			take = true
		}
	}
	return ""
}

// idePlanFromArgs reads the plan name out of the --settings value of the
// claude arguments, up to the -- that ends the options.
func idePlanFromArgs(args []string) string {
	return ide.ExtractPlan(settingsValueFromArgs(args))
}

// ideSpawnFromArgs reads the spawn marker of the session out of the
// --settings value of the claude arguments: "1" when the settings carry
// PROJECT_SPAWN_SESSION=1, the settings of a windowed spawn, and "" for the
// settings of `project open` (issue 356, L9).
func ideSpawnFromArgs(args []string) string {
	return ide.ExtractSpawn(settingsValueFromArgs(args))
}
