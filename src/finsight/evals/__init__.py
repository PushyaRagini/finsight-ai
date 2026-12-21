"""Evaluations: measure grounding and safety properties of the research pipeline.

* ``critic``: plant known errors in a verified memo and measure how many the Critic
  catches (recall) and how many correct claims it wrongly rejects (false positives).
* ``pipeline``: run the whole workflow on scenarios (normal, bad writer, missing data,
  unknown ticker) and score the final memos: citation accuracy, unsupported-claim rate,
  prompt-injection resistance, labelling and graceful failure.
"""
