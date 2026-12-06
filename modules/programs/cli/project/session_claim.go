package main

import (
	"path/filepath"
	"time"

	"genixis/project/internal/backend"
	"genixis/project/internal/coord"
)

// acquireClaim creates the worktree of a new branch: the atomic claim of
// the coordination vocabulary. A new branch starts from --from, else from
// the branch of the worktree the command runs in, else from the default
// branch. --verified-trunk starts from a trunk the caller verified against
// origin, and the claim then fetches nothing and records no projectBase
// (issue #637). A fetch with a limit brings in what was merged upstream since
// main was last pulled. A spawn whose fetch fails refuses a new branch
// from the default branch. A leg must not start on a base that may be
// older than origin main (issue #100).
func acquireClaim(action, dir, mainDir, tree, branch string, args *sessionArgs, here string, result *sessionResult) (coord.Claim, *toolError) {
	base := gitBackend.DefaultBranch(mainDir)
	if base == "" {
		base = "HEAD"
	}
	if current := gitBackend.CurrentBranch(mainDir); current != "" && current != base {
		warn(result, "UNEXPECTED_BRANCH", "main/ is on %s, not the default branch %s; branching from %s", current, base, base)
	}
	from := args.from
	verified := args.verifiedTrunk
	if from == "" && verified == "" && here != "" && here != mainDir && filepath.Dir(here) == dir {
		from = gitBackend.CurrentBranch(here)
		warn(result, "BRANCH_FROM_WORKTREE", "branching from %s, because you are in its worktree (--from overrides)", from)
	}
	if verified != "" {
		// --verified-trunk (issue #637): the caller asserts that it verified
		// this trunk against origin outside this process, so the claim runs
		// no fetch of its own. Inside a sandbox tier no key can run the
		// fetch, and it fails by design (issue #607). The dispatcher then
		// names the trunk its sweep verified (rule 4 of its README). The
		// remote ref wins over the local branch, because the caller verified
		// the origin tip. No projectBase is recorded: the forge hook asks on
		// every push of a branch that another branch records as its base.
		switch {
		case gitBackend.RefExists(mainDir, "refs/remotes/origin/"+verified):
			base = "origin/" + verified
		case gitBackend.RefExists(mainDir, "refs/heads/"+verified):
			base = verified
		default:
			return coord.Claim{}, errNotFound("no branch %s to start from", verified)
		}
	} else {
		if from != "" {
			if gitBackend.RefExists(mainDir, "refs/heads/"+from) {
				base = from
			} else if gitBackend.RefExists(mainDir, "refs/remotes/origin/"+from) {
				base = "origin/" + from
			} else {
				return coord.Claim{}, errNotFound("no branch %s to start from", from)
			}
		}
		// fetch so a new branch starts from what has been merged upstream
		// since main was last pulled. The timeout covers remotes that are
		// only reachable from some networks
		fetched := gitBackend.Fetch(mainDir, false, 10*time.Second)
		if fetched.TimedOut || fetched.Err != nil {
			// a spawn starts a leg that works unattended, and a failed fetch
			// means local main may be older than origin main. A leg on such
			// a base works on problems that main already solved, so the
			// spawn fails loudly instead (exit 12, which the dispatcher
			// retries). A branch that already exists continues its own work,
			// and --from names a base the caller chose, so neither depends
			// on the fetch. open and add keep the fallback: a person reads
			// the warning.
			if action == "spawn" && from == "" &&
				!gitBackend.RefExists(mainDir, "refs/heads/"+branch) &&
				!gitBackend.RefExists(mainDir, "refs/remotes/origin/"+branch) {
				return coord.Claim{}, errUnavailable(
					"couldn't fetch origin, so a spawn would start %s from local %s, which may be older than origin main; retry when origin answers, or pass --from",
					branch, base)
			}
			warn(result, "FETCH_FAILED", "couldn't fetch origin; branching from local %s", base)
		} else if from == "" && gitBackend.RefExists(mainDir, "refs/remotes/origin/"+base) {
			base = "origin/" + base
		}
	}

	var err error
	switch {
	case gitBackend.RefExists(mainDir, "refs/heads/"+branch):
		err = gitBackend.AddWorktree(mainDir, tree, branch, backend.AddExisting, base)
	case gitBackend.RefExists(mainDir, "refs/remotes/origin/"+branch):
		err = gitBackend.AddWorktree(mainDir, tree, branch, backend.AddTrack, base)
	default:
		err = gitBackend.AddWorktree(mainDir, tree, branch, backend.AddNew, base)
	}
	if err != nil {
		return coord.Claim{}, wrapGeneral(err)
	}
	// remember the parent so close counts a merge into it as merged
	if from != "" && gitBackend.RefExists(mainDir, "refs/heads/"+branch) {
		if err := gitBackend.ConfigSet(mainDir, "branch."+branch+".projectBase", from); err != nil {
			return coord.Claim{}, wrapGeneral(err)
		}
	}

	// an .envrc that matches main's is as trusted as main's: allow it, so
	// the environment loads without a manual `direnv allow`. A branch that
	// edits .envrc still needs one
	setupWorktree(mainDir, dir, tree)
	return coord.Claim{Branch: branch, Worktree: tree}, nil
}
