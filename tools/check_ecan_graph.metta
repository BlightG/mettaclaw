; Clear Stage B check for MemoryRef atoms and shared-keyword Assoc links.
;
; Run with: ./tools/run_ecan_check.sh
;
; This checker is offline. It uses the real spaCy keyword extractor and the
; in-memory ECAN spaces, but no embeddings, Chroma database, LLM, or network.

!(import! &self ../repos/mettaclaw/src/helper.py)
!(import! &self ../../PeTTa/lib/lib_combinatorics.metta)
!(import! &self ../repos/mettaclaw/src/utils.metta)
!(import! &self ../repos/mettaclaw/src/ecan_keywords.py)
!(import! &self ../repos/mettaclaw/src/ecan_space.metta)
!(import! &self ../repos/mettaclaw/src/memory.metta)
!(initMemory)

; ---------------------------------------------------------------------------
; 1. Record a small conversation and build the provisional request graph.
; ---------------------------------------------------------------------------

!(let* (($idA
            (recordRequest
               "s1" 1 "2026-01-01 00:00:00"
               "The old bicycle was parked outside."))
         ($idB
            (recordRequest
               "s1" 2 "2026-01-01 00:01:00"
               "The train station was renovated."))
         ($idQ
            (recordRequest
               "s1" 3 "2026-01-01 00:02:00"
               "Where was the old bicycle near the train station?"))
         ($idC
            (recordRequest
               "s1" 4 "2026-01-01 00:03:00"
               "The weather is sunny today."))
         ($requestAtoms (collapse (requestSpaceAtoms)))
         ($ecanAtoms (collapse (ecanSpaceAtoms))))
   (progn
      ; Stable IDs are still returned by recordRequest.
      (test
         $idA
         (stableRequestId
            "s1" 1 "2026-01-01 00:00:00"
            "The old bicycle was parked outside."))
      (test
         $idB
         (stableRequestId
            "s1" 2 "2026-01-01 00:01:00"
            "The train station was renovated."))
      (test
         $idQ
         (stableRequestId
            "s1" 3 "2026-01-01 00:02:00"
            "Where was the old bicycle near the train station?"))

      ; Request records and their extracted keywords still exist.
      (test
         (is-member
            (Request
               $idA 1 "2026-01-01 00:00:00" "s1"
               "The old bicycle was parked outside.")
            $requestAtoms)
         true)
      (test
         (is-member (request_kw $idA "old bicycle") $ecanAtoms)
         true)
      (test
         (is-member (request_kw $idB "train station") $ecanAtoms)
         true)
      (test
         (is-member (request_kw $idQ "old bicycle") $ecanAtoms)
         true)
      (test
         (is-member (request_kw $idQ "train station") $ecanAtoms)
         true)

      ; The current question links to both earlier related requests.
      (test
         (is-member (Assoc $idQ $idA (STV 0.5 0.1)) $requestAtoms)
         true)
      (test
         (is-member (Assoc $idQ $idB (STV 0.5 0.1)) $requestAtoms)
         true)

      ; Links are directed: older requests do not link forward to the question.
      (test
         (collapse (match &requests (Assoc $idA $idQ $tv) True))
         ())
      (test
         (collapse (match &requests (Assoc $idB $idQ $tv) True))
         ())

      ; No reciprocal edge was created for either pair.
      (test
         (collapse (match &requests (Assoc $idQ $idA $tv) True))
         (True))
      (test
         (collapse (match &requests (Assoc $idQ $idB $tv) True))
         (True))

      ; Requests A and B share no keyword, so they are not linked.
      (test
         (collapse (match &requests (Assoc $idA $idB $tv) True))
         ())
      (test
         (collapse (match &requests (Assoc $idB $idA $tv) True))
         ())

      ; The unrelated request has no incoming or outgoing links.
      (test
         (collapse (match &requests (Assoc $idC $anyOther $tv) True))
         ())
      (test
         (collapse (match &requests (Assoc $anyOther $idC $tv) True))
         ())

      ; The keyword space remains keyword-only.
      (test
         (collapse (match &ecan (Request $a $b $c $d $e) True))
         ())
      (test
         (collapse (match &ecan (MemoryRef $a $b) True))
         ())
      (test
         (collapse (match &ecan (Assoc $a $b $c) True))
         ())
      (test
         (collapse (match &ecan (Keyword $k $v) True))
         ())
      (test
         (collapse (match &ecan (Mentions $r $k) True))
         ())

      ; ----------------------------------------------------------------------
      ; 2. Re-ingesting the same request must not change any atoms.
      ; ----------------------------------------------------------------------

      (let $before (sort (collapse (requestSpaceAtoms)))
         (let $_
               (recordRequest
                  "s1" 3 "2026-01-01 00:02:00"
                  "Where was the old bicycle near the train station?")
            (test (sort (collapse (requestSpaceAtoms))) $before)))

      ; ----------------------------------------------------------------------
      ; 3. A learned link value must survive re-ingest.
      ; ----------------------------------------------------------------------

      (progn
         (remove-atom &requests (Assoc $idQ $idA (STV 0.5 0.1)))
         (add-atom &requests (Assoc $idQ $idA (STV 0.9 0.4)))
         (recordRequest
            "s1" 3 "2026-01-01 00:02:00"
            "Where was the old bicycle near the train station?")
         (test
            (collapse (match &requests (Assoc $idQ $idA (STV 0.9 0.4)) True))
            (True))
         (test
            (collapse (match &requests (Assoc $idQ $idA (STV 0.5 0.1)) True))
            ()))

      ; ----------------------------------------------------------------------
      ; 4. MemoryRef attachment is idempotent.
      ; ----------------------------------------------------------------------

      (test (attachMemoryRef $idA "mem-test-1") $idA)
      (test
         (is-member (MemoryRef $idA "mem-test-1")
                    (collapse (requestSpaceAtoms)))
         true)
      (test (attachMemoryRef $idA "mem-test-1") $idA)
      (test
         (length
            (collapse (match &requests (MemoryRef $idA "mem-test-1") True)))
         1)

      ; Different memory IDs for the same request are allowed.
      (test (attachMemoryRef $idA "mem-test-2") $idA)
      (test
         (length
            (collapse (match &requests (MemoryRef $idA $mid) True)))
         2)

      (println! (graph (collapse (requestSpaceAtoms))))
      (println! "PASS: MeTTa-side Stage B checks completed.")))
