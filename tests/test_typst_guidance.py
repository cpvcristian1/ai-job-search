"""Guards for the Typst authoring guidance and the example documents.

Typst is the document toolchain of this fork, so the guidance and the
examples are the only place a test can catch a rule the agent would get
wrong. Each guard below fails on a defect that would otherwise reach a
compiled CV:

- A missing example document, or two of them (the LaTeX ones are gone; keep
  exactly one stock CV and one stock cover letter).
- Guidance that does not name the characters that start a Typst mode (`#`,
  `$`, `*`, `@`), or that teaches the LaTeX escape table instead.
- Guidance that claims a bare bracket swallows its content. It does not:
  brackets are literal in markup, and a compile test proved it. A guard on
  the false claim keeps it from creeping back in.
- Guidance that still sends the agent to a TeX distribution (lualatex,
  xelatex, moderncv, cover.cls) - every command there fails on a machine
  that only installed Typst.
- A compile command that forgets `--font-path fonts`: Typst does not
  auto-discover project fonts, so the CV would render in a fallback face.
- A date range written with a double hyphen: Typst ligates it into an en
  dash, and an ATS that splits ranges on U+002D drops the date.
- An example that does not compile, or whose text layer does not carry the
  contact details, the section headings, or the placeholder bullets.
"""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO / ".claude" / "skills" / "job-application-assistant"
CV_TEMPLATES = SKILL_DIR / "05-cv-templates.md"
COVER_TEMPLATES = SKILL_DIR / "06-cover-letter-templates.md"
APPLY = REPO / ".claude" / "commands" / "apply.md"
EXAMPLE_CV = REPO / "cv" / "main_example.typ"
EXAMPLE_COVER = REPO / "cover_letters" / "cover_example.typ"
FONTS_DIR = REPO / "fonts"

# The escapes the guidance must document: these characters start a Typst mode
# and change the rendered text when they are left bare.
REQUIRED_ESCAPES = ["\\#", "\\$", "\\*", "\\@"]

# Toolchain names that must not appear in the authoring guidance: the repo
# compiles with Typst, and an instruction to run lualatex fails on a machine
# with no TeX distribution - which is every machine that only installed
# Typst.
DEAD_TOOLCHAIN = ["lualatex", "xelatex", "pdflatex", "moderncv", "cover.cls"]


def section(text, heading):
    """Return the body of a markdown section up to the next heading."""
    pattern = re.compile(
        rf"^#+ {re.escape(heading)}[^\n]*\n(.*?)(?=^#+ |\Z)",
        re.MULTILINE | re.DOTALL,
    )
    match = pattern.search(text)
    return match.group(1) if match else None


class TestExampleDocumentsExist(unittest.TestCase):
    """The stock documents are Typst, and the fonts they need are bundled."""

    def test_cv_example_is_typst(self):
        self.assertTrue(EXAMPLE_CV.is_file(), f"missing {EXAMPLE_CV}")
        self.assertFalse(
            (REPO / "cv" / "main_example.tex").exists(),
            "the LaTeX example is gone; keep exactly one stock CV",
        )

    def test_cover_example_is_typst(self):
        self.assertTrue(EXAMPLE_COVER.is_file(), f"missing {EXAMPLE_COVER}")
        self.assertFalse(
            (REPO / "cover_letters" / "cover_example.tex").exists(),
            "the LaTeX example is gone; keep exactly one stock cover letter",
        )

    def test_fonts_are_bundled(self):
        fonts = list(FONTS_DIR.glob("*")) if FONTS_DIR.is_dir() else []
        names = {p.stem.lower() for p in fonts}
        self.assertTrue(
            any(name.startswith("lato") for name in names),
            f"no Lato font in {FONTS_DIR} - the templates need a bundled face",
        )


class TestSpecialCharacterGuidance(unittest.TestCase):
    """The guidance must name the characters that start a Typst mode."""

    def assert_escapes_documented(self, path):
        body = section(path.read_text(encoding="utf-8"), "Typst Special Characters")
        self.assertIsNotNone(
            body, f"{path.name} has no 'Typst Special Characters' section"
        )
        missing = [esc for esc in REQUIRED_ESCAPES if esc not in body]
        self.assertEqual(
            missing,
            [],
            f"{path.name}'s special-characters section is missing: {missing}",
        )

    def test_cv_guide_documents_the_escapes(self):
        self.assert_escapes_documented(CV_TEMPLATES)

    def test_cover_guide_documents_the_escapes(self):
        self.assert_escapes_documented(COVER_TEMPLATES)

    def test_cv_guide_does_not_claim_brackets_swallow_content(self):
        """A compile test showed brackets are literal in markup.

        The earlier version of this guide taught the opposite, and an agent
        following it would escape brackets everywhere and hunt for a bug
        that does not exist.
        """
        body = section(
            CV_TEMPLATES.read_text(encoding="utf-8"), "Typst Special Characters"
        )
        self.assertIsNotNone(body)
        self.assertRegex(
            body,
            re.compile(r"literal", re.IGNORECASE),
            "the guide must state that brackets are literal in markup",
        )
        self.assertNotRegex(
            body,
            re.compile(r"bracket.{0,80}(swallow|drop its content)", re.IGNORECASE),
            "brackets do not swallow content in Typst; the guide must not say so",
        )


class TestDeadToolchainIsGone(unittest.TestCase):
    """No guidance may send the agent to a TeX distribution."""

    def assert_no_dead_toolchain(self, path):
        text = path.read_text(encoding="utf-8")
        found = [name for name in DEAD_TOOLCHAIN if name.lower() in text.lower()]
        self.assertEqual(
            found,
            [],
            f"{path.name} still mentions {found} - the repo compiles with "
            "Typst, and these commands fail without a TeX distribution",
        )

    def test_cv_guide_has_no_dead_toolchain(self):
        self.assert_no_dead_toolchain(CV_TEMPLATES)

    def test_cover_guide_has_no_dead_toolchain(self):
        self.assert_no_dead_toolchain(COVER_TEMPLATES)

    def test_apply_command_has_no_dead_toolchain(self):
        self.assert_no_dead_toolchain(APPLY)


class TestCompileCommandCarriesTheFontPath(unittest.TestCase):
    """`typst compile` without --font-path renders a fallback face."""

    def assert_font_path_in_compile_command(self, path):
        text = path.read_text(encoding="utf-8")
        commands = re.findall(r"typst compile[^\n`]*", text)
        self.assertTrue(
            commands, f"{path.name} has no typst compile command documented"
        )
        without = [cmd for cmd in commands if "--font-path" not in cmd]
        self.assertEqual(
            without,
            [],
            "Typst does not auto-discover project fonts; a compile command "
            "without --font-path fonts renders the CV in a fallback face:\n"
            + "\n".join(without),
        )

    def test_cv_guide_compile_command_has_the_font_path(self):
        self.assert_font_path_in_compile_command(CV_TEMPLATES)

    def test_cover_guide_compile_command_has_the_font_path(self):
        self.assert_font_path_in_compile_command(COVER_TEMPLATES)

    def test_apply_compile_command_has_the_font_path(self):
        self.assert_font_path_in_compile_command(APPLY)


class TestAsciiDateRanges(unittest.TestCase):
    """A double hyphen becomes an en dash, and ATS drops the date."""

    def assert_no_double_hyphen_dates(self, path):
        offending = [
            f"{path.name}:{lineno}: {line.strip()}"
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if re.search(r"\d{4}--\d{4}", line)
        ]
        self.assertEqual(
            offending,
            [],
            "a double hyphen in a date range renders as an en dash, which an "
            "ATS that splits ranges on U+002D drops:\n" + "\n".join(offending),
        )

    def test_cv_example_uses_ascii_date_ranges(self):
        self.assert_no_double_hyphen_dates(EXAMPLE_CV)

    def test_cover_example_uses_ascii_date_ranges(self):
        self.assert_no_double_hyphen_dates(EXAMPLE_COVER)


@unittest.skipIf(shutil.which("typst") is None, "typst is not installed")
class TestExamplesCompile(unittest.TestCase):
    """The stock documents must compile and expose a clean ATS text layer."""

    def compile_example(self, source):
        out = source.with_suffix(".pdf")
        result = subprocess.run(
            [
                "typst",
                "compile",
                "--font-path",
                str(FONTS_DIR),
                str(source),
                str(out),
            ],
            cwd=REPO,
            capture_output=True,
            text=True,
        )
        self.assertEqual(
            result.returncode,
            0,
            f"typst failed on {source.name}:\n{result.stdout}\n{result.stderr}",
        )
        self.assertNotIn(
            "unknown font family",
            result.stderr,
            "the bundled fonts were not found; the --font-path argument is wrong",
        )
        return out

    def verify(self, pdf, *args):
        result = subprocess.run(
            ["python", "tools/verify_pdf.py", str(pdf), *args],
            cwd=REPO,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_cv_example_compiles_with_readable_text(self):
        pdf = self.compile_example(EXAMPLE_CV)
        try:
            self.verify(
                pdf,
                "--pages",
                "1",
                "--contains",
                "[your.email@example.com]",
                "--contains",
                "Professional Experience",
                "--contains",
                "[Skill Category 1]",
                "--contains",
                "[Job Title]",
                "--source",
                str(EXAMPLE_CV),
            )
        finally:
            pdf.unlink(missing_ok=True)

    def test_cover_example_compiles_to_one_page(self):
        pdf = self.compile_example(EXAMPLE_COVER)
        try:
            self.verify(
                pdf,
                "--pages",
                "1",
                "--contains",
                "your.email@example.com",
                "--contains",
                "Dear [Hiring Manager / Team]",
                "--source",
                str(EXAMPLE_COVER),
            )
        finally:
            pdf.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
