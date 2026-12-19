# December 19 application evaluation

I screened the 48 earlier generations against the 12 development questions and required source positions. These are assistant observations, with independent human grading still pending in the original review file.

| Case | Finding across the four records |
| --- | --- |
| BCT-01 | Both models supplied a nonce definition and purpose. Review extra background against the cited passage. |
| BCT-02 | All four listed six components and cited S2. |
| BCT-03 | Both 4B answers omitted the available definition when the live count was absent. Both 8B answers supplied it. |
| BCT-04 | All declined the exact value. Both 4B answers added citations to refusal explanations. |
| ENG-01 | Timing, delay and repetitions were present. Check whether the rubric also requires the interview context. |
| ENG-02 | All expanded STAR and supplied the length. The rubric requests additional context beyond the question. |
| ENG-03 | Both 8B answers omitted the explicit previous-log review step. |
| ENG-04 | Both models declined. Both 4B answers added citations to the explanation. |
| GRAM-01 | Both 8B answers cited S1 instead of S3. The old extractor missed all four definitions. |
| GRAM-02 | All covered quiet and slowly with S3. |
| GRAM-03 | All covered formation and time relationship with S2. |
| GRAM-04 | Both models declined. Both 4B answers added source tags. |

## New checks

The 4B Instruct model with grounded_v4_parts was tried once each on BCT-03, ENG-03 and GRAM-01 with the original excerpts. It gave the PoS definition with S3 and declined the unavailable live count, included review and drilling with S3, and cited S3 for nouns. Only BCT-03 was a prior 4B failure among these three. The earlier 8B errors need separate retesting.

Run scripts.check_new_evidence with python -m and --generate. Eight new synthetic questions use an eight-page PDF including one raster page. Hybrid and adaptive each ranked the expected page first 8/8. The 4B Instruct model answered cabinet Indigo with S1 and declined the missing entrance fee. Workspace.ask took 2.18 and 6.17 seconds with cached indexes. Other local activity can affect timing. A separate technical routing probe exercised reranking twice with 143 ms then 0 ms model load. It tested residency only.

Run python -m scripts.check_thresholds for 18 synthetic sentence pairs. Equal entailment and contradiction cutoffs of 0.70 through 0.90 tied at 17/18 with zero false support. At 0.65 one false support occurred. Retain 0.70 pending representative human labels. This measures single pairs, excluding extraction, alignment and conflict handling.

The synthetic fixtures are now regression cases. Reserve new unseen documents and independently labelled questions for the final research comparison. The measurements above cannot establish a general gain in accuracy.
