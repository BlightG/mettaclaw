; In-memory keyword space for the MeTTaClaw ECAN integration.
;
; This file is the MeTTa-side adapter around src/ecan_keywords.py. It stores
; request records in &requests and their spaCy-extracted keywords in &ecan. It
; does not perform ECAN attention, diffusion, or fluid transport; those later
; stages will consume these atoms.
;
; &ecan contains only:
;   (request_kw req_id "<keyword>")
;
; &requests contains only:
;   (Request req_id turn timestamp session_id raw_text)

!(import_prolog_function string_codes)
!(import_prolog_function string_concat)
!(import_prolog_function sread)

; Convert a py-call atom such as `fluid attention` into one quoted string atom.
; The quote character is built from char code 34 to avoid MeTTa source escaping.
(= (quoted-string $atom)
   (progn (translatePredicate (string_codes $quote (cons 34 ())))
          (sread (string_concat $quote (string_concat $atom $quote)))))

(= (initECAN)
   (progn (bind! &ecan (new-space))
          (bind! &requests (new-space))
          ECAN-READY))

(= (ecanExtract $text)
   (py-call (ecan_keywords.extract (string-safe $text))))

(= (stableRequestId $session $turn $timestamp $text)
   (py-call (ecan_keywords.stable_request_id $session $turn $timestamp (string-safe $text))))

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
