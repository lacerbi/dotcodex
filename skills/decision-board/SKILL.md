---
name: decision-board
description: Put decisions and discussion on a private hosted page usable from desktop and phone. Use when the user requests a decision board, when four or more points need their decision, or when a point needs several rounds of discussion.
---

# Decision board

Use one hosted board per discussion. The user answers on a full page opened from
a link; Codex replies on the cards, records decisions in the project, and opens
the next round. Answers are stored online and shared across devices.

For four or more points, or a discussion likely to take several rounds, offer
the board in one sentence unless the user or active workflow already chose it.
One or two quick questions can stay in chat. Reuse the same board for later
questions on the same work.

## Access and starting a board

Read the private Site configuration at `$CODEX_HOME/decision-board/site.json`
(by default `~/.codex/decision-board/site.json`). It stays outside this skill so
that publishing the skill never publishes it. It is a JSON object:

    {"url": "https://<name>.chatgpt.site", "project_id": "<Sites project ID>",
     "plugin_id": "<Site plugin ID>", "checkout": "<local Site project path>"}

The Sites skill reports `url` and `project_id` (`get_site`); the helper accepts
only an https `.chatgpt.site` URL. Publishing the Site creates its private
plugin, whose ID is `plugin_id`. `checkout` is the local Site project where page
and backend changes are made. If the file is missing, no board Site is set up on
this machine: see "Setting up and maintaining the Site" below, and ask the user
before creating one.

Find the connected tools by their operation names: `list_decision_boards`,
`read_decision_board`, `create_decision_board`, `update_decision_board`.
Use them when available. See [connection.md](references/connection.md) for the
supported private service fallback when this chat does not expose the tools.
Keep the Site owner-private. Never put credentials in board content or files.

Call `create_decision_board` with `board_id` (unique kebab case), `meta`, and
`items`, following [data.md](references/data.md). Existing IDs are refused; list
boards to resolve an uncertain creation before retrying. Give the user the full
page link: `<site URL>/board.html?board=<board_id>`.

The page autosaves answers. Submit freezes the round; the user then tells Codex
in chat to review it. Do not promise an automatic notification or require the
user's computer to stay on. Read the actual saved round before acting on it.

## Writing points

- Give each point a title naming the decision, self-contained context, and one
  recommendation. Explain the problem, proposal and consequences in plain words.
  State whose proposal it is. Define project labels when the label alone would
  not explain the choice.
- Use a `proposal` for a reasoned default the user can accept; use a `call` when
  their preference or missing information determines the answer. Give real
  alternatives clear consequences and mark at most one as recommended.
- Quote the exact small passage a text decision concerns. Prefer a short diff
  for edits. Put supporting evidence in `detail`, behind its toggle.
- Put governing decisions before dependent ones. Check existing project records
  before reopening a settled choice; identify what a reopening would replace.
- Read every new or rewritten card as someone with no source files open. Include
  only material appropriate for the private board and its eventual export.

## Advisers

Advisers are other agents who answer every card as the user would, each on their
own, before a round opens. What they answered goes on the card, in one box
between the context and the options, never behind a toggle.

- **When.** Only when the user asks, or when the project's instructions call for
  it on this kind of board. Otherwise offer it in one line when opening a board,
  and skip it unless the user says yes; a yes holds for the rest of the session.
- **Who.** One, two or three advisers: those the user names, else those the
  project's instructions name, else one GPT-6 Astra at high effort, started as a
  fresh `codex exec` agent that carries none of this session's context. Run other
  agents the way the user's or the project's instructions say.
- **Independence.** Every adviser gets the same brief and the same copy of the
  cards (in a split round, within each share), without Codex's recommendation:
  `python scripts/board.py cards` on the board file before creation, or on SNAP
  with `--round ROUND.json` for a later round, `--only ID` for some points. The
  copy also leaves out section names, since the section of agreed cards would
  tell the advisers that Codex agrees. On a
  call, the leaning goes only in `recommendation` and an option's `recommended`
  mark; on a proposal, the context states what is proposed and the case for it
  goes in `recommendation`. With more than one adviser, the brief tells each that
  others answer too, and none sees another's answers. Read no answer and change
  no card until every adviser has finished.
- **The brief.** Fill [advisers-brief.md](references/advisers-brief.md), or a
  project template that asks for the same things. Each adviser answers each card
  with an answer, why, what it checked, the strongest arguments against the card
  and against its answer, a confidence and corrections, then the points the
  board misses. The launch message names its copy of the cards and its report
  file.
- **Long rounds.** At most about 20 cards per adviser; split a longer round into
  shares, keeping cards that depend on each other together, each with its own
  copy of the cards and its own advisers.
- **After the answers.** Fix the cards the advisers found wrong and reread each
  fixed card cold; a fix that changes what a card asks or offers goes back to the
  advisers, with the round's brief unchanged and a copy of just that card, and a
  fix of wording alone gets a line in `advisersNote`. Fill each card's
  `advisers` (name with effort, answer, confidence, a short note), and name the
  advisers and their reports' folder in `meta.advisers`; then each open card
  needs answers, or an `advisersNote` saying why it has none, as when the user
  skips the advisers for a round. Tell the user the disagreements first, and
  where Codex changed its recommendation after reading the answers. Cards added
  or rewritten later go to the advisers on the same test, unless the round
  settles them on the user's own answer, with the brief brought up to date and
  the same for every adviser of that reading; a card whose text is unchanged
  keeps its answers unless something it rests on changed. `board.py round`
  refuses a rewrite of a card's title, context, detail, kind or options, on a
  card the round doesn't settle on the user's answer, without new answers or an
  `advisersNote`; it can't tell a change of
  substance from one of wording, so the note is Codex's statement that the
  change is one of wording alone. If the user stops the advisers for the rest of
  the board, keep `meta.advisers` and add that they stopped from round N, and
  give each card added or rewritten after that a line in `advisersNote`: the
  cards they answered keep their answers, which need the line.
- **What the answers mean.** Advice by default. The user may hand cards over, as
  in "accept their choice when they agree". They agree when every adviser
  chooses the same option or change as Codex's recommendation, as it stands
  once Codex has read their answers; answers that differ only in wording agree,
  and the card's wording stands. Under a hand-over, an agreed card that the user
  did not answer this round is settled without the user's answer
  (`settle_agreed`) or goes ahead for now (`provisional`, withdrawn with
  `withdraw_provisional` and a reply), with the user's words in `hand_over`,
  shown on each such card. Disagreements go to the user. A hand-over covers only
  the cards, round or board the user named. The hosted board settles nothing
  before Submit, so a hand-over given while a round is open takes effect when
  the user submits that round.
- **The section of agreed cards.** Put the proposals on which every adviser and
  Codex agree in one `section`, after the other cards, headed so that the user
  knows what they are: "Cards every adviser and Codex agree on". They stay
  ordinary cards, each with its own advisers' box and answer. The page offers
  "Accept all in this section" at the head of any section with two or more
  unanswered proposals; the user answers Discuss on any card they want to
  question. Calls, provisional cards and cards the project says the user must
  see on their own stay out of this section.
- **Records.** Keep the brief, the cards' copies and the reports beside the
  board's exported copy, or where the project keeps such files.

The page shows the box, and the backend accepts these settlements, once the
deployed Site matches `site/`. At creation, which checks the whole board, an
agreed point is written as it is stored (`status: "settled"`, `settledRound: 1`,
`decision`, `settledBy: "advisers"`, `handOver`, `advisers`), and a provisional
one with `provisional`, `provisionalRound: 1` and `handOver`.
[data.md](references/data.md) lists the fields and round keys.

## Two project records

The board is a working interface; keep its discussion and outcomes in the project.

- Export the whole board with `board.py export` to a Markdown process record
  beside its plan or task, using the project's conventions. Archive them together.
- Write accepted decisions into the project's authoritative decision records,
  specs or other designated documents. Name the board and round and link its
  process record. A reply or an agent's recommendation is not a user decision;
  a card settled on the advisers' agreement counts as the user's only within the
  hand-over the user gave, which its record cites.

The plan or task names the board link, process record, outcome documents and last
fully recorded round. Follow project rules about what constitutes author approval.

## Processing a submitted round

1. Read a fresh complete snapshot with `read_decision_board`. Save the JSON to
   scratch, then run `python scripts/bridge.py snapshot snapshot.json --out SNAP`.
   Use a new empty directory; it contains the documents and `versions.json`.
2. Write a round instruction file as in [data.md](references/data.md). Accept or a
   chosen option can settle a point, including a comment that simply refines it.
   Discuss or a comment raising a new choice gets a reply and stays open.
   Unanswered or cleared answers carry forward. Reply to a general comment; a
   new issue it raises becomes a new point.
3. Run `python scripts/board.py round SNAP ROUND.json --out WRITES --versions
   SNAP/versions.json`, with WRITES outside SNAP. It validates dispositions,
   copies answers into threads, and preserves repeat-safe recovery. The hosted
   board requires submission before settling or advancing; do not use
   `--unsubmitted` for hosted rounds.
4. Convert each generated `points-*.json` using `python scripts/bridge.py batch
   FILE --out INLINE.json`. Call `update_decision_board` with those `writes`,
   the `board_id`, and a unique `operation_id`. Reuse that ID only for an exact
   retry. On a version conflict, read again and rebuild; never overwrite it.
5. Export `WRITES/after` using `python scripts/board.py export WRITES/after --out
   PROCESS.md --url BOARD_URL --assistant Codex`. Write the accepted outcomes into
   their project documents and update the last recorded round in the plan/task.
6. Convert `open-next.json` with the same bridge, then call
   `update_decision_board`, including `records: {process_path, outcome_paths}`.
   The backend requires these references and a disposition for every submitted
   answer before advancing. Actually write and verify the records first; paths
   alone do not prove their content. An outcome list can be empty for a round
   consisting entirely of discussion.
7. Read back the board to confirm the new round. Tell the user what was settled
   and what remains open, with its link.

If a session stops after point updates, read again and run the helper with the
same round file, into a fresh WRITES directory. It recognizes prior replies and
settlements, so recovery does not duplicate them. Without the round file, use one
holding `round`, `round_note` and, if the round set the advisers' line,
`board_advisers`, which reaches the board only with `open-next.json`. Complete the project records before opening the next
round. Preserve replies explaining a changed recommendation or option set.

## Resuming and closing

Start with the project plan/task's board link and last recorded round. Otherwise
list boards and match the subject, asking only if several fit. Resume an already
submitted round from the saved data; do not ask the user to submit again.

Keep the board while its work remains active. When the associated work is finished,
verify all submitted rounds have project records and archive the process record
with the plan/task. Do not delete the shared Site to close one board. Deletion of
a hosted board or Site needs an explicit user request and a supported operation.

## Setting up and maintaining the Site

The page is adapted from `board.html` in the decision-board skill of the companion
Claude Code repository (lacerbi/dotclaude), and `scripts/board.py` is an identical
copy of that skill's `board.py`. `site/` holds the board's own files, laid out as
in a Site project: the page and its storage client (`public/`), the board rules
and storage (`lib/`), the page, agent and service routes (`app/`), the database
table and its migration (`db/`, `drizzle/`), and their tests. Everything else the
Site needs comes from the Sites skill's starter project.

To set up a Site, create an owner-private Site with the Sites skill, copy `site/`
over its starter, and set `"d1": "DB"` and `"capabilities": ["mcp"]` in its
`.openai/hosting.json`. Run `node --test tests/board-state.test.mjs
tests/board-connection.test.mjs` (Node 22.18 or later), publish, and write the
Site configuration file described above.

For page or backend changes, use the Sites skill on the configured `project_id`,
preserving identity, data and audience. Copy each changed board file back into
`site/` so that `site/` matches the deployed Site.
