import argparse
import ast
import os
import re
import subprocess
import tempfile
from collections import Counter
from functools import cache
from pathlib import Path

from tree_sitter_language_pack import get_parser

GUIDANCE = b"""# Agent Instructions

- Prefer simple, straightforward solutions.
- Read the relevant code before making changes.
- Solve the actual problem with the smallest reasonable change.
- Avoid speculative abstractions and defensive programming for hypothetical failures.
- Handle real errors explicitly.
- Follow existing project conventions.
- Use descriptive names and readable code.
- Do not add comments, docstrings, or documentation.
- Prefer CLI commands and existing project tooling.
- Avoid unrelated changes and formatting.
- Run relevant tests and checks before finishing.
- Never expose secrets.
- Do not commit or push unless requested.
"""

LANGUAGES = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".html": "html",
    ".css": "css",
    ".toml": "toml",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".sh": "bash",
}
DIRECTIVE = re.compile(
    rb"#!|#\s*(?:pyright:|type:|noqa\b|ruff:|fmt:|isort:|shellcheck\b|syntax=|escape=|.*?coding[:=])"
    rb"|//\s*(?:@ts-|eslint-|vite-ignore)|/\*\s*(?:eslint|@vite-ignore|[#@]__PURE__)"
)
parser = cache(get_parser)


def docstrings(data):
    offsets = [0]
    for line in data.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    for node in ast.walk(ast.parse(data)):
        for _, body in ast.iter_fields(node):
            if not isinstance(body, list):
                continue
            strings = [
                stmt
                for stmt in body
                if isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str)
            ]
            for expr in strings:
                start = offsets[expr.lineno - 1] + expr.col_offset
                end = offsets[expr.end_lineno - 1] + expr.end_col_offset
                if match := re.match(rb";[ \t]*", data[end:]):
                    end += match.end()
                empty = (
                    len(strings) == len(body)
                    and expr is body[0]
                    and not isinstance(node, ast.Module)
                )
                yield start, end, b"pass" if empty else b""


def comments(data, language, offset=0):
    if language == "css":
        tokens = rb"""'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|/\*.*?\*/"""
        for token in re.finditer(tokens, data, re.S):
            if token[0].startswith(b"/*"):
                yield offset + token.start(), offset + token.end(), b""
        return
    root = parser(language).parse(data).root_node
    stack = [root]
    while stack:
        node = stack.pop()
        if node.type == "block_scalar" and language == "yaml":
            key = node.parent.parent.child_by_field_name("key")
            if key and key.text in (b"run", b"patterns"):
                start = data.index(b"\n", node.start_byte) + 1
                body = data[start : node.end_byte]
                if key.text == b"run":
                    yield from comments(body, "bash", offset + start)
                else:
                    for match in re.finditer(rb"(?m)^[ \t]*#[^\n]*", body):
                        yield (
                            offset + start + match.start(),
                            offset + start + match.end(),
                            b"",
                        )
        elif node.type == "raw_text" and language == "html":
            lang = "css" if node.parent.type == "style_element" else "javascript"
            yield from comments(node.text, lang, offset + node.start_byte)
        elif node.type == "comment":
            if (
                language == "javascript"
                and node.parent.type == "statement_block"
                and node.parent.parent.type == "catch_clause"
                and all(child.type == "comment" for child in node.parent.named_children)
            ):
                if node == node.parent.named_children[0]:
                    yield offset + node.start_byte, offset + node.end_byte, b"void 0;"
                    continue
            if DIRECTIVE.match(node.text):
                continue
            replacement = b""
            if node.text.startswith(b"# pragma: no cover"):
                replacement = b"# pragma: no cover"
                if node.text == replacement:
                    continue
            if (
                node.parent.type == "jsx_expression"
                and node.parent.named_child_count == 1
            ):
                node = node.parent
            yield offset + node.start_byte, offset + node.end_byte, replacement
        else:
            stack.extend(node.named_children)


def project(path, data, removed):
    file = Path(path)
    ext = file.suffix.lower()
    if path == "AGENTS.md":
        removed[data] += 1
        return GUIDANCE
    if ext in (".md", ".markdown", ".mdown", ".mkd", ".mdx"):
        removed[data] += 1
        return None
    if ext in (".json", ".png", ".typed") or file.name in (
        "LICENSE",
        ".python-version",
        ".gitkeep",
    ):
        return data
    if file.name == "script.py.mako":
        if block := re.match(rb'^""".*?"""\n', data, flags=re.S):
            removed[block[0]] += 1
            data = data[block.end() :]
    if file.name == "pyproject.toml":
        data = re.sub(
            rb'(?m)^readme\s*=\s*["\x27][^"\x27]+\.md["\x27][ \t]*\n', b"", data
        )
    language = LANGUAGES.get(ext)
    if file.name == "uv.lock":
        language = "toml"
    if file.name == "Dockerfile":
        language = "dockerfile"
    if language:
        edits = list(comments(data, language))
        if language == "python":
            edits.extend(docstrings(data))
    elif (
        file.name
        in (
            "Makefile",
            ".gitignore",
            ".dockerignore",
            "env.example",
            "script.py.mako",
            "nginx.conf",
        )
        or ext == ".ini"
    ):
        pattern = rb"(?m)^[ \t]*[;#][^\n]*" if ext == ".ini" else rb"(?m)^[ \t]*#[^\n]*"
        edits = [(m.start(), m.end(), b"") for m in re.finditer(pattern, data)]
    else:
        raise ValueError(f"Unsupported file: {path}")

    for start, end, replacement in sorted(edits, reverse=True):
        removed[data[start:end]] += 1
        left = data.rfind(b"\n", 0, start) + 1
        right = data.find(b"\n", end)
        if right == -1:
            right = len(data)
        if not replacement and not data[end:right].strip():
            if not data[left:start].strip():
                start, end = left, right + 1
                if (
                    language == "javascript"
                    and (start == 0 or data[:start].endswith(b"\n\n"))
                    and data[end : end + 1] == b"\n"
                ):
                    end += 1
            else:
                start = len(data[:start].rstrip(b" \t"))
        elif not replacement and data[start : start + 2] == b"/*":
            replacement = b"\n" if b"\n" in data[start:end] else b" "
        data = data[:start] + replacement + data[end:]
    if language == "python":
        compile(data, path, "exec")
        if edits:
            data = subprocess.check_output(
                ["ruff", "format", "--isolated", "--target-version", "py312", "-"],
                input=data,
            )
    return data


def git(*args, data=None, **kwargs):
    return (
        subprocess.check_output(["git", *args], input=data, **kwargs).decode().strip()
    )


def snapshot(ref):
    entries = subprocess.check_output(["git", "ls-tree", "-rz", ref]).split(b"\0")
    removed = Counter()
    updates = []
    paths = set()
    with subprocess.Popen(
        ["git", "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as blobs:
        for entry in entries[:-1]:
            info, name = entry.split(b"\t", 1)
            mode, _, oid = info.split()
            path = os.fsdecode(name)
            paths.add(path)
            if mode not in (b"100644", b"100755"):
                raise ValueError(f"Unsupported mode: {path}")
            blobs.stdin.write(oid + b"\n")
            blobs.stdin.flush()
            size = int(blobs.stdout.readline().split()[-1])
            data = blobs.stdout.read(size)
            blobs.stdout.read(1)
            result = project(path, data, removed)
            if result == data:
                continue
            if result is None:
                mode, new_oid = b"0", b"0" * len(oid)
            else:
                new_oid = git("hash-object", "-w", "--stdin", data=result).encode()
            updates.append(mode + b" " + new_oid + b"\t" + name + b"\0")
        blobs.stdin.close()
    if "AGENTS.md" not in paths:
        oid = git("hash-object", "-w", "--stdin", data=GUIDANCE)
        updates.append(f"100644 {oid}\tAGENTS.md\0".encode())
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=f"{tmp}/index")
        git("read-tree", ref, env=env)
        git("update-index", "-z", "--index-info", data=b"".join(updates), env=env)
        return git("write-tree", env=env), removed


def verify(ref):
    tree, _ = snapshot(ref)
    if tree != git("rev-parse", ref + "^{tree}"):
        raise SystemExit("Cleanup required:\n" + git("diff", "--name-only", ref, tree))


def refresh(previous):
    source = git("rev-parse", "HEAD")
    tree, _ = snapshot(source)
    verify(tree)
    if previous:
        if not git(
            "log", "-1", "--format=%(trailers:key=Clean-source,valueonly)", previous
        ):
            raise SystemExit("Refusing to refresh a non-generated branch tip")
        if tree == git("rev-parse", previous + "^{tree}"):
            return git("rev-parse", previous)
    message = f"Refresh dev-clean from {source[:12]}\n\nClean-source: {source}"
    return git("commit-tree", tree, "-p", previous or source, "-m", message)


def merge(base, target, feature):
    result = subprocess.run(
        ["git", "merge-tree", "--write-tree", "--merge-base=" + base, target, feature],
        capture_output=True,
        text=True,
    )
    if result.returncode not in (0, 1):
        raise SystemExit(result.stderr)
    tree, _, conflicts = result.stdout.partition("\n")
    return tree, conflicts if result.returncode else ""


def export(name, upstream, baseline):
    if git("status", "--porcelain"):
        raise SystemExit("Commit feature changes first")
    branch = "pr/" + name
    git("check-ref-format", "--branch", branch)
    base = git("merge-base", baseline, "HEAD")
    source = git("log", "-1", "--format=%(trailers:key=Clean-source,valueonly)", base)
    if not source:
        raise SystemExit("Feature must branch from a generated dev-clean commit")
    verify("HEAD")
    changed = git("diff", "--name-only", "--no-renames", base, "HEAD").splitlines()
    if not changed:
        raise SystemExit("No feature changes")
    blocked = {
        "tools/dev_clean.py",
        "tools/test_dev_clean.py",
        ".github/workflows/dev-clean.yml",
        "AGENTS.md",
    }
    if blocked.intersection(changed):
        raise SystemExit("Keep fork tooling and guidance out of feature commits")
    git("fetch", "--no-tags", upstream, "refs/heads/main")
    target = git("rev-parse", "FETCH_HEAD")
    clean_target, original_docs = snapshot(target)
    clean_commit = git("commit-tree", clean_target, "-m", "Clean target for comparison")
    expected, code_conflicts = merge(base, clean_commit, "HEAD")
    result, conflicts = merge(base, target, "HEAD")
    directory = Path.cwd().parent / ("stitch-pr-" + name.replace("/", "-"))
    git("worktree", "add", "-b", branch, str(directory), target)
    print(f"PR worktree: {directory} (baseline source {source})")
    git("read-tree", "--reset", "-u", result, cwd=directory)
    if conflicts or code_conflicts:
        git("restore", "--staged", ".", cwd=directory)
        raise SystemExit(
            f"Resolve and review before committing:\n{conflicts or code_conflicts}"
        )
    actual, remaining = snapshot(result)
    if actual != expected:
        raise SystemExit(
            "Clean code mismatch, review before committing:\n"
            + git("diff", "--stat", expected, actual)
        )
    if original_docs - remaining:
        raise SystemExit(
            "Documentation removed, review before committing:\n"
            + git("diff", "--stat", target, result)
        )
    if result == git("rev-parse", target + "^{tree}"):
        raise SystemExit("Feature already present upstream")
    print(git("commit", "-m", name, cwd=directory))


def main():
    cli = argparse.ArgumentParser()
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("verify").add_argument("ref", nargs="?", default="HEAD")
    commands.add_parser("refresh").add_argument("--previous")
    pr = commands.add_parser("export")
    pr.add_argument("name")
    pr.add_argument("--upstream", default="https://github.com/RMI/stitch.git")
    pr.add_argument("--baseline", default="origin/dev-clean")
    args = cli.parse_args()
    if args.command == "verify":
        verify(args.ref)
    elif args.command == "refresh":
        print(refresh(args.previous))
    else:
        export(args.name, args.upstream, args.baseline)


if __name__ == "__main__":
    main()
