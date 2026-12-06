// Package identity resolves and applies the per-worktree git identity of a
// leg.
//
// A leg is one session on one worktree: an agent session, or the owner in
// the inverted pairing of standing principle 10. The identity of a leg is
// selectable per leg, so a leg that the owner writes commits with the owner
// as author. Every process in the worktree then commits and pushes under
// that identity, because it lives in the per-worktree git config.
//
// The profiles come from main/.claude/settings.local.json, a machine-local
// file that git never commits:
//
//	{
//	  "env": { "GIT_SSH_COMMAND": "ssh -i ~/.ssh/claude-bot -o IdentitiesOnly=yes", ... },
//	  "project": { "identity": {
//	    "owner": { "name": "Jade Meskill", "email": "jade@example" }
//	  }}
//	}
//
// The agent profile (the default) falls back to the legacy env keys
// GIT_SSH_COMMAND and GIT_AUTHOR_*/GIT_COMMITTER*, which is the identity the
// tool has always written. The owner profile falls back to the global git
// config of the user, and clears the ssh command override, so an owner leg
// pushes through the login key of the person. Any other profile name comes
// from the project.identity table only.
//
// The env block of the settings file also reaches the session itself: the
// harness applies it over the environment of the spawned process, so an env
// GIT_SSH_COMMAND there replaces the transport that the environment carried.
// A dispatcher leg carries its transport exactly that way, in the environment
// of its unit. Resolve refuses that conflict instead of letting one transport
// win in silence (issue 766).
package identity

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"

	"genixis/project/internal/backend"
)

// Identity is the git identity of one leg.
type Identity struct {
	// Name and Email are user.name and user.email. Empty means inherit.
	Name string
	// Email is user.email. Empty means inherit.
	Email string
	// SSHCommand is core.sshCommand, the push key of the leg. Empty means
	// the ssh config of the user applies.
	SSHCommand string
}

// Default profiles.
const (
	Agent = "agent"
	Owner = "owner"
)

type settingsFile struct {
	Env     map[string]string `json:"env"`
	Project struct {
		Identity map[string]Identity `json:"identity"`
	} `json:"project"`
}

// TransportConflictError reports a spawn whose identity resolves an ssh
// command while the environment of the spawn already holds one. The harness
// applies the env block of the settings layers over the environment of the
// session, so the value of the settings file wins in every shell, and the
// transport that the environment carried — the tier transport of a
// dispatcher leg — breaks with no error that names it. The error text names
// the file, both values, and the cure.
type TransportConflictError struct {
	// Profile is the identity profile that resolved the ssh command.
	Profile string
	// Settings is the ssh command that the settings file resolved.
	Settings string
	// Env is the GIT_SSH_COMMAND that the environment already held.
	Env string
}

func (e *TransportConflictError) Error() string {
	return fmt.Sprintf(
		"main/.claude/settings.local.json gives the %s profile the ssh command %q, "+
			"and the environment of this spawn already holds GIT_SSH_COMMAND %q: "+
			"two ssh transports compete, the settings layer wins in every shell of "+
			"the session, and the other transport breaks with no error that names "+
			"it; remove env GIT_SSH_COMMAND from main/.claude/settings.local.json, "+
			"or unset the variable of the environment, and start the leg again",
		e.Profile, e.Settings, e.Env)
}

// Resolve picks the identity of a leg. git is the backend the caller works
// with, so the owner profile reads the global config through the same seam
// as every other git read of the tool. mainDir is the project's main
// checkout, whose settings.local.json holds the profiles. Unknown profile
// names are an error, so a typo never silently writes the agent identity
// into an owner leg.
//
// Resolve also refuses a transport conflict (issue 766): when the resolved
// identity holds an ssh command and the environment already holds
// GIT_SSH_COMMAND, the env block of the settings file overrides that
// variable in every shell of the session, so the caller must remove one of
// the two transports before a leg starts. The answer is a
// *TransportConflictError.
func Resolve(git backend.Backend, mainDir, profile string) (Identity, error) {
	if profile == "" {
		profile = Agent
	}
	id, err := resolve(git, mainDir, profile)
	if err != nil {
		return Identity{}, err
	}
	if env := os.Getenv("GIT_SSH_COMMAND"); id.SSHCommand != "" && env != "" {
		return Identity{}, &TransportConflictError{Profile: profile, Settings: id.SSHCommand, Env: env}
	}
	return id, nil
}

func resolve(git backend.Backend, mainDir, profile string) (Identity, error) {
	raw, err := os.ReadFile(filepath.Join(mainDir, ".claude", "settings.local.json"))
	if err != nil {
		if os.IsNotExist(err) {
			if profile == Agent || profile == Owner {
				return Identity{}, nil
			}
			return Identity{}, fmt.Errorf("no identity profile %s and no settings.local.json in main", profile)
		}
		return Identity{}, err
	}
	var file settingsFile
	if err := json.Unmarshal(raw, &file); err != nil {
		return Identity{}, fmt.Errorf("settings.local.json: %w", err)
	}
	chosen, ok := file.Project.Identity[profile]
	if ok {
		return chosen, nil
	}
	switch profile {
	case Agent:
		name := file.Env["GIT_AUTHOR_NAME"]
		if name == "" {
			name = file.Env["GIT_COMMITTER_NAME"]
		}
		email := file.Env["GIT_AUTHOR_EMAIL"]
		if email == "" {
			email = file.Env["GIT_COMMITTER_EMAIL"]
		}
		return Identity{
			Name:       name,
			Email:      email,
			SSHCommand: file.Env["GIT_SSH_COMMAND"],
		}, nil
	case Owner:
		return Identity{
			Name:  git.GlobalConfig("user.name"),
			Email: git.GlobalConfig("user.email"),
		}, nil
	}
	return Identity{}, fmt.Errorf("no identity profile %s in main/.claude/settings.local.json", profile)
}

// Apply writes the identity as the per-worktree git config of tree. It also
// applies to a worktree that already exists, so a leg can re-claim a
// worktree under another identity. Empty fields are cleared, not left from
// an earlier leg. Git then applies the identity to every process in the
// worktree, not only to the shells of a session. An empty identity writes
// nothing and leaves the repository config unchanged, as the fish
// implementation did. This function is part of the spine the owner reviews
// line by line: it rewrites repository config.
func Apply(git backend.Backend, mainDir, tree string, id Identity) error {
	if id == (Identity{}) {
		return nil
	}
	if err := git.EnableWorktreeConfig(mainDir); err != nil {
		return err
	}
	if err := setOrClearWorktree(git, tree, "core.sshCommand", id.SSHCommand); err != nil {
		return err
	}
	if err := setOrClearWorktree(git, tree, "user.name", id.Name); err != nil {
		return err
	}
	return setOrClearWorktree(git, tree, "user.email", id.Email)
}

func setOrClearWorktree(git backend.Backend, tree, key, value string) error {
	if value == "" {
		return git.ConfigUnsetWorktree(tree, key)
	}
	return git.ConfigSetWorktree(tree, key, value)
}
