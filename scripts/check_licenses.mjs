#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

// Reviewed runtime choices. Unknown metadata needs an explicit review before
// this gate can accept it; development dependencies are checked separately.
const allowed = new Set(["MIT", "ISC", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "0BSD", "Zlib"]);
const blocked = new Set();
for (const family of ["GPL", "AGPL"]) {
  for (const version of ["1.0", "2.0", "3.0"]) {
    for (const suffix of ["", "+", "-only", "-or-later"])
      blocked.add(family + "-" + version + suffix);
  }
}

export function acceptableLicense(expression) {
  if (typeof expression !== "string" || !expression.trim() || expression.length > 4096)
    throw new Error("缺少或无效的许可证元数据");
  const tokens = expression.match(/[()]|[A-Za-z0-9][A-Za-z0-9.+-]*/g) || [];
  if (tokens.length > 256 || tokens.join("") !== expression.replace(/\s/g, ""))
    throw new Error("许可证表达式格式无效");
  let cursor = 0;
  const atom = () => {
    if (tokens[cursor] === "(") {
      cursor++;
      const result = disjunction();
      if (tokens[cursor++] !== ")") throw new Error("许可证括号不匹配");
      return result;
    }
    const identifier = tokens[cursor++];
    if (allowed.has(identifier)) return true;
    if (blocked.has(identifier)) return false;
    throw new Error("许可证未审核或无法识别：" + (identifier || "空表达式"));
  };
  const conjunction = () => {
    let result = atom();
    while (tokens[cursor] === "AND") {
      cursor++;
      const next = atom();
      result = result && next;
    }
    return result;
  };
  const disjunction = () => {
    let result = conjunction();
    while (tokens[cursor] === "OR") {
      cursor++;
      const next = conjunction();
      result = result || next;
    }
    return result;
  };
  const result = disjunction();
  if (cursor !== tokens.length) throw new Error("许可证表达式包含未审核条件");
  return result;
}

export function checkLock(lock) {
  const errors = [];
  let checked = 0;
  for (const [location, metadata] of Object.entries(lock.packages ?? {})) {
    if (!location.includes("node_modules/") || metadata.dev === true) continue;
    const name = location.slice(location.lastIndexOf("node_modules/") + 13);
    checked++;
    try {
      if (!acceptableLicense(metadata.license))
        errors.push(name + " 使用禁止的强 copyleft 许可证 " + metadata.license);
    } catch (error) {
      errors.push(name + "：" + error.message);
    }
  }
  return { checked, errors };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
  const lock = JSON.parse(fs.readFileSync(path.join(root, "dashboard-web/package-lock.json"), "utf8"));
  const { checked, errors } = checkLock(lock);
  if (errors.length) {
    for (const error of errors) console.error("错误：" + error);
    process.exitCode = 1;
  } else {
    console.log("npm 许可证检查通过：已检查 " + checked + " 个锁定的生产依赖包，无 GPL/AGPL 强 copyleft。");
  }
}
