"""Trace memory storage/retrieval through PeTTa without a language model or API.

Run from the project root: .venv/bin/python tools/check_memory_path.py [--full]
Fixed embeddings test data flow only, not semantic retrieval quality.
"""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
FACT = "Birhane's test robot is named Copper Finch."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true",
                        help="Load normal agent imports and initialization with offline API/channel doubles")
    parser.add_argument("--turns", action="store_true",
                        help="Also replay command failures and conversation turns (implies --full)")
    parser.add_argument("--output", type=Path, help="Save full PeTTa output for diagnosis")
    args = parser.parse_args()
    args.full = args.full or args.turns
    petta = Path(os.environ.get("PETTA_HOME", str(ROOT.parent / "PeTTa")))
    entry = petta / "src/main.pl"
    if not entry.exists() or not shutil.which("swipl"):
        sys.exit("Install PeTTa/SWI-Prolog or set PETTA_HOME to your PeTTa directory.")
    app = ROOT / "repos/mettaclaw"
    chroma = ROOT / "repos/petta_lib_chromadb/lib_chromadb.py"
    if not app.exists() or not chroma.exists():
        sys.exit("Run the normal setup first so repos/mettaclaw and petta_lib_chromadb exist.")

    with tempfile.TemporaryDirectory(prefix="mettaclaw-memory-check-") as temp:
        sandbox = Path(temp)
        if args.full:
            shutil.copytree(app, sandbox / "repos/mettaclaw",
                            ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", ".env", "memory", "chroma_db"))
            shutil.copytree(chroma.parent, sandbox / "repos/petta_lib_chromadb",
                            ignore=shutil.ignore_patterns(".git", "__pycache__", ".env", "chroma_db"))
        memory = sandbox / "repos/mettaclaw/memory"
        memory.mkdir(parents=True)
        (memory / "persistent.metta").write_text("")
        (memory / "history.metta").write_text("")
        if args.full:
            shutil.copyfile(app / "memory/prompt.txt", memory / "prompt.txt")
            shutil.copyfile(ROOT / "tools/memory_probe.py", sandbox / "memory_probe.py")
            setup = f'''!(import! &self {sandbox}/memory_probe.py)
!(import! &self (library lib_import))
!(git-import! "https://github.com/patham9/mettaclaw.git")
!(import! &self (library mettaclaw lib_mettaclaw))
!(py-call (memory_probe.install_channels))
!(initLoop)
!(initMemory)
!(initChannels)
'''
        else:
            (sandbox / "memory_probe.py").write_text(
                "def embedding(text):\n    return [1.0, 0.0, 0.0]\n"
            )
            setup = f'''!(import! &self {sandbox}/memory_probe.py)
!(import! &self {app}/src/helper.py)
!(import! &self {chroma})
!(import! &self {petta}/lib/lib_combinatorics.metta)
!(import! &self {app}/src/utils.metta)
!(import! &self {app}/src/ecan_keywords.py)
!(import! &self {app}/src/ecan_space.metta)
(= (useGPTEmbedding $text) (py-call (memory_probe.embedding $text)))
!(import! &self {app}/src/memory.metta)
!(import! &self {app}/src/loop.metta)
!(initMemory)
'''
        fixture = sandbox / "check.metta"
        checks = f'''
!(println! (EMPTY_DIRECT (py-call (lib_chromadb.query_with_ids_and_dists (py-call (memory_probe.embedding "robot")) 1))))
!(println! (EMPTY_METTA (query "robot")))
!(let $command (sread "(query \\"robot\\")") (println! (EMPTY_EXECUTOR (execute-command $command))))
!(println! (STORE (remember "{FACT}")))
!(println! (DIRECT (py-call (lib_chromadb.query_with_ids_and_dists (py-call (memory_probe.embedding "robot")) 1))))
!(println! (METTA (query "robot")))
!(let $command (sread "(query \\"robot\\")") (println! (EXECUTOR (execute-command $command))))
'''
        if args.full:
            checks += '''!(let* (($response (py-call (helper.balance_parentheses "query robot")))
         ($sexpr (sread $response))
         ($_ (change-state! &error ()))
         ($results (RESULTS: (collapse (let $s (superpose $sexpr)
             (COMMAND_RETURN: ($s (HandleError COMMAND_FAILED $s (execute-command $s)))))))))
    (progn (println! (PIPELINE $results))
           (change-state! &lastresults (string-safe (repr $results)))
           (println! (NEXT_CONTEXT (getContext)))))
!(println! (EMBEDDING_CALLS (py-call (getattr (py-call (builtins.__import__ "memory_probe")) "embedding_calls"))))
!(println! (CHANNEL_STARTS (py-call (getattr (py-call (builtins.__import__ "memory_probe")) "channel_starts"))))
'''
        if args.turns:
            checks += (ROOT / "tools/agent_turn_checks.metta").read_text()
        fixture.write_text(setup + checks)
        env = os.environ.copy()
        env["VIRTUAL_ENV"] = sys.prefix
        env["ANONYMIZED_TELEMETRY"] = "False"
        if args.full:
            # Avoid allowing real credentials into the diagnostic subprocess.
            for key in tuple(env):
                if key.endswith(("API_KEY", "BOT_TOKEN")):
                    del env[key]
        print(("Full agent imports and initialization; " if args.full else "") +
              "isolated database; fixed embeddings; no model/API calls.", flush=True)
        result = subprocess.run(
            ["swipl", "-q", "-s", str(entry), "--", str(fixture), "-s"],
            cwd=sandbox, env=env, capture_output=True, text=True, timeout=60,
        )
        stages = {}
        turn_stages = {}
        if args.output:
            args.output.write_text(result.stdout + "\nSTDERR:\n" + result.stderr)
        for line in result.stdout.splitlines():
            if line.startswith("(TURN_") and not line.startswith("(TURN_FAILED "):
                print(line)
                turn_stages[line.split()[0].lstrip("(")] = line
            if line.startswith(("(EMPTY_", "(STORE ", "(DIRECT ", "(METTA ", "(EXECUTOR ",
                                "(PIPELINE ", "(NEXT_CONTEXT ", "(EMBEDDING_CALLS ", "(CHANNEL_STARTS ")):
                name = line.split()[0].lstrip("(")
                if name not in stages or stages[name] != line:
                    print(line if not line.startswith("(NEXT_CONTEXT ") else
                          "(NEXT_CONTEXT " + ("contains stored fact" if "Copper Finch" in line else "MISSING stored fact") + ")")
                stages[name] = line
        if result.returncode:
            print(result.stderr, file=sys.stderr)
            sys.exit(result.returncode)
        if len(stages) != (11 if args.full else 7):
            print(result.stdout, file=sys.stderr)
            print(result.stderr, file=sys.stderr)
            sys.exit("FAIL: one or more diagnostic stages did not return a result.")
        failed = [stage for stage in ("DIRECT", "METTA", "EXECUTOR")
                  if "Copper Finch" not in stages[stage]]
        if args.full:
            failed.extend(stage for stage in ("PIPELINE", "NEXT_CONTEXT")
                          if "Copper Finch" not in stages[stage])
            if stages["CHANNEL_STARTS"] != "(CHANNEL_STARTS 1)":
                failed.append("CHANNEL_STARTS (expected one offline channel initialization)")
            count = stages["EMBEDDING_CALLS"].split()[-1].rstrip(")")
            if not count.isdigit() or int(count) < 3:
                failed.append("EMBEDDING_CALLS (normal embedding path was not exercised)")
        if stages["EMPTY_DIRECT"] != "(EMPTY_DIRECT ())":
            failed.append("EMPTY_DIRECT (expected an empty result)")
        if stages["EMPTY_METTA"] != "(EMPTY_METTA ())":
            failed.append("EMPTY_METTA (expected an empty result)")
        if stages["EMPTY_EXECUTOR"] != "(EMPTY_EXECUTOR [])":
            failed.append("EMPTY_EXECUTOR (expected an empty result)")
        if args.turns:
            expected = {
                "TURN_RETRY": "1", "TURN_PENDING_AFTER_QUERY": "true",
                "TURN_PENDING_AFTER_SEND": "false", "TURN_BUDGET_AFTER_SEND": "0",
                "TURN_MESSAGES": "1", "TURN_MESSAGES_BEFORE_RETRY": "0",
                "TURN_FALLBACK_MESSAGES": "1", "TURN_FALLBACK_BUDGET": "0",
                "TURN_FALLBACK_PENDING": "false", "TURN_NEW_RETRY_BUDGET": "0",
                "TURN_EMPTY_PENDING": "true", "TURN_EMPTY_RETRY": "1",
                "TURN_EMPTY_FALLBACK_MESSAGES": "1", "TURN_EMPTY_FINAL_BUDGET": "0",
                "TURN_IDLE_MESSAGES": "0", "TURN_IDLE_BUDGET": "0",
                "TURN_PARSE_RETRY": "1", "TURN_EMPTY_MEMORY_PENDING": "true",
                "TURN_EMPTY_MEMORY_MESSAGES": "1", "TURN_EMPTY_MEMORY_BUDGET": "0",
                "TURN_AUTONOMOUS_BUDGET": "3",
            }
            for name, value in expected.items():
                if turn_stages.get(name) != f"({name} {value})":
                    failed.append(name)
            for name, content in {
                "TURN_ERROR": "Unsupported command: _send",
                "TURN_PENDING": "What is in your memory?",
                "TURN_INPUT": "Unanswered user question:",
                "TURN_QUERY_RESULT": "Copper Finch",
                "TURN_INVALID_REPLY": "Invalid reply:",
                "TURN_PARSE_ERROR": "syntax_error",
                "TURN_EMPTY_MEMORY": "[]",
            }.items():
                if content not in turn_stages.get(name, ""):
                    failed.append(name)
        if failed:
            sys.exit("FAIL: checks failed: " + ", ".join(failed))
        print("PASS: empty and populated memory results reached the command executor" +
              (" and next request context." if args.full else "."))


if __name__ == "__main__":
    main()
