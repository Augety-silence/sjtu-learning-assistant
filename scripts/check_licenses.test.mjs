import { test } from "node:test";
import assert from "node:assert/strict";
import { acceptableLicense, checkLock } from "./check_licenses.mjs";

test("SPDX preserves parentheses, AND precedence, and complete OR choices", () => {
  for (const value of ["MIT", "(MIT OR GPL-3.0-only)", "(MIT AND Zlib)",
    "GPL-3.0-only OR MIT AND Zlib", "(GPL-3.0-only AND MIT) OR Apache-2.0"])
    assert.equal(acceptableLicense(value), true, value);
  for (const value of ["GPL-3.0-only", "AGPL-3.0-or-later",
    "(MIT OR GPL-3.0-only) AND GPL-3.0-only", "MIT AND GPL-3.0-only OR AGPL-3.0-only"])
    assert.equal(acceptableLicense(value), false, value);
});
test("unknown, non-distributable and malformed metadata fail closed", () => {
  for (const value of ["", null, "UNLICENSED", "SEE LICENSE IN LICENSE.txt",
    "not-a-reviewed-license", "MIT OR unknown", "MIT AND", "(MIT", "MIT)",
    "MIT;ISC", "MIT WITH Unknown-exception", "()"])
    assert.throws(() => acceptableLicense(value), undefined, String(value));
});
test("runtime omissions fail while development dependencies remain excluded", () => {
  assert.deepEqual(checkLock({ packages: {
    "": {},
    "node_modules/runtime": { license: "UNLICENSED" },
    "node_modules/dev": { dev: true, license: "GPL-3.0-only" },
    "node_modules/ok": { license: "MIT" },
  }}).checked, 2);
  assert.equal(checkLock({ packages: { "node_modules/missing": {} } }).errors.length, 1);
});
