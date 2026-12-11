; In-memory keyword and request graph for the MeTTaClaw ECAN integration.
;
; This file is the MeTTa-side adapter around src/ecan_keywords.py. It stores
; request records, optional Chroma memory references, and provisional
; request-to-request associations in &requests, and their spaCy-extracted
; keywords in &ecan. It does not perform ECAN attention, diffusion, or fluid
; transport; those later stages will consume these atoms.
;
; &ecan contains only:
;   (request_kw req_id "<keyword>")
;
; &requests contains:
;   (Request req_id turn timestamp session_id raw_text)
;   (MemoryRef req_id memory_id)
;   (Assoc from_req to_req (STV 0.5 0.1))

!(import_prolog_function string_codes)
!(import_prolog_function string_concat)
!(import_prolog_function sread)

; Stage B configuration. These are provisional defaults, not a finalized
; ECAN policy.
(= (ecanMinAssocOverlap) (empty))
(= (ecanMaxAssocCandidates) (empty))
(= (ecanAssocDirection) (empty))

; Convert a py-call atom such as `fluid attention` into one quoted string atom.
; The quote character is built from char code 34 to avoid MeTTa source escaping.
(= (quoted-string $atom)
   (progn (translatePredicate (string_codes $quote (cons 34 ())))
          (sread (string_concat $quote (string_concat $atom $quote)))))

; PeTTa treats any `&name` atom as a space, so &ecan and &requests need no
; explicit creation. Do not use `bind!`/`new-space` here: `bind!` inside a
; function's `progn` prevents the function from reducing.
(= (initECAN)
   (progn (configure ecanMinAssocOverlap 1)
          (configure ecanMaxAssocCandidates 10)
          (configure ecanAssocDirection newer_to_older)
          ECAN-READY))

(= (ecanExtract $text)
   (py-call (ecan_keywords.extract (string-safe $text))))

(= (stableRequestId $session $turn $timestamp $text)
   (py-call (ecan_keywords.stable_request_id $session $turn $timestamp (string-safe $text))))

; Return the quoted keywords already stored for one request.
(= (requestKeywords $reqId)
   (collapse (match &ecan (request_kw $reqId $kw) $kw)))

; Count shared normalized keywords between two requests.
(= (keywordOverlapCount $reqA $reqB)
   (let* (($kwsA (requestKeywords $reqA))
          ($kwsB (requestKeywords $reqB))
          ($shared (collapse
                     (let $kw (superpose $kwsA)
                       (if (is-member $kw $kwsB) $kw)))))
     (length $shared)))

; Collect earlier same-session requests that share at least one keyword with
; the current request. Candidates are found through the &ecan keyword index so
; old request text does not need to be re-extracted.
(= (keywordCandidates $reqId $session $turn)
   (let $kws (requestKeywords $reqId)
     (unique-atom
       (collapse
         (let* (($kw (superpose $kws))
                ($other (match &ecan (request_kw $other $kw) $other))
                ($otherTurn (match &requests (Request $other $t $ts $s $txt) $t))
                ($otherSession (match &requests (Request $other $t $ts $s $txt) $s)))
           (if (and (== $otherSession $session)
                    (and (< $otherTurn $turn)
                         (!= $other $reqId)))
               ($other $otherTurn)))))))

; Score candidates so msort puts the highest overlap first, then the newest
; turn, then the request ID for deterministic ties.
(= (scoredAssocCandidates $reqId $candidates)
   (collapse
     (let ($other $otherTurn) (superpose $candidates)
       (let $overlap (keywordOverlapCount $reqId $other)
         (if (>= $overlap (ecanMinAssocOverlap))
             ((* -1 $overlap) (* -1 $otherTurn) $other))))))

(= (rankedAssocCandidates $reqId $session $turn)
   (let $scored
     (scoredAssocCandidates $reqId (keywordCandidates $reqId $session $turn))
     (if (== $scored ())
         ()
         (takeK (ecanMaxAssocCandidates) (msort $scored)))))

; A pair may already have a link in either direction. Existing links are never
; duplicated or reset, which preserves learned STV values on re-ingest.
(= (assocExists $reqA $reqB)
   (let $found
     (collapse
       (match &requests (Assoc $from $to $tv)
         (if (or (and (== $from $reqA) (== $to $reqB))
                 (and (== $from $reqB) (== $to $reqA)))
             true)))
     (if (== $found ()) false true)))

(= (recordAssocLinks $reqId $session $turn)
   (let $ranked (rankedAssocCandidates $reqId $session $turn)
     (collapse
       (let ($negOverlap $negTurn $other)
         (superpose $ranked)
         (if (not (assocExists $reqId $other))
             (let* (($from (if (== (ecanAssocDirection) older_to_newer)
                               $other
                               $reqId))
                    ($to (if (== (ecanAssocDirection) older_to_newer)
                             $reqId
                             $other)))
               (add-atom &requests (Assoc $from $to (STV 0.5 0.1)))))))))

; Link a request record to an existing Chroma memory ID. Multiple different
; memory IDs are allowed; repeating the same pair is idempotent.
(= (attachMemoryRef $reqId $memoryId)
   (progn
     (remove-atom &requests (MemoryRef $reqId $memoryId))
     (add-atom &requests (MemoryRef $reqId $memoryId))
     $reqId))

(= (recordRequest $session $turn $timestamp $text)
   (let* (($reqId (stableRequestId $session $turn $timestamp $text))
          ($rows (ecanExtract $text))
          ($requestAtom (Request $reqId $turn $timestamp $session $text)))
      (progn
        (remove-atom &requests $requestAtom)
        (add-atom &requests $requestAtom)
        (collapse
          (let* (($row (superpose $rows))
                 ($label (car-atom $row))
                 ($keyword (quoted-string $label))
                 ($kwAtom (request_kw $reqId $keyword)))
            (progn
              (remove-atom &ecan $kwAtom)
              (add-atom &ecan $kwAtom)
              True)))
        (recordAssocLinks $reqId $session $turn)
        $reqId)))

(= (recordRequestWithMemory $session $turn $timestamp $text $memoryId)
   (let $reqId (recordRequest $session $turn $timestamp $text)
        (progn
          (attachMemoryRef $reqId $memoryId)
          $reqId)))

(= (keywordsForQuery $text)
   (let $rows (ecanExtract $text)
        (collapse
          (let $row (superpose $rows)
            (let $label (car-atom $row)
              (quoted-string $label))))))

; Space lookup is intentionally left as a top-level `match &ecan` in the
; checker. In this PeTTa version, wrapping `match &ecan` in a user-defined
; function did not reduce reliably, so the checker binds a keyword from
; keywordsForQuery and queries &ecan directly.
(= (ecanSpaceAtoms)
   (get-atoms &ecan))

(= (requestSpaceAtoms)
   (get-atoms &requests))
