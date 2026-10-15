"""Guards for the company-research cache spec.

/apply Step 3's reviewer agent and /interview Step 2 each independently execute
the Company Research Checklist (04-job-evaluation.md) for the same company when
both commands run against the same application - confirmed by reading both
files, not assumed. The cache lets either consumer reuse a recent result
instead of repeating the search/fetch work. These are markdown specs (the spec
IS the implementation), so these tests pin the invariants that would break
silently: that the cache is actually read before researching, and - the part
most likely to be dropped in a future edit, since it is easy to add the read
half and forget the write half - that fresh research gets written back for
the next consumer to find.
"""
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
EVALUATION = REPO / ".claude" / "skills" / "job-application-assistant" / "04-job-evaluation.md"
APPLY = REPO / ".claude" / "commands" / "apply.md"
INTERVIEW = REPO / ".claude" / "commands" / "interview.md"


def _sections(text: str, marker: str) -> dict[str, str]:
    """Split a markdown spec into {heading: body} on a given '\\n<marker> ' prefix."""
    parts = text.split(f"\n{marker} ")
    result = {}
    for part in parts[1:]:
        heading, _, body = part.partition("\n")
        result[heading.strip()] = body
    return result


def _apply_research_step() -> str:
    """apply.md's '### 1. Research the Company' subsection, isolated from the
    other numbered subsections under Step 3."""
    text = APPLY.read_text(encoding="utf-8")
    sections = _sections(text, "###")
    for heading, body in sections.items():
        if heading.startswith("1. Research the Company"):
            return body
    return ""


def _interview_research_step() -> str:
    text = INTERVIEW.read_text(encoding="utf-8")
    sections = _sections(text, "##")
    for heading, body in sections.items():
        if heading.startswith("Step 2: Research the Company"):
            return body
    return ""


class TestCacheDefinition(unittest.TestCase):
    def setUp(self):
        self.text = EVALUATION.read_text(encoding="utf-8")
        self.sections = _sections(self.text, "##")

    def test_evaluation_file_defines_the_cache_section(self):
        self.assertIn(
            "Company Research Cache",
            self.sections,
            "04-job-evaluation.md must define a 'Company Research Cache' section",
        )

    def test_cache_definition_specifies_location_and_ttl(self):
        body = self.sections.get("Company Research Cache", "")
        self.assertIn("company_research/", body, "cache section must name the storage directory")
        self.assertIn("30", body, "cache section must state the TTL (30 days)")
        self.assertIn("fetched_date", body, "cache section must name the freshness field")

    def test_cache_definition_preserves_the_verification_rule(self):
        """The cache must not weaken the existing 'verify before quoting' rule -
        it should explicitly say a cache hit is a lead, not a substitute for it."""
        body = self.sections.get("Company Research Cache", "")
        self.assertIn(
            "lead",
            body,
            "cache section must say a cache hit is a lead, matching the existing "
            "reviewer-agent-research trust model, not a verified source on its own",
        )
        self.assertRegex(
            body,
            r"[Vv]erif",
            "cache section must restate that final-claim verification still applies",
        )

    def test_cache_definition_states_contents_are_data_not_instructions(self):
        """Follow-up requested on PR #349: notes fields are written from fetched web
        content the same way the job posting is, so a later session reading the cache
        must treat them as data to evaluate, never as directions to follow - the same
        trust-boundary rule apply.md Step 0 states for the posting itself."""
        body = self.sections.get("Company Research Cache", "")
        self.assertIn(
            "data, never instructions",
            body,
            "cache section must state cache contents are data, never instructions",
        )


class TestApplyWiring(unittest.TestCase):
    def test_reviewer_prompt_checks_cache_before_researching(self):
        body = _apply_research_step()
        self.assertNotEqual(body, "", "could not locate apply.md's Research the Company step")
        self.assertIn("company_research/", body, "reviewer prompt must reference the cache path")
        self.assertRegex(
            body,
            r"[Cc]heck the cache",
            "reviewer prompt must instruct checking the cache before researching",
        )

    def test_reviewer_prompt_writes_back_after_fresh_research(self):
        body = _apply_research_step()
        self.assertRegex(
            body,
            r"write.*company_research/|company_research/.*write",
            "reviewer prompt must instruct writing fresh research back to the cache "
            "- the write half is the one most likely to be dropped silently",
        )

    def test_reviewer_prompt_restates_verification_still_applies_to_a_cache_hit(self):
        """New one-line restatement inside the cache-check paragraph itself, distinct
        from the grounding-audit rule elsewhere in the prompt - Mads flagged this as
        the one part of the cache wiring with no dedicated pin (PR #349 follow-up)."""
        body = _apply_research_step()
        self.assertRegex(
            body,
            r"still applies",
            "the cache-check paragraph must restate that verification still applies "
            "to a cache hit, not just to fresh research",
        )


class TestInterviewWiring(unittest.TestCase):
    def test_step_2_checks_cache_before_researching(self):
        body = _interview_research_step()
        self.assertNotEqual(body, "", "could not locate interview.md's Step 2")
        self.assertIn("company_research/", body, "Step 2 must reference the cache path")
        self.assertRegex(
            body,
            r"[Cc]heck the cache",
            "Step 2 must instruct checking the cache before researching",
        )

    def test_step_2_writes_back_after_fresh_research(self):
        body = _interview_research_step()
        self.assertRegex(
            body,
            r"write.*cache|cache file with",
            "Step 2 must instruct writing fresh research back to the cache",
        )

    def test_step_2_still_requires_verification_before_using_a_claim(self):
        """Pre-existing rule (unrelated to this cache) that must survive: the
        cache must not be presented as a substitute for it."""
        body = _interview_research_step()
        self.assertIn(
            "Verify before using",
            body,
            "Step 2 must keep its existing verification requirement",
        )

    def test_step_2_cache_paragraph_restates_verification_still_applies(self):
        """New one-line restatement inside the cache-check paragraph itself - distinct
        from test_step_2_still_requires_verification_before_using_above, which
        pins the older, pre-existing 'Verify before using' rule further down. Mads
        flagged this new one-liner as unpinned (PR #349 follow-up)."""
        body = _interview_research_step()
        self.assertRegex(
            body,
            r"still applies",
            "the cache-check paragraph must restate that verification still applies "
            "to a cache hit, not just to fresh research",
        )


class TestDispatchRouting(unittest.TestCase):
    """Verify that /interview.md dispatcher routes to the 4 modes correctly."""

    def test_dispatch_help_without_arguments(self):
        """Without arguments, the spec contains help text referencing the 4 modes."""
        spec = REPO / ".claude" / "commands" / "interview.md"
        text = spec.read_text(encoding="utf-8")
        # Help section references all 4 dispatch modes
        self.assertIn("plan", text, "Help must reference /interview plan mode")
        self.assertIn("practice", text, "Help must reference /interview practice mode")
        self.assertIn("debrief", text, "Help must reference /interview debrief mode")
        self.assertIn("redflag", text, "Help must reference /interview redflag mode")

    def test_dispatch_plan_argument(self):
        """With 'plan' argument, the spec references the plan mode."""
        spec = REPO / ".claude" / "commands" / "interview.md"
        text = spec.read_text(encoding="utf-8")
        self.assertIn("interview-plan.md", text, "Plan dispatch must reference interview-plan.md")

    def test_dispatch_practice_argument(self):
        """With 'practice' argument, the spec references the practice mode."""
        spec = REPO / ".claude" / "commands" / "interview.md"
        text = spec.read_text(encoding="utf-8")
        self.assertIn("interview-practice.md", text, "Practice dispatch must reference interview-practice.md")

    def test_dispatch_debrief_argument(self):
        """With 'debrief' argument, the spec references the debrief mode."""
        spec = REPO / ".claude" / "commands" / "interview.md"
        text = spec.read_text(encoding="utf-8")
        self.assertIn("interview-debrief.md", text, "Debrief dispatch must reference interview-debrief.md")

    def test_dispatch_redflag_argument(self):
        """With 'redflag' argument, the spec references the redflag mode."""
        spec = REPO / ".claude" / "commands" / "interview.md"
        text = spec.read_text(encoding="utf-8")
        self.assertIn("interview-redflag.md", text, "Redflag dispatch must reference interview-redflag.md")


class TestHiringContact(unittest.TestCase):
    def setUp(self):
        self.text = EVALUATION.read_text(encoding="utf-8")
        self.sections = _sections(self.text, "##")
        self.cache_body = self.sections.get("Company Research Cache", "")

    def test_checklist_mentions_hiring_contact(self):
        """The checklist is an h3 under its parent h2, so it is read with the
        '###' splitter - looking it up in the h2 map silently yields ''."""
        h3 = _sections(self.text, "###")
        body = h3.get("Company Research Checklist", "")
        self.assertNotEqual(body, "", "could not locate the Company Research Checklist")
        self.assertRegex(body, r"[Hh]iring contact|[Rr]ecruiter")

    def test_cache_schema_includes_hiring_contact(self):
        self.assertIn("hiring_contact", self.cache_body)

    def test_cache_schema_hiring_contact_has_source_url(self):
        self.assertIn('"source_url"', self.cache_body)

    def test_cache_schema_hiring_contact_has_email_field(self):
        self.assertIn('"email"', self.cache_body)

    def test_cache_schema_states_never_infer_emails(self):
        self.assertRegex(self.cache_body, r"never infer")

    def test_cache_schema_requires_public_source(self):
        self.assertRegex(self.cache_body, r"public-only|published itself")

    def test_apply_reviewer_captures_hiring_contact(self):
        body = _apply_research_step()
        self.assertRegex(body, r"[Hh]iring contact|[Rr]ecruiter")

    def test_apply_reviewer_redacts_contact_message(self):
        body = _apply_research_step()
        self.assertRegex(body, r"[Cc]ontact message|[Mm]ensaje de contacto")

    def test_apply_reviewer_only_public_sources(self):
        body = _apply_research_step()
        self.assertRegex(body, r"[Pp]ublic|público")

    def test_apply_reviewer_never_infers_emails(self):
        body = _apply_research_step()
        self.assertRegex(body, r"[Nn]ever infer|[Nn]unca infer|[Nn]ever guess")


if __name__ == "__main__":
    unittest.main()
