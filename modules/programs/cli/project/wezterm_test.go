package main

import (
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"syscall"
	"testing"
	"time"

	"genixis/project/internal/shell"
)

// The windows of issue #101, one per user and host: the pure finders read
// what `wezterm cli list --format json` reports, a window is found by its
// computed title (issue #115), and the tab of a session by its pinned name.
// The WezTerm calls themselves stay outside the tests. The scratch
// acceptance covers them.

// hostWindowList is a desktop of two windows: the local one with a home tab
// and a session tab, the window of a remote user and host beside it, and a
// window without a pinned title that is no window of the layer at all.
func hostWindowList() []weztermPane {
	return []weztermPane{
		{PaneID: 0, TabID: 0, WindowID: 0},
		{PaneID: 1, TabID: 1, WindowID: 1, TabTitle: "home", WindowTitle: "jademeskill@m2pro-mbp"},
		{PaneID: 2, TabID: 2, WindowID: 1, TabTitle: "genixis", WindowTitle: "jademeskill@m2pro-mbp"},
		{PaneID: 3, TabID: 3, WindowID: 2, TabTitle: "home", WindowTitle: "dev@services"},
		{PaneID: 4, TabID: 4, WindowID: 2, TabTitle: "genixis", WindowTitle: "dev@services"},
	}
}

func TestWeztermHostWindowDiscovery(t *testing.T) {
	panes := hostWindowList()
	if id, ok := weztermWindowWithTitle(panes, "jademeskill@m2pro-mbp"); !ok || id != 1 {
		t.Errorf("window of the local user and host = %d, %v; want 1, true", id, ok)
	}
	if id, ok := weztermWindowWithTitle(panes, "dev@services"); !ok || id != 2 {
		t.Errorf("window of the remote user and host = %d, %v; want 2, true", id, ok)
	}
	// a second user on a host that already has a window gets none of it:
	// the sessions of two users never share one window
	if _, ok := weztermWindowWithTitle(panes, "root@services"); ok {
		t.Errorf("a window of another user was found")
	}
	if _, ok := weztermWindowWithTitle(panes, "services"); ok {
		t.Errorf("a window titled with the host alone was found")
	}
	// a window without a pinned title is no window of the layer, not even
	// for the empty title
	if _, ok := weztermWindowWithTitle(panes, ""); ok {
		t.Errorf("the empty title matched a window")
	}
}

func TestWeztermSessionTabByName(t *testing.T) {
	panes := hostWindowList()
	if id, ok := weztermTabWithTitle(panes, 1, "genixis"); !ok || id != 2 {
		t.Errorf("session tab = %d, %v; want 2, true", id, ok)
	}
	// the home tab is a tab of the same kind, under its reserved name
	if id, ok := weztermTabWithTitle(panes, 1, "home"); !ok || id != 1 {
		t.Errorf("home tab = %d, %v; want 1, true", id, ok)
	}
	if _, ok := weztermTabWithTitle(panes, 1, "themes"); ok {
		t.Errorf("a session with no tab was found")
	}
	// the tab of another window never matches, and neither does an untitled
	// tab
	if _, ok := weztermTabWithTitle(panes, 0, "home"); ok {
		t.Errorf("an untitled tab matched the home tab name")
	}
}

func TestHostnameTitle(t *testing.T) {
	for host, want := range map[string]string{
		"m2pro-mbp":            "m2pro-mbp",
		"m2pro-mbp.local":      "m2pro-mbp",
		"M2Pro-MBP.home":       "m2pro-mbp",
		"services.localdomain": "services",
		"desktop":              "desktop",
	} {
		if got := hostnameTitle(host); got != want {
			t.Errorf("hostnameTitle(%q) = %q, want %q", host, got, want)
		}
	}
}

// The title of a window is user@host, whatever the case of the parts and
// the domain of the resolver: two calls that name one login must agree.
func TestHostWindowTitle(t *testing.T) {
	for _, tc := range []struct{ user, host, want string }{
		{"jademeskill", "m2pro-mbp", "jademeskill@m2pro-mbp"},
		{"jademeskill", "m2pro-mbp.local", "jademeskill@m2pro-mbp"},
		{"dev", "services.localdomain", "dev@services"},
		{"Dev", "Services", "dev@services"},
	} {
		if got := hostWindowTitle(tc.user, tc.host); got != tc.want {
			t.Errorf("hostWindowTitle(%q, %q) = %q, want %q", tc.user, tc.host, got, tc.want)
		}
	}
}

// The one attach command behind the tab and the window of a session: a
// local shell runs a tmux attach against the target, and a shell behind
// the forward of a remote host window ssh's back into this login, because
// the GUI runs on the machine at the other end of the forward (issue
// #141). The pane script itself is pinned by TestRemoteAttachCommand.
func TestAttachCommand(t *testing.T) {
	live, _ := net.Listen("unix", filepath.Join(t.TempDir(), "gui-sock-live"))
	defer live.Close()
	t.Setenv("SSH_CONNECTION", "")
	got := attachCommand("=42", "genixis")
	if want := []string{"tmux", "attach", "-t", "=42"}; !slices.Equal(got, want) {
		t.Errorf("attach of a local shell = %q, want %q", got, want)
	}
	t.Setenv("SSH_CONNECTION", "10.0.0.4 4242 10.0.0.9 22")
	t.Setenv("WEZTERM_UNIX_SOCKET", live.Addr().String())
	t.Setenv("PROJECT_GUI_SOCKET", "/tmp/gui-sock-4")
	got = attachCommand("=42", "genixis")
	if got[0] != "sh" || got[1] != "-c" {
		t.Fatalf("attach behind a forward = %q, want the pane script of a tab", got)
	}
	script := got[2]
	if !strings.Contains(script, "tmux attach -t =genixis") || !strings.Contains(script, "PROJECT_GUI_SOCKET=/tmp/gui-sock-4") {
		t.Errorf("the script of a forward attaches to the session and carries the socket: %q", script)
	}
}

// The home tab of the window of one user and host carries the marker that
// the WezTerm config reads as the window title: the reserved home name on
// this machine, or the login of a delegated window.
func TestHomeTabTitle(t *testing.T) {
	if got := homeTabTitle(localWindowTitle()); got != "home" {
		t.Errorf("home tab title of the local window = %q; want home", got)
	}
	if got := homeTabTitle(delegatedTitle); got != delegatedTitle {
		t.Errorf("home tab title of a delegated window = %q; want %s", got, delegatedTitle)
	}
}

// delegatedTitle is the title of a delegated window that no machine holds
// as its local one: the tests of the remote home tab must take the remote
// branch on every machine, also on services as dev, where dev@services is
// the title of the local window.
const delegatedTitle = "root@alpha-tower"

// A window title names a remote login when it is not this user on this
// host, and the title itself is the ssh target of that login.
func TestLoginTarget(t *testing.T) {
	if target, ok := loginTarget(localWindowTitle()); ok {
		t.Errorf("the local window title named a remote login: %q", target)
	}
	if target, ok := loginTarget(""); ok {
		t.Errorf("the empty title named a remote login: %q", target)
	}
	if target, ok := loginTarget("services"); ok {
		t.Errorf("a title without a login user named a remote login: %q", target)
	}
	if target, ok := loginTarget(delegatedTitle); !ok || target != delegatedTitle {
		t.Errorf("login target of a delegated window = %q, %v; want %s, true", target, ok, delegatedTitle)
	}
}

// The home tab of a remote login stays a plain shell: the command marks
// its pane with PROJECT_HOME_TAB, and the interactive init of fish runs
// no bare tmux under that mark (issue #134), so the tab joins no session,
// and a plain ssh login keeps its auto-attach. The greeting of the shell,
// the fastfetch panel, comes from the build of the remote (issue #297),
// so the command carries no fastfetch of its own. The line is pinned
// word for word, because the login shell of the remote, fish or a POSIX
// shell alike, parses it. The forward of the tab rides the same env
// prefix (issue #141): the shell of the home tab opens tabs in the window
// it lives in.
func TestRemoteHomeCommand(t *testing.T) {
	want := `exec env PROJECT_HOME_TAB=1 $SHELL -l`
	if got := remoteHomeCommand(nil); got != want {
		t.Errorf("remote home command = %q, want %q", got, want)
	}
	forward := &guiForward{local: "/tmp/gui-sock-4", remote: "/tmp/wezterm-fwd-7"}
	want = `exec env PROJECT_HOME_TAB=1 WEZTERM_UNIX_SOCKET=/tmp/wezterm-fwd-7 PROJECT_GUI_SOCKET=/tmp/gui-sock-4` +
		` $SHELL -l`
	if got := remoteHomeCommand(forward); got != want {
		t.Errorf("remote home command with a forward = %q, want %q", got, want)
	}
}

// The new-tab key of a login window runs the remote home command in the
// WezTerm config (issue #142), and the project tool runs it on the home tab
// of that window: the copy in the config must stay word for word the same
// as the form of no forward, or a new tab drifts from its home tab. The
// loop pieces of the pane script ride the same rule (issue #882): a tab of
// the key and a tab of the tool must offer the same re-establish state.
// The quoted words of the script ride the same rule too (issue #929): the
// marker check of the config admits a window title that holds a quote
// byte, and the config must quote the target and the command the way the
// tool quotes them, or the local sh reads a broken or an injected line.
// The Nix build of this check ships the Go module alone, so the probe skips
// where the file is not beside it. A run from a checkout holds both halves.
func TestRemoteHomeCommandAgreesWithWeztermConfig(t *testing.T) {
	src, err := os.ReadFile(filepath.Join("..", "..", "gui", "wezterm.nix"))
	if err != nil {
		t.Skipf("wezterm.nix is not beside this module: %v", err)
	}
	if !strings.Contains(string(src), remoteHomeCommand(nil)) {
		t.Errorf("wezterm.nix does not hold the remote home command word for word: %s", remoteHomeCommand(nil))
	}
	if !strings.Contains(string(src), sshTabLoopHead) {
		t.Errorf("wezterm.nix does not hold the head of the ssh tab loop word for word: %s", sshTabLoopHead)
	}
	if !strings.Contains(string(src), sshTabLoopTail) {
		t.Errorf("wezterm.nix does not hold the tail of the ssh tab loop word for word: %s", sshTabLoopTail)
	}
	// the gsub of the copy substitutes the escaped form of one quote byte:
	// the close-escape-open idiom that shell.Quote writes for an embedded
	// quote byte, without the wrapping quotes of the whole word. The nix
	// string of the config escapes the closing pair of that idiom with one
	// more quote byte, so the file holds the pair as three.
	quoteEscape := strings.TrimSuffix(strings.TrimPrefix(shell.Quote(`'`), `'`), `'`)
	if !strings.Contains(string(src), `.. [[ -t ]] .. shQuote(target) ..`) {
		t.Errorf("wezterm.nix does not quote the target of the new-tab key: %s", quoteEscape)
	}
	if !strings.Contains(string(src), `.. shQuote(remoteHomeCommand) .. sshTabLoopTail`) {
		t.Errorf("wezterm.nix does not quote the remote home command of the new-tab key")
	}
	if !strings.Contains(string(src), `string.gsub(word, [[']], [[`+quoteEscape+`']])`) {
		t.Errorf("wezterm.nix does not escape a quote byte the way shell.Quote does: %s", quoteEscape)
	}
	// a window title with a quote byte: the pane script of the key holds the
	// title as one word. The probe builds the script from the pinned pieces
	// the way the config builds it, and sh -n reads the script and runs none
	// of it.
	if _, err := exec.LookPath("sh"); err != nil {
		t.Skipf("sh is not on PATH: %v", err)
	}
	target := `dev'@services`
	script := sshTabLoopHead + ` -t ` + shell.Quote(target) + ` -- ` + shell.Quote(remoteHomeCommand(nil)) + sshTabLoopTail
	path := filepath.Join(t.TempDir(), "pane-script")
	if err := os.WriteFile(path, []byte(script+"\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if out, err := exec.Command("sh", "-n", path).CombinedOutput(); err != nil {
		t.Errorf("sh -n rejects the pane script of a title with a quote byte %q: %v: %s", script, err, out)
	}
}

// The home tab of a fresh host window: a fish in the home directory of
// the user. The interactive init of the shell prints the fastfetch panel
// at its start (issue #297), so the spawn command runs the shell alone.
// The home tab of a remote login runs on that login: an ssh to the user
// and the host of the title, and no local shell and no local directory
// reach the pane. The ssh of the tab forwards the GUI socket when one
// exists (issue #141).
func TestHomeTabCommand(t *testing.T) {
	got := weztermHomeTabArgs(localWindowTitle(), "/home/dev", nil)
	want := []string{
		"spawn", "--new-window",
		"--cwd", "/home/dev",
		"--", "sh", "-c", `exec "${SHELL:-fish}"`,
	}
	if !slices.Equal(got, want) {
		t.Errorf("home tab command of the local window = %q, want %q", got, want)
	}
	// no home directory: the tab starts in the default one
	got = weztermHomeTabArgs(localWindowTitle(), "", nil)
	if slices.Contains(got, "--cwd") {
		t.Errorf("home tab command of no cwd keeps --cwd: %q", got)
	}
	// the home tab of a delegated window runs on its login: the pane script
	// of the title, the remote command inside it, and no local cwd
	got = weztermHomeTabArgs(delegatedTitle, "/home/dev", nil)
	want = []string{
		"spawn", "--new-window",
		"--", "sh", "-c", `while :; do ssh -o ConnectTimeout=10 -o ServerAliveInterval=15 -o ServerAliveCountMax=3` +
			` -t 'root@alpha-tower' -- 'exec env PROJECT_HOME_TAB=1 $SHELL -l'` +
			` && exit; printf '\nssh ended; press Enter to reconnect, or Ctrl+D to close.\n'; read -r x || exit; done`,
	}
	if !slices.Equal(got, want) {
		t.Errorf("home tab command of a delegated window = %q, want %q", got, want)
	}
	if slices.Contains(got, "--cwd") {
		t.Errorf("home tab command of a remote login keeps a local cwd: %q", got)
	}
	// a GUI that is up gives the ssh of the tab a forward: -R names the
	// remote socket and the GUI socket of this machine, and the remote
	// command exports both paths to the login
	forward := &guiForward{local: "/tmp/gui-sock-4", remote: "/tmp/wezterm-fwd-7"}
	got = weztermHomeTabArgs(delegatedTitle, "/home/dev", forward)
	want = []string{
		"spawn", "--new-window",
		"--", "sh", "-c", `while :; do ssh -o ConnectTimeout=10 -o ServerAliveInterval=15 -o ServerAliveCountMax=3` +
			` -o ExitOnForwardFailure=yes -R '/tmp/wezterm-fwd-7:/tmp/gui-sock-4' -t 'root@alpha-tower'` +
			` -- 'exec env PROJECT_HOME_TAB=1 WEZTERM_UNIX_SOCKET=/tmp/wezterm-fwd-7 PROJECT_GUI_SOCKET=/tmp/gui-sock-4 $SHELL -l'` +
			` && exit; printf '\nssh ended; press Enter to reconnect, or Ctrl+D to close.\n'; read -r x || exit; done`,
	}
	if !slices.Equal(got, want) {
		t.Errorf("home tab command with a forward = %q, want %q", got, want)
	}
}

// The pane script of a tab of a remote host window (issue #882): sh runs
// the ssh in a loop, the ServerAlive pair ends a dead line of a sleep of
// the machine that runs the GUI, and the prompt holds the pane for one
// Enter. A clean exit of the ssh exits the loop, so a deliberate logout
// closes the tab as before. The script is pinned word for word, and the
// copy in the WezTerm config is held against the same bytes by
// TestRemoteHomeCommandAgreesWithWeztermConfig.
func TestSshTabArgs(t *testing.T) {
	got := sshTabArgs("dev@services", "exec $SHELL -l", nil)
	want := []string{
		"sh", "-c", `while :; do ssh -o ConnectTimeout=10 -o ServerAliveInterval=15 -o ServerAliveCountMax=3` +
			` -t 'dev@services' -- 'exec $SHELL -l'` +
			` && exit; printf '\nssh ended; press Enter to reconnect, or Ctrl+D to close.\n'; read -r x || exit; done`,
	}
	if !slices.Equal(got, want) {
		t.Errorf("pane script of a tab without a forward = %q, want %q", got, want)
	}
	got = sshTabArgs("dev@services", "exec $SHELL -l",
		&guiForward{local: "/tmp/gui-sock-4", remote: "/tmp/wezterm-fwd-7"})
	want = []string{
		"sh", "-c", `while :; do ssh -o ConnectTimeout=10 -o ServerAliveInterval=15 -o ServerAliveCountMax=3` +
			` -o ExitOnForwardFailure=yes -R '/tmp/wezterm-fwd-7:/tmp/gui-sock-4' -t 'dev@services' -- 'exec $SHELL -l'` +
			` && exit; printf '\nssh ended; press Enter to reconnect, or Ctrl+D to close.\n'; read -r x || exit; done`,
	}
	if !slices.Equal(got, want) {
		t.Errorf("pane script of a tab with a forward = %q, want %q", got, want)
	}
}

// The pane script of a tab runs under the sh of the machine that runs the
// GUI, and the command of a session tab holds single quotes
// (remoteSessionCommand): shell.Quote must land every argument as one word
// of that script, or the local sh splits the line or expands it. The probe
// parses each built script with sh -n over a file of its own, which reads
// the script and runs none of it. The check needs the sh binary, so it
// skips where PATH holds none.
func TestSshTabScriptParses(t *testing.T) {
	if _, err := exec.LookPath("sh"); err != nil {
		t.Skipf("sh is not on PATH: %v", err)
	}
	forward := &guiForward{local: "/tmp/gui-sock-4", remote: "/tmp/wezterm-fwd-7"}
	for _, tc := range []struct {
		target  string
		cmd     string
		forward *guiForward
	}{
		{"dev@services", remoteHomeCommand(nil), nil},
		{"dev@services", remoteHomeCommand(forward), forward},
		{"dev@services", remoteSessionCommand("genixis", nil), nil},
		{"dev@services", remoteSessionCommand("genixis", forwardEnvArgs(forward)), forward},
	} {
		script := sshTabScript(tc.target, tc.cmd, tc.forward)
		path := filepath.Join(t.TempDir(), "pane-script")
		if err := os.WriteFile(path, []byte(script+"\n"), 0o644); err != nil {
			t.Fatal(err)
		}
		if out, err := exec.Command("sh", "-n", path).CombinedOutput(); err != nil {
			t.Errorf("sh -n rejects the pane script %q: %v: %s", script, err, out)
		}
	}
}

// The sockets of the GUI sit in the runtime dir of wezterm, the same
// directory upstream computes (RUNTIME_DIR, config/src/lib.rs): the XDG
// runtime dir plus wezterm on Linux, /tmp/wezterm when no runtime dir
// exists, and the .local/share/wezterm directory of the home directory on
// every other system. The issue names the same directory for m2pro-mbp.
func TestWeztermSocketDir(t *testing.T) {
	if !goosLinux {
		want := filepath.Join(userHomeDir(), ".local", "share", "wezterm")
		if got := weztermSocketDir(); got != want {
			t.Errorf("socket dir = %q, want %q", got, want)
		}
		return
	}
	t.Setenv("XDG_RUNTIME_DIR", "/run/user/1042")
	if got := weztermSocketDir(); got != "/run/user/1042/wezterm" {
		t.Errorf("socket dir of the runtime dir = %q, want /run/user/1042/wezterm", got)
	}
	t.Setenv("XDG_RUNTIME_DIR", "")
	if got := weztermSocketDir(); got != "/tmp/wezterm" {
		t.Errorf("socket dir of no runtime dir = %q, want /tmp/wezterm", got)
	}
}

// listen opens a live unix socket at the path for one test: a listener
// answers a dial on it, so the path plays the socket of a GUI that runs.
func listen(t *testing.T, path string) {
	t.Helper()
	listener, err := net.Listen("unix", path)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { listener.Close() })
}

// deadSocket leaves a socket file at the path with no process that answers
// on it: the shape that a GUI which died without its cleanup leaves
// behind. A dial on it fails, and a stat of it still shows a socket.
func deadSocket(t *testing.T, path string) {
	t.Helper()
	fd, err := syscall.Socket(syscall.AF_UNIX, syscall.SOCK_STREAM, 0)
	if err != nil {
		t.Fatal(err)
	}
	defer syscall.Close(fd)
	if err := syscall.Bind(fd, &syscall.SockaddrUnix{Name: path}); err != nil {
		t.Fatal(err)
	}
}

// The socket of the GUI is found again for every tab, because a restart of
// the GUI changes the pid in the name: the variable of a pane wins while a
// process answers on it, and otherwise the newest gui-sock of the socket
// dir that a process answers on does. A dial probes the liveness (issue
// #745): a GUI that died without its cleanup leaves its socket file
// behind, and the file alone names no process.
func TestGuiSocketOnThisMachine(t *testing.T) {
	dir := t.TempDir()
	t.Setenv("WEZTERM_UNIX_SOCKET", "")
	if got := guiSocketOnThisMachine(dir); got != "" {
		t.Errorf("socket of an empty socket dir = %q, want none", got)
	}
	older := filepath.Join(dir, "gui-sock-10")
	listen(t, older)
	fresh := filepath.Join(dir, "gui-sock-20")
	listen(t, fresh)
	old := time.Now().Add(-time.Hour)
	if err := os.Chtimes(fresh, time.Now(), time.Now()); err != nil {
		t.Fatal(err)
	}
	if err := os.Chtimes(older, old, old); err != nil {
		t.Fatal(err)
	}
	if got := guiSocketOnThisMachine(dir); got != fresh {
		t.Errorf("socket of the socket dir = %q, want the newest %q", got, fresh)
	}
	// the variable of a pane wins while a process answers on it
	t.Setenv("WEZTERM_UNIX_SOCKET", older)
	if got := guiSocketOnThisMachine(dir); got != older {
		t.Errorf("socket of the pane variable = %q, want %q", got, older)
	}
	// a socket file that no process answers on falls back to the socket
	// dir, also when the pane variable names it: the file alone names no
	// GUI
	deadPane := filepath.Join(dir, "gui-sock-30")
	deadSocket(t, deadPane)
	t.Setenv("WEZTERM_UNIX_SOCKET", deadPane)
	if got := guiSocketOnThisMachine(dir); got != fresh {
		t.Errorf("socket behind a dead pane variable = %q, want %q", got, fresh)
	}
	// a missing path in the pane variable falls back to the socket dir
	t.Setenv("WEZTERM_UNIX_SOCKET", filepath.Join(dir, "gui-sock-gone"))
	if got := guiSocketOnThisMachine(dir); got != fresh {
		t.Errorf("socket behind a missing pane variable = %q, want %q", got, fresh)
	}
	// the newest entry that no process answers on loses to an older entry
	// that answers: the dead file of the prior GUI can carry the newer time
	// beside the fresh socket of the restart
	t.Setenv("WEZTERM_UNIX_SOCKET", "")
	deadNewest := filepath.Join(dir, "gui-sock-40")
	deadSocket(t, deadNewest)
	newest := time.Now().Add(time.Minute)
	if err := os.Chtimes(deadNewest, newest, newest); err != nil {
		t.Fatal(err)
	}
	if got := guiSocketOnThisMachine(dir); got != fresh {
		t.Errorf("socket beside a dead newest entry = %q, want the live %q", got, fresh)
	}
	// a socket dir of dead files alone names no GUI
	deadDir := t.TempDir()
	deadSocket(t, filepath.Join(deadDir, "gui-sock-50"))
	if got := guiSocketOnThisMachine(deadDir); got != "" {
		t.Errorf("socket of a dir of dead files = %q, want none", got)
	}
}

// A shell behind the forward of a remote host window knows the GUI socket
// of the machine that owns the window from PROJECT_GUI_SOCKET, and a shell
// without a forward builds none.
func TestCarriedGuiForward(t *testing.T) {
	t.Setenv("PROJECT_GUI_SOCKET", "")
	if got := carriedGuiForward(); got != nil {
		t.Errorf("forward of no variable = %v, want none", got)
	}
	t.Setenv("PROJECT_GUI_SOCKET", "/tmp/gui-sock-4")
	got := carriedGuiForward()
	if got == nil || got.local != "/tmp/gui-sock-4" {
		t.Fatalf("forward of the variable = %v, want local /tmp/gui-sock-4", got)
	}
	if got.remote == "" || got.remote == got.local {
		t.Errorf("remote path of the forward = %q, want a fresh unique path", got.remote)
	}
}

// guiForwarded names the shell of a tab whose ssh put a socket on this
// host: the login came over ssh, and the variable names a live socket, so
// a pane of the GUI itself and a login whose forward never came up both
// keep the behavior of a local shell.
func TestGuiForwarded(t *testing.T) {
	live, _ := net.Listen("unix", filepath.Join(t.TempDir(), "gui-sock-live"))
	defer live.Close()
	t.Setenv("SSH_CONNECTION", "")
	t.Setenv("WEZTERM_UNIX_SOCKET", live.Addr().String())
	if guiForwarded() {
		t.Errorf("a pane of the GUI itself sat behind a forward")
	}
	t.Setenv("SSH_CONNECTION", "10.0.0.4 4242 10.0.0.9 22")
	t.Setenv("WEZTERM_UNIX_SOCKET", "")
	if guiForwarded() {
		t.Errorf("a plain ssh login without the variable sat behind a forward")
	}
	t.Setenv("WEZTERM_UNIX_SOCKET", filepath.Join(t.TempDir(), "gui-sock-gone"))
	if guiForwarded() {
		t.Errorf("a login whose forward never came up sat behind a forward")
	}
	t.Setenv("WEZTERM_UNIX_SOCKET", live.Addr().String())
	if !guiForwarded() {
		t.Errorf("the shell of a tab with a live forward sat behind no forward")
	}
}

// localSocketDir points the socket lookup of this machine at an empty
// directory for one test, and returns the socket dir: no GUI of the machine
// that runs the tests reaches the resolution of the layer. The runtime dir
// serves Linux, the home directory serves every other system.
func localSocketDir(t *testing.T) string {
	t.Helper()
	root := t.TempDir()
	t.Setenv("XDG_RUNTIME_DIR", root)
	t.Setenv("HOME", root)
	dir := weztermSocketDir()
	must(t, os.MkdirAll(dir, 0o755))
	return dir
}

// Every wezterm call of a shell behind a socket forward carries a sanitized
// environment (issue #160): `wezterm cli spawn` gives the environment of the
// caller to the new pane, and the GUI at the other end of the forward
// resolves the pane program against it, so the environment of the remote
// host, whose PATH holds no binary of the machine of the GUI, cannot serve
// it. HOME and USER derive from PROJECT_GUI_SOCKET, PATH holds the shared
// system directories and the profile entries of that home, TERM is wezterm,
// and WEZTERM_UNIX_SOCKET stays for the cli itself. A shell without a
// forward keeps the environment of the caller, with only the tmux client
// variables stripped. The base of a local shell pins the socket of a GUI
// that answers on every call (issue #745): a dead value of the pane
// variable reaches no wezterm call, and the pin of a live value repeats
// the value, so a pane of the GUI keeps its behavior.
func TestWeztermBase(t *testing.T) {
	t.Setenv("SSH_CONNECTION", "")
	t.Setenv("WEZTERM_UNIX_SOCKET", "")
	dir := localSocketDir(t)
	want := []string{"-u", "TMUX", "-u", "TMUX_PANE", "wezterm"}
	if got := weztermBase(); !slices.Equal(got, want) {
		t.Errorf("base of a local shell without a GUI = %q, want %q", got, want)
	}
	// a GUI that answers pins its socket on the call: the value of the pane
	// variable is dead, and the restart of the GUI made the socket of the
	// dir
	gui := filepath.Join(dir, "gui-sock-31")
	listen(t, gui)
	t.Setenv("WEZTERM_UNIX_SOCKET", filepath.Join(dir, "gui-sock-gone"))
	want = []string{"-u", "TMUX", "-u", "TMUX_PANE", "WEZTERM_UNIX_SOCKET=" + gui, "wezterm"}
	if got := weztermBase(); !slices.Equal(got, want) {
		t.Errorf("base behind a dead pane variable = %q, want %q", got, want)
	}
	// the pin of a live value of a pane of the GUI repeats the value
	t.Setenv("WEZTERM_UNIX_SOCKET", gui)
	if got := weztermBase(); !slices.Equal(got, want) {
		t.Errorf("base of a live pane = %q, want %q", got, want)
	}
	live, _ := net.Listen("unix", filepath.Join(t.TempDir(), "gui-sock-live"))
	defer live.Close()
	t.Setenv("SSH_CONNECTION", "10.0.0.4 4242 10.0.0.9 22")
	t.Setenv("WEZTERM_UNIX_SOCKET", live.Addr().String())
	t.Setenv("PROJECT_GUI_SOCKET", "/Users/jade/.local/share/wezterm/gui-sock-4")
	want = []string{
		"-i",
		"HOME=/Users/jade",
		"USER=jade",
		"PATH=/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:/run/current-system/sw/bin" +
			":/Users/jade/.nix-profile/bin:/etc/profiles/per-user/jade/bin",
		"TERM=wezterm",
		"WEZTERM_UNIX_SOCKET=" + live.Addr().String(),
		"wezterm",
	}
	if got := weztermBase(); !slices.Equal(got, want) {
		t.Errorf("base behind a forward = %q, want %q", got, want)
	}
	// a socket of a Linux runtime dir names no home of the user of the GUI:
	// no HOME, no USER, and no profile entry of an unknown user is built
	t.Setenv("PROJECT_GUI_SOCKET", "/run/user/1042/wezterm/gui-sock-5")
	want = []string{
		"-i",
		"PATH=/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:/run/current-system/sw/bin",
		"TERM=wezterm",
		"WEZTERM_UNIX_SOCKET=" + live.Addr().String(),
		"wezterm",
	}
	if got := weztermBase(); !slices.Equal(got, want) {
		t.Errorf("base of a runtime-dir socket = %q, want %q", got, want)
	}
}

// Every cli call of the window layer carries `--no-auto-start` (issue
// #745): no call of this layer starts a wezterm-mux-server of its own. A
// GUI that answers serves the call, and a machine without one fails the
// call, so the fallback of `wezterm start` covers that machine.
func TestWeztermCli(t *testing.T) {
	t.Setenv("SSH_CONNECTION", "")
	t.Setenv("WEZTERM_UNIX_SOCKET", "")
	dir := localSocketDir(t)
	want := []string{"-u", "TMUX", "-u", "TMUX_PANE", "wezterm", "cli", "--no-auto-start"}
	if got := weztermCli(); !slices.Equal(got, want) {
		t.Errorf("cli of a local shell without a GUI = %q, want %q", got, want)
	}
	gui := filepath.Join(dir, "gui-sock-31")
	listen(t, gui)
	t.Setenv("WEZTERM_UNIX_SOCKET", filepath.Join(dir, "gui-sock-gone"))
	got := weztermCli()
	if !slices.Contains(got, "WEZTERM_UNIX_SOCKET="+gui) {
		t.Errorf("cli behind a dead pane variable pins no live socket: %q", got)
	}
	if got[len(got)-2] != "cli" || got[len(got)-1] != "--no-auto-start" {
		t.Errorf("cli prefix does not end with the cli group and `--no-auto-start`: %q", got)
	}
}

// The home of the user of the GUI is the directory that holds the
// .local/share/wezterm directory of the socket that PROJECT_GUI_SOCKET
// names. A socket below another root names no home.
func TestGuiSocketHome(t *testing.T) {
	for _, tc := range []struct{ socket, want string }{
		{"/Users/jade/.local/share/wezterm/gui-sock-4", "/Users/jade"},
		{"/home/dev/.local/share/wezterm/gui-sock-40", "/home/dev"},
		{"/run/user/1042/wezterm/gui-sock-5", ""},
		{"/tmp/wezterm/gui-sock-5", ""},
		{"gui-sock-4", ""},
		{"", ""},
	} {
		if got := guiSocketHome(tc.socket); got != tc.want {
			t.Errorf("home of %q = %q, want %q", tc.socket, got, tc.want)
		}
	}
}
