import { test } from "node:test";
import assert from "node:assert/strict";
import { createState, changeState } from "../lib/board-state.ts";

const seed = (n = 2) => createState({ title: "Test" }, Array.from({ length: n }, (_, i) => ({ id: "point-" + (i + 1), title: "Point " + (i + 1) })));
const save = (state, id, verdict = "accept", text = "", extra = {}) => changeState(state, { kind: "save", path: "responses/" + id, data: { round: 1, verdict, text, state: "draft" }, if_version: state.versions["responses/" + id] || 0, ...extra }, 1000).state;
function submitted(verdict = "accept") {
  let s = save(seed(), "point-1", verdict, verdict === "discuss" ? "A question" : "");
  s = changeState(s, { kind: "lease", holder: "one", ttlMs: 60000 }, 1000).state;
  return changeState(s, { kind: "submit", round: 1, holder: "one", data: { answered: 1, open: 1, general: false } }, 1001).state;
}
const batch = (s, id, writes, records) => changeState(s, { kind: "batch", operation_id: id, writes, records }, 1100);
const write = (s, collection, doc_id, data) => ({ collection, doc_id, if_version: s.versions[collection + "/" + doc_id] || 0, data });

test("20 cards keep separate answers and partial submission", () => {
  let s = save(seed(20), "point-17", "discuss", "Read this comment");
  s = changeState(s, { kind: "lease", holder: "phone" }, 1000).state;
  s = changeState(s, { kind: "submit", round: 1, holder: "phone", data: { answered: 1, open: 19, general: false } }, 1001).state;
  assert.equal(s.docs["rounds/r1"].open, 19);
  assert.equal(s.docs["responses/point-17"].text, "Read this comment");
  assert.equal(s.docs["items/point-17"].status, "open");
});
test("stale saves, submitted edits and competing tabs are rejected", () => {
  const s = save(seed(), "point-1");
  assert.throws(() => save(s, "point-1", "discuss", "New", { if_version: 0 }), /another view/);
  const locked = changeState(s, { kind: "lease", holder: "one" }, 1000).state;
  assert.equal(changeState(locked, { kind: "lease", holder: "two" }, 1001).result.acquired, false);
  assert.throws(() => save(locked, "point-2", "accept", "", { holder: "two" }), /Another tab/);
  assert.throws(() => save(submitted(), "point-2"), /already been submitted/);
});
test("a failed or changed submission stays open", () => {
  let s = save(seed(), "point-1");
  s = changeState(s, { kind: "lease", holder: "one" }, 1000).state;
  assert.throws(() => changeState(s, { kind: "submit", round: 1, holder: "one", data: { answered: 2, open: 0 } }, 1001), /Answers changed/);
  assert.equal(s.docs["rounds/r1"], undefined);
  assert.throws(() => changeState(s, { kind: "submit", round: 1, holder: "one", data: { answered: 1, open: 1 } }, 99000), /lease expired/);
});
test("settlement requires submitted acceptance", () => {
  for (const s of [seed(), submitted("discuss")]) {
    assert.throws(() => batch(s, "bad", [write(s, "items", "point-1", { ...s.docs["items/point-1"], status: "settled", settledRound: 1, decision: "Yes" })]), /submitted acceptance/);
  }
});
test("versioned replies, records and next round preserve unanswered points", () => {
  let s = submitted();
  const point = { ...s.docs["items/point-1"], status: "settled", settledRound: 1, decision: "Accepted", thread: [{ who: "you", round: 1, verdict: "Accepted", text: "" }] };
  s = batch(s, "reply", [write(s, "items", "point-1", point)]).state;
  const next = write(s, "board", "meta", { ...s.docs["board/meta"], round: 2 });
  assert.throws(() => batch(s, "advance", [next]), /Record the discussion/);
  const result = batch(s, "advance", [next], { process_path: "discussion.md", outcome_paths: ["PLAN.md"] });
  assert.equal(result.state.docs["board/meta"].round, 2);
  assert.equal(result.state.docs["items/point-2"].status, "open");
  assert.equal(batch(result.state, "advance", [next]).result.duplicate, true);
});
test("received answers require a disposition and user history", () => {
  const s = submitted("discuss");
  const next = write(s, "board", "meta", { ...s.docs["board/meta"], round: 2 });
  assert.throws(() => batch(s, "advance", [next], { process_path: "discussion.md", outcome_paths: [] }), /settlement or reply/);
});
test("metadata from storage never contaminates persisted state", () => {
  const result = changeState({ ...seed(), id: "test", revision: 12 }, { kind: "lease", holder: "test" }, 1000);
  assert.equal(result.state.revision, undefined);
  assert.equal(result.state.id, undefined);
});
const ADVISERS = [{ name: "GPT-6 Astra (high)", answer: "Accept" }];
const ADVISED = { title: "Test", advisers: "GPT-6 Astra at high; reports in reviews/." };
const RECORDS = { process_path: "discussion.md", outcome_paths: [] };
const settle = (s, id, extra = {}) => write(s, "items", id, { ...s.docs["items/" + id], status: "settled", settledRound: 1, decision: "Yes", ...extra });
const meta2 = (s) => write(s, "board", "meta", { ...s.docs["board/meta"], round: 2 });

test("a point settles on the advisers' agreement only under a hand-over, and not over the user's answer", () => {
  const s = submitted("discuss");
  const base = { status: "settled", settledRound: 1, decision: "Yes", settledBy: "advisers", advisers: ADVISERS };
  assert.throws(() => batch(s, "bad", [settle(s, "point-2", base)]), /submitted acceptance/);
  assert.equal(batch(s, "ok", [settle(s, "point-2", { ...base, handOver: "words" })]).result.applied, true);
  assert.throws(() => batch(s, "over", [settle(s, "point-1", { ...base, handOver: "words" })]), /submitted acceptance/);
  assert.throws(() => batch(s, "prov", [write(s, "items", "point-1", { ...s.docs["items/point-1"], provisional: "Go.", provisionalRound: 2, handOver: "words", advisers: ADVISERS })]), /answered this round/);
  const fresh = { title: "New", kind: "proposal", order: 30, ...base, handOver: "words" };
  assert.equal(batch(s, "new", [write(s, "items", "point-3", fresh)]).result.applied, true);
  const settledOnce = batch(s, "ok", [settle(s, "point-2", { ...base, handOver: "words" })]).state;
  assert.throws(() => batch(settledOnce, "again", [settle(settledOnce, "point-2", { ...base, handOver: "words", decision: "Changed" })]), /stays as it was settled/);
});
test("a board is checked as a whole when it is created", () => {
  const made = createState(ADVISED, [{ id: "agreed-1", title: "A", status: "settled", settledRound: 1, decision: "Yes", settledBy: "advisers", advisers: ADVISERS, handOver: "words" }]);
  assert.equal(made.docs["items/agreed-1"].status, "settled");
  assert.throws(() => createState({ title: "Test" }, [{ id: "bad", title: "B", status: "settled", settledRound: 1, decision: "Yes" }]), /start open/);
  assert.throws(() => createState(ADVISED, [{ id: "p", title: "P" }]), /every open point/);
  assert.equal(createState(ADVISED, [{ id: "p", title: "P", advisersNote: "The user skipped the advisers." }]).docs["items/p"].status, "open");
  assert.throws(() => createState({ title: "Test" }, [{ id: "p", title: "P", advisers: ADVISERS }]), /names no advisers/);
  assert.throws(() => createState(ADVISED, [{ id: "p", title: "P", advisers: [null] }]), /name and an answer/);
  assert.throws(() => createState(ADVISED, [{ id: "p", title: "P", advisers: ADVISERS, provisional: "Go." }]), /hand-over/);
});
test("a round's advance is checked on the board as the whole batch leaves it", () => {
  let s = submitted("discuss");
  const answered = { ...s.docs["items/point-1"], thread: [{ who: "you", round: 1, verdict: "Discuss", text: "A question" }, { who: "codex", round: 1, text: "An answer" }] };
  s = batch(s, "reply", [write(s, "items", "point-1", answered)]).state;
  const erase = { ...s.docs["items/point-1"], thread: [] };
  assert.throws(() => batch(s, "erase", [meta2(s), write(s, "items", "point-1", erase)], RECORDS), /earlier messages/);
});
test("a settled point is not reopened, and a discussion keeps its earlier messages", () => {
  const s = submitted();
  const done = { ...s.docs["items/point-1"], status: "settled", settledRound: 1, decision: "Yes", thread: [{ who: "you", round: 1, verdict: "Accepted", text: "" }] };
  const settledOnce = batch(s, "settle", [write(s, "items", "point-1", done)]).state;
  assert.throws(() => batch(settledOnce, "reopen", [write(settledOnce, "items", "point-1", { ...done, status: "open" })]), /stays settled/);
  assert.throws(() => batch(settledOnce, "erase", [write(settledOnce, "items", "point-1", { ...done, thread: [] })]), /earlier messages/);
});
test("an empty reply is not a disposition", () => {
  let s = submitted("discuss");
  const blank = { ...s.docs["items/point-1"], thread: [{ who: "you", round: 1, verdict: "Discuss", text: "A question" }, { who: "codex", round: 1, text: "" }] };
  s = batch(s, "blank", [write(s, "items", "point-1", blank)]).state;
  assert.throws(() => batch(s, "advance", [meta2(s)], RECORDS), /settlement or reply/);
});
test("while a round is open, each batch leaves the board whole", () => {
  const s = createState(ADVISED, [{ id: "p", title: "P", advisers: ADVISERS }]);
  assert.throws(() => batch(s, "bare", [write(s, "items", "q", { title: "Q", kind: "proposal", order: 20 })]), /every open point/);
  assert.equal(batch(s, "noted", [write(s, "items", "q", { title: "Q", kind: "proposal", order: 20, advisersNote: "Added after the advisers ran." })]).result.applied, true);
});
test("provisional values are checked", () => {
  for (const provisional of [true, {}, ["Go"], 1, ""]) {
    assert.throws(() => createState(ADVISED, [{ id: "p", title: "P", advisers: ADVISERS, handOver: "words", provisional }]), /as text/);
  }
});
test("general comments are submitted and need a reply", () => {
  let s = save(seed(), "general", "discuss", "General question");
  s = changeState(s, { kind: "lease", holder: "one" }, 1000).state;
  s = changeState(s, { kind: "submit", round: 1, holder: "one", data: { answered: 0, open: 2, general: true } }, 1001).state;
  assert.throws(() => batch(s, "advance", [write(s, "board", "meta", { title: "Test", round: 2 })], { process_path: "discussion.md", outcome_paths: [] }), /general/);
});
