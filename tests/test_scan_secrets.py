"""scripts/scan_secrets.py: what it catches (real-shaped keys, secret-named literals, personal emails in code, data files), what it leaves alone
(placeholders, env lookups, storage-key names, published contacts, tests), that findings never print a full value, and that this repository is clean."""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
import os, sys
import testkit

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import scan_secrets as S

T = testkit.Checker("secret scan")
scan = lambda rel, text, allow=frozenset(): S.scan_text(rel, text, set(allow))
rules = lambda f: [r for _, r, _ in f]
REAL_GROQ = "gsk_" + "Q7mZ3vK9xT2bL5nR8cW1yD4h"        # built from parts: this file must not itself look like a leaked key

T.check("a Groq-shaped key is found", any("Groq" in r for r in rules(scan("a.py", f'k = "{REAL_GROQ}"'))))
T.check("a GitHub token and a private key block are found", len(scan("a.py", "t=ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4")) >= 1 and len(scan("a.txt", "-----BEGIN " + "PRIVATE KEY-----")) == 1)
T.check("a secret-named variable with a long literal is found", any("assign" in r for r in rules(scan("a.py", 'PROXY_' + 'KEY = "k7Hs9dLq' + '2Wm4Zx8Vb1Nc"'))))
T.check("the same name read from the environment is fine", not scan("a.py", 'PROXY_KEY = os.getenv("PROXY_KEY", "")') and not scan("a.ts", "const k = process.env.PROXY_KEY"))
T.check("placeholders and the jwt.io sample are ignored", not scan("t.py", 'x = "gsk_abcdefghijklmnop1234567890"; GROQ_API_KEY = "ci-offline-dummy"') and not scan("t.py", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkw.abcdefghijklmn"))
T.check("the name of an environment variable is not a secret, a mixed-case literal still is", not scan("a.py", 'p = dict(key_env="CLOUDFLARE_API_TOKEN")') and any("assign" in r for r in rules(scan("a.py", 'API_KEY = "Sk7Hs9dLq2Wm4Zx8"'))))
T.check("a browser storage key name is not a secret", not scan("a.tsx", "const TOKEN_KEY = 'nuevai.metrics.token';"))
T.check("a personal email in code is found; in a test, a doc or a fake domain it is not",
        len(scan("pipeline/x.py", 'UA = "bot (contact jane.doe@gmail.com)"')) == 1 and not scan("test_x.py", 'a = "jane.doe@gmail.com"') and not scan("README.md", "write jane.doe@gmail.com")
        and not scan("pipeline/x.py", 'a = "someone@example.com"') and not scan("pipeline/x.py", 'a = "attacker@evil.example"'))
T.check("an allowlisted address passes", not scan("pipeline/x.py", 'a = "box@school.org"', {"box@school.org"}))
T.check("a findings never carry the full value", all("Q7mZ3vK9xT2bL5nR8cW1yD4h" not in v for _, _, v in scan("a.py", f'k = "{REAL_GROQ}"')) and S.mask("jane.doe@gmail.com") == "j***@gmail.com")
T.check("data files are recognised by extension", ".xlsx" in S.DATA_EXT and ".csv" in S.DATA_EXT and ".docx" in S.DATA_EXT)
T.check("the allowlist explains every entry", all("#" in l for l in open(S.ALLOW_FILE).read().splitlines() if l.strip() and not l.startswith("#")))
T.check("this repository is clean", S.main() == 0)
T.done()
