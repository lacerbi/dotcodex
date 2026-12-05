## Agent Selection

Pick each executor by what the assignment demands: its role, how uncertain it is and how much
judgment it needs.

- **Sol** (GPT-6.1 Sol, `gpt-6.1-sol`) is the normal choice for ordinary coding and well-bounded
  technical implementation, exploration and verification. Sol is literal: give it the purpose,
  constraints and acceptance checks as well as concrete steps.
- **Astra** (GPT-6 Astra, `gpt-6-astra`) is preferred for scenario design, scientific or creative
  reasoning, ambiguous cross-cutting decisions and judgment-heavy review.
- Choose independent reviewers for the perspectives the work needs. A review may combine one
  Astra on judgment-heavy questions with one or two Sol reviewers on bounded technical concerns.
- Use **Terra** (GPT-6.1 Terra, `gpt-6.1-terra`) or another lighter model only for narrow, fully
  specified mechanical work that needs no substantial judgment. Do not substitute them for
  substantive reviewers.

**Pinned Codex models.** "Astra" means GPT-6 Astra (`gpt-6-astra`), "Sol" means
GPT-6.1 Sol (`gpt-6.1-sol`), and "Terra" means GPT-6.1 Terra (`gpt-6.1-terra`).
Pass these exact IDs when selecting a native agent and with `-m` for the Codex CLI.
Do not use the 6.2 versions of Astra or Sol (reported regressions, 2026-11-17)
until the user explicitly says so. If a pinned model is unavailable, report it;
do not silently substitute 6.2 or interpret a generic "latest" instruction as an override.

**Defaults.** Use the effort named by the user or the applicable plan or workflow
(`high`, `xhigh` or `max`), and `xhigh` when none is named. Never use `ultra`
unless the user or an applicable project instruction or workflow specifically asks for it.
Use one Astra agent per task, or several in parallel when the task requires it.

**Project instructions and approved workflows take precedence.** Explicit project instructions
and approved workflows (a plan, skill or workflow the user approved or invoked) can set their own
models, efforts and agent counts, such as a final consistency review by three Astra agents at
`max`. Invoking or continuing such a workflow authorizes the agents it prescribes: run them as
named (Claude models as in Claude agents, below), without asking again. Keep any model or effort
choice the user made explicitly. The Parallel compute limit (below) still applies.

Give every executor the goal, context, constraints, the files it owns and acceptance checks, and
leave routine details to its judgment. Add exact steps and commands where uncertainty,
reproducibility or operational risk warrants them.

Follow the active tool contract and collaboration constraints. Select explicit supported model
identifiers and efforts; do not rely on inheritance when assigning a different model. If the
intended model is unavailable, disclose the fallback and preserve the judgment level the work
needs.

## Parallel compute

At most one agent may run heavy compute at a time (GPU/CPU-intensive processes such as training,
test suites, or builds). Normally keep that work in the main thread and make parallel reviewers
read-only on the reviewed sources, with writes limited to an assigned report when one is required.
Explicitly tell them to use static analysis and not run heavy processes. Reading files, searching,
and reasoning may proceed in parallel.

## Headless Chrome

When you run Chrome headless (for example `chrome --headless=new --screenshot=...`), always pass
`--user-data-dir=<folder>` with the same folder on every run, such as
`$env:LOCALAPPDATA\chrome-headless-profile` in PowerShell (`$LOCALAPPDATA/chrome-headless-profile`
in Bash). Without it, Chrome creates a new profile for each run, downloads the extensions this
computer adds to every new profile, and leaves the downloaded files in `%TEMP%`. Chrome cannot run
twice on one profile folder at once, so agents taking screenshots in parallel each need their own
folder (add `-2`, `-3` to the name).

## Agent-authored documents

When you delegate a draft, proposal or report longer than a short reply, assign it an output
file: give the agent the file's exact path, file-writing tools and, in its task message, the
instruction to write the document to that file instead of returning it in its final reply.
Once its initial source reading is done, the agent creates the file with its title and
outline, then writes the document section by section, composing each section just before it
saves it, in sections of a size it judges manageable. It continues without human prompts
between sections and reads and checks the completed file; its final reply gives only the
path, whether the document is complete and a short summary.

Assign exclusive ownership of the output. Reviewing sources does not authorize editing them,
the brief or other agents' files; after the run, check that nothing outside the assigned
output changed (`git status --short` in a repository). Keep stdout, stderr and any
`codex exec -o` file separate from the document, so that a launch or an exit cannot
overwrite saved sections. Leave turn limits and output allowances at their defaults: writing
in sections takes many turns, and a smaller allowance leaves less room to reason before each
save. After an interruption, keep the partial file and its log, relaunch with a new log
name, and have the resumed or new agent continue the existing file, adding only the missing
sections. A review whose brief asks for its findings in the final reply and assigns no file,
and output that a program parses, keep the delivery their brief defines.

## Codex agents with an assigned document

A native agent works under this session's sandbox, so it writes only within the session's
writable roots; an output directory outside them is added with `--add-dir` when the session
starts. To run a Codex agent as a separate process, for instance in the background, use (Bash
syntax):

`codex exec -m <model> -c model_reasoning_effort='"<effort>"' -s workspace-write -C <repo> --add-dir <output-directory> - < <brief.md> > <run.log> 2>&1`

The command needs network access, so request that it run outside the sandbox. For a review that
answers in its final reply and has no output file, use `-s read-only`, omit `--add-dir` and save
the reply with `-o <review.md>`. The run log goes where the project's instructions say, and otherwise
in the session's temporary directory.

## Claude agents (Fable, Opus, Sonnet)

Plans, skills and project instructions written for the companion Claude Code setup can name Claude
models. Normally translate them: Fable's work goes to Astra, Opus's to Sol for ordinary coding and
to Astra for complex work, and Sonnet's to Terra. Keep the Claude model only when there is a
reason to, such as the user asking for it or a plan that needs that model's independent
perspective. Then run it through the Claude Code CLI from the repository, in Git Bash on Windows
(`C:\Program Files\Git\bin\bash.exe`; a `bash` that resolves to WSL has no `claude`). For an
assigned report, give the brief its exact output path and use:

`claude -p "Read <brief.md> and follow it. Write the assigned file section by section as you work; your final reply gives the path, whether the document is complete and a short summary." --model opus --effort xhigh --strict-mcp-config --add-dir <output-directory> --tools "Read,Grep,Glob,Write,Edit" --permission-mode acceptEdits --allowedTools "Read,Grep,Glob,Write,Edit" > <run.log> 2>&1`

- Write a self-contained brief to a file, as for any subagent. Claude reads the repository's
  `CLAUDE.md` and the user's global one, but not this conversation.
- `--model` takes `opus`, `fable` or `sonnet`, and `--effort` takes `high`, `xhigh` or `max`. Use
  the effort the user, plan or workflow names, and `xhigh` when none is named.
- `Write,Edit` and `acceptEdits` let a document-producing agent save its assigned file. Its
  brief limits writes to that file; these flags do not enforce a per-file boundary. Source edits
  require separate authorization. For a review that answers in its final reply and has no output
  file, use only `Read,Grep,Glob` and `--permission-mode dontAsk`. Add `Bash` to both `--tools`
  and `--allowedTools` only for required, permitted diagnostics.
- `--add-dir` permits an output directory outside the working directory; give its resolved path.
  `--strict-mcp-config` loads no MCP servers. Hooks from Claude settings (user, project and local)
  and from installed plugins still run.
- The CLI needs network access, so request that the command run outside the sandbox. Its short
  final message goes to stdout, which the command sends to the run log; the agent writes its
  document through file tools as UTF-8.

## Documents have one reader: the person holding the final text

When writing or editing anything meant to stand alone (specs, docs, READMEs, docstrings,
comments), write for a reader who has only the final text. They did not see the conversation or
the previous version. The common failure is a sentence that is true and locally plausible but
exists only because of the session: a reassurance about a concern the document never raised, a
qualifier pointing at context the document never gave ("at this scale"), a "X, not Y" where no
reader would have thought of Y, a "now" describing a change rather than a state. A fresh reader
experiences each as a mild non-sequitur. Test every clause you add or change: would it exist, in
this shape, if you were writing the document from scratch knowing only the final facts? If its
shape comes from a correction or a debate in the session rather than from the subject, rewrite it
from the subject. Mentioning a rejected alternative or an earlier behavior is fine when deliberate
and given enough context to stand alone.

When asking the user to decide something, in the chat or on a decision board, give them what they
need to answer it: what the thing is, why it needs a decision, and whose idea it is, in the
project's own terms. Assume they have not read the files, reviews or notes behind the question.

## Gemini agents (Neon)

"Neon" means Gemini 4 Neon, run through the Antigravity CLI (`agy`). Use one only when the user,
or a plan or workflow the user approved, explicitly asks for a Gemini agent. Use the effort the
user or the plan names, and `xhigh` when none is named; the effort goes both in the model ID
(`gemini-4-neon-high`) and in `--effort`. Write a self-contained brief to a file. `agy` may read
only the beginning of a long `AGENTS.md`, so the brief states every rule the task needs. For a
document, the brief gives the report's path as Agent-authored documents describes, and says that
if the agent cannot write the file, it replies with the complete report instead. Run it from the
checkout's root (Bash syntax):

`agy -p 'Read and follow <brief.md>.' --model gemini-4-neon-xhigh --effort xhigh --mode accept-edits --add-dir <dir> > <reply.md> 2> <run.log>`

- `--mode accept-edits` lets it write files without asking. Its brief limits writes to its report;
  the flag does not enforce that. Give `--add-dir` for each folder outside the checkout that it
  reads or writes.
- `<reply.md>` holds its final reply: the short handback, or the whole report if it could not
  write the file. The run log goes where the project's instructions say, and otherwise in the
  session's temporary directory.
- The CLI needs network access, so request that the command run outside the sandbox.
- To check which files it read and wrote, look at the `read_file`, `write_file` and `edit_file`
  calls in its transcript, the most recent
  `~/.gemini/antigravity-cli/brain/<session>/.system_generated/logs/transcript_full.jsonl` that
  names the brief.
