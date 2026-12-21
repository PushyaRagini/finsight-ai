"""Deterministic financial analysis: metrics with audit trails and rule-based risk flags."""

from finsight.analysis.engine import analyze
from finsight.analysis.facts_table import FactsTable
from finsight.analysis.risk import RULES, evaluate_risks

__all__ = ["RULES", "FactsTable", "analyze", "evaluate_risks"]
