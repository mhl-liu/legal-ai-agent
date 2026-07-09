"""
评估模块

Usage:
    from app.evaluation import run_full_evaluation
"""
from app.evaluation.ragas_evaluator import RagasEvaluator
from app.evaluation.legal_evaluator import LegalEvaluator
from app.evaluation.report import generate_report

__all__ = ["RagasEvaluator", "LegalEvaluator", "generate_report"]
