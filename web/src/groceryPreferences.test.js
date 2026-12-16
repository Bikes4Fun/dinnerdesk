import test from "node:test";
import assert from "node:assert/strict";
import { groceryWriter } from "./groceryPreferences.js";

test("only the edited field is sent and rapid edits advance their own revision", async () => {
  const sent = [];
  const writer = groceryWriter(async body => {
    sent.push(body);
    return { grocery_revisions: { stores: "remote", aisles: "next" } };
  });
  writer.load({ grocery_revisions: { stores: "original", aisles: "first" } });
  await writer.save({ showMeals: false });
  await Promise.all([writer.save({ aisles: [1] }), writer.save({ aisles: [2] })]);
  await writer.save({ stores: [] });
  assert.deepEqual(sent, [
    { showMeals: false },
    { aisles: [1], expected_revisions: { aisles: "first" } },
    { aisles: [2], expected_revisions: { aisles: "next" } },
    { stores: [], expected_revisions: { stores: "original" } },
  ]);
});

test("a conflict drops subsequent stale edits without replaying them", async () => {
  let calls = 0;
  const writer = groceryWriter(async () => { calls++; throw new Error("conflict"); });
  writer.load({ grocery_revisions: { aisles: "old" } });
  const first = writer.save({ aisles: [1] });
  const queued = writer.save({ aisles: [2] });
  await assert.rejects(first, /conflict/);
  await queued;
  assert.equal(calls, 1);
});
