"""
app.agents.plan 单元测试

覆盖：计划规范化、跳过路由、节点状态初始化、质量提示。
纯逻辑，无需外部依赖。
"""
from app.agents.plan import (
    UserNode,
    NodeStatus,
    STAGE_ORDER,
    DEFAULT_PLAN,
    normalize_plan,
    is_selected,
    stage_of_backend_node,
    next_selected_stage,
    first_selected_stage,
    initial_node_status,
    compute_quality_hint,
)


# ============================================================
# normalize_plan
# ============================================================

def test_normalize_none_returns_default_full_plan():
    assert normalize_plan(None) == list(DEFAULT_PLAN)
    assert normalize_plan([]) == list(DEFAULT_PLAN)


def test_normalize_orders_by_stage_order():
    # 乱序输入 → 按 STAGE_ORDER 输出
    out = normalize_plan([UserNode.DOCUMENT, UserNode.CASE_SUMMARY, UserNode.STATUTE])
    assert out == [UserNode.CASE_SUMMARY, UserNode.STATUTE, UserNode.DOCUMENT]


def test_normalize_dedupes():
    out = normalize_plan([UserNode.STATUTE, UserNode.STATUTE, UserNode.CASE_SUMMARY])
    assert out == [UserNode.CASE_SUMMARY, UserNode.STATUTE]


def test_normalize_filters_unknown():
    out = normalize_plan(["garbage", UserNode.DOCUMENT])
    # 未知项被过滤；case_summary 入口被强制加入
    assert out == [UserNode.CASE_SUMMARY, UserNode.DOCUMENT]


def test_normalize_always_includes_case_summary_entry():
    # 用户只勾了文书，也要保证 case_summary 入口在
    out = normalize_plan([UserNode.DOCUMENT])
    assert UserNode.CASE_SUMMARY in out


def test_normalize_only_unknown_falls_back_to_default():
    out = normalize_plan(["nope", "still-nope"])
    # 全非法 → case_summary 被加入，结果至少含入口
    assert UserNode.CASE_SUMMARY in out


# ============================================================
# is_selected / stage_of_backend_node
# ============================================================

def test_is_selected():
    plan = [UserNode.CASE_SUMMARY, UserNode.DOCUMENT]
    assert is_selected(plan, UserNode.CASE_SUMMARY)
    assert not is_selected(plan, UserNode.STATUTE)


def test_stage_of_backend_node_maps_all_backend_nodes():
    assert stage_of_backend_node("intake") == UserNode.CASE_SUMMARY
    assert stage_of_backend_node("scoring") == UserNode.CASE_SUMMARY
    assert stage_of_backend_node("human_confirm") == UserNode.CASE_SUMMARY
    assert stage_of_backend_node("statute_retrieval") == UserNode.STATUTE
    assert stage_of_backend_node("statute_confirm") == UserNode.STATUTE
    assert stage_of_backend_node("case_search") == UserNode.CASE
    assert stage_of_backend_node("case_confirm") == UserNode.CASE
    assert stage_of_backend_node("document_generation") == UserNode.DOCUMENT
    assert stage_of_backend_node("document_scoring") == UserNode.DOCUMENT
    assert stage_of_backend_node("document_confirm") == UserNode.DOCUMENT


def test_stage_of_backend_node_unknown_returns_none():
    assert stage_of_backend_node("complete") is None
    assert stage_of_backend_node("nonexistent") is None


# ============================================================
# next_selected_stage
# ============================================================

def test_next_selected_stage_basic():
    plan = list(DEFAULT_PLAN)
    assert next_selected_stage(plan, UserNode.CASE_SUMMARY) == UserNode.STATUTE
    assert next_selected_stage(plan, UserNode.STATUTE) == UserNode.CASE
    assert next_selected_stage(plan, UserNode.CASE) == UserNode.DOCUMENT
    assert next_selected_stage(plan, UserNode.DOCUMENT) is None


def test_next_selected_stage_skips_unselected():
    # 计划只含 案情摘要 + 文书 → 摘要之后直接跳到文书
    plan = [UserNode.CASE_SUMMARY, UserNode.DOCUMENT]
    assert next_selected_stage(plan, UserNode.CASE_SUMMARY) == UserNode.DOCUMENT


def test_next_selected_stage_from_unselected_stage():
    # 从一个未被选中的 stage 出发，也应正确找到其后的选中项
    plan = [UserNode.CASE_SUMMARY, UserNode.DOCUMENT]
    assert next_selected_stage(plan, UserNode.STATUTE) == UserNode.DOCUMENT
    assert next_selected_stage(plan, UserNode.CASE) == UserNode.DOCUMENT


def test_next_selected_stage_none_after_last_selected():
    plan = [UserNode.CASE_SUMMARY, UserNode.STATUTE]
    assert next_selected_stage(plan, UserNode.STATUTE) is None
    assert next_selected_stage(plan, UserNode.CASE) is None


# ============================================================
# first_selected_stage
# ============================================================

def test_first_selected_stage():
    assert first_selected_stage(list(DEFAULT_PLAN)) == UserNode.CASE_SUMMARY
    assert first_selected_stage([UserNode.DOCUMENT]) == UserNode.DOCUMENT
    assert first_selected_stage([]) is None


# ============================================================
# initial_node_status
# ============================================================

def test_initial_node_status_marks_selected_pending_others_skipped():
    plan = [UserNode.CASE_SUMMARY, UserNode.DOCUMENT]
    status = initial_node_status(plan)
    assert status[UserNode.CASE_SUMMARY] == NodeStatus.PENDING
    assert status[UserNode.DOCUMENT] == NodeStatus.PENDING
    assert status[UserNode.STATUTE] == NodeStatus.SKIPPED
    assert status[UserNode.CASE] == NodeStatus.SKIPPED
    # 覆盖所有 stage
    assert set(status.keys()) == set(STAGE_ORDER)


# ============================================================
# compute_quality_hint
# ============================================================

def test_no_hint_when_document_not_selected():
    plan = [UserNode.CASE_SUMMARY, UserNode.STATUTE]
    assert compute_quality_hint(plan) == ""


def test_no_hint_when_full_plan():
    assert compute_quality_hint(list(DEFAULT_PLAN)) == ""


def test_hint_when_document_missing_statute_and_case():
    plan = [UserNode.CASE_SUMMARY, UserNode.DOCUMENT]
    hint = compute_quality_hint(plan)
    assert hint != ""
    assert "法条搜索" in hint
    assert "案例搜索" in hint


def test_hint_suppressed_when_state_already_has_products():
    plan = [UserNode.CASE_SUMMARY, UserNode.DOCUMENT]
    state = {
        "retrieved_statutes": [{"article_number": "第1条"}],
        "retrieved_cases": [{"title": "案例A"}],
    }
    # 已有法条和案例产物 → 不再提示这两项
    assert compute_quality_hint(plan, state) == ""


def test_hint_partial_when_only_statute_present_in_state():
    plan = [UserNode.CASE_SUMMARY, UserNode.DOCUMENT]
    state = {"retrieved_statutes": [{"article_number": "第1条"}]}
    hint = compute_quality_hint(plan, state)
    assert "案例搜索" in hint
    assert "法条搜索" not in hint


def test_hint_when_only_document_selected_mentions_case_summary_if_no_product():
    # 仅文书（normalize 会补入 case_summary，所以这里手工构造无摘要场景）
    plan = [UserNode.DOCUMENT]
    hint = compute_quality_hint(plan, {})
    assert "案情摘要" in hint
