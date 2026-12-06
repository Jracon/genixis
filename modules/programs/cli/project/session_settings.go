package main

import "genixis/project/internal/settings"

// sessionSettings is the settings of one claude start of runSession: the
// memory directory, the plan, and the plan name are shared by every start.
// Permissions ride for a worktree session (spawn and open with a branch).
// Markers ride for a spawn alone, the one delta of the three callers.
func sessionSettings(memoryDir string, permissions *settings.Permissions, plan *settings.Plan, markers []settings.EnvPair, planName string) settings.Settings {
	return settings.Settings{
		MemoryDir:   memoryDir,
		Permissions: permissions,
		Plan:        plan,
		Markers:     markers,
		PlanName:    planName,
	}
}

// treePermissions is the permissions object of one worktree session: the
// spawn rules of the git metadata beside a copy of the tracked project layer
// of the worktree (issue 627). The copy puts the gate rules of the repository
// into the settings file, the one layer that every session kind on record
// loaded. The gate commands of a leg no longer depend on the
// working-directory layer alone. When the project file exists but reads as
// no rule set, the caller warns and copies nothing.
func treePermissions(tree string, reads []string, mainGit string, result *sessionResult) *settings.Permissions {
	permissions := &settings.Permissions{Reads: reads, GitDir: mainGit}
	allow, deny, err := settings.LoadProjectRules(tree)
	if err != nil {
		warn(result, "PROJECT_RULES_UNREADABLE",
			"the project settings file of the worktree reads no rule set, so it rides the working-directory layer alone: %v", err)
		return permissions
	}
	permissions.Allow = allow
	permissions.Deny = deny
	return permissions
}
