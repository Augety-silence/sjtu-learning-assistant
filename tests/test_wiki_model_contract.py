"""Safe structural diagnostics for model Wiki repair, without model calls."""
from __future__ import annotations

import copy
import json
import unittest

from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledgeError
from sjtu_learning_assistant.knowledge_wiki import validate_wiki
from sjtu_learning_assistant.wiki_model_contract import extract_safe_validation_feedback


def draft(count=2):
    ids = [f"S{i:03d}" for i in range(1, count + 1)]
    return {
        "title": "Course",
        "overview": "Course outline [source:S001]",
        "covered_documents": ids,
        "concepts": [
            {"name": f"Concept {i}", "aliases": [], "markdown": f"Explanation [source:{source}]",
             "source_ids": [source]}
            for i, source in enumerate(ids, 1)
        ],
        "relations": [],
    }


class WikiModelContractTests(unittest.TestCase):
    def feedback(self, value, allowed=None):
        return extract_safe_validation_feedback(
            json.dumps(value), allowed if allowed is not None else {"S001", "S002"})

    def test_valid_draft_has_no_issues_and_does_not_change_source_text(self):
        value = draft()
        before = copy.deepcopy(value)
        self.assertIs(value, validate_wiki(value, {"S001", "S002"}))
        result = self.feedback(value)
        self.assertEqual("valid_object", result["json_status"])
        self.assertEqual([], result["issues"])
        self.assertTrue(result["coverage_assessable"])
        self.assertEqual([], result["missing_concept_source_ids"])
        self.assertEqual(before, value)
        json.dumps(result, allow_nan=False)

    def test_actual_concept_count_explains_the_old_generic_failure(self):
        value = draft(24)
        allowed = set(value["covered_documents"])
        with self.assertRaises(CompiledKnowledgeError):
            validate_wiki(value, allowed)
        result = self.feedback(value, allowed)
        self.assertEqual(24, result["actual"]["concept_count"])
        self.assertEqual({"minimum": 1, "maximum": 20}, result["limits"]["concept_count"])
        issue = next(row for row in result["issues"] if row["field"] == "concepts")
        self.assertEqual("count_range", issue["code"])
        self.assertEqual(24, issue["actual_count"])
        self.assertTrue(result["coverage_assessable"])

    def test_declaration_of_36_does_not_replace_24_actual_concept_sources(self):
        value = draft(24)
        value["covered_documents"] = [f"S{i:03d}" for i in range(1, 37)]
        allowed = set(value["covered_documents"])
        result = self.feedback(value, allowed)
        self.assertEqual(36, result["actual"]["covered_documents_count"])
        self.assertEqual(24, result["actual"]["concept_cited_source_count"])
        self.assertEqual([], result["missing_declared_source_ids"])
        self.assertEqual([f"S{i:03d}" for i in range(25, 37)],
                         result["missing_concept_source_ids"])
        self.assertTrue(any(row["code"] == "coverage" for row in result["issues"]))

    def test_repair_which_only_appends_source_indexes_still_has_missing_coverage(self):
        value = draft()
        value["concepts"][0]["source_ids"].append("S003")
        value["covered_documents"].append("S003")
        result = self.feedback(value, {"S001", "S002", "S003"})
        self.assertEqual(["S003"], result["missing_concept_source_ids"])
        issue = next(row for row in result["issues"] if row["code"] == "source_index_mismatch")
        self.assertEqual(["S003"], issue["index_only_source_ids"])
        self.assertEqual([], issue["citation_only_source_ids"])

    def test_unknown_citations_are_located_and_never_marked_as_complete(self):
        value = draft()
        value["overview"] = "Unknown [source:S999]"
        result = self.feedback(value)
        self.assertEqual(["S999"], result["unknown_source_ids"])
        self.assertFalse(result["coverage_assessable"])
        issue = next(row for row in result["issues"] if row["code"] == "unknown_source")
        self.assertEqual("overview", issue["field"])
        self.assertEqual(1, issue["unknown_source_count"])

    def test_safe_unknown_reference_ids_and_secrets_are_not_echoed(self):
        value = draft()
        secret = "-".join(("sk", "synthetic", "private", "value"))
        url = "://".join(("https", "host.invalid/private"))
        value["overview"] = f"Unknown [source:{secret}] [source:{url}]"
        value["title"] = secret + "\n"
        value["concepts"][0]["name"] = secret + "\n"
        value["relations"] = [{"from": secret, "to": url, "reason": secret}]
        result = self.feedback(value)
        encoded = json.dumps(result)
        self.assertNotIn(secret, encoded)
        self.assertNotIn(url, encoded)
        self.assertNotIn("https://", encoded)
        self.assertEqual([], result["unknown_source_ids"])
        self.assertEqual(2, result["unknown_source_count"])
        self.assertFalse(result["coverage_assessable"])

    def test_unknown_source_indexes_and_declarations_are_reported(self):
        value = draft()
        value["covered_documents"].append("S999")
        value["concepts"][0]["source_ids"].append("S998")
        result = self.feedback(value)
        self.assertEqual(["S998", "S999"], result["unknown_source_ids"])
        self.assertFalse(result["coverage_assessable"])
        self.assertTrue(any(row["field"] == "covered_documents" and
                            row["code"] == "unknown_source" for row in result["issues"]))

    def test_non_list_concepts_return_the_actual_type(self):
        value = draft()
        value["concepts"] = {"count": 2}
        result = self.feedback(value)
        self.assertEqual("object", result["actual"]["concept_type"])
        self.assertIsNone(result["actual"]["concept_count"])
        self.assertFalse(result["coverage_assessable"])
        self.assertTrue(any(row["field"] == "concepts" and row["code"] == "type"
                            for row in result["issues"]))

    def test_alias_count_text_lengths_and_relation_limit_are_precise(self):
        value = draft()
        value["overview"] = "x" * 901
        value["concepts"][0]["aliases"] = ["alias"] * 9
        value["concepts"][0]["markdown"] = "x" * 1401
        value["relations"] = [
            {"from": "Concept 1", "to": "Concept 2", "reason": "[source:S001]"}
        ] * 31
        result = self.feedback(value)
        lookup = {(row["field"], row["code"]): row for row in result["issues"]}
        self.assertEqual(901, lookup[("overview", "text_length")]["actual_chars"])
        self.assertEqual(9, lookup[("concepts[0].aliases", "count_range")]["actual_count"])
        self.assertEqual(1401, lookup[("concepts[0].markdown", "text_length")]["actual_chars"])
        self.assertEqual(31, lookup[("relations", "count_range")]["actual_count"])
        self.assertEqual(31, result["actual"]["relation_count"])

    def test_duplicate_names_and_invalid_relation_endpoints_are_reported_by_position(self):
        value = draft()
        value["concepts"][1]["name"] = value["concepts"][0]["name"]
        value["relations"] = [{"from": "Missing", "to": "Concept 1", "reason": "[source:S001]"}]
        result = self.feedback(value)
        self.assertTrue(any(row["field"] == "concepts[1].name" and
                            row["code"] == "duplicate_concept" for row in result["issues"]))
        self.assertTrue(any(row["field"] == "relations[0].from" and
                            row["code"] == "unknown_concept" for row in result["issues"]))
        self.assertNotIn("Missing", json.dumps(result))

    def test_missing_declared_source_diff_is_independent_of_concept_coverage(self):
        value = draft()
        value["covered_documents"] = ["S001"]
        result = self.feedback(value)
        self.assertEqual(["S002"], result["missing_declared_source_ids"])
        self.assertEqual([], result["missing_concept_source_ids"])

    def test_malformed_json_does_not_leak_a_raw_response_fragment(self):
        secret = "-".join(("sk", "synthetic", "response"))
        raw = '{"title":' + json.dumps(secret) + ","
        result = extract_safe_validation_feedback(raw, {"S001"})
        self.assertEqual("invalid_json", result["json_status"])
        self.assertFalse(result["coverage_assessable"])
        self.assertNotIn(secret, json.dumps(result))

    def test_fenced_json_is_accepted_like_the_existing_validator_parser(self):
        value = draft()
        result = extract_safe_validation_feedback(
            "```json\n" + json.dumps(value) + "\n```", {"S001", "S002"})
        self.assertEqual("valid_object", result["json_status"])
        self.assertEqual([], result["issues"])

    def test_invalid_response_types_roots_and_oversize_have_safe_diagnostics(self):
        for raw, status in ((None, "invalid_response_type"),
                            ("[]", "invalid_root_type"),
                            ("x" * 60001, "response_too_long")):
            with self.subTest(status=status):
                result = extract_safe_validation_feedback(raw, {"S001"})
                self.assertEqual(status, result["json_status"])
                self.assertFalse(result["coverage_assessable"])
                json.dumps(result, allow_nan=False)

    def test_invalid_nested_types_do_not_crash_or_treat_bool_as_count(self):
        value = draft()
        value["covered_documents"] = True
        value["concepts"] = [True, {"name": None, "aliases": None,
                                    "markdown": None, "source_ids": True}]
        value["relations"] = [False]
        result = self.feedback(value)
        self.assertFalse(result["coverage_assessable"])
        self.assertEqual("boolean", result["actual"]["covered_documents_type"])
        self.assertGreater(len(result["issues"]), 5)
        json.dumps(result, allow_nan=False)

    def test_feedback_is_deterministic_and_returns_new_mutable_containers(self):
        value = json.dumps(draft())
        first = extract_safe_validation_feedback(value, {"S002", "S001"})
        second = extract_safe_validation_feedback(value, {"S001", "S002"})
        self.assertEqual(first, second)
        first["limits"]["concept_count"]["maximum"] = 100
        self.assertEqual(20, second["limits"]["concept_count"]["maximum"])

    def test_unsafe_allowed_identifiers_are_omitted_and_counted_without_echo(self):
        result = extract_safe_validation_feedback("{}", {"S001", "https://private.invalid"})
        self.assertEqual(["S001"], result["allowed_source_ids"])
        self.assertEqual(1, result["invalid_allowed_source_count"])
        self.assertNotIn("https://", json.dumps(result))

    def test_real_data_structure_shapes_explain_draft_coverage_and_repair_count(self):
        allowed = {f"S{i:03d}" for i in range(1, 38)}
        for count, missing in (
                (19, {"S002", "S027", "S031", "S033"}),
                (21, {"S002", "S031", "S033"})):
            value = draft(count)
            value["covered_documents"] = sorted(allowed)
            cited = sorted(allowed - missing)
            for index, item in enumerate(value["concepts"]):
                assigned = cited[index::count]
                item["markdown"] = "Explanation " + " ".join(
                    f"[source:{source}]" for source in assigned)
                item["source_ids"] = assigned
            if count == 21:
                value["concepts"][19]["markdown"] += " Tuple <V,E>"
            with self.subTest(concept_count=count):
                with self.assertRaises(CompiledKnowledgeError):
                    validate_wiki(value, allowed)
                result = self.feedback(value, allowed)
                self.assertEqual(count, result["actual"]["concept_count"])
                self.assertEqual(len(allowed - missing),
                                 result["actual"]["concept_cited_source_count"])
                self.assertEqual(sorted(missing), result["missing_concept_source_ids"])
                count_errors = [row for row in result["issues"]
                                if row["field"] == "concepts" and row["code"] == "count_range"]
                self.assertEqual(count > 20, bool(count_errors))
                if count == 21:
                    unsafe = next(row for row in result["issues"]
                                  if row["field"] == "concepts[19].markdown" and
                                  row["code"] == "unsafe_format")
                    self.assertIn("LaTeX", unsafe["instruction"])
                    self.assertFalse(result["coverage_assessable"])

    def test_real_macro_repair_keeps_the_same_12_missing_sources(self):
        allowed = {f"S{i:03d}" for i in range(1, 37)}
        missing = {"S007", "S008", "S013", "S015", "S018", "S019",
                   "S020", "S025", "S026", "S028", "S033", "S036"}
        value = draft(17)
        value["covered_documents"] = sorted(allowed)
        cited = sorted(allowed - missing)
        for index, item in enumerate(value["concepts"]):
            assigned = cited[index::17]
            item["markdown"] = "Explanation " + " ".join(
                f"[source:{source}]" for source in assigned)
            item["source_ids"] = assigned
        original = self.feedback(value, allowed)
        repaired = copy.deepcopy(value)
        repaired["overview"] += " Rewritten outline."
        for item in repaired["concepts"]:
            item["source_ids"] = list(item["source_ids"])
        feedback = self.feedback(repaired, allowed)
        self.assertEqual(17, feedback["actual"]["concept_count"])
        self.assertEqual(36, feedback["actual"]["covered_documents_count"])
        self.assertEqual(24, feedback["actual"]["concept_cited_source_count"])
        self.assertEqual(sorted(missing), feedback["missing_concept_source_ids"])
        self.assertEqual(original["missing_concept_source_ids"],
                         feedback["missing_concept_source_ids"])
        self.assertFalse(any(row["code"] == "count_range" for row in feedback["issues"]))

    def test_many_malformed_concepts_bound_feedback_without_hiding_total_issues(self):
        value = draft()
        value["concepts"] = [None] * 400
        result = self.feedback(value)
        self.assertEqual(400, result["actual"]["concept_count"])
        self.assertEqual(200, len(result["issues"]))
        self.assertGreater(result["issue_count"], 400)
        self.assertTrue(result["issues_truncated"])

    def test_exact_validator_boundaries_remain_valid(self):
        value = draft(20)
        value["title"] = "x" * 80
        citation = "[source:S001]"
        value["overview"] = "x" * (900 - len(citation)) + citation
        for item in value["concepts"]:
            item["aliases"] = ["a" * 80] * 8
            citation = f"[source:{item['source_ids'][0]}]"
            item["markdown"] = "x" * (1400 - len(citation)) + citation
        citation = "[source:S001]"
        value["relations"] = [
            {"from": "Concept 1", "to": "Concept 2",
             "reason": "x" * (240 - len(citation)) + citation}
        ] * 30
        allowed = set(value["covered_documents"])
        validate_wiki(value, allowed)
        result = self.feedback(value, allowed)
        self.assertEqual([], result["issues"])
        self.assertTrue(result["coverage_assessable"])

    def test_actual_cached_numeric_angle_token_is_math_and_keeps_citation(self):
        value = draft()
        numeric = '<1，m>'
        value["concepts"][0]["markdown"] = "Mathematical bounds " + numeric + " [source:S001]"
        validate_wiki(value, {"S001", "S002"})
        result = self.feedback(value)
        self.assertEqual([], result["issues"])
        self.assertTrue(result["coverage_assessable"])

    def test_math_angles_starting_with_number_space_minus_or_tex_are_allowed(self):
        expressions = ("x<0 and y>0", "x< 0 and y>0", "x<-1 and y>1", r"x<\\alpha and y>0")
        for expression in expressions:
            with self.subTest(expression=expression):
                value = draft()
                value["concepts"][0]["markdown"] = expression + " [source:S001]"
                validate_wiki(value, {"S001", "S002"})
                self.assertEqual([], self.feedback(value)["issues"])

    def test_real_html_declarations_urls_images_and_letter_angle_tuples_remain_rejected(self):
        forbidden = ("<script>alert(1)</script>", "<img src=x>", "<div>text</div>",
                     "<!-- comment -->", "<!DOCTYPE html>", "<?xml version=\"1.0\"?>",
                     "</div>", "<V,E>", "://".join(("https", "host.invalid")),
                     "![image](asset.png)")
        for markup in forbidden:
            with self.subTest(markup=markup):
                value = draft()
                value["concepts"][0]["markdown"] = markup + " [source:S001]"
                with self.assertRaises(CompiledKnowledgeError):
                    validate_wiki(value, {"S001", "S002"})
                self.assertTrue(any(row["code"] == "unsafe_format"
                                    for row in self.feedback(value)["issues"]))

    def test_numeric_angle_in_source_label_is_still_invalid(self):
        value = draft()
        value["concepts"][0]["name"] = "Bounds " + '<1，m>'
        with self.assertRaises(CompiledKnowledgeError):
            validate_wiki(value, {"S001", "S002"})
        self.assertTrue(any(row["field"] == "concepts[0].name" and
                            row["code"] == "unsafe_format" for row in self.feedback(value)["issues"]))


class WikiSemanticReviewContractTests(unittest.TestCase):
    def feedback(self, value, allowed=None):
        from sjtu_learning_assistant.wiki_model_contract import extract_safe_review_feedback
        return extract_safe_review_feedback(value, allowed or {f"S{i:03d}" for i in range(1, 7)})

    def review(self):
        return {"approved": False, "covered_documents": [f"S{i:03d}" for i in range(1, 7)],
                "issues": ["Money neutrality cites S002; its supporting source is S005.",
                           "The monetary policy relation must use evidence in S005.",
                           "Frictional unemployment omits matching evidence in S002."]}

    def test_actual_three_issue_rejection_is_actionable_without_changing_input(self):
        import copy
        value = self.review()
        before = copy.deepcopy(value)
        result = self.feedback(value)
        self.assertTrue(result["actionable"])
        self.assertIs(False, result["approved"])
        self.assertEqual(3, result["issue_count"])
        self.assertEqual(value["issues"], result["issues"])
        self.assertTrue(result["coverage_complete"])
        self.assertTrue(result["requires_independent_review"])
        self.assertEqual(before, value)
        json.dumps(result, allow_nan=False)

    def test_known_partial_coverage_allows_revision_and_never_approves_publication(self):
        value = self.review()
        value["covered_documents"] = ["S002", "S005"]
        result = self.feedback(value)
        self.assertTrue(result["actionable"])
        self.assertFalse(result["coverage_complete"])
        self.assertEqual(["S001", "S003", "S004", "S006"], result["missing_source_ids"])
        self.assertIs(False, result["approved"])
        value["approved"] = True
        value["issues"] = []
        approved_partial = self.feedback(value)
        self.assertFalse(approved_partial["actionable"])
        self.assertEqual("inconsistent_approval", approved_partial["review_status"])

    def test_approved_complete_review_does_not_request_semantic_repair(self):
        value = self.review()
        value.update(approved=True, issues=[])
        result = self.feedback(value)
        self.assertFalse(result["actionable"])
        self.assertEqual("approved", result["review_status"])

    def test_unknown_coverage_and_unknown_issue_references_never_trigger_repair(self):
        for location in ("coverage", "issue"):
            with self.subTest(location=location):
                value = self.review()
                if location == "coverage":
                    value["covered_documents"].append("S999")
                else:
                    value["issues"].append("Wrong support [source:S999].")
                result = self.feedback(value)
                self.assertFalse(result["actionable"])
                self.assertEqual(["S999"], result["unknown_source_ids"])
                self.assertEqual([], result["issues"])

    def test_arbitrary_unknown_reference_is_not_echoed(self):
        value = self.review()
        unknown = "-".join(("private", "opaque", "reference"))
        value["issues"] = ["Wrong support [source:" + unknown + "]."]
        result = self.feedback(value)
        self.assertFalse(result["actionable"])
        self.assertEqual(1, result["unknown_source_count"])
        self.assertNotIn(unknown, json.dumps(result))

    def test_duplicates_nonlists_and_nonboolean_approval_are_rejected(self):
        for field, replacement in (("approved", "false"), ("approved", 0),
                                   ("covered_documents", ["S001", "S001"]),
                                   ("covered_documents", True), ("issues", "incorrect"),
                                   ("issues", [None]), ("issues", ["  "]), ("issues", ["!!!"])):
            with self.subTest(field=field):
                value = self.review()
                value[field] = replacement
                self.assertFalse(self.feedback(value)["actionable"])

    def test_issue_count_and_character_limits_are_exact_and_bounded(self):
        value = self.review()
        value["issues"] = ["Evidence " + "word " * 238 + "x"] * 16
        self.assertTrue(self.feedback(value)["actionable"])
        value["issues"].append("Another issue.")
        result = self.feedback(value)
        self.assertFalse(result["actionable"])
        self.assertEqual(17, result["issue_count"])
        self.assertLessEqual(len(result["issues"]), 16)
        value["issues"] = ["x" * 1201]
        self.assertFalse(self.feedback(value)["actionable"])

    def test_unsafe_feedback_does_not_echo_urls_credentials_or_html(self):
        unsafe = ("://".join(("https", "private.invalid/path")),
                  "-".join(("sk", "synthetic", "private", "value")),
                  " ".join(("Bearer", "unit" * 8)), "<script>test</script>",
                  "![image](asset.png)", "X" * 40)
        for text in unsafe:
            with self.subTest(kind=len(text)):
                value = self.review()
                value["issues"] = ["Wrong evidence " + text]
                result = self.feedback(value)
                self.assertFalse(result["actionable"])
                self.assertEqual([], result["issues"])
                self.assertNotIn(text, json.dumps(result))
                self.assertEqual(1, result["unsafe_issue_count"])

    def test_mathematical_feedback_is_preserved_for_revision(self):
        value = self.review()
        value["issues"] = ["The sign x<0 and y>0 is reversed; verify against S005."]
        result = self.feedback(value)
        self.assertTrue(result["actionable"])
        self.assertEqual(value["issues"], result["issues"])

    def test_malformed_or_oversize_responses_do_not_echo_raw_fragments(self):
        from sjtu_learning_assistant.wiki_model_contract import extract_safe_review_feedback
        secret = "-".join(("private", "response", "fragment"))
        for raw in (None, "[]", '{"issues":"' + secret, "x" * 60001):
            with self.subTest(kind=type(raw).__name__):
                result = extract_safe_review_feedback(raw, {"S001"})
                self.assertFalse(result["actionable"])
                self.assertNotIn(secret, json.dumps(result))
                json.dumps(result, allow_nan=False)

    def test_empty_rejection_and_inconsistent_approval_are_not_actionable(self):
        value = self.review()
        value["issues"] = []
        self.assertEqual("rejected_without_issues", self.feedback(value)["review_status"])
        value = self.review()
        value["approved"] = True
        self.assertEqual("inconsistent_approval", self.feedback(value)["review_status"])


class WikiOverviewFeedbackTests(unittest.TestCase):
    def test_all_concepts_cover_sources_but_overview_missing_citation_is_reported(self):
        value = draft(6)
        value["overview"] = "A coherent map without a source citation."
        allowed = set(value["covered_documents"])
        with self.assertRaises(CompiledKnowledgeError):
            validate_wiki(value, allowed)
        feedback = extract_safe_validation_feedback(json.dumps(value), allowed)
        self.assertEqual(6, feedback["actual"]["concept_cited_source_count"])
        self.assertEqual([], feedback["missing_concept_source_ids"])
        self.assertEqual([{"field": "overview", "code": "missing_citation"}], feedback["issues"])
        self.assertFalse(feedback["coverage_assessable"])


class WikiStructuralRepairContractTests(unittest.TestCase):
    def transactional(self):
        value = draft()
        value["concepts"][1].update(
            name="Classroom record scope",
            markdown=("This excerpt records paper distribution and attendance confirmation; "
                      "it does not contain a substantive teaching topic. [source:S002]"))
        value["overview"] = ("Course ideas are recorded in the study material [source:S001]; "
                             "another excerpt only documents classroom interaction [source:S002].")
        return value

    def test_supported_transactional_scope_is_a_real_cited_topic(self):
        value = self.transactional()
        validate_wiki(value, {"S001", "S002"})
        feedback = extract_safe_validation_feedback(json.dumps(value), {"S001", "S002"})
        self.assertEqual([], feedback["issues"])
        self.assertEqual([], feedback["missing_concept_source_ids"])
        self.assertEqual(2, feedback["actual"]["concept_cited_source_count"])

    def test_source_list_cannot_replace_factual_transactional_body_citation(self):
        value = self.transactional()
        value["concepts"][1]["markdown"] = "This excerpt only contains classroom interaction."
        with self.assertRaises(CompiledKnowledgeError):
            validate_wiki(value, {"S001", "S002"})
        feedback = extract_safe_validation_feedback(json.dumps(value), {"S001", "S002"})
        self.assertEqual(["S002"], feedback["missing_concept_source_ids"])
        self.assertTrue(any(row["field"] == "concepts[1].markdown" and
                            row["code"] == "missing_citation" for row in feedback["issues"]))

    def test_overview_revision_can_preserve_all_existing_concept_bodies(self):
        import copy
        value = draft()
        value["overview"] = "An uncited course outline."
        concepts = copy.deepcopy(value["concepts"])
        with self.assertRaises(CompiledKnowledgeError):
            validate_wiki(value, {"S001", "S002"})
        value["overview"] = "The material introduces the first course topic [source:S001]."
        validate_wiki(value, {"S001", "S002"})
        self.assertEqual(concepts, value["concepts"])
        self.assertEqual([], extract_safe_validation_feedback(
            json.dumps(value), {"S001", "S002"})["issues"])


if __name__ == "__main__":
    unittest.main()
