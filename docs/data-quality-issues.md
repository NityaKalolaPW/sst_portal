# Data quality and review register

Observed 22 December 2026; exact timestamps retained in ignored snapshots. Source readability does not mean policy approval. Contact/response payloads remain in ignored local files.

| ID | Source / locator | Observation | Treatment / missing decision |
| --- | --- | --- | --- |
| DQ-01 | Master Sheet2!C6 | Canned-response label links to SST Forms | Classify by actual forms schema |
| DQ-02 | Escalation Categorywise Lead mapping!A54:I54 and A64:I64 | Duplicate ACCA with different Category L1 | Hold both; SST to confirm authoritative mapping |
| DQ-03 | Same tab A57:I57 and A72:I72 | Bihar bord / Bihar Board, differing contacts | Hold both as possible aliases; do not merge |
| DQ-04 | Same tab scattered contacts | Whitespace, multiple names/emails, name-only cells, blanks | Raw retention; trimmed display; only literal emails extracted; no identities guessed |
| DQ-05 | Same tab D77 | L3 placeholder | Role shown as not supplied; Warehouse L1/L2 retained |
| DQ-06 | Same tab A70:D71, B75:D80 | Section headers and ECOM submatrix | Recognize headers; preserve role context; do not create header contacts |
| DQ-07 | Same tab B81:B86 and unlabeled K cells | Foundation/CUET responsibility notes; K header blank | Unassigned notes held; attached row notes kept verbatim without guessing a new role |
| DQ-08 | SST Forms ECOM C2:C10 | Plain tracker titles without URLs | Display title and unavailable-link state; no guessed tracker URL |
| DQ-09 | ECOM 📝 Reponses!D8:F8 | COD variants contain 5–7 versus 10–15 days | Preserve all variants; choose neither timeline |
| DQ-10 | ECOM 📝 Reponses!D2:F44 | Editorial directions, missing variants and placeholders | All 43 topics held pending content/version validation; no copy-response output |
| DQ-11 | Trackers & Links vs SST Forms | JNF wording differs: language versus language/class | Use direct forms source verbatim; retain discrepancy for review; no combined rewrite |
| DQ-12 | Product list!A1:Z1 | Bundle/component/child identifiers and quantities | Header inventory only; no flattening or stock/price/dispatch/entitlement inference |
| DQ-13 | All form destinations and trackers | URLs read from directory metadata only | Do not claim destination access or successful form processing |
| DQ-14 | All sources | File modification is not record freshness | Distinct observation, file-modified and unknown effective/review dates |

71 escalation entries are consistent directory references. Four rows are quarantined: ACCA twice and the possible Bihar alias twice. No L1→L2/L3 timing, automatic emailing or case tracking is inferred.

`local/review.json` preserves contact-us, English and Hinglish variants separately, including unfinished material. Automated defect flags are aids to source review, not a publication-readiness decision. Apparently complete responses also remain unpublished until SST confirms their version and context.
