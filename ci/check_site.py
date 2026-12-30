#!/usr/bin/env python3
"""Checks for the static reader site. Standard library plus `node --check`.

Fails when:
  * paid subscriber notes are written into a public page again;
  * an inline script has a syntax error;
  * a script looks up an element id that the page does not have;
  * an id is used twice in one page;
  * a local link, image or #anchor points at nothing;
  * the API base URL is not https;
  * a published prize record was changed, or does not follow the one before it;
  * any file in the repository looks like part of the private engine
    (reader code, Chart 43, model or database files, archives) or a secret.

Usage: python3 ci/check_site.py [site directory]
"""
import hashlib
import html.parser
import json
import os
import re
import subprocess
import sys
import tempfile

# Keys and text of the subscriber notes that used to ship inside index.html.
# Those notes now come only from the API after sign-in.
PAID_MARKERS = [
    "proFindings",
    "proOverview",
    "Subscriber interrogation notes for",
]

# The engine (reader, Chart 43, LockT/VGL1 models, VCT tables, databases) lives
# only in the private repos and on the server. This repository and its history
# are public, so none of it may ever be committed here.
ENGINE_MARKERS = [
    "vigor-chart43",          # Chart 43 data schema
    "Master Chart 43",
    "chart_register",
    "VR1_CHART",
    "VR1_RECOVERED",
    "VIGOR_COMPLETE_READER",
    "vigor_vct",              # reader / VCT translation tables
    "VIGOR_six_stage",
    "PRIVATE KEY-----",       # private keys
    '"private_key_id"',       # Google service-account key file
    "DATABASE_URL=",
]
# File types that never belong on a static site: code other than the page
# itself, models, databases and archives.
ENGINE_SUFFIXES = (
    ".py", ".dart", ".sql", ".sqlite", ".sqlite3", ".db", ".pkl", ".pickle",
    ".pt", ".pth", ".onnx", ".h5", ".npy", ".npz", ".tflite", ".joblib",
    ".zip", ".tar", ".gz", ".tgz", ".7z", ".pem", ".key", ".p12", ".env",
)
ENGINE_NAMES = re.compile(r"chart43|chart_43|lockt|vgl1|vigor_vct|vct_|atlas_crops|service.?account", re.I)
# The checks themselves are allowed to name the markers above.
ENGINE_ALLOWED = {os.path.join("ci", "check_site.py")}
TEXT_SUFFIXES = (".html", ".js", ".css", ".json", ".md", ".txt", ".yml", ".yaml", ".csv", ".xml", ".svg", "")

ID_LOOKUP = re.compile(
    r"""getElementById\(\s*["']([^"']+)["']\s*\)"""
    r"""|querySelector(?:All)?\(\s*["']#([A-Za-z][\w-]*)["']\s*\)"""
)
API_BASE = re.compile(r"""API_BASE(?:_URL)?\s*=\s*["']([^"']*)["']""")


class Page(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = []
        self.refs = []  # (attribute, value, line)
        self.scripts = []  # (start line, code)
        self._script = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.append((a["id"], self.getpos()[0]))
        for name in ("href", "src"):
            if a.get(name):
                self.refs.append((name, a[name], self.getpos()[0]))
        if tag == "script" and not a.get("src") and a.get("type", "text/javascript") in (
            "text/javascript", "module", "application/javascript"
        ):
            self._script = (self.getpos()[0], [])

    def handle_data(self, data):
        if self._script is not None:
            self._script[1].append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._script is not None:
            self.scripts.append((self._script[0], "".join(self._script[1])))
            self._script = None


def check_page(root, name, errors):
    path = os.path.join(root, name)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    page = Page()
    page.feed(text)
    page.close()

    for marker in PAID_MARKERS:
        if marker in text:
            line = text[: text.index(marker)].count("\n") + 1
            errors.append(f"{name}:{line}: paid subscriber content marker {marker!r} is in a public page")

    seen = {}
    for ident, line in page.ids:
        if ident in seen:
            errors.append(f"{name}:{line}: id {ident!r} is also used on line {seen[ident]}")
        seen.setdefault(ident, line)

    for attr, value, line in page.refs:
        if re.match(r"^(?:[a-z][a-z0-9+.-]*:|//)", value, re.I):
            continue  # external URL, mailto:, data:, javascript:
        target, _, anchor = value.partition("#")
        target = target.split("?")[0]
        if target:
            path = os.path.normpath(os.path.join(root, target))
            # GitHub Pages and Cloudflare serve page.html at /page, so an extensionless link counts if page.html exists
            if not os.path.exists(path) and not (not os.path.splitext(target)[1] and os.path.isfile(path + ".html")):
                errors.append(f"{name}:{line}: {attr}={value!r} points to a file that doesn't exist")
        elif anchor and anchor not in seen:
            errors.append(f"{name}:{line}: {attr}={value!r} points to an id that doesn't exist")

    for start, code in page.scripts:
        if not code.strip():
            continue
        for m in ID_LOOKUP.finditer(code):
            ident = m.group(1) or m.group(2)
            if ident not in seen:
                line = start + code[: m.start()].count("\n")
                errors.append(f"{name}:{line}: script looks up id {ident!r}, which the page doesn't have")
        for m in API_BASE.finditer(code):
            if not m.group(1).startswith("https://"):
                line = start + code[: m.start()].count("\n")
                errors.append(f"{name}:{line}: API base URL {m.group(1)!r} is not https")
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tmp:
            tmp.write(code)
        try:
            result = subprocess.run(["node", "--check", tmp.name], capture_output=True, text=True)
        finally:
            os.unlink(tmp.name)
        if result.returncode != 0:
            lines = result.stderr.strip().splitlines()
            where = re.search(r":(\d+)$", lines[0]) if lines else None
            line = start + int(where.group(1)) - 1 if where else start
            message = next((l.strip() for l in lines if "Error" in l), "see node --check output")
            errors.append(f"{name}:{line}: inline script has a syntax error: {message}")
    return len(page.scripts)


def check_engine_leaks(root, errors):
    """Fail on any file that looks like part of the private engine or a secret."""
    count = 0
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".git"]
        for fname in files:
            path = os.path.join(folder, fname)
            rel = os.path.relpath(path, root)
            count += 1
            if rel in ENGINE_ALLOWED:
                continue
            lower = fname.lower()
            if lower.endswith(ENGINE_SUFFIXES) or lower == ".env":
                errors.append(f"{rel}: this kind of file (code, model, database, archive or key) "
                              "must stay in a private repo, not this public one")
            if ENGINE_NAMES.search(rel):
                errors.append(f"{rel}: the file name looks like private engine material")
            if not lower.endswith(TEXT_SUFFIXES):
                continue
            try:
                with open(path, encoding="utf-8", errors="ignore") as f:
                    text = f.read()
            except OSError:
                continue
            for marker in ENGINE_MARKERS:
                if marker in text:
                    line = text[: text.index(marker)].count("\n") + 1
                    errors.append(f"{rel}:{line}: private engine or secret marker {marker!r} is in a public repo")
    return count


def check_prize_records(root, errors):
    """Each prize/YYYY-MM.json must match the SHA-256 shown on prize.html and name the one before it."""
    folder = os.path.join(root, "prize")
    if not os.path.isdir(folder):
        return
    with open(os.path.join(root, "prize.html"), encoding="utf-8") as f:
        page = f.read()
    previous = None
    for name in sorted(os.listdir(folder)):
        with open(os.path.join(folder, name), "rb") as f:
            data = f.read()
        digest = hashlib.sha256(data).hexdigest()
        if not re.search(re.escape(name) + r":\s*<code[^>]*>" + digest + "</code>", page):
            errors.append(f"prize/{name}: its SHA-256 ({digest}) is not the one shown on prize.html")
        if json.loads(data)["previous_record_sha256"] != previous:
            errors.append(f"prize/{name}: previous_record_sha256 is not the record before it")
        previous = digest


def main(argv):
    root = argv[1] if len(argv) > 1 else "."
    pages = sorted(n for n in os.listdir(root) if n.endswith(".html"))
    if "index.html" not in pages:
        print("index.html not found", file=sys.stderr)
        return 1
    errors = []
    for name in pages:
        scripts = check_page(root, name, errors)
        print(f"checked {name} ({scripts} inline script{'s' if scripts != 1 else ''})")
    print(f"checked {check_engine_leaks(root, errors)} files for private engine material")
    check_prize_records(root, errors)
    for e in errors:
        print(f"::error::{e}" if os.environ.get("GITHUB_ACTIONS") else f"error: {e}")
    if errors:
        print(f"{len(errors)} problem(s) found")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
