# Board data and helper inputs

Create with `board_id`, a `meta` object and an `items` array:

```json
{
  "board_id": "scenario-decisions",
  "meta": {"title": "Scenario decisions", "eyebrow": "Example project", "intro": "Decisions for this review."},
  "items": [{
    "id": "keep-names", "kind": "call", "section": "Setting",
    "title": "Keep the character names?", "context": "Explain the relevant choice here.",
    "recommendation": "Keep the names for consistency with the history.",
    "options": [
      {"key": "keep", "label": "Keep names", "note": "History needs no edits.", "recommended": true},
      {"key": "change", "label": "Change names", "note": "Update each reference in the history."}
    ]
  }]
}
```

New points start open, with no decision, settlement or thread history, apart from
a point settled on the advisers' agreement under the user's hand-over (see
SKILL.md, "Advisers"). `general`
is reserved. `order` controls sequence; defaults are increments of ten. Optional
`group` is a small label; `detail` holds expandable supporting material. The page
supports paragraphs, bullets, code fences (including diff), inline code and bold.

A round file for `board.py round`:

```json
{
  "round": 1,
  "settle": {"keep-names": "The character names remain unchanged."},
  "reply": {"other-point": "Explain the answer and remaining choice."},
  "update": {"other-point": {"context": "Revised context.", "changed": "Describe the revision."}},
  "add": [{"id": "new-point", "kind": "proposal", "title": "New decision", "context": "Explain it.", "recommendation": "State the proposed choice."}],
  "general_reply": "Reply to the user's general comment.",
  "round_note": "Names settled; the other point needs another look."
}
```

Only `round` is required; omit unused fields. A settlement must reflect the user's
submitted acceptance, or the advisers' agreement under the user's hand-over. The
helper requires a reply for a material recommendation, kind or option change
after an answer; it adds before-and-after text to the thread. Explain material
scope changes in the reply as well.

On a board with advisers, `meta.advisers` names them, their effort and their
reports' folder, and each open point carries `advisers`, a list of
`{"name": "GPT-6 Astra (high)", "answer": "Option a", "confidence": "high", "note": "…"}`
with every value as text, or an `advisersNote` saying why it has none.
`advisersNote` also says how the card changed because of their answers, or that
the answers are to an earlier wording. Leave out a field that doesn't apply: the
backend and the helper refuse `null` in these fields and in `meta.advisers`, and
the backend refuses a `provisional` that isn't text.

While a round is open, the backend checks the whole board after each batch.
Between Submit and the advance to the next round, it checks the board only at
the advance. A batch can't reopen a settled point, and a write keeps every
earlier message of a point's discussion. The round file may also hold:

```json
{
  "hand_over": "The user's words handing points over.",
  "settle_agreed": {"agreed-point": "The decision, as everyone agreed it."},
  "provisional": {"other-point": "The choice the work goes ahead with for now."},
  "withdraw_provisional": ["point-going-ahead"],
  "board_advisers": "meta.advisers' new text; empty to remove it."
}
```

`board_advisers` can remove the line only while no point shows advisers'
answers; to stop the advisers for the rest of a board, add to the line that they
stopped from round N.

A rerun settles each point with the same decision. `settle_agreed` writes
`settledBy: "advisers"` and `handOver`; `provisional` writes `provisional`,
`provisionalRound` and `handOver`. Both need `hand_over` and the advisers'
answers on the point, and refuse a point the user answered this round.
`withdraw_provisional` removes the mark and needs a reply or settlement.

`board.py cards BOARD.json | SNAP [--round ROUND.json] [--only ID]... --out FILE.md`
writes the open points for the advisers, in the board's order: each one's id, kind,
context, detail, options with their notes, and what the user has said on it,
including the answers of the round being processed. With `--round`, it checks the
round file as `round` does, and leaves out the points it settles. It leaves out
the recommendation, the "recommended" marks, the advisers' box, the section names,
the marks of how points were settled and the assistant's replies, and warns past 20 points or when a title, context, detail or option mentions a
recommendation.

Snapshots contain `docs` keyed by `collection/document`, `versions` with integer
document versions, a board `id`, and a storage `revision`. The bridge extracts
`board/`, `items/`, `responses/` and `rounds/` for the unchanged helper. Its generated
batches contain `collection`, `doc_id`, `file_path`, and existing-document
`if_version`. The bridge inlines `file_path` as `data` for the hosted update tool.

The helper's historical thread author value `claude` is retained for compatibility;
the hosted page, and the export with `--assistant Codex`, display it as Codex. Do
not rewrite saved history merely to rename this field. User messages have
`who: "you"`.

For exporting, `board.py export SNAP --out FILE.md --url URL --assistant Codex`
also accepts `--omit ID` and `--redact FILE.json`. Redactions are `[text, replacement]` pairs; keep the
redaction input somewhere authorized for the original content.
