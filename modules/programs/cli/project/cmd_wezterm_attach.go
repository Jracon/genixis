package main

import (
	"fmt"
	"io"
	"strings"

	"genixis/project/internal/spec"
)

// weztermAttachError opens the tab of a session in the window of the GUI
// behind the forward of a remote host window (see wezterm.go) and adapts
// its failure to the builder's error type. The caller has already checked
// that no other client shows the session.
func weztermAttachError(target, name string) *toolError {
	if _, err := weztermAttach(target, name, false); err != nil {
		return wrapGeneral(err)
	}
	return nil
}

// cmdWeztermAttach is the PATH form of wezterm-attach, a symlink beside the
// project binary. From a shell behind the socket forward of a remote host
// window it opens the tab of one session in the window of the GUI; from
// every other shell — a local one, and a plain ssh login — it attaches the
// session in this terminal (issue #520).
func cmdWeztermAttach(argv []string, stdout, stderr io.Writer) spec.ExitCode {
	if helpFlag(argv) {
		printCommandDoc(stdout, "wezterm-attach")
		return spec.Success
	}
	if len(argv) != 1 || argv[0] == "" {
		fmt.Fprintln(stderr, "usage: wezterm-attach <session>")
		return spec.ArgError
	}
	var err error
	if guiTabReachable() {
		_, err = weztermAttach(argv[0], strings.TrimPrefix(argv[0], "="), false)
	} else {
		// the *toolError of the attach stays a pointer here: a typed nil
		// would read as a failure of the error interface
		if toolErr := tmuxAttachError(argv[0]); toolErr != nil {
			err = toolErr
		}
	}
	if err != nil {
		fmt.Fprintf(stderr, "wezterm-attach: %v\n", err)
		return spec.GeneralError
	}
	return spec.Success
}
