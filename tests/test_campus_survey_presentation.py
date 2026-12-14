"""普通填空、响应式两行布局和模型设计约束的回归。"""
from copy import deepcopy
import pytest
from sjtu_learning_assistant.campus_questionnaire import validate_design, make_plan, QuestionnaireService
from sjtu_learning_assistant.campus_web import CampusWebError
from test_campus_questionnaire import Platform

def grouped():
    return {"title": "心理价位", "access": "public", "constraints": {"plain_inputs": True},
            "questions": [
        {"title": group + meaning, "kind": "short_text", "format": "nonnegative_decimal",
         "required": True, "layout": {"row": row, "col": 1 + index * 6, "width": 6}}
        for row, group in enumerate(("单杯", "卡费"), 1)
        for index, meaning in enumerate(("太便宜", "划算", "偏贵", "太贵"))]}

def test_two_price_groups_use_two_native_rows_and_no_table():
    design = validate_design(grouped())
    meta, questions = make_plan(design, {"id": 1}, [])
    assert meta["row_count"] == 2
    assert all(q["type"] == 1 and not q["option"]["multiline"] for q in questions)
    assert [(q["row"], q["col"], q["width"]) for q in questions] == [
        (row, col, 6) for row in (1, 2) for col in (1, 7, 13, 19)]

def test_native_roundtrip_retains_format_layout_and_question_ids():
    platform = Platform()
    service = QuestionnaireService(lambda: platform)
    row = {"profile": "default", "changes": {}, "command": {
        "operation": "survey_save", "design": validate_design(grouped())}}
    saved = service.execute(row)
    assert saved["verified"] and saved["saved"] and saved["layout_valid"]
    reconstructed = {"title": saved["title"], "access": saved["access"],
        "questions": [{k: v for k, v in q.items() if k != "question_id"} for q in saved["questions"]]}
    assert reconstructed["questions"] == validate_design(grouped())["questions"]
    again = service.execute({"profile": "default", "changes": {}, "command": {
        "operation": "survey_save", "questionnaire_id": 1, "revision": saved["revision"],
        "design": validate_design(reconstructed)}})
    assert again["questions"] == saved["questions"]

@pytest.mark.parametrize("change", [
    lambda d: d["questions"][1]["layout"].update(col=6),
    lambda d: d["questions"][0]["layout"].update(width=25),
    lambda d: d["questions"][0]["layout"].update(row=0),
    lambda d: d["questions"][4]["layout"].update(row=3),
    lambda d: d["questions"][0].pop("layout"),
    lambda d: d["questions"][0]["layout"].update(width=True),
])
def test_invalid_grid_is_rejected_before_saving(change):
    design = grouped(); change(design)
    with pytest.raises(CampusWebError):
        validate_design(design)

def test_plain_input_requirement_rejects_numeric_table():
    design = {"title": "生活费", "access": "public", "constraints": {"plain_inputs": True},
        "questions": [{"title": "生活费与天数", "kind": "numeric_fields", "required": True,
            "fields": [{"title": "预算", "format": "hundreds"}, {"title": "天数", "format": "days_120"}]}]}
    with pytest.raises(CampusWebError, match="表格"):
        validate_design(design)

def test_named_followup_requirement_rejects_text_only_skip_instruction():
    design = {"title": "方案", "access": "public", "constraints": {"conditional_questions": ["消费计划"]},
        "questions": [{"title": "采用", "kind": "single_choice", "choices": ["是", "否"], "required": True},
            {"title": "消费计划", "kind": "short_text", "format": "nonnegative_integer", "required": True,
             "description": "选择否时填0"}]}
    with pytest.raises(CampusWebError, match="显示条件"):
        validate_design(design)
    design["questions"][1]["show_when"] = [[{"question": "采用", "operator": "equals", "choice": "是"}]]
    assert validate_design(design)["questions"][1]["show_when"]

@pytest.mark.parametrize("fmt,good,bad", [
    ("hundreds", "2500", "2550"),
    ("days_120", "120", "121"),
    ("integer_min4", "4", "3"),
    ("positive_integer", "1", "0"),
    ("nonnegative_integer", "0", "1.5"),
    ("nonnegative_decimal", "7.90", "-1"),
])
def test_plain_fill_uses_native_regex_for_document_constraints(fmt, good, bad):
    import re
    design = validate_design({"title": "数字填空", "access": "public", "questions": [
        {"title": "金额", "kind": "short_text", "format": fmt, "required": True}]})
    _, questions = make_plan(design, {"id": 1}, [])
    pattern = questions[0]["option"]["regex"]
    assert re.fullmatch(pattern, good)
    assert not re.fullmatch(pattern, bad)

def test_server_overlap_blocks_publication():
    platform = Platform(); service = QuestionnaireService(lambda: platform)
    saved = service.execute({"profile": "default", "changes": {}, "command": {
        "operation": "survey_save", "design": validate_design(grouped())}})
    platform.questions[1][1]["col"] = 6
    read = service.read("default", 1)
    assert not read["layout_valid"] and read["publish_blockers"]


def coffee_design():
    import json
    from pathlib import Path
    return json.loads((Path(__file__).parent / "fixtures/campus_coffee_conditional_design.json").read_text())

def native_questions():
    return make_plan(validate_design(coffee_design()), {"id": 1}, [])[1]

def shown(question, answers):
    groups = question.get("visible_logic") or []
    return not groups or any(all(answers.get(c["question_id"]) == c["value"] for c in group) for group in groups)

@pytest.mark.parametrize("cups", [None, 0, 1, 2, 3, 4, 5, 100])
def test_directed_card_boundary_and_previous_answer_changes(cups):
    questions = native_questions()
    source = next(q for q in questions if q["title"].startswith("4. "))
    adoption = next(q for q in questions if q["title"].startswith("16. "))
    followup = next(q for q in questions if q["title"].startswith("17. "))
    detail = next(q for q in questions if q["title"].startswith("4a. "))
    tier = None if cups is None else str(cups) + "杯" if cups < 4 else "4杯及以上"
    source_value = next((o["value"] for o in source["option"]["items"] if o["title"] == tier), None)
    yes = adoption["option"]["items"][0]["value"]
    answers = {source["id"]: source_value, adoption["id"]: yes}
    assert shown(adoption, answers) == (cups is not None and cups < 4)
    assert shown(followup, answers) == (cups is not None and cups < 4)
    assert shown(detail, answers) == (cups is not None and cups >= 4)

@pytest.mark.parametrize("plan", ["A", "B", "C", "D"])
@pytest.mark.parametrize("answer", [None, "是", "否"])
def test_all_plan_consumption_questions_require_adoption(plan, answer):
    questions = native_questions()
    adoption = next(q for q in questions if "方案" + plan + "：" in q["title"] and "是否采用" in q["title"])
    followup = next(q for q in questions if "方案" + plan + "：" in q["title"] and "消费计划" in q["title"])
    source = next(q for q in questions if q["title"].startswith("4. "))
    choice = next((o["value"] for o in adoption["option"]["items"] if o["title"] == answer), None)
    answers = {adoption["id"]: choice, source["id"]: source["option"]["items"][0]["value"]}
    assert shown(followup, answers) == (answer == "是")

def test_age_is_recorded_for_all_groups_and_original_matrix_fields_remain():
    design = validate_design(coffee_design())
    age = design["questions"][0]
    assert age["kind"] == "single_choice" and len(age["choices"]) == 5
    assert not age.get("finish_on") and not age.get("show_when")
    assert sum(len(q.get("rows", [])) for q in design["questions"]) == 8
    assert len(design["constraints"]["conditional_questions"]) == 9
