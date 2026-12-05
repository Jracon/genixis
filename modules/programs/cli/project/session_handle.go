package main

import (
	"encoding/json"
	"os/exec"
	"strings"
)

// parseSessionID reads the session id out of the output of `claude --bg`.
// The documented print is one block on the way out (code.claude.com/docs,
// agent view, "Dispatch an agent from your shell"):
//
//	backgrounded · 7c5dcf5d · flaky-test-fix
//	  claude agents             list sessions
//	  claude attach 7c5dcf5d    open in this terminal
//	  claude logs 7c5dcf5d      show recent output
//	  claude stop 7c5dcf5d      stop this session
//
// The first line names the id between two " · " separators; the name
// segment at the end is absent without --name, and a "Starting background
// service" line can sit above the block. The attach hint names the id a
// second time, so it serves as the second anchor when the first line
// drifts. A candidate counts only when a pane command can quote it as one
// word. An output that holds no anchor answers "", and the caller falls
// back to the session name (issue #208).
func parseSessionID(output string) string {
	for _, line := range strings.Split(output, "\n") {
		fields := strings.Split(strings.TrimSpace(line), " · ")
		if len(fields) >= 2 && fields[0] == "backgrounded" && paneWord(fields[1]) {
			return fields[1]
		}
	}
	for _, line := range strings.Split(output, "\n") {
		fields := strings.Fields(line)
		if len(fields) >= 3 && fields[0] == "claude" && fields[1] == "attach" && paneWord(fields[2]) {
			return fields[2]
		}
	}
	return ""
}

// paneWord reports whether word can stand as the one quoted argument of the
// pane command in every shell that tmux may run it through (see
// legViewCommand): no whitespace, no single quote, no backslash, and a
// length that no wrapped line reaches.
func paneWord(word string) bool {
	return word != "" && !strings.ContainsAny(word, "'\\ \t") && len(word) <= 100
}

// sessionUUIDOf reads the full session UUID of one background session from
// `claude agents --json` (issue #524). The listing carries two ids per entry
// (the harness docs, agent view, "List sessions as JSON"): `id`, the short
// form that `claude --bg` prints and that attach, logs, and stop take, and
// `sessionId`, the full session UUID that `claude --resume` alone accepts.
// The short id matches first; the session name serves when claude printed no
// id, because the spawn always passes --name. A listing that fails, holds no
// JSON, or names neither handle answers "", the caller warns, and the
// envelope carries no uuid: a session that no leg can resume loses nothing
// else.
func sessionUUIDOf(session, sessionID string) string {
	if session == "" && sessionID == "" {
		return ""
	}
	output, err := exec.Command("claude", "agents", "--json").Output()
	if err != nil {
		return ""
	}
	var listed []map[string]any
	if err := json.Unmarshal(output, &listed); err != nil {
		return ""
	}
	byID := func(entry map[string]any) bool {
		return sessionID != "" && str(entry["id"]) == sessionID
	}
	byName := func(entry map[string]any) bool {
		return sessionID == "" && str(entry["name"]) == session
	}
	for _, entry := range listed {
		if !byID(entry) && !byName(entry) {
			continue
		}
		if uuid := str(entry["sessionId"]); uuid != "" {
			return uuid
		}
	}
	return ""
}

// str reads one JSON value of a decoded listing as a string, "" for every
// other shape.
func str(value any) string {
	text, _ := value.(string)
	return text
}
