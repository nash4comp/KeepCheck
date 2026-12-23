# Tests that every identifier the code cites exists in the specification.
"""Traceability between the code and the architecture document.

Module names, requirement identifiers and boundary names are used in source
comments, in commit messages, in the diagrams and in the report. They are only
worth using if they all point at the same definition, and nothing enforces
that by itself: a comment citing FR-13 reads exactly the same whether or not
the document holds an FR-13.

That is not hypothetical. FR-13 was promised in the proposal and the design,
implemented in Unit 6, and had no entry in section 4 until the implementation
was about to be committed. The code would have cited a requirement the source
of truth did not define, and no test would have noticed.

These read the document and check the citations against it. The document is
the source of truth, so where the two disagree it is the code that is wrong.
"""

from __future__ import annotations

import re

import pytest

# Test level: the subject is agreement between the code and the architecture document (FR-14).
pytestmark = pytest.mark.system

# Every tree whose files cite these identifiers. src/ alone was not enough:
# FR-14 was cited by twenty-nine files under tests/ and tools/ while the
# document held FR-01 to FR-13, and this check read none of them.
SOURCES = ("src", "tests", "tools")
SPEC = ("docs", "architecture.md")

# Identifiers that name something other than a requirement of this system.
# NFR-07 is a property of the repository rather than of a module, and the
# contract version is not an identifier of this document at all.
CITED_ELSEWHERE: set[str] = set()


@pytest.fixture
def spec(repo_root) -> str:
    return (repo_root / SPEC[0] / SPEC[1]).read_text(encoding="utf-8")


@pytest.fixture
def declared(spec) -> dict[str, set[str]]:
    """The identifiers the architecture document defines, by kind."""
    return {
        "FR": set(re.findall(r"^\| (FR-\d\d) +\|", spec, re.M)),
        "NFR": set(re.findall(r"^\| (NFR-\d\d) +\|", spec, re.M)),
        "M": set(re.findall(r"\b(M\d\d?)\b", spec)),
        "B": set(re.findall(r"\b(B[1-4])\b", spec)),
    }


def cited(repo_root, pattern: str) -> dict[str, set[str]]:
    """Every identifier matching pattern in the source tree, by file."""
    found: dict[str, set[str]] = {}
    for tree in SOURCES:
        for path in sorted((repo_root / tree).rglob("*.py")):
            hits = set(re.findall(pattern, path.read_text(encoding="utf-8")))
            if hits:
                found[str(path.relative_to(repo_root))] = hits
    return found


def test_the_document_declares_the_requirements_it_is_read_for(declared):
    """A parse that silently matched nothing would pass every test below."""
    assert len(declared["FR"]) >= 13
    assert len(declared["NFR"]) >= 9
    assert "FR-13" in declared["FR"]


def test_the_source_tree_cites_identifiers_at_all(repo_root):
    """Guard against the three tests below passing on an empty search.

    Each of them checks that nothing unknown is cited. A glob that found no
    files, or a pattern that matched nothing, satisfies that perfectly while
    checking nothing, so the search itself is asserted first.
    """
    requirements = cited(repo_root, r"\b((?:N?FR)-\d\d)\b")
    modules = cited(repo_root, r"\b(M\d\d?)\b")

    assert len(requirements) >= 8, sorted(requirements)
    assert len(modules) >= 8, sorted(modules)
    assert "FR-13" in set().union(*requirements.values())


def test_every_requirement_the_code_cites_is_declared(repo_root, declared):
    """The check that would have caught FR-13 before it was written down."""
    known = declared["FR"] | declared["NFR"] | CITED_ELSEWHERE
    for path, hits in cited(repo_root, r"\b((?:N?FR)-\d\d)\b").items():
        unknown = hits - known
        assert not unknown, f"{path} cites {sorted(unknown)}"


def test_every_module_the_code_cites_is_declared(repo_root, declared):
    for path, hits in cited(repo_root, r"\b(M\d\d?)\b").items():
        unknown = hits - declared["M"]
        assert not unknown, f"{path} cites {sorted(unknown)}"


def test_every_boundary_the_code_cites_is_declared(repo_root, declared):
    for path, hits in cited(repo_root, r"\b(B[1-4])\b").items():
        unknown = hits - declared["B"]
        assert not unknown, f"{path} cites {sorted(unknown)}"


def test_the_requirements_run_without_a_gap(declared):
    """A missing number means a requirement was dropped, not renumbered."""
    numbers = sorted(int(fr.split("-")[1]) for fr in declared["FR"])

    assert numbers == list(range(1, len(numbers) + 1))


def test_the_change_record_names_the_version_in_the_header(spec):
    """A document that records changes has to say which one it is at.

    Summers treats a specification as a configuration item, and an item
    without a version is one nobody can cite precisely. The header and the
    change record are two places the version appears, so they can disagree.
    """
    header = re.search(r"^Version (\d+\.\d+)", spec, re.M)
    assert header, spec[:200]

    rows = re.findall(r"^\| (\d+\.\d+) \|", spec, re.M)
    assert rows, "no change record"
    assert header.group(1) == rows[-1]
