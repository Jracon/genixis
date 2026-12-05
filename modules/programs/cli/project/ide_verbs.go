package main

import (
	"fmt"
	"io"
	"os"
	"strconv"
	"strings"
	"time"

	"genixis/project/internal/ide"
)

// ideCloseReload implements `ide close` and `ide reload`, which run from a
// pane of the ide window they act on. close refuses while nvim holds unsaved
// buffers; reload picks up a rebuild: the tmux config, and nvim with its
// tabs, its windows, and the file tree. The claude pane and the shells keep
// running.
func ideCloseReload(action string, stderr io.Writer) *toolError {
	editor := tmuxWindowOption(os.Getenv("TMUX_PANE"), "@ide_editor")
	if editor == "" {
		return errGeneral("ide: %s runs inside an ide window", action)
	}
	sock := tmuxWindowOption(editor, "@ide_sock")
	if isSocket(sock) {
		if count, err := strconv.Atoi(nvimExpr(sock, `luaeval('#vim.tbl_filter(function(b) return vim.bo[b.bufnr].buftype == "" end, vim.fn.getbufinfo({bufmodified = 1}))')`)); err == nil && count > 0 {
			_, _ = tmux("select-pane", "-t", editor)
			return errGeneral("ide: nvim has %d unsaved buffer(s); write or discard them first", count)
		}
	}
	// a viewer standing in for nvim (ide-view) has nvim's pane in a
	// throwaway session: swap it back, clear the option, and close the
	// viewer pane, the canonical restoreEditor of the ide verbs
	restoreEditor(editor)
	if action == "close" {
		// last: this ends the shell running it, and the session if it was
		// the only window
		if _, err := tmux("kill-window", "-t", editor); err != nil {
			return wrapGeneral(err)
		}
		return nil
	}

	// tmux: new options and bindings apply at once; removed ones linger
	// until the server restarts
	if configFiles := tmuxDisplay("", "#{config_files}"); configFiles != "" {
		_, _ = tmux(append([]string{"source-file", "-q"}, strings.Split(configFiles, ",")...)...)
	}
	// nvim: save its tabs and windows, quit, and start the new one on the
	// same socket. The session leaves out options, which would bring back
	// the old runtimepath (and so the old config).
	sessionFile := ide.SessionFile(sock)
	_ = os.Remove(sessionFile)
	if isSocket(sock) {
		_ = nvimExpr(sock, fmt.Sprintf("execute('set sessionoptions-=blank sessionoptions-=options | mksession! %s')", sessionFile))
		_ = nvimSend(sock, `<C-\><C-N>:qa<CR>`)
		for i := 0; i < 50; i++ {
			if !isSocket(sock) {
				break
			}
			time.Sleep(100 * time.Millisecond)
		}
		if isSocket(sock) {
			_, _ = tmux("select-pane", "-t", editor)
			return errGeneral("ide: nvim didn't quit; reload it by hand")
		}
	}
	nvimCmd := []string{"nvim", "--listen", sock}
	if _, statErr := os.Stat(sessionFile); statErr == nil {
		nvimCmd = append(nvimCmd, "-S", sessionFile, "-c", "call delete(v:this_session)")
	}
	escaped := make([]string, len(nvimCmd))
	for i, part := range nvimCmd {
		escaped[i] = ide.FishEscape(part)
	}
	if _, err := tmux("send-keys", "-t", editor, strings.Join(escaped, " "), "Enter"); err != nil {
		return wrapGeneral(err)
	}
	ideLayout(editor)
	fmt.Fprintln(stderr, "ide: reloaded tmux and nvim; restart claude with /exit and `claude --continue`, and shells with `exec fish`")
	return nil
}

// popSessionName builds the tmux session name of `ide pop` from the live
// window name and the live window id. The denylist of the ruling on issue
// #382 rules the whole assembled name (issue #565): the window name comes
// from outside this code — the -n flag of the builder, which passes a
// branch name or a typed title, a rename-window typed at the keyboard, the
// automatic rename of tmux — and behind a socket forward the name lands
// unquoted in the executed tab line of remoteSessionCommand (remote.go),
// so a byte of the unquoted-word class would expand or break that line. A
// run of denied bytes becomes one underscore. The dot and the colon of a
// window name, which this builder once mapped to a hyphen, collapse with
// the rest of the class, the way sessionName treats every other session
// name of this tool.
func popSessionName(windowName, windowID string) string {
	return sessionName("pop-" + windowName + "-" + strings.TrimPrefix(windowID, "@"))
}

// idePop implements `ide pop`: the current tmux window moves into a WezTerm
// window of its own. The window opens on the machine that owns the GUI, so
// a shell behind the forward of a window of a remote login reaches it over
// ssh, and a plain ssh login has no window that can show it.
func idePop() *toolError {
	pane := os.Getenv("TMUX_PANE")
	if pane == "" {
		return errGeneral("ide: pop runs inside tmux")
	}
	if os.Getenv("SSH_CONNECTION") != "" && !guiForwarded() {
		return errGeneral("ide: pop opens a WezTerm window, and a plain ssh login has none that shows it")
	}
	if !commandExists("wezterm") {
		return errGeneral("ide: wezterm isn't installed")
	}
	// moving a session's only window would destroy the session, and this
	// client with it
	if tmuxDisplay(pane, "#{session_windows}") == "1" {
		return errGeneral("ide: this is the only window of its session; open a second WezTerm window with `tmux new -s <name>`")
	}
	window := tmuxDisplay(pane, "#{window_id}")
	session := popSessionName(tmuxDisplay(pane, "#{window_name}"), window)
	// the placeholder keeps the new session's first window away from fish,
	// which would attach tmux inside it
	placeholder, err := tmux("new-session", "-dP", "-F", "#{window_id}", "-s", session, "sleep 60")
	if err != nil {
		return wrapGeneral(err)
	}
	_, _ = tmux("move-window", "-s", window, "-t", session+":")
	_, _ = tmux("kill-window", "-t", placeholder)
	if err := weztermOwnWindow(session); err != nil {
		return wrapGeneral(err)
	}
	return nil
}
