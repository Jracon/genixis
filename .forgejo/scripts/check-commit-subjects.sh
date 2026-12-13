#!/usr/bin/env bash
# the one home of the commit subject walk: the subjects workflow of the
# forge, the worker gate of a leg, and the commit-msg hook of a checkout
# call this file. The layers thus cannot drift (issues 439 and 657). The
# AGENTS.md of the project routes the worker gate of a leg to this file
# fail on any error
set -euo pipefail

# the pattern of the COMMITS section of AGENTS.md: type, optional scope,
# optional breaking mark, colon, one space, and a lowercase summary start
pattern='^(feat|fix|refactor|style|chore|ci|docs|revert)(\([a-z0-9][a-z0-9-]*\))?!?: [a-z]'

# check_subject applies the three rules of the COMMITS section to one
# subject: the length bar, the pattern, and the period rule. Both modes
# below share this function, so no second copy of the rules can drift
check_subject() {
	local subject="$1"
	local status=0
	# at most 72 characters in the subject
	if [[ ${#subject} -gt 72 ]]; then
		echo "subject is longer than 72 characters: ${subject}"
		status=1
	fi
	if ! [[ $subject =~ ${pattern} ]]; then
		echo "subject does not follow conventional commits (see AGENTS.md, section COMMITS): ${subject}"
		status=1
	fi
	# no trailing period
	if [[ ${subject} == *. ]]; then
		echo "subject ends with a period: ${subject}"
		status=1
	fi
	return "$status"
}

# the subject mode of the commit-time layer: one subject as the argument
# of --subject (issue 657). The commit-msg hook of a checkout calls it.
# The merge-word pass belongs to this mode alone: git writes the subject
# of a merge commit itself, and the commit-time walk reads every commit,
# so a subject that starts with the word Merge passes. The range mode
# below reads no merge commit through its --no-merges read, so the pass
# cannot reach it, and a subject that only starts with the letters of
# Merge passes nowhere
if [[ ${1:-} == --subject ]]; then
	if [[ $# -ne 2 ]]; then
		echo "usage: check-commit-subjects.sh --subject <subject>" >&2
		exit 2
	fi
	if [[ $2 == Merge || $2 == Merge\ * ]]; then
		exit 0
	fi
	if ! check_subject "$2"; then
		exit 1
	fi
	exit 0
fi

# one argument: the commit range, for example main..HEAD
if [[ $# -ne 1 ]]; then
	echo "usage: check-commit-subjects.sh <base>..<head>" >&2
	exit 2
fi

# a broken range fails the run, so a typo cannot pass the gate silently.
# The read below cannot carry this, because bash ignores the exit status
# of a process substitution. An empty range holds no commit and passes
if ! count=$(git rev-list --count --no-merges "$1"); then
	echo "not a readable commit range: $1" >&2
	exit 2
fi
if [[ "$count" -eq 0 ]]; then
	exit 0
fi

# the walk reads the subjects through process substitution, because
# command substitution strips each trailing newline of the captured
# text: git log lists the commit nearest the base last, so an empty
# subject on that commit would lose its line and pass the walk
# (issue 445)
status=0
while IFS= read -r subject; do
	if ! check_subject "$subject"; then
		status=1
	fi
done < <(git log --format='%s' --no-merges "$1")
exit "$status"
