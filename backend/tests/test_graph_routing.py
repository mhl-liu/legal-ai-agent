"""
计划感知路由测试

直接测试 graph.py 中的路由函数：在给定 session_plan 与确认标志时，
是否按"跳过未选中 stage"的规则跳到正确的下一个后端节点。
"""
from langgraph.graph import END

from app.agents.graph import (
    route_after_human_confirm,
    route_after_statute_confirm,
    route_after_case_confirm,
    route_after_statute_retrieval,
    route_after_case_search,
)
from app.agents.plan import UserNode


# ============================================================
# route_after_human_confirm（案情摘要完成后）
# ============================================================

def test_human_confirm_full_plan_goes_to_statute():
    state = {
        "case_confirmed": True,
        "session_plan": [UserNode.CASE_SUMMARY, UserNode.STATUTE, UserNode.CASE, UserNode.DOCUMENT],
    }
    assert route_after_human_confirm(state) == "statute_retrieval"


def test_human_confirm_skips_to_case_when_statute_unselected():
    state = {
        "case_confirmed": True,
        "session_plan": [UserNode.CASE_SUMMARY, UserNode.CASE, UserNode.DOCUMENT],
    }
    assert route_after_human_confirm(state) == "case_search"


def test_human_confirm_skips_to_document_when_only_document():
    state = {
        "case_confirmed": True,
        "session_plan": [UserNode.CASE_SUMMARY, UserNode.DOCUMENT],
    }
    assert route_after_human_confirm(state) == "document_generation"


def test_human_confirm_goes_to_complete_when_only_summary():
    state = {
        "case_confirmed": True,
        "session_plan": [UserNode.CASE_SUMMARY],
    }
    assert route_after_human_confirm(state) == "complete"


def test_human_confirm_not_confirmed_waits():
    state = {"case_confirmed": False, "session_plan": [UserNode.CASE_SUMMARY]}
    assert route_after_human_confirm(state) == END


def test_human_confirm_no_plan_defaults_full_chain():
    # 未提供 plan → normalize 默认全选 → 走法条
    state = {"case_confirmed": True}
    assert route_after_human_confirm(state) == "statute_retrieval"


# ============================================================
# route_after_statute_confirm（法条完成后）
# ============================================================

def test_statute_confirm_full_plan_goes_to_case():
    state = {
        "statutes_confirmed": True,
        "session_plan": [UserNode.CASE_SUMMARY, UserNode.STATUTE, UserNode.CASE, UserNode.DOCUMENT],
    }
    assert route_after_statute_confirm(state) == "case_search"


def test_statute_confirm_skips_to_document_when_case_unselected():
    state = {
        "statutes_confirmed": True,
        "session_plan": [UserNode.CASE_SUMMARY, UserNode.STATUTE, UserNode.DOCUMENT],
    }
    assert route_after_statute_confirm(state) == "document_generation"


def test_statute_confirm_goes_to_complete_when_last():
    state = {
        "statutes_confirmed": True,
        "session_plan": [UserNode.CASE_SUMMARY, UserNode.STATUTE],
    }
    assert route_after_statute_confirm(state) == "complete"


def test_statute_confirm_retry_supplement():
    state = {
        "statutes_confirmed": False,
        "next_action": "retry_statute_with_supplement",
        "session_plan": [UserNode.CASE_SUMMARY, UserNode.STATUTE],
    }
    assert route_after_statute_confirm(state) == "statute_retrieval"


def test_statute_confirm_wait():
    state = {
        "statutes_confirmed": False,
        "next_action": "wait_user_input",
        "session_plan": [UserNode.CASE_SUMMARY, UserNode.STATUTE],
    }
    assert route_after_statute_confirm(state) == END


# ============================================================
# route_after_case_confirm（案例完成后）
# ============================================================

def test_case_confirm_goes_to_document():
    state = {
        "cases_confirmed": True,
        "session_plan": [UserNode.CASE_SUMMARY, UserNode.CASE, UserNode.DOCUMENT],
    }
    assert route_after_case_confirm(state) == "document_generation"


def test_case_confirm_goes_to_complete_when_no_document():
    state = {
        "cases_confirmed": True,
        "session_plan": [UserNode.CASE_SUMMARY, UserNode.CASE],
    }
    assert route_after_case_confirm(state) == "complete"


def test_case_confirm_retry():
    state = {
        "cases_confirmed": False,
        "next_action": "retry_case_search",
        "session_plan": [UserNode.CASE_SUMMARY, UserNode.CASE],
    }
    assert route_after_case_confirm(state) == "case_search"


# ============================================================
# 无结果时的跳过路由
# ============================================================

def test_statute_retrieval_empty_skips_by_plan():
    # 无检索结果，且计划里案例未选 → 跳到文书
    state = {
        "retrieved_statutes": [],
        "next_action": "",
        "session_plan": [UserNode.CASE_SUMMARY, UserNode.STATUTE, UserNode.DOCUMENT],
    }
    assert route_after_statute_retrieval(state) == "document_generation"


def test_statute_retrieval_with_results_goes_to_confirm():
    state = {
        "retrieved_statutes": [{"article_number": "第1条"}],
        "next_action": "",
        "session_plan": [UserNode.CASE_SUMMARY, UserNode.STATUTE, UserNode.DOCUMENT],
    }
    assert route_after_statute_retrieval(state) == "statute_confirm"


def test_case_search_skip_to_document_by_plan():
    state = {
        "next_action": "skip_to_document",
        "session_plan": [UserNode.CASE_SUMMARY, UserNode.CASE, UserNode.DOCUMENT],
    }
    assert route_after_case_search(state) == "document_generation"


def test_case_search_skip_to_complete_when_no_document():
    state = {
        "next_action": "skip_to_document",
        "session_plan": [UserNode.CASE_SUMMARY, UserNode.CASE],
    }
    assert route_after_case_search(state) == "complete"
