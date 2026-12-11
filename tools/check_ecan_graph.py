"""Check Stage B memory links against a real, isolated Chroma database.

Run from the project root: .venv/bin/python tools/check_ecan_graph.py

Uses fixed embeddings and a temporary chroma_db, so it makes no model or
network calls. Verifies that remember-with-id returns the Chroma UUID,
remember still returns REMEMBER-SUCCESS, and recordRequestWithMemory attaches
a MemoryRef pointing at the stored Chroma row.
"""

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid


ROOT = Path(__file__).resolve().parents[1]
FACT = "The old bicycle was parked outside."
SECOND = "A second memory about the train station."


def parse_tag(stdout, tag):
    """Return the last value printed for (TAG ...), including nested parens."""
    pattern = re.compile(r"^\(%s " % re.escape(tag), re.MULTILINE)
    value = None
    for match in pattern.finditer(stdout):
        start = match.start() + len(tag) + 2
        depth = 1
        in_string = False
        escaped = False
        i = start
        while i < len(stdout):
            ch = stdout[i]
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
            elif ch == '"':
                in_string = True
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        value = stdout[start:i]
    return value


def main():
    petta = Path(os.environ.get("PETTA_HOME", str(ROOT.parent / "PeTTa")))
    entry = petta / "src/main.pl"
    if not entry.exists() or not shutil.which("swipl"):
        sys.exit("Install PeTTa/SWI-Prolog or set PETTA_HOME to your PeTTa directory.")
    app = ROOT / "repos/mettaclaw"
    chroma = ROOT / "repos/petta_lib_chromadb/lib_chromadb.py"
    if not app.exists() or not chroma.exists():
        sys.exit("Run the normal setup first so repos/mettaclaw and petta_lib_chromadb exist.")

    with tempfile.TemporaryDirectory(prefix="mettaclaw-ecan-graph-") as temp:
        sandbox = Path(temp)
        memory = sandbox / "repos/mettaclaw/memory"
        memory.mkdir(parents=True)
        (memory / "persistent.metta").write_text("")
        (memory / "history.metta").write_text("")
        (sandbox / "memory_probe.py").write_text(
            "def embedding(text):\n    return [1.0, 0.0, 0.0]\n"
        )

        fixture = sandbox / "check.metta"
        fixture.write_text(f'''!(import! &self {sandbox}/memory_probe.py)
!(import! &self {app}/src/helper.py)
!(import! &self {chroma})
!(import! &self {petta}/lib/lib_combinatorics.metta)
!(import! &self {app}/src/utils.metta)
!(import! &self {app}/src/ecan_keywords.py)
!(import! &self {app}/src/ecan_space.metta)
(= (useGPTEmbedding $text) (py-call (memory_probe.embedding $text)))
!(import! &self {app}/src/memory.metta)
!(initMemory)

!(let* (($memId (remember-with-id "{FACT}"))
        ($reqId
           (recordRequestWithMemory
              "s1" 1 "2026-01-01 00:00:00" "{FACT}" $memId))
        ($refs (collapse (match &requests (MemoryRef $r $m) ($r $m))))
        ($back (py-call (lib_chromadb.query_by_id $memId)))
        ($rememberResult (remember "{SECOND}")))
   (progn
     (println! (STORE_ID $memId))
     (println! (REQ_ID $reqId))
     (println! (REFS $refs))
     (println! (BACK $back))
     (println! (REMEMBER_RESULT $rememberResult))))
''')

        env = os.environ.copy()
        env["VIRTUAL_ENV"] = sys.prefix
        env["ANONYMIZED_TELEMETRY"] = "False"
        print("Isolated Chroma database; fixed embeddings; no model/API calls.", flush=True)
        result = subprocess.run(
            ["swipl", "-q", "-s", str(entry), "--", str(fixture), "-s"],
            cwd=sandbox, env=env, capture_output=True, text=True, timeout=60,
        )
        stdout = result.stdout
        if result.returncode:
            print(stdout, file=sys.stderr)
            print(result.stderr, file=sys.stderr)
            sys.exit(result.returncode)

        failures = []
        store_id = parse_tag(stdout, "STORE_ID")
        req_id = parse_tag(stdout, "REQ_ID")
        refs = parse_tag(stdout, "REFS")
        back = parse_tag(stdout, "BACK")
        remember_result = parse_tag(stdout, "REMEMBER_RESULT")

        try:
            uuid.UUID(store_id or "")
        except (ValueError, TypeError, AttributeError):
            failures.append("STORE_ID is not a Chroma UUID")
        if not req_id or not req_id.startswith("req_"):
            failures.append("REQ_ID is missing or not a stable request id")
        if store_id not in (refs or ""):
            failures.append("REFS does not contain the stored memory id")
        if req_id not in (refs or ""):
            failures.append("REFS does not contain the request id")
        if FACT not in (back or ""):
            failures.append("BACK did not return the stored Chroma content")
        if store_id not in (back or ""):
            failures.append("BACK did not return the stored Chroma id")
        if remember_result != "REMEMBER-SUCCESS":
            failures.append("REMEMBER_RESULT was not REMEMBER-SUCCESS")

        if failures:
            print(stdout, file=sys.stderr)
            sys.exit("FAIL: " + ", ".join(failures))
        print(f"(STORE_ID {store_id})")
        print(f"(REQ_ID {req_id})")
        print(f"(REFS {refs})")
        print(f"(BACK {back})")
        print(f"(REMEMBER_RESULT {remember_result})")
        print("PASS: Chroma UUID, MemoryRef attachment, and remember wrapper verified.")


if __name__ == "__main__":
    main()
