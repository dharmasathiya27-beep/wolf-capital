import assert from "node:assert/strict";
import { test } from "node:test";
import { dateLabel, money } from "../lib/format";

test("missing metrics remain distinct from zero", () => {
  assert.equal(money(null), "Unavailable");
  assert.equal(money("0"), "£0.00");
  assert.equal(money("invalid"), "Unavailable");
});

test("London prices in pence retain their original denomination", () => {
  assert.equal(money("125.50", "GBX"), "125.5 GBX");
  assert.equal(money("125.50", "GBp"), "125.5 GBX");
  assert.equal(money("1.255", "GBP"), "£1.26");
  assert.match(money("125.50", "USD"), /125\.50/);
});

test("date-only goal deadlines do not shift across timezones", () => {
  assert.equal(dateLabel("2028-12-31"), "31 Dec 2028");
  assert.equal(dateLabel(null), "Unavailable");
  assert.equal(dateLabel("bad-date"), "Unavailable");
});
