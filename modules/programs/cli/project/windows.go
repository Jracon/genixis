package main

import (
	"fmt"
	"io"
	"os"
	"strings"

	"genixis/project/internal/ide"
)

// ideOpen puts the ide window of one checkout on screen. It is the port of
// the ideIn block of the former fish function. The layout builder itself is
// the ide subcommand of this binary.
//
// A project of its own gets its own tmux session: from a tmux session of
// another project, `ide --detach` makes the session, where plain `ide`
// would add a tab to the current session. A session that is named after the
// project, or that already holds an ide window of one of its checkouts,
// counts as the project's session. A window that is already open comes in
// front of this client, through select-window and switch-client. Behind the
// socket forward of a remote host window (issue #141) the GUI of the login
// shows the session as a tab of the host window instead, and the client of
// the caller stays where it is. Outside tmux, the session attaches in this
// terminal, the way a hand-run `ide --session` does and the way a plain ssh
// login goes (issue #520). Behind a forward it opens as a tab of the host
// window. A call that came over ssh from `project` on another machine
// instead makes or finds the window without attaching. It prints the
// session name for the caller.
func ideOpen(stderr io.Writer, project, dir, planName string, path string, ideArgs []string, oauthTokenFile string) error {
	window := ideWindow(path)
	// a plan applies only where claude starts: when the open window of this
	// checkout runs another plan (or none), restart its claude pane under
	// the requested settings
	if window != "" {
		if current := tmuxWindowOption(window, "@ide_plan"); current != planName {
			if err := replan(stderr, window, planName, ideArgs, oauthTokenFile); err != nil {
				return err
			}
		}
	}
	if os.Getenv("PROJECT_REMOTE_ARGV") != "" {
		if window == "" {
			if err := ideBuild(prepend("--detach", project, path, ideArgs), stderr, false, oauthTokenFile); err != nil {
				return err
			}
		}
		fmt.Println(sessionName(project))
		return nil
	}
	if os.Getenv("TMUX") == "" {
		// outside tmux the session attaches in this terminal, the way a
		// hand-run `ide --session` does (issue #520). Only a shell behind
		// the socket forward of a remote host window gets a tab of the host
		// window, because its GUI can show one
		if guiTabReachable() {
			if window == "" {
				return buildErr(stderr, prepend("--detach", project, path, ideArgs), oauthTokenFile)
			}
			session := tmuxDisplay(window, "#S")
			attached := tmuxDisplay(window, "#{session_attached}")
			shown, err := weztermAttach("="+session, session, attached != "" && attached != "0")
			if err != nil {
				return err
			}
			if !shown {
				printfDiag(stderr, "session %s already has a client, and its tab is on no desktop here", session)
			}
			return nil
		}
		return buildErr(stderr, prepend("--session", project, path, ideArgs), oauthTokenFile)
	}
	if window != "" && tmuxDisplay(window, "#{session_id}") == tmuxDisplay("", "#{session_id}") {
		_, _ = tmux("select-window", "-t", window)
		return nil
	}
	if window == "" {
		current := tmuxDisplay("", "#S")
		if current == sessionName(project) || len(tmuxWindowsUnder(dir)) > 0 {
			return buildErr(stderr, append([]string{path}, ideArgs...), oauthTokenFile)
		}
	} else {
		return switchToWindow(stderr, window)
	}
	// no window here, and this session is not the project's: give the
	// project its own detached session and window. A shell that does not
	// sit behind a forward switches this client below, so the build prints
	// no attach hint (issue 532)
	if err := ideBuild(prepend("--detach", project, path, ideArgs), stderr, !guiForwarded(), oauthTokenFile); err != nil {
		return err
	}
	// behind a forward the detach path has opened the tab of the session
	// already (see detachReaching). Every other shell — a local one, and a
	// plain ssh login — switches this client to the window
	if guiForwarded() {
		return nil
	}
	window = ideWindow(path)
	if window == "" {
		return nil
	}
	return switchToWindow(stderr, window)
}

// buildErr runs the builder and returns its failure as the plain error of
// ideOpen. A direct return of the *toolError of the builder would hand a
// typed nil to the caller: the error interface of a nil pointer reads as
// non-nil, so every successful build would report a failure.
func buildErr(stderr io.Writer, argv []string, oauthTokenFile string) error {
	if err := ideBuild(argv, stderr, false, oauthTokenFile); err != nil {
		return err
	}
	return nil
}

// guiTabReachable reports whether the GUI behind the socket forward of the
// remote host window this shell sits in (issue #141) can show a tab from
// this shell. A local shell and a plain ssh login reach no GUI, and the
// caller falls back to the terminal itself (issue #520).
func guiTabReachable() bool {
	if !commandExists("wezterm") {
		return false
	}
	return guiForwarded()
}

// switchToWindow brings an ide window that sits in another session in front
// of this client. Behind the forward of a remote host window (issue #141)
// the GUI of the login shows the session as a tab of the host window. The
// client of the caller stays where it is: a terminal that already shows
// that session only needs the window selected, and one that does not gets
// the tab. Every other shell — a local one, and a plain ssh login —
// switches this client to the window (issue #520).
func switchToWindow(stderr io.Writer, window string) error {
	if guiTabReachable() {
		if attached := tmuxDisplay(window, "#{session_attached}"); attached != "" && attached != "0" {
			// a terminal already shows that session
			_, _ = tmux("select-window", "-t", window)
			printfDiag(stderr, "already open in tmux session %s", tmuxDisplay(window, "#S"))
			return nil
		}
		// no terminal shows that session (its tab was closed): give it a
		// tab in the host window, and leave this client on its own session
		_, _ = tmux("select-window", "-t", window)
		if _, err := weztermAttach(tmuxDisplay(window, "#{session_id}"), tmuxDisplay(window, "#S"), false); err != nil {
			return err
		}
		return nil
	}
	_, _ = tmux("select-window", "-t", window)
	_, _ = tmux("switch-client", "-t", window)
	return nil
}

// tmuxWindowsUnder lists the windows of the current session whose @ide_dir
// is under dir, the check that a tmux session already holds an ide window
// of this project. The match is the dir plus a slash, so a sibling checkout
// of the same prefix never matches.
func tmuxWindowsUnder(dir string) [][2]string {
	var found [][2]string
	for _, line := range tmuxWindowOptionLines("@ide_dir") {
		parts := strings.SplitN(line, " ", 2)
		if len(parts) == 2 && strings.HasPrefix(parts[1], dir+"/") {
			found = append(found, [2]string{parts[0], parts[1]})
		}
	}
	return found
}

// tmuxWindowOption reads a window option, empty when unset.
func tmuxWindowOption(window, option string) string {
	out, _ := tmux("show-option", "-wqv", "-t", window, option)
	return out
}

// replan restarts the claude pane of an ide window under other settings,
// with the plan that `project open` asked for: a plan applies only where
// claude starts, so the pane gets a fresh claude, and the settings name the
// endpoint that serves the conversation. The restart resumes the
// conversation of the pane by its recorded session id. The --continue flag
// would pick the most recent conversation of the directory. Another claude
// started there after the pane would have been resumed instead. This was
// the defect of entry 14 of the audit of issue 218, fixed as L9 of issue
// 356. A window of an
// older build pinned no id, so no transcript carries it and the restart
// falls back to --continue. A window of a spawn keeps its session kind: the
// builder recorded @ide_spawn, and the respawn sets the spawn marker in the
// pane environment. The settings of `project open` that the restart
// passes carry no marker, and the forge hook reads it (entry 15 of the same
// audit). What waited at a prompt in the old process is lost.
// oauthTokenFile reaches the pane start script of the new plan, so a plan
// of the OAuth form carries its token into the restarted pane too
// (issue 995).
func replan(stderr io.Writer, window, planName string, claudeArgs []string, oauthTokenFile string) error {
	agent := tmuxWindowOption(window, "@ide_agent")
	editor := tmuxWindowOption(window, "@ide_editor")
	sock := tmuxWindowOption(window, "@ide_sock")
	if agent == "" || sock == "" {
		return errGeneral("the ide window of this checkout has no claude pane to restart")
	}
	respawn := []string{
		"respawn-pane", "-k", "-t", agent,
		"-e", "IDE_EDITOR_PANE=" + editor, "-e", "IDE_NVIM_SOCK=" + sock,
	}
	if tmuxWindowOption(window, "@ide_spawn") == "1" {
		respawn = append(respawn, "-e", "PROJECT_SPAWN_SESSION=1")
	}
	if _, err := tmux(respawn...); err != nil {
		return wrapGeneral(err)
	}
	args := append([]string{"--continue"}, claudeArgs...)
	if id := ide.SessionUUID(sock); ide.TranscriptExists(tmuxWindowOption(window, "@ide_dir"), id) {
		args = append([]string{"--resume", id}, claudeArgs...)
	}
	if err := claudePaneStart(agent, sock, args, oauthTokenFile); err != nil {
		return err
	}
	_, _ = tmux("set-option", "-w", "-t", window, "@ide_plan", planName)
	under := "no plan"
	if planName != "" {
		under = "plan " + planName
	}
	printfDiag(stderr, "restarted the claude pane under %s; the conversation continues", under)
	return nil
}

// prepend builds an ide argument list with a mode flag and its value before
// the path and the rest.
func prepend(mode, session, path string, rest []string) []string {
	return append([]string{mode, session, path}, rest...)
}
