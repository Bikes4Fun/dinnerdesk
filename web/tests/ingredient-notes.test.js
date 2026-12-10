import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { parseIngLine, withoutNotes } from "../src/parseIngredient.js";
import { scaleAmount } from "../src/quantity.js";

const fixture = JSON.parse(readFileSync(new URL("../../tests/fixtures/ingredient_notes.json", import.meta.url)));

test("notes in parentheses match the shared platform contract", () => {
  for (const c of fixture.cases) {
    assert.equal(withoutNotes(c.quantity), c.stripped, c.quantity);
    assert.equal(scaleAmount(c.quantity, c.base, c.servings), c.expected, c.quantity);
  }
});

test("a typed line drops its note from the quantity and the name", () => {
  for (const line of [
    "1 1/2 lb salmon fillet (about 1 6oz fillet per person)",
    "1 1/2 lb (about 1 6oz fillet per person) salmon fillet",
  ]) {
    assert.deepEqual(parseIngLine(line), { quantity: "1 1/2 lb", name: "salmon fillet" });
  }
  assert.deepEqual(parseIngLine("1 (14 oz) can diced tomatoes"), { quantity: "1 (14 oz) can", name: "diced tomatoes" });
});
