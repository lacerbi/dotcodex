---
name: gemini
description: Hand a task to a Gemini agent, such as Neon (Gemini 4 Neon), which the user runs in an Antigravity CLI (agy) session of their own. Write its brief, give the user the line to paste, wait for the report and read it. Use only when the user, or a plan or workflow the user approved, explicitly asks for a Gemini or Neon agent, or invokes $gemini.
---

# Gemini agents

"Neon" means Gemini 4 Neon. A Gemini agent works in a session that the user starts and controls, in the Antigravity CLI (`agy`). Only the user starts the session. Your part is to write a brief for the agent, give the user one line to paste into the session, and read the report when it is done. Below, a "run" is one such task, from the brief to the report.

The session the user is talking to prepares the run. A sub-agent that needs a Gemini agent says so in its final reply.

"The checkout" is the git working tree you are working in, or the project's folder if it is not a git repository.

## 1. Make the run's folder

Each run has a folder of its own in the checkout, named `<date>-<model>-<topic>`, such as `2026-01-31-neon-parser-review`. If that folder already exists, add `-2`, `-3` and so on. Create it in the first of these that applies:

1. The folder that the project's instructions name for Gemini agents.
2. `gemini/` under the first of `tmp/`, `.tmp/`, `temp/`, `scratch/` and `build/` that exists at the checkout's root and whose contents git ignores. Check a path inside it, such as `git check-ignore -q tmp/gemini/x`.
3. `tmp/gemini/`, which you create. In a git repository, add the line `/tmp/gemini/` to the file whose path `git rev-parse --git-path info/exclude` prints, unless the line is already there. All worktrees of the repository share that file. If the sandbox does not let you write it, request approval.

## 2. Write the brief

Write `brief.md` in the run's folder, starting from `brief-template.md` beside this file. Fill in every placeholder, and delete those that do not apply.

- The brief contains only the task: the goal, the files, the rules and the report. It mentions no other AI tool, in its text or in its paths; reread it for this before handing over. If the task cannot be described without naming one, for instance because it is specifically about one, ask the user first.
- State every rule the task needs, the project's own rules included. `agy` may load only part of the project's instructions: as seen in November 2026, it loads `GEMINI.md` without expanding its imports, and only the beginning of a long `AGENTS.md`.
- Give paths relative to the checkout's root, with forward slashes. Give an absolute path for a file outside the checkout.
- The agent reads existing files where they are. Only a file that has to be made for the run, such as a rendered prompt, goes in the run's folder.

The agent writes two files in the run's folder. The first is `report.md`. The second is the marker, `report.md.done`, which it creates when it stops. The marker holds one line: `complete`, or `incomplete: ` and the reason.

## 3. Hand over and wait

Note the output of `git status --short`, to compare it later. Then tell the user, in a progress message:

- to start a new `agy` session in the checkout's root, giving its path;
- the model and the effort to select, which `agy` may offer as one choice: the effort the user or the approved plan names for the run, and `xhigh` when none is named;
- each folder outside the checkout that the agent has to read, including one that a junction or symlink in the checkout leads to;
- the line to paste, in a code block of its own: `Read and follow <folder>/brief.md`, where `<folder>` is the run's folder relative to the checkout's root, with forward slashes.

Wait in the same turn until the marker appears, for up to two hours. If the turn has to end before that, ask the user to say when the report is done.

If the wait ends without a marker, the user may not have started the session yet. Ask, and wait again if the run is still going on or still to come.

## 4. Read the report

Read the marker, then the report. If the marker says `incomplete`, tell the user the reason. To continue the run, delete the marker, give the user the same line and wait again; the agent continues the existing report.

Then check what the agent read and changed:

- Find its transcript, the most recent `~/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript_full.jsonl` that contains the name of the run's folder and comes from this checkout. Its `read_file` calls show files read, and its `write_file` and `edit_file` calls show files written. A `run_command` call can do either, and a script can open files that its command does not name, so say where your list may be incomplete. The `model` field of its steps gives the model and effort that ran. If there is no such transcript, say that the files read and written were not checked.
- Compare `git status --short` with the output you noted. It shows neither changes in ignored folders nor further changes to files that were already modified, and another session may have changed files in the meantime.

Tell the user what the report says, and what these checks showed if anything was wrong.

## 5. Clean up

Clean up only after a run whose marker says `complete`. If the work relies on the brief and the report, copy them to where the project keeps its analysis outputs, and check the copies. Otherwise ask the user whether they are still needed. Then delete this run's folder. After any other run, keep the folder until the user says what to do with it.
