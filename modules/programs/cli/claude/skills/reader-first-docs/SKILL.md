---
name: reader-first-docs
description: Use when you write or review documentation that a person reads, for example a code comment, a module header, a topic file, a README, or a report. States the reader-first principle that every project applies to its own surfaces, and the register that serves each text.
---

# Reader-First Docs

A text serves its reader. This skill states the principle for each surface and leaves each concrete form to the project that owns the surface.

## The principle

1. Name the reader of each text before you write it. The reader is a person or an agent.
2. Start a text for a person with a summary of one or two sentences. Name the action of the reader after the summary. When the reader needs no action, write the word none.
3. Put evidence for agents below the summary. Evidence is command output and the full detail of a finding. Link the evidence to its home.
4. Let one entity hold one record. Do not spread one record over several entities, and do not merge two records into one entity.
5. Give each fact one home. Link to the home from every other place that needs the fact (see the `drift-free-prose` skill).

## The register

The register depends on the function of the text.

1. A text that instructs follows the full rule set of the `technical-english` skill. A text that instructs is, for example, a rule, a skill, an `AGENTS.md`, and an acceptance criterion.
2. A text that explains to a person follows comprehension first. The reader must understand the topic after one read. Choose the order, the examples, and the length for that reader. The sentence-rule core of the `technical-english` skill still applies to each sentence.
3. A text that holds both functions separates them into sections, so each section has one register.
4. The `diataxis` skill gives the form of a topic file.

## The project binding

A project binds each surface in its own files. The skill holds no form of a surface.

1. Write the form of a surface in a topic file that the `AGENTS.md` of the project names.
2. Write one row for the surface in a standards register of the project. The row names the standard and the file where it lives.
3. When the project holds no standards register, create the register in the same change that binds the first surface.
4. Do not copy this skill into the files of the project. Link to it for the principle.
