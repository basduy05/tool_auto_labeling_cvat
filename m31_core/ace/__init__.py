"""ACE: Auto-Label Correction Estimator (M31 v2.23 CLI prototype).

Modules:
  gt_io         verified GT loading (S3 split / sha256 / schema / size checks)
  edit_ops      pure T-04 matcher wrapper -> B_full and per-box operations
  review_hints  per-box review hints + the `ace` block of a score row
  stats         small statistics helpers (Spearman, group bootstrap, Wilson, weak-class rule)
  common        hashing / json / jsonl helpers shared by the tools
"""
