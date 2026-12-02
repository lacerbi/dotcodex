#!/usr/bin/env python3
"""Bookkeeping for a decision board: seed it, build a round's writes, export it, write its points for advisers.

    board.py seed   BOARD.json --out DIR
    board.py round  SNAPSHOT ROUND.json --out DIR [--versions VERSIONS.json]
    board.py export SNAPSHOT --out FILE.md [--url URL] [--omit ID]... [--redact REDACT.json] [--assistant NAME]
    board.py cards  BOARD.json | SNAPSHOT [--round ROUND.json] [--only ID]... --out FILE.md

SNAPSHOT is a directory holding the board's data as ArtifactData saves it with out_dir:
board/meta.json, board/general.json, items/<id>.json, responses/<id>.json and rounds/r<N>.json.

seed and round write each document as a JSON file under DIR/docs/ and the ArtifactData batch
writes as DIR/points-1.json, points-2.json and so on, then DIR/open-next.json, at most 50
writes each. Each file holds the `writes` list for one ArtifactData batch call, printed too.
round also writes DIR/after/, the snapshot as it stands once the points are written, for export.
cards writes the open points for the advisers to answer, without Claude's recommendation.
The input formats are described in SKILL.md.
"""
import argparse
import datetime
import difflib
import json
import pathlib
import re
import shutil
import sys

BATCH = 50                     # writes per ArtifactData batch
BATCH_BYTES = 900_000          # serialized documents per batch, under the batch's 1 MiB
DOC_BYTES = 256 * 1024 - 4096  # one document, under the database's 256 KiB
ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
# Fields that record how a point was settled or went ahead provisionally. Only this script writes them:
# from a round file's settle keys and provisional, or, at seeding, from a point's `agreed` or `provisional`.
MARKS = {"status", "decision", "settledRound", "settledBy", "handOver", "provisional", "provisionalRound"}
# Fields a new point can't bring: it starts open, with no history. `agreed` belongs to the board file
# for seed; in a round file, settle_agreed does its work.
FRESH_ONLY = MARKS | {"thread", "changedRound", "changed", "agreed"}
# Fields an update can't set.
NOT_UPDATED = MARKS | {"id", "thread"}
# The user's answers that count as an Accept.
ACCEPTS = ("accept", "option")


def is_text(value, empty_ok=False):
    return isinstance(value, str) and (empty_ok or bool(value.strip()))


def fail(msg):
    sys.exit(f"board.py: {msg}")


def read_json(path):
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        fail(f"{path} does not exist")
    except json.JSONDecodeError as e:
        fail(f"{path} is not valid JSON: {e}")


def load_dir(path):
    if not path.is_dir():
        return {}
    return {p.stem: read_json(p) for p in sorted(path.glob("*.json"))}


def load_snapshot(src):
    if not (src / "board" / "meta.json").is_file() or not (src / "items").is_dir():
        fail(f"{src} has no board/meta.json and items/: save the board's data there first")
    board = load_dir(src / "board")
    return {
        "meta": board.get("meta", {}),
        "general": board.get("general"),
        "items": load_dir(src / "items"),
        "responses": load_dir(src / "responses"),
        "rounds": load_dir(src / "rounds"),
    }


# ---------- checking points ----------

def check_point(pid, doc, taken, quiet=False):
    if not isinstance(pid, str) or not ID.match(pid):
        fail(f"point id {pid!r} is not a short kebab-case name")
    if pid == "general":
        fail("the point id 'general' is taken by the general comments box")
    if pid in taken:
        fail(f"point id {pid!r} is used twice")
    if not isinstance(doc, dict):
        fail(f"point {pid!r} is not a JSON object")
    if not is_text(doc.get("title")):
        fail(f"point {pid!r} has no title, as text")
    if doc.get("kind", "proposal") not in ("proposal", "call"):
        fail(f"point {pid!r} has kind {doc.get('kind')!r}; use 'proposal' or 'call'")
    for key in ("context", "detail", "recommendation", "section", "group", "changed"):
        if doc.get(key) is not None and not isinstance(doc[key], str):
            fail(f"point {pid!r}: {key!r} is text")
    opts = doc.get("options")
    if opts is None:
        opts = []
    if not isinstance(opts, list) or any(
            not isinstance(o, dict) or not is_text(o.get("key")) or not isinstance(o.get("label"), str)
            or (o.get("note") is not None and not isinstance(o["note"], str)) for o in opts):
        fail(f"point {pid!r}: 'options' is a list of options, each with a key and a label as text")
    keys = [o["key"] for o in opts]
    if len(set(keys)) != len(keys):
        fail(f"point {pid!r}: every option needs its own key")
    if sum(1 for o in opts if o.get("recommended")) > 1:
        fail(f"point {pid!r}: at most one option is recommended")
    if doc.get("kind") == "call" and not opts and not quiet:
        print(f"note: call {pid!r} has no options, so it gets an Accept button", file=sys.stderr)
    # The advisers' fields are left out when they don't apply, never null, as the Codex backend requires.
    if "advisers" in doc:
        advisers = doc["advisers"]
        if not isinstance(advisers, list) or any(
                not isinstance(a, dict) or not is_text(a.get("name")) or not is_text(a.get("answer"))
                or any(k in a and not is_text(a[k], empty_ok=True) for k in ("confidence", "note"))
                for a in advisers):
            fail(f"point {pid!r}: 'advisers' is a list of answers, each with a name and an answer as text, and "
                 "optionally a confidence and a note as text; leave out what doesn't apply rather than give null")
    if "advisersNote" in doc and not is_text(doc["advisersNote"], empty_ok=True):
        fail(f"point {pid!r}: 'advisersNote' is text; leave it out rather than give null")


def is_open(doc):
    return doc.get("status") != "settled"


def has_advice(doc):
    """Whether the point's advisers' box has something to show: answers, or a note saying why there are none."""
    return bool(doc.get("advisers")) or is_text(doc.get("advisersNote"))


def check_board(meta, items):
    """Checks of every point and across points, on the board as it will stand: items maps id -> doc."""
    for pid, doc in items.items():
        check_point(pid, doc, set(), quiet=True)
    if "advisers" in meta and not is_text(meta["advisers"], empty_ok=True):
        fail("board/meta's 'advisers' is text; leave it out rather than give null")
    if is_text(meta.get("advisers")):
        missing = sorted(pid for pid, doc in items.items() if is_open(doc) and not has_advice(doc))
        if missing:
            fail("this board has advisers, so every open point shows their answers, or a line in 'advisersNote' "
                 "saying why it has none; these have neither: " + ", ".join(missing))
    elif any(d.get("advisers") for d in items.values()):
        fail("some points carry advisers' answers, but board/meta has no 'advisers' line naming the advisers and "
             "where their reports are: give it in the board file's meta, or with 'board_advisers'")


def hand_over_fields(doc, pid, hand_over, what):
    if not is_text(hand_over):
        fail(f"{what} {pid!r} needs 'hand_over': the user's words handing these points over, as they gave them")
    if not doc.get("advisers"):
        fail(f"{what} {pid!r} needs the advisers' answers on the point")


def new_point(doc, order):
    doc = dict(doc)
    pid = doc.pop("id")
    if "agreed" in doc or "provisional" in doc:
        fail(f"new point {pid!r} sets 'agreed' or 'provisional', which belong to the board file for seed; in a "
             "round file, name the point in 'settle_agreed' or 'provisional'")
    bad = FRESH_ONLY & set(doc)
    if bad:
        fail(f"new point {pid!r} sets {', '.join(sorted(bad))}; a new point starts open, with no history")
    doc.setdefault("kind", "proposal")
    doc.setdefault("status", "open")
    doc.setdefault("group", "")
    doc.setdefault("order", order)
    return pid, doc


# ---------- writing the batches ----------

def emit(out, docs, versions, final=None):
    """docs: list of (collection, doc_id, data, existed). final: the same, written in its own last batch."""
    out = pathlib.Path(out)
    (out / "docs").mkdir(parents=True, exist_ok=True)
    # Batch files from an earlier run into the same folder would be sent again with stale versions.
    for old in [*out.glob("points-*.json"), out / "open-next.json"]:
        if old.is_file():
            old.unlink()
    missing = [f"{c}/{d}" for c, d, _, existed in docs + ([final] if final else [])
               if existed and f"{c}/{d}" not in versions]
    if missing:
        fail("these documents already exist, so their writes need the version last read; put it in a versions "
             "file ({\"items/<id>\": N, \"board/meta\": N}) from the listing and pass --versions:\n  "
             + "\n  ".join(missing))

    def size(data):
        return len(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    for c, d, data, _ in docs + ([final] if final else []):
        if size(data) > DOC_BYTES:
            fail(f"{c}/{d} would be {size(data)} bytes, over the database's 256 KiB for one document")

    def write(c, d, data, existed):
        path = out / "docs" / f"{c.replace('/', '_')}__{d}.json"
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        w = {"op": "set", "collection": c, "doc_id": d, "file_path": str(path.resolve())}
        if existed:
            w["if_version"] = versions[f"{c}/{d}"]
        return w

    # Batches of at most BATCH writes and BATCH_BYTES of documents.
    batches, current, used = [], [], 0
    for c, d, data, existed in docs:
        n = size(data)
        if current and (len(current) == BATCH or used + n > BATCH_BYTES):
            batches.append(current)
            current, used = [], 0
        current.append(write(c, d, data, existed))
        used += n
    if current:
        batches.append(current)
    files = [(out / f"points-{i + 1}.json", b) for i, b in enumerate(batches)]
    if final:
        files.append((out / "open-next.json", [write(*final)]))
    for path, writes in files:
        path.write_text(json.dumps(writes, indent=1), encoding="utf-8", newline="\n")
        print(f"== {path.name}: {len(writes)} write{'s' if len(writes) != 1 else ''}")
        print(json.dumps(writes))
    return files


# ---------- seed ----------

def cmd_seed(args):
    board = read_json(args.board)
    meta = dict(board.get("meta") or {})
    if not (meta.get("title") or "").strip():
        fail("the board's meta needs a title")
    meta.setdefault("round", 1)
    unknown = set(board) - {"meta", "items", "hand_over"}
    if unknown:
        fail(f"unknown keys in the board file: {', '.join(sorted(unknown))}")
    hand_over = board.get("hand_over")
    docs, taken = [], set()
    for i, raw in enumerate(board.get("items") or []):
        if "id" not in raw:
            fail(f"point {i + 1} has no id")
        raw = dict(raw)
        agreed, provisional = raw.pop("agreed", None), raw.pop("provisional", None)
        check_point(raw["id"], raw, taken)
        taken.add(raw["id"])
        pid, doc = new_point(raw, (i + 1) * 10)
        if agreed is not None and provisional is not None:
            fail(f"point {pid!r} is both agreed and provisional; give it one of them")
        for key, value in (("agreed", agreed), ("provisional", provisional)):
            if value is not None and not is_text(value):
                fail(f"point {pid!r}: {key!r} is the decision, or the choice the work goes ahead with, as text")
        if agreed is not None:
            hand_over_fields(doc, pid, hand_over, "the agreed point")
            doc.update(status="settled", settledRound=meta["round"], decision=agreed, settledBy="advisers",
                       handOver=hand_over)
        if provisional is not None:
            hand_over_fields(doc, pid, hand_over, "the provisional point")
            doc.update(provisional=provisional, provisionalRound=meta["round"], handOver=hand_over)
        docs.append(("items", pid, doc, False))
    if not docs:
        fail("the board has no points")
    check_board(meta, {d: data for _, d, data, _ in docs})
    emit(args.out, docs, {}, ("board", "meta", meta, False))


# ---------- round ----------

def verdict_label(item, resp):
    v = resp.get("verdict")
    if v == "accept":
        return "Accepted"
    if v == "option":
        label = next((o.get("label") for o in item.get("options") or [] if o.get("key") == resp.get("option")), None)
        return f"Option: {label or resp.get('option')}"
    return "Discuss"


def answered(resp, n):
    return (resp and resp.get("round") == n
            and (resp.get("verdict") in ACCEPTS or (resp.get("text") or "").strip()))


def accepted(resp, n):
    return bool(resp) and resp.get("round") == n and resp.get("verdict") in ACCEPTS


def has_entry(thread, who, n, text=None):
    """Whether the thread has this round's entry by `who`; with `text`, one that is that text, or that text
    followed by the before-and-after excerpts this script adds."""
    def same(m):
        t = m.get("text") or ""
        return text is None or t == text or t.startswith(text.rstrip() + "\n\n")
    return any(m.get("who") == who and m.get("round") == n and same(m) for m in thread)


def field_lines(doc, key):
    if key == "options":
        return [f"{o.get('label', o.get('key'))}{' (recommended)' if o.get('recommended') else ''}"
                f"{': ' + o['note'] if o.get('note') else ''}" for o in doc.get("options") or []]
    if key == "kind":
        return [doc.get("kind") or "proposal"]
    return (doc.get(key) or "").splitlines()


def change_excerpt(old, new):
    """Before-and-after diffs of the fields an earlier answer agreed to."""
    parts = []
    for key in ("recommendation", "options", "kind"):
        a, b = field_lines(old, key), field_lines(new, key)
        if a != b:
            # The changed lines with one line of context, without the file header.
            lines = list(difflib.unified_diff(a, b, lineterm="", n=1))[2:]
            verb = "they" if key == "options" else "it"
            parts.append(f"The {key}, as {verb} changed:\n\n```diff\n" + "\n".join(lines) + "\n```")
    return "\n\n".join(parts)


def rewritten(old, new):
    """Whether the point the advisers answered changed: its title, context, detail, kind or options. They never
    see the recommendation, so a change of it, or of which option is recommended, leaves their answers standing.
    The script can't tell a change of substance from a change of wording: either needs new answers, or a line
    in advisersNote."""
    def opts(doc):
        return [{k: v for k, v in o.items() if k != "recommended"} for o in doc.get("options") or []]
    return (any((old.get(k) or "") != (new.get(k) or "") for k in ("title", "context", "detail"))
            or (old.get("kind") or "proposal") != (new.get("kind") or "proposal")
            or opts(old) != opts(new))


ROUND_KEYS = {"round", "settle", "reply", "update", "add", "general_reply", "round_note", "settle_agreed",
              "provisional", "withdraw_provisional", "hand_over", "board_advisers"}


def check_round_file(spec):
    """The round file's shape, with its missing maps and lists filled in as empty."""
    if not isinstance(spec, dict):
        fail("the round file is a JSON object")
    unknown = set(spec) - ROUND_KEYS
    if unknown:
        fail(f"unknown keys in the round file: {', '.join(sorted(unknown))}")
    spec = dict(spec)
    if not isinstance(spec.get("round"), int) or isinstance(spec.get("round"), bool):
        fail("the round file needs 'round', the number of the round it closes")
    for key in ("settle", "reply", "settle_agreed", "provisional", "update"):
        value = {} if spec.get(key) is None else spec[key]
        if key == "update":
            if not isinstance(value, dict) or not all(isinstance(f, dict) for f in value.values()):
                fail("'update' maps point ids to the fields that change")
        elif not isinstance(value, dict) or not all(is_text(v) for v in value.values()):
            fail(f"'{key}' maps point ids to text")
        spec[key] = value
    value = [] if spec.get("withdraw_provisional") is None else spec["withdraw_provisional"]
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        fail("'withdraw_provisional' is a list of point ids")
    spec["withdraw_provisional"] = value
    add = [] if spec.get("add") is None else spec["add"]
    if not isinstance(add, list) or not all(isinstance(r, dict) for r in add):
        fail("'add' is a list of new points")
    spec["add"] = add
    for key in ("general_reply", "round_note", "board_advisers"):
        if spec.get(key) is not None and not is_text(spec[key], empty_ok=True):
            fail(f"'{key}' is text")
    if spec.get("hand_over") is not None and not is_text(spec["hand_over"]):
        fail("'hand_over' is the user's words, as text")
    return spec


def cmd_round(args):
    src, out = args.snapshot.resolve(), args.out.resolve()
    if src == out or out in src.parents or src in out.parents:
        fail("the snapshot and --out must be separate directories, neither inside the other")
    snap = load_snapshot(args.snapshot)
    spec = check_round_file(read_json(args.spec))
    versions = read_json(args.versions) if args.versions else {}
    meta, items, responses = snap["meta"], snap["items"], snap["responses"]
    n = spec["round"]
    if meta.get("round") != n:
        fail(f"the board's open round is {meta.get('round')}, but the round file says {n}")

    # The snapshot must hold every answer the round's submission counted.
    submitted = snap["rounds"].get(f"r{n}")
    if submitted is None:
        if not args.unsubmitted:
            fail(f"the snapshot has no rounds/r{n}: save rounds/ again, or pass --unsubmitted for a round the "
                 "user answered without submitting")
        print(f"note: round {n} was not submitted on the page; processing it anyway", file=sys.stderr)
    else:
        got = sum(1 for pid, r in responses.items() if pid != "general" and answered(r, n))
        want = submitted.get("answered") or 0
        if got < want:
            fail(f"round {n} was submitted with {want} answers, but the snapshot holds {got}: save responses/ again, "
                 "every page of it")
        if submitted.get("general") and not answered(responses.get("general"), n):
            fail(f"round {n} was submitted with a general comment, but the snapshot has none: save responses/ again")
    # Every answer belongs to a point in the snapshot; one that doesn't means the items listing is short.
    orphans = sorted(pid for pid, r in responses.items() if pid != "general" and pid not in items and answered(r, n))
    if orphans:
        fail(f"the snapshot has answers for points it doesn't hold ({', '.join(orphans)}): save items/ again, "
             "every page of it")
    settle, agreed, provisional = spec["settle"], spec["settle_agreed"], spec["provisional"]
    withdrawn = set(spec["withdraw_provisional"])
    hand_over = spec.get("hand_over")
    for pid in set(settle) & set(agreed):
        fail(f"{pid!r} is in both 'settle' and 'settle_agreed'")
    for pid in set(provisional) & (set(settle) | set(agreed)):
        fail(f"{pid!r} is both settled and provisional")
    for pid in withdrawn & set(provisional):
        fail(f"{pid!r} is in both 'provisional' and 'withdraw_provisional'")

    # New points first, so that settle_agreed and provisional can name them. One on the board exactly as
    # this add would write it, apart from what those two keys give it, still without a discussion and either
    # open or settled this round, was added by an earlier run; any other point with its id is a different point.
    def bare(doc):
        return {k: v for k, v in doc.items() if k not in MARKS}

    # Each new point's order counts from the points that aren't in this add list, so that a rerun after some
    # of them went in gives the rest the orders the first run gave them.
    added = {}
    taken = set()
    add_ids = {raw.get("id") for raw in spec["add"]}
    top = max([d.get("order", 0) for pid, d in items.items() if pid not in add_ids] + [0])
    for raw in spec["add"]:
        pid = raw.get("id")
        if pid is None:
            fail("a new point has no id")
        top += 10
        if pid in items:
            old = items[pid]
            if (bare(new_point(raw, old.get("order"))[1]) == bare(old) and not old.get("thread")
                    and (is_open(old) or old.get("settledRound") == n)):
                print(f"note: {pid!r} is already on the board, from an earlier run of this round", file=sys.stderr)
                continue
            fail(f"point id {pid!r} is already on the board as a different point; give the new point another id")
        check_point(pid, raw, taken)
        taken.add(pid)
        pid, doc = new_point(raw, top)
        added[pid] = doc

    changed = {}  # pid -> new doc
    def doc_of(pid, new_ok=False):
        if new_ok and pid in added:
            return added[pid]
        if pid not in changed:
            if pid not in items:
                fail(f"no point {pid!r} on the board" + (" (a new point can't take that key)" if pid in added else ""))
            changed[pid] = json.loads(json.dumps(items[pid]))
            changed[pid].setdefault("thread", [])
        return changed[pid]

    # The user's answers go into each point's thread.
    for pid, resp in responses.items():
        if pid == "general" or not answered(resp, n):
            continue
        doc = doc_of(pid)
        if not has_entry(doc["thread"], "you", n):
            doc["thread"].append({"who": "you", "round": n, "verdict": verdict_label(items[pid], resp),
                                  "text": resp.get("text") or ""})

    # Card rewrites, with an excerpt of what changed when the point already has an answer.
    replies = dict(spec.get("reply") or {})
    for pid, fields in (spec.get("update") or {}).items():
        bad = set(fields) & NOT_UPDATED
        if bad:
            fail(f"update of {pid!r} sets {', '.join(sorted(bad))}; settle points with 'settle', 'settle_agreed' "
                 "or 'provisional'")
        doc = doc_of(pid)
        before = dict(doc)
        doc.update(fields)
        check_point(pid, doc, set())
        doc["changedRound"] = n + 1
        if not (fields.get("changed") or "").strip():
            print(f"note: the update of {pid!r} has no 'changed' line for the card", file=sys.stderr)
        # A point the round settles on the user's own answer needs no new advice: the user has decided it.
        if (before.get("advisers") and rewritten(before, doc) and pid not in settle
                and not (fields.get("advisers") or is_text(fields.get("advisersNote")))):
            fail(f"the update of {pid!r} rewrites the point the advisers answered: give their answers to the new "
                 "version in 'advisers', or say in 'advisersNote' that their answers are to the earlier one")
        excerpt = change_excerpt(before, doc)
        if excerpt and any(m.get("who") == "you" for m in doc["thread"]):
            if pid not in replies:
                fail(f"the update of {pid!r} changes what an earlier answer agreed to; give it a reply that says why")
            replies[pid] = replies[pid].rstrip() + "\n\n" + excerpt

    # Claude's replies, each written once: a rerun recognizes it by its own text, excerpts or not.
    base = spec.get("reply") or {}
    for pid, text in replies.items():
        doc = doc_of(pid)
        if not has_entry(doc["thread"], "claude", n, base.get(pid, text)):
            doc["thread"].append({"who": "claude", "round": n, "text": text})
        doc["changedRound"] = n + 1

    # Settled points: on the user's Accept or chosen option this round.
    for pid, decision in settle.items():
        doc = doc_of(pid)
        if not is_open(doc):
            if doc.get("settledRound") == n and doc.get("decision") == decision:
                continue  # settled by an earlier run of this round
            fail(f"{pid!r} is already settled" + (
                f" in round {n} with another decision: a rerun of the round settles it as the first run did"
                if doc.get("settledRound") == n else ""))
        if not accepted(responses.get(pid), n):
            fail(f"settling {pid!r} needs your Accept or a chosen option in round {n}")
        doc.update(status="settled", settledRound=n, decision=decision)
        for key in ("provisional", "provisionalRound", "handOver"):
            doc.pop(key, None)

    # Points settled on the advisers' agreement, and points the work goes ahead with for now, under the
    # user's hand-over, quoted in the round file; neither on a point the user answered this round.
    for pid, decision in agreed.items():
        doc = doc_of(pid, new_ok=True)
        if (doc.get("settledBy") == "advisers" and doc.get("settledRound") == n
                and doc.get("decision") == decision and doc.get("handOver") == hand_over):
            continue  # settled by an earlier run of this round
        if not is_open(doc):
            fail(f"{pid!r} is already settled")
        if answered(responses.get(pid), n):
            fail(f"you answered {pid!r} in round {n}: settle it on your answer, or reply")
        hand_over_fields(doc, pid, hand_over, "the agreed point")
        doc.update(status="settled", settledRound=n, decision=decision, settledBy="advisers", handOver=hand_over)
        for key in ("provisional", "provisionalRound"):
            doc.pop(key, None)
    for pid, choice in provisional.items():
        doc = doc_of(pid, new_ok=True)
        if not is_open(doc):
            fail(f"{pid!r} is settled, so it can't go ahead provisionally")
        if answered(responses.get(pid), n):
            fail(f"you answered {pid!r} in round {n}: reply to your answer, rather than going ahead provisionally")
        hand_over_fields(doc, pid, hand_over, "the provisional point")
        doc.update(provisional=choice, provisionalRound=n + 1, handOver=hand_over)
    # A provisional mark withdrawn, with a reply or a settlement that says why.
    for pid in sorted(withdrawn):
        doc = doc_of(pid)
        if not doc.get("provisional"):
            print(f"note: {pid!r} has no provisional mark (withdrawn by an earlier run of this round?)",
                  file=sys.stderr)
            continue
        if pid not in replies and pid not in settle:
            fail(f"withdrawing the provisional mark of {pid!r} needs a reply or a settlement that says why")
        for key in ("provisional", "provisionalRound", "handOver"):
            doc.pop(key, None)

    # Every answer this round gets a settle or a reply, from this round file or an earlier run of the round.
    def covered(pid):
        doc = changed.get(pid) or items[pid]
        return (pid in settle or pid in replies
                or (doc.get("status") == "settled" and doc.get("settledRound") == n)
                or has_entry(doc.get("thread") or [], "claude", n))
    left = sorted(pid for pid, r in responses.items()
                  if pid != "general" and answered(r, n) and not covered(pid))
    if left:
        fail("these answers have neither a settle nor a reply in the round file: " + ", ".join(left))
    gresp = responses.get("general")
    if (answered(gresp, n) and not spec.get("general_reply")
            and not has_entry((snap["general"] or {}).get("thread") or [], "claude", n)):
        fail("the general comment has no general_reply in the round file")

    # The general comments box.
    general = None
    if answered(gresp, n) or spec.get("general_reply"):
        general = json.loads(json.dumps(snap["general"] or {}))
        general.setdefault("thread", [])
        if answered(gresp, n) and not has_entry(general["thread"], "you", n):
            general["thread"].append({"who": "you", "round": n, "text": gresp.get("text") or ""})
        reply = spec.get("general_reply")
        if reply and not has_entry(general["thread"], "claude", n, reply):
            general["thread"].append({"who": "claude", "round": n, "text": reply})
            general["changedRound"] = n + 1
        if snap["general"] is not None and general == snap["general"]:
            general = None

    # Only points that changed are written, so running the same round again writes nothing twice.
    def same(doc, old):  # doc_of gives every point it reads a thread, empty if it had none
        return doc == old or ({k: v for k, v in doc.items() if not (k == "thread" and v == [])} == old)
    changed = {pid: doc for pid, doc in changed.items() if not same(doc, items[pid])}
    docs = [("items", pid, doc, True) for pid, doc in changed.items()]
    docs += [("items", pid, doc, False) for pid, doc in added.items()]
    if general is not None:
        docs.append(("board", "general", general, snap["general"] is not None))
    new_meta = dict(meta, round=n + 1, roundNoteRound=n + 1, roundNote=spec.get("round_note") or "")
    if "board_advisers" in spec:
        if (spec.get("board_advisers") or "").strip():
            new_meta["advisers"] = spec["board_advisers"]
        else:
            new_meta.pop("advisers", None)
    check_board(new_meta, {**items, **changed, **added})
    emit(args.out, docs, versions, ("board", "meta", new_meta, True))
    # The data as it stands once the points are written, for the export of the round.
    after = pathlib.Path(args.out) / "after"
    if after.exists():
        shutil.rmtree(after)
    shutil.copytree(args.snapshot, after)
    # The round's copy is made before the next round opens, so its board/meta stays at this round, with the
    # advisers' line as the round leaves it.
    after_meta = dict(meta)
    if "advisers" in new_meta:
        after_meta["advisers"] = new_meta["advisers"]
    else:
        after_meta.pop("advisers", None)
    for c, d, data, _ in docs + [("board", "meta", after_meta, True)]:
        path = after / c / f"{d}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    settled = sum(1 for pid, doc in changed.items()
                  if doc.get("status") == "settled" and items[pid].get("status") != "settled")
    settled += sum(1 for doc in added.values() if doc.get("status") == "settled")
    print(f"round {n}: {len(changed)} points updated ({settled} settled), {len(added)} added; "
          f"write the points-* batches, then the project's records, then open-next.json")


# ---------- export ----------

def quote(text):
    lines = text.rstrip().splitlines()
    return "\n".join("> " + line if line.strip() else ">" for line in lines)


def thread_lines(thread, assistant):
    out = []
    for m in thread or []:
        # Replies are stored with who "claude" whichever assistant wrote them.
        who = assistant if m.get("who") == "claude" else "You"
        verdict = f" ({m['verdict']})" if m.get("verdict") else ""
        out += [f"**{who}, round {m.get('round', '?')}{verdict}:**", ""]
        if (m.get("text") or "").strip():
            out += [quote(m["text"]), ""]
    return out


def adviser_lines(it):
    out = []
    for a in it.get("advisers") or []:
        conf = f" ({a['confidence'].strip()} confidence)" if is_text(a.get("confidence")) else ""
        out.append(f"- **{a['name'].strip()}: {a['answer'].strip()}**{conf}.")
        if is_text(a.get("note")):
            # The note stays inside its adviser's item, whatever paragraphs or bullets it holds.
            out += ["", *("  " + line if line.strip() else "" for line in a["note"].strip().splitlines())]
    if is_text(it.get("advisersNote")):
        out += ["", it["advisersNote"].strip()]
    return out


def point_lines(pid, it, assistant):
    settled = it.get("status") == "settled"
    kind = "Your call" if it.get("kind") == "call" else "Proposal"
    state = f"settled in round {it['settledRound']}" if settled and it.get("settledRound") else (
        "settled" if settled else "open")
    meta = " · ".join(x for x in [f"`{pid}`", kind, it.get("group") or "", state] if x)
    out = [f"### {it.get('title') or pid}", "", meta, ""]
    if settled and it.get("settledBy") == "advisers":
        out += [f"Settled on the advisers' agreement, under the user's hand-over: {it.get('handOver', '').strip()}", ""]
    if settled and it.get("decision"):
        out += ["**Decision.**", "", it["decision"].strip(), ""]
    if not settled and (it.get("provisional") or "").strip():
        out += [f"**Going ahead for now, from round {it.get('provisionalRound', '?')}.**", "",
                it["provisional"].strip(), "", f"Under the user's hand-over: {it.get('handOver', '').strip()}", ""]
    if (it.get("context") or "").strip():
        out += ["**Context.**", "", it["context"].strip(), ""]
    if has_advice(it):
        out += ["**Advisers.**", ""] + adviser_lines(it) + [""]
    if (it.get("detail") or "").strip():
        out += ["**Detail.**", "", it["detail"].strip(), ""]
    if it.get("options"):
        out += ["**Options.**", ""]
        for o in it["options"]:
            rec = " (recommended)" if o.get("recommended") else ""
            note = f": {o['note']}" if o.get("note") else ""
            out.append(f"- **{o.get('label', o.get('key', ''))}**{rec}{note}")
        out.append("")
    if (it.get("recommendation") or "").strip():
        out += ["**Recommendation.**", "", it["recommendation"].strip(), ""]
    if not settled and (it.get("changed") or "").strip():
        out += [f"**Updated in round {it.get('changedRound', '?')}.**", "", it["changed"].strip(), ""]
    if it.get("thread"):
        out += ["**Discussion.**", ""] + thread_lines(it["thread"], assistant)
    return out


def export_text(snap, url, omit, date, assistant="Claude"):
    meta, general, items, rounds = snap["meta"], snap["general"] or {}, snap["items"], snap["rounds"]
    left_out = [pid for pid in items if pid in omit]
    shown = sorted(((pid, it) for pid, it in items.items() if pid not in omit),
                   key=lambda kv: (kv[1].get("order", 10**9), kv[0]))
    settled = sum(1 for _, it in shown if it.get("status") == "settled")

    out = [f"# {meta.get('title') or 'Decision board'}", ""]
    where = f" ({url})" if url else ""
    out += [f"Copy of the decision board{where}, made {date} at round {meta.get('round', '?')}: every point with "
            f"its discussion. {settled} of {len(shown)} points settled.", ""]
    if left_out:
        k = len(left_out)
        out += [f"{k} point{' is' if k == 1 else 's are'} left out of this copy.", ""]
    if meta.get("eyebrow"):
        out += [f"*{meta['eyebrow']}*", ""]
    if (meta.get("intro") or "").strip():
        out += [meta["intro"].strip(), ""]
    if (meta.get("advisers") or "").strip():
        out += [f"**Advisers.** {meta['advisers'].strip()}", ""]

    section = None
    for pid, it in shown:
        sec = it.get("section") or "Points"
        if sec != section:
            out += [f"## {sec}", ""]
            section = sec
        out += point_lines(pid, it, assistant)

    if general.get("thread"):
        out += ["## General comments", ""] + thread_lines(general["thread"], assistant)

    if rounds:
        out += ["## Rounds", "", "| Round | Submitted | Answered | Left open | General comment |",
                "|---|---|---|---|---|"]
        for r in sorted(rounds.values(), key=lambda r: r.get("round", 0)):
            when = (r.get("submittedAt") or "")[:16].replace("T", " ")
            out.append(f"| {r.get('round', '?')} | {when} | {r.get('answered', '')} | {r.get('open', '')} | "
                       f"{'yes' if r.get('general') else ''} |")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def redact(value, pairs, hits):
    if isinstance(value, str):
        for i, (old, new) in enumerate(pairs):
            if old in value:
                hits.add(i)
                value = value.replace(old, new)
        return value
    if isinstance(value, list):
        return [redact(v, pairs, hits) for v in value]
    if isinstance(value, dict):
        return {k: redact(v, pairs, hits) for k, v in value.items()}
    return value


def cmd_export(args):
    snap = load_snapshot(args.snapshot)
    unknown = set(args.omit) - set(snap["items"])
    if unknown:
        fail(f"--omit names points not on the board: {', '.join(sorted(unknown))}")
    pairs = [tuple(p) for p in read_json(args.redact)] if args.redact else []
    hits = set()
    # The board's own text is redacted before it is laid out, so quoting can't hide a match; the
    # sentences this script writes are redacted after.
    snap = redact(snap, pairs, hits)
    text = redact(export_text(snap, args.url, set(args.omit), args.date, args.assistant), pairs, hits)
    missed = [old for i, (old, _) in enumerate(pairs) if i not in hits]
    if missed:
        fail("redactions not found anywhere on the board: " + "; ".join(repr(o[:60]) for o in missed))
    left = [old for old, _ in pairs if old in text]
    if left:
        fail("redacted text is still in the copy: " + "; ".join(repr(o[:60]) for o in left))
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {args.out}")


# ---------- the points for the advisers ----------

LEANING = re.compile(r"\brecommend", re.IGNORECASE)


def cmd_cards(args):
    src = args.source
    closed = set()
    if src.is_dir():
        snap = load_snapshot(src)
        meta, items = snap["meta"], json.loads(json.dumps(snap["items"]))
        # The user's answers of the open round, which reach the threads only when the round is processed.
        n = meta.get("round")
        for pid, resp in snap["responses"].items():
            if pid in items and answered(resp, n):
                thread = items[pid].setdefault("thread", [])
                if not has_entry(thread, "you", n):
                    thread.append({"who": "you", "round": n, "verdict": verdict_label(items[pid], resp),
                                   "text": resp.get("text") or ""})
    else:
        if args.round:
            fail("--round goes with a snapshot of the board, not with a board file")
        board = read_json(src)
        meta, items = board.get("meta") or {}, {}
        for i, raw in enumerate(board.get("items") or []):
            raw = dict(raw)
            pid = raw.pop("id", None)
            if not pid:
                fail(f"point {i + 1} has no id")
            if raw.get("agreed") is not None:
                closed.add(pid)  # seed writes it settled
            raw.setdefault("order", (i + 1) * 10)
            items[pid] = raw
    if args.round:
        # The board as it will stand once this round file is applied, checked as `round` checks it.
        spec = check_round_file(read_json(args.round))
        if spec["round"] != meta.get("round"):
            fail(f"the board's open round is {meta.get('round')}, but the round file says {spec['round']}")
        for pid, fields in spec["update"].items():
            if pid not in items:
                fail(f"the round file updates {pid!r}, which is not on the board")
            bad = set(fields) & NOT_UPDATED
            if bad:
                fail(f"the round file's update of {pid!r} sets {', '.join(sorted(bad))}, which 'round' refuses")
            items[pid].update(fields)
            check_point(pid, items[pid], set(), quiet=True)
        add_ids = {raw.get("id") for raw in spec["add"]}
        top = max([d.get("order", 0) for pid, d in items.items() if pid not in add_ids] + [0])
        taken = set()
        for raw in spec["add"]:
            pid = raw.get("id")
            if not pid:
                fail("a new point in the round file has no id")
            top += 10
            if pid in items:
                # Already on the board from an earlier run of `round`, or a different point with that id.
                if {k: v for k, v in new_point(raw, items[pid].get("order"))[1].items() if k not in MARKS} \
                        != {k: v for k, v in items[pid].items() if k not in MARKS}:
                    fail(f"point id {pid!r} is already on the board as a different point")
                continue
            check_point(pid, raw, taken, quiet=True)
            taken.add(pid)
            items[pid] = new_point(raw, top)[1]
        closed = set(spec["settle"]) | set(spec["settle_agreed"])
    shown = sorted(((pid, d) for pid, d in items.items() if d.get("status") != "settled" and pid not in closed),
                   key=lambda kv: (kv[1].get("order", 10**9), kv[0]))
    if args.only:
        for pid in sorted(set(args.only) - {p for p, _ in shown}):
            fail(f"--only names {pid!r}, which is being settled, so the advisers don't answer it"
                 if pid in closed else f"--only names {pid!r}, which is not an open point on the board")
        shown = [(pid, d) for pid, d in shown if pid in args.only]
    if not shown:
        fail("there are no open points to write")

    title = meta.get("title") or "Decision board"
    out = [f"# {title}: the points to answer", "",
           f"{len(shown)} point{'s' if len(shown) != 1 else ''} from the decision board \"{title}\", for the user "
           "to decide. A proposal is something the user accepts or comments on; a call asks the user to choose "
           "between options. Claude's recommendation is left out.", ""]
    for pid, it in shown:
        kind = "Call" if it.get("kind") == "call" else "Proposal"
        # The section is left out: a section of agreed cards would tell the advisers that Claude agrees.
        where = " · ".join(x for x in [f"`{pid}`", kind, it.get("group") or ""] if x)
        out += [f"## {it.get('title') or pid}", "", where, ""]
        for label, key in [("Context.", "context"), ("Detail.", "detail")]:
            if (it.get(key) or "").strip():
                out += [f"**{label}**", "", it[key].strip(), ""]
        if it.get("options"):
            out += ["**Options.**", ""]
            for o in it["options"]:
                note = f": {o['note']}" if o.get("note") else ""
                out.append(f"- **{o.get('label', o.get('key', ''))}** (key `{o.get('key', '')}`){note}")
            out.append("")
        mine = [m for m in it.get("thread") or [] if m.get("who") == "you"]
        if mine:
            out += ["**What the user has said on this point.**", ""]
            for m in mine:
                verdict = f" ({m['verdict']})" if m.get("verdict") else ""
                out += [f"*Round {m.get('round', '?')}{verdict}:*", ""]
                if (m.get("text") or "").strip():
                    out += [quote(m["text"]), ""]
    args.out.write_text("\n".join(out).rstrip() + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {args.out}: {len(shown)} point{'s' if len(shown) != 1 else ''}")
    leaning = [pid for pid, it in shown
               if any(LEANING.search(t or "") for t in [it.get("title"), it.get("context"), it.get("detail")]
                      + [o.get(k) for o in it.get("options") or [] for k in ("label", "note")])]
    if leaning:
        print("note: these points mention a recommendation in their title, context, detail or options, which "
              "the advisers will read: " + ", ".join(leaning), file=sys.stderr)
    if len(shown) > 20:
        print(f"note: {len(shown)} points is more than about 20 for one adviser; split them into shares with "
              "--only, keeping points that depend on each other in the same share", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed", help="build the writes that start a board")
    s.add_argument("board", type=pathlib.Path, help="the board's meta and points (see SKILL.md)")
    s.add_argument("--out", type=pathlib.Path, required=True)
    r = sub.add_parser("round", help="build the writes that close a round and open the next")
    r.add_argument("snapshot", type=pathlib.Path)
    r.add_argument("spec", type=pathlib.Path, help="the round's decisions and replies (see SKILL.md)")
    r.add_argument("--out", type=pathlib.Path, required=True)
    r.add_argument("--versions", type=pathlib.Path, help="versions of the documents to be written")
    r.add_argument("--unsubmitted", action="store_true",
                   help="process a round the user answered without submitting it on the page")
    e = sub.add_parser("export", help="write the board as one Markdown file")
    e.add_argument("snapshot", type=pathlib.Path)
    e.add_argument("--out", type=pathlib.Path, required=True)
    e.add_argument("--url", default="", help="the board's link, named at the top of the file")
    e.add_argument("--omit", action="append", default=[], metavar="ID", help="leave this point out (repeatable)")
    e.add_argument("--redact", type=pathlib.Path,
                   help="JSON list of [text, replacement] pairs applied to the copy; each must match")
    e.add_argument("--date", default=datetime.date.today().isoformat(), help="date of the copy (default: today)")
    e.add_argument("--assistant", default="Claude", metavar="NAME",
                   help="name shown on the assistant's replies (default: Claude)")
    c = sub.add_parser("cards", help="write the open points for the advisers, without Claude's recommendation")
    c.add_argument("source", type=pathlib.Path, help="the board file for seed, or a snapshot of the board")
    c.add_argument("--round", type=pathlib.Path, help="with a snapshot: the round file, applied first")
    c.add_argument("--only", action="append", default=[], metavar="ID", help="write only this point (repeatable)")
    c.add_argument("--out", type=pathlib.Path, required=True)
    args = ap.parse_args()
    {"seed": cmd_seed, "round": cmd_round, "export": cmd_export, "cards": cmd_cards}[args.cmd](args)


if __name__ == "__main__":
    main()
