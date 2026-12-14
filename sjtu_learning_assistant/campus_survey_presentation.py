"""原生普通填空和24列布局；把用户明确要求作为保存前的设计约束。"""
from .campus_web import CampusWebError
from .campus_survey_text import plain_text

def invalid(message):
    return CampusWebError(message, category="invalid_params")

def grid_valid(questions, row_count):
    if not questions or type(row_count) is not int or not 1 <= row_count <= 80:
        return False
    last = (0, 0); ends = {}; rows = set()
    for question in questions:
        row, col, width = (question.get(key) for key in ("row", "col", "width"))
        if any(type(n) is not int for n in (row, col, width)):
            return False
        if not 1 <= row <= 80 or not 1 <= col <= 24 or not 1 <= width <= 24 or col + width > 25:
            return False
        if (row, col) <= last or col != ends.get(row, 1):
            return False
        last = (row, col); ends[row] = col + width; rows.add(row)
    return rows == set(range(1, row_count + 1))

def validate_layout(questions):
    if not any("layout" in q for q in questions):
        return
    native = []
    for q in questions:
        layout = q.get("layout")
        if type(layout) is not dict or set(layout) != {"row", "col", "width"}:
            raise invalid("指定布局时，每题均需提供layout的row、col、width。")
        if any(type(layout[key]) is not int for key in ("row", "col", "width")):
            raise invalid("layout的row、col、width必须是整数。")
        native.append(layout)
    maximum = max((q.get("row", 0) for q in native), default=0)
    if not grid_valid(native, maximum):
        raise invalid("题目布局必须按行列排序、连续且不重叠，使用1起始的24列网格。")

def validate_constraints(value, questions):
    if value is None:
        return None
    if type(value) is not dict or set(value) - {"plain_inputs", "conditional_questions"}:
        raise invalid("问卷constraints字段无效。")
    result = {}
    if "plain_inputs" in value:
        if type(value["plain_inputs"]) is not bool:
            raise invalid("plain_inputs必须是布尔值。")
        result["plain_inputs"] = value["plain_inputs"]
        if value["plain_inputs"] and any(q["kind"] == "numeric_fields" for q in questions):
            raise invalid("用户要求普通填空，不能使用数字表格；请拆成独立填空并指定布局。")
    if "conditional_questions" in value:
        titles = value["conditional_questions"]
        if (type(titles) is not list or not 1 <= len(titles) <= 80
                or any(type(t) is not str or not t.strip() for t in titles)):
            raise invalid("conditional_questions需要1至80个题目标题。")
        titles = [plain_text(t) for t in titles]
        if len(set(titles)) != len(titles):
            raise invalid("conditional_questions不能重复。")
        indexed = {q["title"]: q for q in questions}
        for title in titles:
            if title not in indexed or not indexed[title].get("show_when"):
                raise invalid("指定的条件题必须存在并设置真实显示条件，不能只写文字提示：" + title)
        result["conditional_questions"] = titles
    return result
