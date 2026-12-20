import tempfile
import unittest
from pathlib import Path

from sjtu_learning_assistant.current_term_md_conversion import convert_local


class AdditionalFoundationTextTests(unittest.TestCase):
    def test_course_code_and_notebook_preserve_complete_original(self):
        cases = {
            ".sql": "SELECT * FROM students;\n-- 作业二\n",
            ".css": ".course { color: red; }\n",
            ".html": "<html><script>window.data = 1</script><p>课程</p></html>",
            ".ipynb": '{"cells":[{"cell_type":"code","source":["print(1)"]}],"nbformat":4}',
        }
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for index, (suffix, content) in enumerate(cases.items()):
                with self.subTest(suffix=suffix):
                    source = root / ("course" + suffix)
                    source.write_text(content, encoding="utf-8")
                    original = source.read_bytes()
                    destination = root / str(index)
                    result = convert_local(source, source.name, destination)
                    markdown = (destination / result["md"]).read_text(encoding="utf-8")
                    self.assertIn(content, markdown)
                    self.assertIn("未进行 AI 总结或审校", markdown)
                    self.assertEqual(source.read_bytes(), original)
