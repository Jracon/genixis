package main

import (
	"bytes"
	"io"
	"os"
	"os/exec"
	"runtime"
	"strings"
)

// goosDarwin gates the launchd-owned tmux server of Darwin.
var goosDarwin = runtime.GOOS == "darwin"

// tmuxLaunchdLabel is the label of the launchd agent that runs the tmux
// server on Darwin. tmux.nix sets it and must stay in step.
const tmuxLaunchdLabel = "org.nix-community.home.tmux"

// tmuxServerCheck is the Darwin gate of the builder: launchd owns the tmux
// server there (see docs/cli.md), so a client must
// not start one. -N makes a client fail instead of starting a server.
func tmuxServerCheck() *toolError {
	if !goosDarwin {
		return nil
	}
	cmd := exec.Command("tmux", "-N", "start-server")
	cmd.Stdout = io.Discard
	cmd.Stderr = io.Discard
	if err := cmd.Run(); err != nil {
		return errGeneral("tmux: no server; launchd starts it. Run `launchctl kickstart gui/%d/%s`, or read ~/Library/Logs/tmux-server.log",
			os.Getuid(), tmuxLaunchdLabel)
	}
	return nil
}

// idePane runs a tmux command that prints a pane id (-P -F '#{pane_id}') and
// returns it. On Darwin a new-session goes through -N so that it cannot
// start a server of its own.
func idePane(args ...string) (string, error) {
	if args[0] == "new-session" && goosDarwin {
		full := append([]string{"-N"}, args...)
		cmd := exec.Command("tmux", full...)
		var out bytes.Buffer
		cmd.Stdout = &out
		cmd.Stderr = io.Discard
		err := cmd.Run()
		return strings.TrimSpace(out.String()), err
	}
	return tmux(args...)
}

// ideWindowWithDir lists the window whose @ide_dir is exactly dir, from the
// windows that extra names: all sessions (-a), the current session (none),
// or one target.
func ideWindowWithDir(dir string, extra ...string) string {
	return firstWindowWithOption(tmuxWindowOptionLines("@ide_dir", extra...), dir)
}

// sessionExists reports whether a session of exactly this name exists.
func sessionExists(session string) bool {
	_, err := tmux("has-session", "-t", "="+session)
	return err == nil
}

// tmuxAttachError runs tmux attach in the foreground of this terminal.
func tmuxAttachError(target string) *toolError {
	if err := runForeground("tmux", "attach", "-t", target); err != nil {
		return wrapGeneral(err)
	}
	return nil
}

// runForeground runs a command in the foreground of the caller's terminal,
// until it quits.
func runForeground(name string, args ...string) error {
	cmd := exec.Command(name, args...)
	cmd.Stdin = os.Stdin
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	return cmd.Run()
}

// terminalSize is `tput cols` or `tput lines`, 80 by 24 when it cannot read
// a terminal.
func terminalSize(what string) string {
	out, err := runCmd("", nil, "tput", what)
	if err != nil || out == "" {
		if what == "lines" {
			return "24"
		}
		return "80"
	}
	return out
}

// nvimExpr asks the nvim of a socket for one expression and returns its
// stdout, empty on failure.
func nvimExpr(sock, expr string) string {
	out, _ := runCmd("", nil, "nvim", "--headless", "--server", sock, "--remote-expr", expr)
	return out
}

// nvimSend types keys into the nvim of a socket.
func nvimSend(sock, keys string) error {
	cmd := exec.Command("nvim", "--headless", "--server", sock, "--remote-send", keys)
	cmd.Stdout = io.Discard
	cmd.Stderr = io.Discard
	return cmd.Run()
}

// tmuxPaneOption reads a pane option, empty when unset.
func tmuxPaneOption(target, option string) string {
	out, _ := tmux("show-option", "-pqv", "-t", target, option)
	return out
}

// isSocket reports whether a path is a unix socket, the fish `test -S`.
func isSocket(path string) bool {
	if path == "" {
		return false
	}
	info, err := os.Stat(path)
	return err == nil && info.Mode()&os.ModeSocket != 0
}
