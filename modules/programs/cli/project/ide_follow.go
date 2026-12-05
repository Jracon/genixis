package main

import (
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
)

// followPayload is the stdin payload of a PostToolUse hook: the working
// directory of the session and the input the tool took.
type followPayload struct {
	Cwd       string `json:"cwd"`
	ToolInput struct {
		FilePath     string `json:"file_path"`
		NotebookPath string `json:"notebook_path"`
	} `json:"tool_input"`
}

// followTarget reads the file and the working directory out of the payload of
// a PostToolUse hook. The file is the file_path of Write and Edit, or the
// notebook_path of NotebookEdit, and the directory is cwd. Bytes that are not
// JSON, a payload that names no file, and a file under .scratch of the working
// directory give no target, and the follow stays silent: scratch holds the
// machine traffic of the session, and the editor pane follows the work, not
// the scratch (issue #351).
func followTarget(payload []byte) (file, dir string) {
	var p followPayload
	if json.Unmarshal(payload, &p) != nil {
		return "", ""
	}
	file = p.ToolInput.FilePath
	if file == "" {
		file = p.ToolInput.NotebookPath
	}
	if file == "" || underScratch(file, p.Cwd) {
		return "", p.Cwd
	}
	return file, p.Cwd
}

// underScratch reports whether file sits under .scratch of dir. A relative
// file resolves against dir, and the join folds the dot segments, so every
// spelling of one scratch path answers the same. Without dir there is nothing
// to resolve against, and the file answers false. Symlinks stay unresolved,
// because the payload names the path that the tool wrote.
func underScratch(file, dir string) bool {
	if dir == "" {
		return false
	}
	scratch := filepath.Join(dir, ".scratch")
	full := filepath.Clean(file)
	if !filepath.IsAbs(full) {
		full = filepath.Join(dir, full)
	}
	return full == scratch || strings.HasPrefix(full, scratch+string(filepath.Separator))
}

// ideFollow implements `ide follow`, the PostToolUse hook that the settings of
// `project open` and `project spawn` register on the tools that write files
// (issue #190). The payload on stdin names the file; the ide window whose
// @ide_dir is the working directory of the session holds the nvim that follows
// it, over the genixis.ide.follow call of its socket. The follow is a
// convenience for the person at the window: with no window, no socket, no file
// in the payload, or only a scratch file, it writes nothing and succeeds, so a
// session never sees a failure of the follow. It writes nothing while a
// client of the session sits at the editor pane of the window too (issues
// #504 and #564): the person edits in that pane, and the follow would swap
// the buffer under their cursor or switch the tab page. It also never selects
// a pane: the claude pane keeps the focus of the person.
func ideFollow(stdin io.Reader) *toolError {
	payload, err := io.ReadAll(stdin)
	if err != nil {
		return nil
	}
	file, dir := followTarget(payload)
	if file == "" {
		return nil
	}
	if dir == "" {
		if wd, err := os.Getwd(); err == nil {
			dir = wd
		}
	}
	window := ideWindow(dir)
	if window == "" {
		return nil
	}
	if editorFocus(window) {
		return nil
	}
	sock := tmuxWindowOption(window, "@ide_sock")
	if !isSocket(sock) {
		return nil
	}
	expr := fmt.Sprintf("luaeval('require(\"genixis.ide\").follow(_A)', %s)", vimString(file))
	_ = nvimExpr(sock, expr)
	return nil
}

// editorFocus reports whether a client of the session of an ide window sits
// at the editor pane, so the person edits in the nvim of that pane. The read
// is the same class as the @ide_sock read: the @ide_editor option of the
// window names the pane, and one display-message holds the pane's window, the
// two flags of the focus, and the attached count of the session. The window
// must be the named one: a read-only viewer (ide-view) can stand in the
// editor position while the nvim pane sits in the throwaway session of the
// viewer, and a pane out there is never the pane the person edits in. A
// window without the option, or a pane that no display answers, is not in
// focus.
func editorFocus(window string) bool {
	editor := tmuxWindowOption(window, "@ide_editor")
	if editor == "" {
		return false
	}
	return paneFocus(window, tmuxDisplay(editor, "#{window_id} #{window_active} #{pane_active} #{session_attached}"))
}

// paneFocus reads the `#{window_id} #{window_active} #{pane_active}
// #{session_attached}` display of one pane against the window of the person:
// a client of the session sits at the pane when the pane sits in that window,
// the window is the active window of its session, the pane is the active pane
// of that window, and the session holds a client. The two flags alone stay
// set after the client of the session switches to another session and when a
// detached build starts without one (issue #564), so the attached count is
// what tells a session a person watches from one that runs on alone. The
// count names every client, so any answer above zero holds. Every other
// shape, also a display that failed, answers no focus.
func paneFocus(window, display string) bool {
	parts := strings.Fields(display)
	return len(parts) == 4 && parts[0] == window && parts[1] == "1" && parts[2] == "1" && parts[3] != "0"
}
