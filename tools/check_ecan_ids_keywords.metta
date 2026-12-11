; Clear Stage A check for stable IDs, spaCy keywords, and &ecan lookup.
;
; Run with: ./tools/run_ecan_check.sh
;
; This is the readable checker. The older Python harness is still available as
; tools/check_ecan_ids_keywords.py, but this file states the checks directly in
; MeTTa instead of generating MeTTa source from Python strings.

!(import! &self ../repos/mettaclaw/src/helper.py)
!(import! &self ../../PeTTa/lib/lib_combinatorics.metta)
!(import! &self ../repos/mettaclaw/src/utils.metta)
!(import! &self ../repos/mettaclaw/src/ecan_keywords.py)
!(import! &self ../repos/mettaclaw/src/ecan_space.metta)
!(import! &self ../repos/mettaclaw/src/memory.metta)
!(initMemory)

; ---------------------------------------------------------------------------
; 1. Stable request IDs.
; ---------------------------------------------------------------------------

!(test
   (stableRequestId
      "s1" 1 "2026-01-01 00:00:00"
      "The old bicycle was parked outside.")
   (stableRequestId
      "s1" 1 "2026-01-01 00:00:00"
      "The old bicycle was parked outside."))

!(test
   (not (==
      (stableRequestId
         "s1" 1 "2026-01-01 00:00:00"
         "The old bicycle was parked outside.")
      (stableRequestId
         "s1" 2 "2026-01-01 00:01:00"
         "The train station was renovated.")))
   true)

; ---------------------------------------------------------------------------
; 2. spaCy keyword extraction.
; ---------------------------------------------------------------------------

!(test
   (sort (keywordsForQuery "old bicycle near the train station"))
   (sort ("old bicycle" "train station")))

!(test
   (sort (keywordsForQuery "Where was the old bicycle near the train station?"))
   (sort ("old bicycle" "train station")))

!(test
   (keywordsForQuery "the and is")
   ())

; ---------------------------------------------------------------------------
; 3. Record requests, then look them up by each keyword.
; ---------------------------------------------------------------------------

!(let $idA
      (recordRequest
         "s1" 1 "2026-01-01 00:00:00"
         "The old bicycle was parked outside.")
   (let $idB
         (recordRequest
            "s1" 2 "2026-01-01 00:01:00"
            "The train station was renovated.")
      (let $idQ
            (recordRequest
               "s1" 3 "2026-01-01 00:02:00"
               "Where was the old bicycle near the train station?")
      (let $atoms (collapse (ecanSpaceAtoms))
        (let $requestAtoms (collapse (requestSpaceAtoms))
         (progn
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

            (let $kws (keywordsForQuery "old bicycle near the train station")
               (let $kw1 (car-atom $kws)
                  (let $rest (cdr-atom $kws)
                     (let $kw2 (car-atom $rest)
                        (progn
                           (test
                              (sort (collapse (match &ecan (request_kw $r $kw1) $r)))
                              (sort ($idA $idQ)))
                           (test
                              (sort (collapse (match &ecan (request_kw $r $kw2) $r)))
                              (sort ($idB $idQ))))))))

            (test
               (is-member
                  (Request
                     $idA 1 "2026-01-01 00:00:00" "s1"
                     "The old bicycle was parked outside.")
                  $requestAtoms)
               true)
            (test
               (is-member
                  (Request
                     $idB 2 "2026-01-01 00:01:00" "s1"
                     "The train station was renovated.")
                  $requestAtoms)
               true)
            (test
               (is-member
                  (Request
                     $idQ 3 "2026-01-01 00:02:00" "s1"
                     "Where was the old bicycle near the train station?")
                  $requestAtoms)
               true)

            (test
               (is-member (request_kw $idA "old bicycle") $atoms)
               true)
            (test
               (is-member (request_kw $idB "train station") $atoms)
               true)
            (test
               (is-member (request_kw $idQ "old bicycle") $atoms)
               true)
            (test
               (is-member (request_kw $idQ "train station") $atoms)
               true)))))))

; ---------------------------------------------------------------------------
; 4. Idempotency: re-recording the same request changes no atoms.
; ---------------------------------------------------------------------------

!(let $before (collapse (ecanSpaceAtoms))
   (let $_
         (recordRequest
            "s1" 1 "2026-01-01 00:00:00"
            "The old bicycle was parked outside.")
      (test (sort (collapse (ecanSpaceAtoms))) (sort $before))))

; ---------------------------------------------------------------------------
; 5. &ecan is keyword-only; old schema and unevaluated helper atoms are gone.
; ---------------------------------------------------------------------------

!(test
   (collapse (match &ecan (Request $anyId $anyTurn $anyTime $anySession $anyText) $out))
   ())

!(test
   (collapse (match &ecan (Keyword $k $v) $out))
   ())

!(test
   (collapse (match &ecan (Mentions $r $k) $out))
   ())

!(test
   (collapse (match &ecan (request_kw $id (quoted-string $x)) $out))
   ())

!(test
   (collapse (match &ecan (Request $id $t $ts $s (string-safe $x)) $out))
   ())

!(println! (ecan (ecanSpaceAtoms)))
!(println! (requests (requestSpaceAtoms)))
!(println! "PASS: MeTTa-side Stage A checks completed.")
