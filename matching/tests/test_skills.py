from django.test import SimpleTestCase

from matching.skills import detect_skills, score_skills


class SkillTests(SimpleTestCase):
    def test_actual_documents_change_the_result(self):
        target = detect_skills("Python, Django, Redis, Docker")
        first = score_skills(detect_skills("I build with Python and Django."), target)
        second = score_skills(detect_skills("I build with Redis, Docker, Python and Django."), target)
        self.assertEqual(first["skill_coverage_percent"], 50.0)
        self.assertEqual(second["skill_coverage_percent"], 100.0)
        self.assertEqual(first["missing_skills"], ["Docker", "Redis"])

    def test_aliases_and_word_boundaries(self):
        skills = detect_skills("Postgres, PostgreSQL, JS, JavaScript, Docker Compose, redis.\nrestful API")
        self.assertEqual(skills, ["Docker Compose", "JavaScript", "PostgreSQL", "Redis", "REST API"])
        self.assertNotIn("Java", skills)
        self.assertEqual(detect_skills("javascriptish restful policy"), [])

    def test_unicode_case_and_whitespace_normalization(self):
        self.assertEqual(detect_skills("Ｐｙｔｈｏｎ, DJANGO\n REST FRAMEWORK; C++; C#"), ["C#", "C++", "Django REST Framework", "Python"])

    def test_unknown_target_never_fabricates_score(self):
        result = score_skills(["Python"], detect_skills("Experience in creative ideation."))
        self.assertIsNone(result["skill_coverage_percent"])
        self.assertEqual(result["status"], "no_recognized_target_skills")
        self.assertEqual(result["matched_skills"], [])

    def test_unknown_resume_never_fills_default_skills(self):
        result = score_skills(detect_skills("I design ceramics."), ["Python", "Redis", "unknown"])
        self.assertEqual(result["skill_coverage_percent"], 0)
        self.assertEqual(result["missing_skills"], ["Python", "Redis"])
        self.assertNotIn("unknown", result["missing_skills"])

    def test_repetition_does_not_raise_score(self):
        self.assertEqual(detect_skills("Python " * 5000), ["Python"])
        self.assertEqual(score_skills(["Python"] * 100, ["Python", "Redis"])["skill_coverage_percent"], 50)
