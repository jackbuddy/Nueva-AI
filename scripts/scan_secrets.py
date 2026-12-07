#!/usr/bin/env python
"""Scan the files git tracks for secrets and personal data before they reach a public repository. Offline, no dependencies.

    python scripts/scan_secrets.py            # exit 1 when something is found
    python scripts/scan_secrets.py --list     # also print what each rule looks for

Rules (each finding prints the file, line and rule, with the value masked, never in full):
  key       API keys and tokens by their well-known shapes (Groq, OpenAI, GitHub, Google, Slack, AWS, Stripe, JWTs, private key blocks)
  assign    a variable named like a secret (KEY, TOKEN, SECRET, PASSWORD, SALT) assigned a long literal instead of an environment lookup
  email     an email address in CODE or CONFIG (.py .ts .tsx .js .mjs .yml .yaml .json .toml .sh) that is neither on the allowlist below nor already listed in
            knowledge/ or docs (those are published contacts): an address built into code (a crawler User-Agent, a default recipient) is published with the repo
  data      a spreadsheet, document or database file tracked in git (rosters and family lists arrive in these)
Allowlist: scripts/secrets_allow.txt, one entry per line, `email:<address>` or `path:<prefix>`; every entry should say why in a trailing comment.
Test files and fixtures use obviously fake values and are skipped for the `email` rule only.
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOW_FILE = ROOT / "scripts" / "secrets_allow.txt"
CODE_EXT = {".py", ".ts", ".tsx", ".js", ".mjs", ".yml", ".yaml", ".json", ".toml", ".sh"}
DATA_EXT = {".xlsx", ".xls", ".csv", ".docx", ".doc", ".db", ".sqlite", ".sqlite3", ".pkl"}
SKIP_DIRS = ("node_modules/", ".next/", "docs/coverage/", "package-lock.json")
FAKE_EMAIL = re.compile(r"(\.\.\.@|\.example\b|@example\.|@test\.|@testing\.|@localhost|noreply@|no-reply@|@users\.noreply\.github\.com|@sentry\.|@2x\.|@\d)", re.I)

KEY_RULES = {
    "Groq key": r"\bgsk_[A-Za-z0-9]{20,}",
    "OpenAI-style key": r"\bsk-[A-Za-z0-9_\-]{20,}",
    "GitHub token": r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}",
    "Google API key": r"\bAIza[0-9A-Za-z_\-]{30,}",
    "Google OAuth secret": r"\bGOCSPX-[0-9A-Za-z_\-]{20,}",
    "Slack token": r"\bxox[abprs]-[0-9A-Za-z\-]{10,}",
    "AWS access key": r"\bAKIA[0-9A-Z]{16}\b",
    "Stripe key": r"\b[sr]k_(?:live|test)_[0-9A-Za-z]{16,}",
    "Supabase secret key": r"\bsb_secret_[A-Za-z0-9_\-]{16,}",
    "JWT": r"\beyJ[A-Za-z0-9_\-]{15,}\.eyJ[A-Za-z0-9_\-]{15,}\.[A-Za-z0-9_\-]{10,}",
    "private key block": r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |)PRIVATE KEY-----",
}
ASSIGN = re.compile(r"""(?ix)\b[A-Z0-9_]*(?:KEY|SECRET|TOKEN|PASSWORD|PASSWD|SALT)[A-Z0-9_]*\b\s*[:=]\s*["']([A-Za-z0-9+/_\-=.]{16,})["']""")
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+\b")


PLACEHOLDER = re.compile(r"(?i)abcdefg|abcd.*efgh|1234567|xxxx|your[_-]|dummy|offline|fake|example|changeme|placeholder|eyJzdWIiOiIxMjM0NTY3ODkw")
ENV_NAME = re.compile(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$")     # "CLOUDFLARE_API_TOKEN": the NAME of an environment variable (read with os.getenv elsewhere), not its value
STORAGE_KEY = re.compile(r"^[a-z][A-Za-z]{0,13}(?:[._-](?:[A-Za-z]{1,14}|v\d+))+$")          # 'nuevai.metrics.token', 'insights-viewer': names of browser storage slots (words, optionally a version like v1), not secrets


def mask(v: str) -> str:
    v = str(v)
    if "@" in v:
        local, _, dom = v.partition("@")
        return f"{local[:1]}***@{dom}"
    return v[:4] + "***" + v[-2:] if len(v) > 8 else "***"


def load_allow() -> tuple[set[str], list[str]]:
    emails, paths = set(), []
    if ALLOW_FILE.exists():
        for line in ALLOW_FILE.read_text().splitlines():
            line = line.split("#")[0].strip()
            if line.startswith("email:"):
                emails.add(line[6:].strip().lower())
            elif line.startswith("path:"):
                paths.append(line[5:].strip())
    for d in ("knowledge", "docs"):         # a contact address the school's own published facts already list is not a leak when code repeats it
        for f in (ROOT / d).glob("*.md"):
            emails |= {m.lower() for m in EMAIL.findall(f.read_text(encoding="utf-8", errors="ignore"))}
    return emails, paths


def is_test(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    return name.startswith("test_") or "/fixtures/" in rel or name.endswith((".test.mjs", ".test.ts"))


def scan_text(rel: str, text: str, allow_emails: set[str] = frozenset()) -> list[tuple[int, str, str]]:
    """-> [(line, rule, masked value)] for one file's text."""
    out = []
    ext = "." + rel.rsplit(".", 1)[-1].lower() if "." in rel.rsplit("/", 1)[-1] else ""
    for n, line in enumerate(text.splitlines(), 1):
        for name, rx in KEY_RULES.items():
            for m in re.finditer(rx, line):
                if not PLACEHOLDER.search(m.group(0)):
                    out.append((n, f"key: {name}", mask(m.group(0))))
        m = ASSIGN.search(line)
        if m and not PLACEHOLDER.search(m.group(1)) and not STORAGE_KEY.match(m.group(1)) and not ENV_NAME.match(m.group(1)) and not re.search(r"os\.(?:getenv|environ)|process\.env|\$\{?[A-Z_]+", line):
            out.append((n, "assign: secret-like name with a literal value", mask(m.group(1))))
        if ext in CODE_EXT and not is_test(rel):
            for m in EMAIL.finditer(line):
                a = m.group(0)
                if a.lower() in allow_emails or FAKE_EMAIL.search(a):
                    continue
                out.append((n, "email in code or config", mask(a)))
    return out


def tracked() -> list[str]:
    r = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True)
    return [f for f in r.stdout.split("\0") if f]


def main() -> int:
    if "--list" in sys.argv:
        print(__doc__)
    emails, paths = load_allow()
    findings = []
    for rel in tracked():
        if rel.startswith(SKIP_DIRS) or any(rel.startswith(p) for p in paths) or rel == "scripts/scan_secrets.py":
            continue
        p = ROOT / rel
        if not p.is_file():
            continue
        if p.suffix.lower() in DATA_EXT:
            findings.append((rel, 0, "data file tracked in git", p.suffix.lower()))
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        findings += [(rel, n, rule, val) for n, rule, val in scan_text(rel, text, emails)]
    for rel, n, rule, val in findings:
        print(f"FOUND  {rel}:{n}  {rule}  [{val}]")
    print(f"{len(findings)} finding(s)" if findings else "ok: no secrets or personal data found in tracked files")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
