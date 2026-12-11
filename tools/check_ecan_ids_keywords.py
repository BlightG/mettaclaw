"""Offline check for Stage A: stable IDs and spaCy keyword atoms in &ecan.

Run from the project root: .venv/bin/python tools/check_ecan_ids_keywords.py

No API keys, network calls, embeddings, or Chroma database are used.
"""

import argparse
import os
from collections import Counter
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]

TEXT_A = "The old bicycle was parked outside."
TEXT_B = "The train station was renovated."
QUERY = "old bicycle near the train station"
QUESTION = "Where was the old bicycle near the train station?"
SESSION = "s1"
TURN_A = 1
TURN_B = 2
TURN_Q = 3
TIME_A = "2026-01-01 00:00:00"
TIME_B = "2026-01-01 00:01:00"
TIME_Q = "2026-01-01 00:02:00"


def build_fixture(app, petta, sandbox):
    memory = sandbox / "repos/mettaclaw/memory"
    memory.mkdir(parents=True)
    (memory / "persistent.metta").write_text("")
    (memory / "history.metta").write_text("")

    setup = f'''!(import! &self {app}/src/helper.py)
!(import! &self {petta}/lib/lib_combinatorics.metta)
!(import! &self {app}/src/utils.metta)
!(import! &self {app}/src/ecan_keywords.py)
!(import! &self {app}/src/ecan_space.metta)
!(import! &self {app}/src/memory.metta)
!(initMemory)
'''

    checks = f'''
!(println! (ID_A (stableRequestId "{SESSION}" {TURN_A} "{TIME_A}" "{TEXT_A}")))
!(println! (ID_A_AGAIN (stableRequestId "{SESSION}" {TURN_A} "{TIME_A}" "{TEXT_A}")))
!(println! (ID_B (stableRequestId "{SESSION}" {TURN_B} "{TIME_B}" "{TEXT_B}")))
!(println! (KW_A (keywordsForQuery "{QUERY}")))
!(println! (KW_A_AGAIN (keywordsForQuery "{QUERY}")))
!(println! (KW_EMPTY (keywordsForQuery "the and is")))
!(println! (REC_A (recordRequest "{SESSION}" {TURN_A} "{TIME_A}" "{TEXT_A}")))
!(println! (REC_B (recordRequest "{SESSION}" {TURN_B} "{TIME_B}" "{TEXT_B}")))
!(println! (Q_ID (stableRequestId "{SESSION}" {TURN_Q} "{TIME_Q}" "{QUESTION}")))
!(println! (Q_KW (keywordsForQuery "{QUESTION}")))
!(println! (Q_REC (recordRequest "{SESSION}" {TURN_Q} "{TIME_Q}" "{QUESTION}")))
!(let $kws (keywordsForQuery "{QUERY}")
   (let $kw (car-atom $kws)
      (progn
        (println! (MATCH (collapse (match &ecan (request_kw $r $kw) $r))))
        (println! (Q_MATCH (collapse (match &ecan (request_kw $r $kw) $r)))))))
!(let $kws (keywordsForQuery "{QUERY}")
   (let $rest (cdr-atom $kws)
     (let $kw (car-atom $rest)
       (progn
         (println! (MATCH2 (collapse (match &ecan (request_kw $r $kw) $r))))
         (println! (Q_MATCH2 (collapse (match &ecan (request_kw $r $kw) $r))))))))
!(println! (ATOMS_BEFORE (ecanSpaceAtoms)))
!(println! (REQ_ATOMS_BEFORE (requestSpaceAtoms)))
!(println! (REC_A_AGAIN (recordRequest "{SESSION}" {TURN_A} "{TIME_A}" "{TEXT_A}")))
!(println! (ATOMS_AFTER (ecanSpaceAtoms)))
!(println! (REQ_ATOMS_AFTER (requestSpaceAtoms)))
'''
    return setup + checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Save full PeTTa output for diagnosis")
    args = parser.parse_args()

    petta = Path(os.environ.get("PETTA_HOME", str(ROOT.parent / "PeTTa")))
    entry = petta / "src/main.pl"
    app = ROOT / "repos/mettaclaw"
    if not entry.exists() or not shutil.which("swipl"):
        sys.exit("Install PeTTa/SWI-Prolog or set PETTA_HOME to your PeTTa directory.")
    if not (app / "src/ecan_space.metta").exists():
        sys.exit("Run the normal setup first so repos/mettaclaw contains the ECAN files.")

    with tempfile.TemporaryDirectory(prefix="mettaclaw-ecan-check-") as temp:
        sandbox = Path(temp)
        fixture = sandbox / "check.metta"
        fixture.write_text(build_fixture(app, petta, sandbox))

        env = os.environ.copy()
        env["VIRTUAL_ENV"] = sys.prefix
        for key in tuple(env):
            if key.endswith(("API_KEY", "BOT_TOKEN")):
                del env[key]

        result = subprocess.run(
            ["swipl", "-q", "-s", str(entry), "--", str(fixture), "-s"],
            cwd=sandbox,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        stdout = result.stdout
        if args.output:
            args.output.write_text(stdout + "\nSTDERR:\n" + result.stderr)
        if result.returncode:
            sys.stderr.write(stdout)
            sys.stderr.write(result.stderr)
            sys.exit(result.returncode)

    def one(name):
        found = [line for line in stdout.splitlines() if line.startswith(f"({name} ")]
        if not found:
            sys.exit(f"FAIL: missing {name} diagnostic")
        return found[0][len(name) + 2 : -1]

    def ids(name):
        return re.findall(r"(?:req|kw)_[0-9a-f]+", one(name))

    def atoms(name):
        rows = [line[len(name) + 2 : -1] for line in stdout.splitlines()
                if line.startswith(f"({name} ")]
        return Counter(rows)

    id_a = one("ID_A")
    id_a_again = one("ID_A_AGAIN")
    id_b = one("ID_B")
    kw_a = one("KW_A")
    kw_a_again = one("KW_A_AGAIN")
    kw_empty = one("KW_EMPTY")
    rec_a = one("REC_A")
    rec_b = one("REC_B")
    q_id = one("Q_ID")
    q_kw = one("Q_KW")
    rec_q = one("Q_REC")
    rec_a_again = one("REC_A_AGAIN")
    match_ids = ids("MATCH")
    q_match_ids = ids("Q_MATCH")
    match2_ids = ids("MATCH2")
    q_match2_ids = ids("Q_MATCH2")

    failures = []
    if id_a != id_a_again:
        failures.append("stableRequestId changed for identical input")
    if id_a == id_b:
        failures.append("different turns produced the same request ID")
    if not id_a.startswith("req_") or not id_b.startswith("req_"):
        failures.append("request IDs are missing the req_ prefix")
    if kw_a != kw_a_again or kw_a == "()":
        failures.append("keyword extraction is not deterministic or returned no keywords")
    if '"old bicycle"' not in kw_a or '"train station"' not in kw_a:
        failures.append("expected both keywords as quoted string atoms")
    if "kw_" in kw_a:
        failures.append("keywordsForQuery still returned concept IDs")
    if kw_empty != "()":
        failures.append("stopword-only query should return no keywords")
    if rec_a != id_a or rec_b != id_b or rec_a_again != id_a:
        failures.append("recordRequest did not return the stable request ID")
    if q_id != rec_q or q_id in (id_a, id_b):
        failures.append("question request ID was not stable and distinct")
    if '"old bicycle"' not in q_kw or '"train station"' not in q_kw:
        failures.append("question did not produce both quoted keywords")
    if rec_a not in match_ids or rec_q not in match_ids or rec_b in match_ids:
        failures.append("first-keyword lookup did not find request A and the question only")
    if rec_a not in q_match_ids or rec_q not in q_match_ids or rec_b in q_match_ids:
        failures.append("question lookup did not find the question and request A only")
    if rec_b not in match2_ids or rec_q not in match2_ids or rec_a in match2_ids:
        failures.append("second-keyword lookup did not find request B and the question only")
    if rec_b not in q_match2_ids or rec_q not in q_match2_ids or rec_a in q_match2_ids:
        failures.append("question lookup did not find the question and request B only")
    before = atoms("ATOMS_BEFORE")
    req_before = atoms("REQ_ATOMS_BEFORE")
    if before != atoms("ATOMS_AFTER") or req_before != atoms("REQ_ATOMS_AFTER"):
        failures.append("re-recording the same turn duplicated atoms")
    if req_before.get(
        f'(Request {id_a} {TURN_A} "{TIME_A}" "{SESSION}" "{TEXT_A}")', 0
    ) != 1:
        failures.append("request text was not stored as a single quoted string atom")
    if req_before.get(
        f'(Request {rec_q} {TURN_Q} "{TIME_Q}" "{SESSION}" "{QUESTION}")', 0
    ) != 1:
        failures.append("question text was not stored as a single quoted string atom")
    expected_request_atoms = {
        f'(Request {id_a} {TURN_A} "{TIME_A}" "{SESSION}" "{TEXT_A}")',
        f'(Request {id_b} {TURN_B} "{TIME_B}" "{SESSION}" "{TEXT_B}")',
        f'(Request {rec_q} {TURN_Q} "{TIME_Q}" "{SESSION}" "{QUESTION}")',
    }
    if not expected_request_atoms <= set(req_before):
        failures.append("Request atoms are missing from &requests")
    if any(atom.startswith("(Request ") for atom in before):
        failures.append("Request atoms leaked into &ecan")
    expected_kw_atoms = {
        f'(request_kw {id_a} "old bicycle")',
        f'(request_kw {id_b} "train station")',
        f'(request_kw {rec_q} "old bicycle")',
        f'(request_kw {rec_q} "train station")',
    }
    if not expected_kw_atoms <= set(before):
        failures.append("request_kw atoms do not use request IDs and quoted keywords")
    if any(atom.startswith(("(Keyword ", "(Mentions ")) for atom in before):
        failures.append("old Keyword or Mentions atoms still present in &ecan")
    if "(string-safe " in stdout or "(quoted-string " in stdout:
        failures.append("unevaluated string helper expression was stored in &ecan")

    if failures:
        sys.exit("FAIL: " + "; ".join(failures))

    print("PASS: stable IDs, spaCy extraction, and &ecan keyword lookup verified.")
    print(f"  request A: {id_a}")
    print(f"  keywords:  {kw_a}")
    print(f"  question:  {rec_q}")
    print(f"  q matches: {q_match_ids}")
    print(f"  q matches 2: {q_match2_ids}")


if __name__ == "__main__":
    main()
