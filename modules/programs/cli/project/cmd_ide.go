package main

import (
	"fmt"
	"io"
	"os"
	"path/filepath"

	"genixis/project/internal/ide"
	"genixis/project/internal/spec"
)

// This file is the port of the fish function `ide` of fish.nix (issue #74,
// phase 3, the ide leg): the window builder of a checkout and its pop,
// close, and reload verbs, plus the claude pane start (the former
// __ide_claude) and wezterm-attach. The command line and the @ide_* options
// are unchanged. The pure parts they rest on are frozen in internal/ide.

// cmdIde is the `project ide` subcommand. The fish function of the same name
// is a stub that only adds the cd of the caller's shell (the PROJECT_CD_FILE
// protocol). Every other consumer, `project` included, lands here.
func cmdIde(argv []string, stdout, stderr io.Writer) spec.ExitCode {
	verb := ""
	if len(argv) > 0 {
		verb = argv[0]
	}
	var err *toolError
	switch verb {
	case "--help", "-h":
		// only at the verb position: later words can be claude arguments,
		// and claude owns its own --help
		printCommandDoc(stdout, "ide")
		return spec.Success
	case "pop":
		err = idePop()
	case "follow":
		err = ideFollow(os.Stdin)
	case "close", "reload":
		err = ideCloseReload(verb, stderr)
	default:
		err = ideBuild(argv, stderr, false, "")
	}
	if err != nil {
		fmt.Fprintln(stderr, err)
		return err.code
	}
	return spec.Success
}

// ideBuild is the window builder. argv is the ide command line:
// [--detach|--session <session>] [dir] [title] [claude args...]. stderr
// takes the attach hint of the detach ending. switching says that the caller
// brings the new window in front of this client right after the build. That
// ending then prints no hint (the in-tmux open path, see ideOpen).
// oauthTokenFile is the OAuth token file of the plan that the session of the
// window runs under, empty for the `project ide` command line, which starts
// claude with the arguments that its caller passed and loads no plan: the
// pane start script reads the file, so the token rides the pane environment
// alone (issue 995).
//
// A window is nvim over a shell on the left and in the middle, and claude
// on the right. The file tree sits as a left split inside nvim (issue
// #196). --detach puts the window in a named session without attaching
// and without switching a window: scripts and agents use it. One project
// gets one session. The GUI behind a forward shows it as a tab, and the
// attach hint names it on every other shell (see detachReaching). Outside
// tmux the command attaches to the session it names (or the one named
// after the directory). Inside tmux the window is a tab of the current
// session, built in place when that window is one lone pane.
func ideBuild(argv []string, stderr io.Writer, switching bool, oauthTokenFile string) *toolError {
	if err := tmuxServerCheck(); err != nil {
		return err
	}
	detach := false
	session := ""
	if len(argv) > 0 && (argv[0] == "--detach" || argv[0] == "--session") {
		if argv[0] == "--detach" {
			detach = true
		}
		if len(argv) > 1 {
			session = argv[1]
			argv = argv[2:]
		} else {
			argv = nil
		}
	}
	dirValue := "."
	if len(argv) > 0 {
		dirValue = argv[0]
	}
	dir, err := resolvePath(dirValue)
	if err != nil {
		return wrapGeneral(err)
	}
	name := ""
	if len(argv) > 1 {
		name = argv[1]
	}
	if name == "" {
		name = filepath.Base(dir)
	}
	if session == "" {
		session = name
	}
	session = sessionName(session)
	var claudeArgs []string
	if len(argv) > 2 {
		claudeArgs = argv[2:]
	}

	inTmux := os.Getenv("TMUX") != ""

	// Every answer for a window that already exists comes before the memory
	// gate, so it never reads the memory (issue 273). The builder is the one
	// place every ide window comes from — project ide, project open, the
	// windowed half of spawn. Project open reaches an open window through
	// the builder in the exact place a person needs it. That place can be
	// a host without a GUI, over ssh, below the memory floor. The --detach
	// refusal comes first for the same reason. It names the window, not the
	// memory, and the window does not go away when the host runs short.
	if detach {
		// one window per checkout, whatever the session
		if w := ideWindowWithDir(dir, "-a"); w != "" {
			return errGeneral("ide: %s already has an ide window", dir)
		}
	} else if inTmux {
		if w := ideWindowWithDir(dir); w != "" {
			_, _ = tmux("select-window", "-t", w)
			return nil
		}
	} else if sessionExists(session) {
		// the session may hold other checkouts of a project: attach on this
		// directory's window, or add one
		if w := ideWindowWithDir(dir, "-t", "="+session); w != "" {
			_, _ = tmux("select-window", "-t", w)
			return tmuxAttachError("=" + session)
		}
	}
	// the memory gate (issue 267): every path below opens panes of its own,
	// and panes are the memory that a short host cannot spare
	if err := memoryGate("ide"); err != nil {
		return err
	}
	var editor string
	switch {
	case detach:
		if sessionExists(session) {
			editor, err = idePane("new-window", "-d", "-P", "-F", "#{pane_id}", "-t", "="+session+":", "-n", name, "-c", dir)
		} else {
			// size it like the window it will show in, if any. The
			// client-attached hook re-proportions the panes anyway
			var size []string
			if inTmux {
				size = []string{"-x", tmuxDisplay("", "#{window_width}"), "-y", tmuxDisplay("", "#{window_height}")}
			} else {
				// behind a forward the session opens as a tab of the host
				// window, and this terminal is a fair guess for its size.
				// At the 80x24 default every pane would scale up on attach
				size = []string{"-x", terminalSize("cols"), "-y", terminalSize("lines")}
			}
			args := append([]string{"new-session", "-d", "-P", "-F", "#{pane_id}", "-s", session, "-c", dir, "-n", name}, size...)
			editor, err = idePane(args...)
		}
		if err != nil {
			return wrapGeneral(err)
		}
	case inTmux:
		if tmuxDisplay(os.Getenv("TMUX_PANE"), "#{window_panes}") == "1" {
			// this lone pane becomes the editor pane. The shell of the
			// caller follows into the directory through the cd protocol
			editor = os.Getenv("TMUX_PANE")
			writeCDFile(dir)
			_, _ = tmux("rename-window", "-t", editor, name)
		} else {
			editor, err = idePane("new-window", "-P", "-F", "#{pane_id}", "-n", name, "-c", dir)
			if err != nil {
				return wrapGeneral(err)
			}
		}
	case sessionExists(session):
		editor, err = idePane("new-window", "-d", "-P", "-F", "#{pane_id}", "-t", "="+session+":", "-n", name, "-c", dir)
		if err != nil {
			return wrapGeneral(err)
		}
		_, _ = tmux("select-window", "-t", editor)
	default:
		// size the detached session like this terminal. At the 80x24
		// default, attaching would scale 30 columns up proportionally
		editor, err = idePane("new-session", "-d", "-P", "-F", "#{pane_id}", "-s", session, "-c", dir, "-n", name,
			"-x", terminalSize("cols"), "-y", terminalSize("lines"))
		if err != nil {
			return wrapGeneral(err)
		}
	}

	// per pane, not per session, so several ide windows can share a session
	sock := ide.SocketPath(tmuxDisplay(editor, "#{pid}-#{pane_id}"))
	_ = os.Remove(sock)
	env := []string{"-e", "IDE_EDITOR_PANE=" + editor, "-e", "IDE_NVIM_SOCK=" + sock}
	agent, err := idePane(append(append([]string{"split-window"}, env...), "-P", "-F", "#{pane_id}", "-h", "-l", "30%", "-t", editor, "-c", dir)...)
	if err != nil {
		return wrapGeneral(err)
	}
	shell, err := idePane(append(append([]string{"split-window"}, env...), "-P", "-F", "#{pane_id}", "-v", "-l", "20%", "-t", editor, "-c", dir)...)
	if err != nil {
		return wrapGeneral(err)
	}
	// the plan of the agent session, which the settings of `project` name in
	// PROJECT_PLAN. The record lets a later `project open` tell whether the
	// pane already runs the requested plan (empty: none)
	plan := idePlanFromArgs(claudeArgs)
	// the session kind of the agent pane, recorded so that a replan restores
	// the spawn marker that the settings carried. The settings of a windowed
	// spawn pass PROJECT_SPAWN_SESSION=1, the settings of `project open`
	// pass none, and the forge hook reads the marker (issue 356, L9)
	spawn := ideSpawnFromArgs(claudeArgs)
	for _, args := range ide.OptionWrites(editor, agent, dir, plan, spawn, shell, sock) {
		if _, err := tmux(args...); err != nil {
			return wrapGeneral(err)
		}
	}
	// the pane session starts with the id that the socket of the window
	// derives. A later replan then resumes exactly this conversation,
	// instead of the most recent conversation of the directory (issue 356,
	// L9, see ide.SessionUUID)
	sessionArgs := append([]string{"--session-id", ide.SessionUUID(sock)}, claudeArgs...)
	if err := claudePaneStart(agent, sock, sessionArgs, oauthTokenFile); err != nil {
		return err
	}
	_, _ = tmux("select-pane", "-t", editor)

	if detach {
		_, _ = tmux("send-keys", "-t", editor, "nvim --listen "+sock, "Enter")
		ideLayout(editor)
		attached := tmuxDisplay("="+session+":", "#{session_attached}")
		switch detachReaching(attached != "" && attached != "0",
			guiTabReachable(), os.Getenv("PROJECT_REMOTE_ARGV") != "") {
		case reachHostTab:
			return weztermAttachError("="+session, session)
		case reachHint:
			// no GUI reaches this shell (issue #520), so the hint names the
			// command. A caller that switches this client to the window right
			// after needs no command (issue 532)
			if !switching {
				fmt.Fprintf(stderr, "ide: attach with `tmux attach -t =%s`\n", session)
			}
		}
		return nil
	}
	if !inTmux {
		_, _ = tmux("send-keys", "-t", editor, "nvim --listen "+sock, "Enter")
		return tmuxAttachError("=" + session)
	}
	ideLayout(editor)
	if editor == os.Getenv("TMUX_PANE") {
		// this pane is the editor: nvim takes it over until it quits
		if err := runForeground("nvim", "--listen", sock); err != nil {
			return wrapGeneral(err)
		}
		return nil
	}
	_, _ = tmux("send-keys", "-t", editor, "nvim --listen "+sock, "Enter")
	return nil
}

// detachReach names how a finished detached session reaches its person.
type detachReach int

const (
	// reachShown: a terminal already shows the session, and its status bar
	// lists the new window
	reachShown detachReach = iota
	// reachHostTab: the session gets a tab in the host window, behind the
	// forward of a remote host window
	reachHostTab
	// reachHint: stderr names the `tmux attach` command for a person at
	// this terminal, unless the caller switches this client to the window
	// itself
	reachHint
	// reachQuiet: this half prints nothing
	reachQuiet
)

// detachReaching decides how a finished detached session reaches its person.
// A terminal that already shows the session lists the new window in its
// status bar. Otherwise the session gets a tab in the host window, or the
// attach hint for a person at this terminal. gui says that the GUI behind
// the socket forward of the remote host window this shell sits in can show
// a tab from here (see guiTabReachable, issue #141). A local shell and a
// plain ssh login reach no GUI, and the hint names the command (issue
// #520). The remote half of a delegated open or spawn prints no hint and
// opens no tab: the local half opens the attach tab right after. The line
// would name a command that the person does not need and cannot run from
// the local machine. A second tab would race the first. remoteHalf is
// PROJECT_REMOTE_ARGV, which the delegation sets and ideOpen reads the
// same way (issue #136).
func detachReaching(shown, gui, remoteHalf bool) detachReach {
	switch {
	case shown:
		return reachShown
	case remoteHalf:
		return reachQuiet
	case gui:
		return reachHostTab
	default:
		return reachHint
	}
}
