---
name: drift-free-prose
description: Use when you write or review prose that restates a fact, in a documentation file, a code comment, an AGENTS.md, or an issue body. Gives the rules against drift: one commit for a change and its documents, plain reads, one source for each fact, and the three disposition classes of a restatement.
---

# Drift-Free Prose

Prose that restates a fact drifts from its source at the next change, and the drift costs the reader who acts on stale text. This skill holds the core rules against that drift.

## One Commit for a Change and Its Documents

A change and the documents it touches land in one commit, because a document that lands apart from its change drifts from the code.

## Plain Reads

Plain reads stay first-class. With no index and no agent present, plain search and a file reader reach every record.

## One Source Holds Each Fact

One source holds each fact. When two topics need one fact, the file of one topic holds the fact, and the file of the other topic points to it, because two copies of one fact drift apart at the next change.

## The Drift-Free Prose Standard

Prose that restates a machine fact follows the drift-free prose standard. A machine fact is a fact that a machine derives, for example a count, a name, or a list. The standard binds each place where prose restates a fact: a documentation file, a code comment, an AGENTS.md, and an issue body.

Three disposition classes rule a restatement:

a. A decorative restatement, a sentence that restates a machine fact which an adjacent line or list enumerates, states no number. The enumeration stays, and the sentence names the machine source that derives the fact.
b. A functional twin is a restatement whose two sides machines consume, for example paths, unit names, and file lists. A functional twin takes a gate check or a shared derivation. No prose cure serves it.
c. A teaching restatement that must stay keeps the fact, names the machine source beside it, and rides review. Where a standing signal is wanted, a report serves, never a failing gate.

The enforcement of the standard is a project choice: a gate, a report, or review alone.
