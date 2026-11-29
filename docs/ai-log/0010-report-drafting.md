# 0010: Drafting my report sections

- **Date:** 2026-11-29
- **Who:** Alireza
- **Tool / model:** Claude Code (Opus 5.5)
- **Stage:** docs
- **Related commit / PR:** none (the report is in Overleaf)

## Prompt

> give me the contents i need for the report rn the parts that we can write rn and just leave the
> space for parts that josiah is writing ... make sure there is no long dashes and use /humanizer
> for making it more human written like and avoid fancy wordings

Later:

> double check my contents to paste and make sure they are completely correct

## What the AI produced

- LaTeX for the abstract, Introduction, Student Improvements (all subsections except faster loss
  recovery and cutoffs, which Josiah wrote), Evaluation, Lessons Learned and Conclusion, with the
  sweep table, the small- and large-message tables, and two figures (`final-small-p99.pdf`,
  `incast-incoming.pdf`).
- A merge of these parts into Josiah's current Overleaf version, keeping his text unchanged, with
  a line-by-line check that none of his lines were lost or altered.
- A review of the compiled PDF: page count, figures, tables and cross-references.

## What worked

- The Evaluation numbers were taken from the generated result tables, so every number in the text
  could be traced to a file.
- The final report compiled to exactly 7 pages, with all figures, tables and references
  resolving.

## What failed or was incomplete

1. **A claim contradicted Josiah's section.** The first draft said the computed cutoffs lowered
   the small-message P99. Josiah's section concludes they had no measurable effect. The claim was
   dropped and his subsection kept.
2. **The introduction misdescribed how the baseline was made.** It said the AI designed the
   protocol; Josiah's section says we wrote a specification first. The sentence was changed to
   match.
3. **Overlap with Josiah's text.** The Methodology repeated his Test Environment section and was
   shortened to point to it.
4. **Overstated or outdated sentences.** Checking every number against the result files found
   eight to fix, for example:
   - "17 messages failed", where some had been delivered but the sender reported them as failed;
   - a duplicate-data reduction "by about a quarter" that was computed against runs that had
     since been deleted;
   - a drop range from a run that no longer existed (replaced by 38 and 149 from the sweep);
   - a resend mechanism stated as a measured fact, when it is our explanation.
5. **It could not compile LaTeX locally**, so the page count and layout were checked from the
   PDFs I exported from Overleaf.

## What we changed

- I pasted the corrected parts in pieces into the shared Overleaf project rather than replacing
  the whole file, so Josiah's ongoing edits were not overwritten.
- I made the units and range dashes consistent across the report, added our university usernames,
  and added a note that the fast-recovery measurements were made before the incoming budget.
