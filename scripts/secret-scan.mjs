#!/usr/bin/env node
// Meridian secret scanner — dependency-free, runs before every push.
//
// Usage:
//   node scripts/secret-scan.mjs                 # scan all tracked files (working tree)
//   node scripts/secret-scan.mjs <base>..<head>  # scan every added line in a commit range
//
// Exits 1 if anything that looks like a credential is found.
// To allow a known-safe line, append the marker:  meridian-secret-scan:allow

import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";

const RULES = [
  ["GitHub token", /\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b/],
  ["GitHub fine-grained PAT", /\bgithub_pat_[A-Za-z0-9_]{60,}\b/],
  ["Anthropic API key", /\bsk-ant-[A-Za-z0-9_\-]{20,}/],
  ["OpenAI-style API key", /\bsk-(?:proj-)?[A-Za-z0-9]{32,}\b/],
  ["Google API key", /\bAIza[0-9A-Za-z_\-]{35}\b/],
  ["AWS access key id", /\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/],
  ["Slack token", /\bxox[abprs]-[A-Za-z0-9-]{10,}/],
  ["Private key block", /-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----/],
  ["JWT", /\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}/],
  ["Credential in URL", /[a-z][a-z0-9+.-]*:\/\/[^\s:/@]+:[^\s@/]{3,}@/i],
  [
    "Hard-coded secret assignment",
    /\b(?:password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret)\b\s*[:=]\s*["'][^"'\s]{8,}["']/i,
  ],
];

const BLOCKED_PATHS = [
  /(^|\/)\.env(\..+)?$/, // .env, .env.local … (but not .env.example)
  /\.(pem|key|p12|pfx|jks|keystore|ppk)$/i,
  /(^|\/)(id_rsa|id_ed25519)(\.pub)?$/,
  /(^|\/)\.git-credentials$/,
  /credentials.*\.json$/i,
];
const ALLOWED_PATHS = [/(^|\/)\.env\.example$/];
const ALLOW_MARKER = "meridian-secret-scan:allow";
// Reviewed false positives (synthetic test fixtures, documentation), pinned by
// file path + SHA-256 of the trimmed line. Pinning by content keeps historical
// commits scannable without rewriting history, and any edit to a pinned line,
// or the same text in another file, is flagged again.
const ALLOWLIST_FILE = ".secret-scan-allowlist.json";
const ALLOWED_FINGERPRINTS = new Set(
  existsSync(ALLOWLIST_FILE)
    ? JSON.parse(readFileSync(ALLOWLIST_FILE, "utf8")).entries.map((e) => `${e.path}#${e.sha256}`)
    : []
);
const fingerprint = (path, line) => `${path}#${createHash("sha256").update(line.trim()).digest("hex")}`;
const SELF = "scripts/secret-scan.mjs";

const git = (...args) =>
  execFileSync("git", args, { encoding: "utf8", maxBuffer: 256 * 1024 * 1024 });

const findings = [];

function checkPath(path, where) {
  if (ALLOWED_PATHS.some((r) => r.test(path))) return;
  if (BLOCKED_PATHS.some((r) => r.test(path))) {
    findings.push(`${where}: ${path} — file type must never be committed`);
  }
}

function checkLine(path, lineNo, line, where) {
  if (path === SELF || line.includes(ALLOW_MARKER)) return;
  if (ALLOWED_FINGERPRINTS.has(fingerprint(path, line))) return;
  for (const [name, re] of RULES) {
    if (re.test(line)) {
      // Never echo the secret itself.
      findings.push(`${where}: ${path}:${lineNo} — possible ${name}`);
    }
  }
}

function scanWorkingTree() {
  const files = git("ls-files", "-z").split("\0").filter(Boolean);
  for (const f of files) {
    checkPath(f, "tracked");
    let text;
    try {
      text = readFileSync(f, "utf8");
    } catch {
      continue;
    }
    if (text.includes("\0")) continue; // binary
    text.split(/\r?\n/).forEach((l, i) => checkLine(f, i + 1, l, "tracked"));
  }
  return files.length;
}

function scanRange(revArgs) {
  const commits = git("rev-list", ...revArgs).split("\n").filter(Boolean);
  for (const c of commits) {
    const short = c.slice(0, 8);
    const diff = git("show", "--format=", "--unified=0", "--no-color", "--no-ext-diff", c);
    let path = "";
    let lineNo = 0;
    for (const l of diff.split("\n")) {
      if (l.startsWith("+++ ")) {
        path = l.slice(4).replace(/^b\//, "");
        if (path !== "/dev/null") checkPath(path, `commit ${short}`);
      } else if (l.startsWith("@@")) {
        const m = /\+(\d+)/.exec(l);
        lineNo = m ? Number(m[1]) : 0;
      } else if (l.startsWith("+")) {
        checkLine(path, lineNo, l.slice(1), `commit ${short}`);
        lineNo++;
      }
    }
  }
  return commits.length;
}

const revArgs = process.argv.slice(2);
const n = revArgs.length ? scanRange(revArgs) : scanWorkingTree();
const unit = revArgs.length ? "commit(s)" : "tracked file(s)";

if (findings.length) {
  console.error(`secret-scan: ${findings.length} finding(s) in ${n} ${unit}:`);
  for (const f of findings) console.error("  - " + f);
  console.error(`\nRemove the secret (and rotate it). For a false positive, append "${ALLOW_MARKER}".`);
  process.exit(1);
}
console.log(`secret-scan: clean (${n} ${unit} scanned)`);
