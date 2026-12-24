import contextlib
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from dev_clean import GUIDANCE, export, git, project, refresh, verify


class CleanTest(unittest.TestCase):
    def test_formats(self):
        cases = {
            "a.py": (
                b'#!/usr/bin/python\n"""module"""\nclass A:\n    """docs"""\n    x = "#"  # note\n    """description"""\n    def f(self):\n        """empty"""\n',
                b'#!/usr/bin/python\nclass A:\n    x = "#"\n\n    def f(self):\n        pass\n',
            ),
            "a.jsx": (
                b'/** docs */\nconst s = <b>{/* note */}{"//"}</b>; // note\n',
                b'const s = <b>{"//"}</b>;\n',
            ),
            "a.sh": (b'#!/bin/sh\necho "#" # note\n', b'#!/bin/sh\necho "#"\n'),
            "a.yml": (
                b'run: |\n  # note\n  echo "#"\nname: "#" # note\n',
                b'run: |\n  echo "#"\nname: "#"\n',
            ),
            "a.html": (b"<!-- note -->\n<p>ok</p>", b"<p>ok</p>"),
            "a.css": (b'a { content: "/*"; } /* note */', b'a { content: "/*"; }'),
            "pyproject.toml": (b'readme = "README.md"\nname = "#"\n', b'name = "#"\n'),
            "nested/README.MD": (b"docs", None),
            "AGENTS.md": (b"old", GUIDANCE),
        }
        for path, (before, after) in cases.items():
            with self.subTest(path=path):
                self.assertEqual(project(path, before, Counter()), after)
                if after is not None:
                    self.assertEqual(project(path, after, Counter()), after)
        with self.assertRaises(ValueError):
            project("unknown.xyz", b"", Counter())

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        repo = Path(tmp, "repo")
        repo.mkdir()
        self.enterContext(contextlib.chdir(repo))
        git("init", "-q", "-b", "main")
        git("config", "user.name", "Test")
        git("config", "user.email", "test@example.org")

    def baseline(self):
        Path("README.md").write_text("keep")
        Path("AGENTS.md").write_text("original")
        Path("a.py").write_text(
            'def f():\n    """keep"""\n    x = 1  # keep\n    y = 2\n    return x + y\n'
        )
        git("add", ".")
        git("commit", "-qm", "source")
        clean = refresh(None)
        self.assertEqual(clean, refresh(clean))
        git("branch", "dev-clean", clean)
        git("switch", "-qc", "feature", clean)
        verify("HEAD")
        self.assertFalse(Path("README.md").exists())

    def test_round_trip(self):
        self.baseline()
        Path("a.py").write_text(Path("a.py").read_text().replace("x + y", "x - y"))
        git("commit", "-qam", "edit")
        Path("new.js").write_text("const n = 1;\n")
        git("add", ".")
        git("commit", "-qm", "add")
        export("example", ".", "dev-clean")
        self.assertEqual(git("rev-parse", "pr/example^"), git("rev-parse", "main"))
        self.assertEqual(
            git("show", "pr/example:a.py"),
            git("show", "main:a.py").replace("x + y", "x - y"),
        )
        self.assertEqual(git("show", "pr/example:README.md"), "keep")
        self.assertEqual(git("show", "pr/example:AGENTS.md"), "original")
        self.assertEqual(git("show", "pr/example:new.js"), "const n = 1;")
        self.assertEqual(git("branch", "--show-current"), "feature")

    def test_inline_comment_needs_review(self):
        self.baseline()
        Path("a.py").write_text(Path("a.py").read_text().replace("x = 1", "x = 9"))
        git("commit", "-qam", "change a commented line")
        with self.assertRaisesRegex(SystemExit, "Resolve"):
            export("inline", ".", "dev-clean")
        self.assertEqual(git("rev-parse", "pr/inline"), git("rev-parse", "main"))
        pending = Path("../stitch-pr-inline/a.py").read_text()
        self.assertIn("x = 1  # keep", pending)
        self.assertIn("x = 9", pending)

    def test_reject_new_prose(self):
        self.baseline()
        Path("notes.md").write_text("unwanted")
        Path("a.py").write_text("# new comment\n" + Path("a.py").read_text())
        git("add", ".")
        git("commit", "-qm", "notes")
        with self.assertRaisesRegex(SystemExit, "Cleanup required") as failure:
            export("notes", ".", "dev-clean")
        self.assertIn("a.py", str(failure.exception))
        self.assertIn("notes.md", str(failure.exception))

    def test_conflict(self):
        self.baseline()
        for branch, value in (("main", "3"), ("feature", "4")):
            git("switch", "-q", branch)
            Path("a.py").write_text(
                Path("a.py").read_text().replace("x = 1", f"x = {value}")
            )
            git("commit", "-qam", "edit")
        with self.assertRaisesRegex(SystemExit, "Resolve"):
            export("conflict", ".", "dev-clean")
        self.assertEqual(git("rev-parse", "pr/conflict"), git("rev-parse", "main"))

    def test_rename_and_delete(self):
        self.baseline()
        git("mv", "a.py", "renamed.py")
        git("commit", "-qm", "rename")
        export("rename", ".", "dev-clean")
        self.assertEqual(git("show", "pr/rename:renamed.py"), git("show", "main:a.py"))
        git("rm", "renamed.py")
        git("commit", "-qm", "delete")
        with self.assertRaisesRegex(SystemExit, "Resolve|Documentation removed"):
            export("delete", ".", "dev-clean")
        self.assertEqual(git("rev-parse", "pr/delete"), git("rev-parse", "main"))

    def test_refresh(self):
        self.baseline()
        git("switch", "-q", "main")
        Path("b.js").write_text("// removed\nconst y = 2;\n")
        git("add", ".")
        git("commit", "-qm", "update")
        new = refresh("dev-clean")
        self.assertEqual(git("rev-parse", new + "^"), git("rev-parse", "dev-clean"))
        self.assertEqual(git("show", new + ":b.js"), "const y = 2;")
        with self.assertRaises(SystemExit):
            verify("main")
