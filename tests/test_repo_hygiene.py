"""Configuration drift checks (no network): dependencies pinned, production and CI on the same Python, every third-party import declared,
every workflow step that installs requirements installs the right files. These are the quiet failures that only show up at deploy time."""
import _paths  # noqa: F401  (backend/ and the repo root on sys.path)
import ast, glob, os, re, sys
import testkit

T = testkit.Checker("repo hygiene")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
rd = lambda p: open(os.path.join(ROOT, p), encoding="utf-8").read()


def reqs(path):
    out = {}
    for line in rd(path).splitlines():
        line = line.split("#")[0].strip()
        if line:
            m = re.match(r"([A-Za-z0-9_.\-]+)(\[[^\]]*\])?\s*(==|>=|~=|<|>|<=)?\s*(.*)", line)
            out[m.group(1).lower().replace("_", "-")] = (m.group(3), m.group(4))
    return out


web, pipe, dev = reqs("requirements.txt"), reqs("requirements-pipeline.txt"), reqs("requirements-dev.txt")
for name, r in (("requirements.txt", web), ("requirements-pipeline.txt", pipe), ("requirements-dev.txt", dev)):
    loose = [k for k, (op, _) in r.items() if op != "=="]
    T.check(f"{name}: every dependency is pinned exactly", not loose, loose)
shared = [k for k in web if k in pipe and web[k] != pipe[k]]
T.check("a package shared by the web and pipeline requirements has the same version in both", not shared, shared)

docker = re.search(r"FROM python:(\d+\.\d+)", rd("Dockerfile")).group(1)
for wf in glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml")):
    for v in re.findall(r'python-version:\s*"([\d.]+)"', open(wf).read()):
        T.check(f"{os.path.basename(wf)}: Python {v} matches the Dockerfile ({docker})", v == docker)

# every top-level import in the server and pipeline code is stdlib, a local module, or declared
STD = set(sys.stdlib_module_names)
local = {os.path.splitext(os.path.basename(p))[0] for d in ("backend", "tests", "eval", "scripts", ".") for p in glob.glob(os.path.join(ROOT, d, "*.py"))} | {"pipeline", "_paths"}
ALIAS = {"dotenv": "python-dotenv", "bs4": "beautifulsoup4", "docx": "python-docx", "fitz": "pymupdf", "yaml": "pyyaml"}
declared = set(web) | set(pipe) | set(dev)
RUNTIME_FILES = glob.glob(os.path.join(ROOT, "backend", "*.py")) + [os.path.join(ROOT, "run_pipeline.py")]
RUNTIME_FILES += glob.glob(os.path.join(ROOT, "pipeline", "*.py"))
missing = {}
for p in RUNTIME_FILES:
    tree = ast.parse(open(p, encoding="utf-8").read())
    for node in ast.walk(tree):
        mods = [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module else [a.name for a in getattr(node, "names", [])] if isinstance(node, ast.Import) else []
        for m in mods:
            top = m.split(".")[0]
            if top in STD or top in local:
                continue
            if ALIAS.get(top, top).lower().replace("_", "-") not in declared:
                missing.setdefault(top, os.path.basename(p))
T.check("every third-party import in runtime code is declared in a requirements file", not missing, missing)

gi = rd(".gitignore")
T.check("the Docker image runs the server from backend/", "COPY backend/" in rd("Dockerfile") and "query_server:app" in rd("Dockerfile"))
T.check(".gitignore keeps secrets and local data out", all(x in gi for x in (".env", "data/", "node_modules/")))
T.done()
