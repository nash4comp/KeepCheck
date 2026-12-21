# Tests the Dockerfile and .dockerignore without needing a Docker daemon.
"""The container definition, read as text.

Building an image needs a daemon, which the test suite cannot assume: it runs
in continuous integration and on whatever machine a reader has. What it can
do is check the definition, and the properties worth checking are ones a
successful build would not reveal anyway.

A build succeeds whether or not the image runs as root. It succeeds whether
or not the host's virtual environment was copied in, and that one is worse
than it sounds: the copied directory holds Windows binaries and an absolute
interpreter path, so the container would carry a broken Python that shadows
the one the image installed, and the failure would surface somewhere else
entirely.
"""

from __future__ import annotations

import pytest

# Test level: the subject is a shipped artifact, read as text (FR-14).
pytestmark = pytest.mark.system


@pytest.fixture
def dockerfile(repo_root) -> str:
    return (repo_root / "Dockerfile").read_text(encoding="utf-8")


@pytest.fixture
def excluded(repo_root) -> list[str]:
    text = (repo_root / ".dockerignore").read_text(encoding="utf-8")
    return [
        line.strip() for line in text.splitlines()
        if line.strip() and not line.startswith("#")
    ]


def test_the_base_image_matches_continuous_integration(
    dockerfile, repo_root
):
    """One interpreter to reason about, not two.

    A container that reproduced the figures on a different Python than CI
    would mean a disagreement between them proves nothing about either.
    """
    workflow = (
        repo_root / ".github" / "workflows" / "ci.yml"
    ).read_text(encoding="utf-8")

    assert 'python-version: "3.11"' in workflow
    assert "FROM python:3.11-slim" in dockerfile


def test_the_image_does_not_run_as_root(dockerfile):
    """Nothing in the pipeline needs root, and the dashboard reads caller
    records, so the process that reads them should not be able to write
    outside its own work area."""
    assert "USER keepcheck" in dockerfile
    assert dockerfile.index("USER keepcheck") > dockerfile.index("COPY . .")


def test_the_host_virtual_environment_is_excluded(excluded):
    """The exclusion a successful build would not reveal.

    .venv/ holds this machine's binaries and an absolute interpreter path.
    Copied in, it shadows the Python the image installed and breaks somewhere
    unrelated, long after the build reported success.
    """
    assert ".venv/" in excluded
    assert "venv/" in excluded


def test_no_secret_can_reach_the_image_by_the_build_context(excluded):
    """NFR-05. None of these is in the repository, and the image must not
    become the route by which one arrives."""
    for pattern in (".env", ".env.*", "*.key"):
        assert pattern in excluded, pattern


def test_dependencies_are_installed_before_the_source_is_copied(dockerfile):
    """Editing a source file must not reinstall the dependency layer."""
    assert dockerfile.index("COPY requirements.txt") < dockerfile.index(
        "RUN pip install"
    ) < dockerfile.index("COPY . .")


def test_the_default_command_is_the_test_suite(dockerfile):
    """An image whose first act is to prove itself.

    It can do that because no test calls a model, so the proof needs no key,
    no network and no budget. The same property is why CI runs with no
    secret configured.
    """
    assert 'CMD ["pytest", "-v"]' in dockerfile


def test_the_baselines_are_carried_into_the_image(excluded):
    """An image that cannot show the measurement it reproduces is harder to
    check, not easier. Ad-hoc run output is excluded; the baselines are not.
    """
    assert "results/*.json" in excluded
    assert "results/" not in excluded
    assert "results/baselines/" not in excluded


# Paths the suite opens by name. The image runs this suite as its default
# command, so a path excluded from the build context is a test that passes
# here and fails there, in the one environment the exclusion was meant to
# make trustworthy.
NEEDED_BY_TESTS = (
    ".dockerignore",
    ".github/workflows/ci.yml",
    "Dockerfile",
    "config/rates.json",
    "docs/architecture.md",
    "fixtures/transcripts/sample-001.json",
    "pytest.ini",
    "results/baselines",
    "results/summary.csv",
    "results/summary.md",
    "run_pipeline.py",
    "run_dashboard.py",
    "demo.py",
    "tests",
    # Imported by the tests, not opened by path: the thresholds in section 10
    # of the architecture document reach the suite through it.
    "tools/acceptance.py",
    # Likewise, and the report it describes is checked against the fixture.
    "tools/make_classification_report.py",
    "results/classification.md",
    # Likewise, and the report it describes is checked against this suite.
    "tools/make_test_summary.py",
    "results/test-summary.md",
)


def test_every_path_the_suite_reads_survives_the_build_context(
    repo_root, excluded
):
    """The exclusion list is checked against what the tests actually open.

    This was not hypothetical. .github/ was excluded as build noise, and the
    test that checks the image and continuous integration agree on a Python
    version reads .github/workflows/ci.yml. The container job would have
    built a correct image and then failed inside it, on a test about the
    image, for a reason that had nothing to do with the image.
    """
    import fnmatch

    for path in NEEDED_BY_TESTS:
        assert (repo_root / path).exists(), f"{path} is not in the repository"
        for pattern in excluded:
            head = pattern.rstrip("/")
            assert not fnmatch.fnmatch(path, head), f"{path} by {pattern}"
            assert not path.startswith(head + "/"), f"{path} by {pattern}"
            first = path.split("/")[0]
            assert not fnmatch.fnmatch(first, head), f"{path} by {pattern}"


def test_the_list_above_is_the_list_the_tests_use(repo_root):
    """A hand-kept list drifts, so it is checked against the test sources."""
    import re

    opened: set[str] = set()
    for path in sorted((repo_root / "tests").glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r'repo_root((?: / "[^"]+")+)', text):
            parts = re.findall(r'"([^"]+)"', match.group(1))
            opened.add("/".join(parts))

    assert opened, "found no repo-relative reads"
    missing = sorted(opened - set(NEEDED_BY_TESTS))
    assert not missing, missing


def test_the_image_writes_nothing_into_its_own_source(dockerfile):
    """The source is root-owned and the process is not root, so anything
    that tried to write beside it would fail at run time rather than at
    build time. Two things would try, and both are turned off.
    """
    assert "PYTHONDONTWRITEBYTECODE=1" in dockerfile
    assert "-p no:cacheprovider" in dockerfile


def test_every_path_the_suite_reads_is_tracked_by_git(repo_root):
    """Present on disk is not the same as present in the repository.

    results/ is ignored with named exceptions. A generated report therefore
    lands in the working tree, satisfies every test that opens it, and never
    reaches a clone, because git add skips an ignored path without saying so
    and git status reports the tree clean.

    Continuous integration found that; this suite could not, because the test
    above asks the filesystem and the filesystem had the file. The image is
    built from a checkout, so a path the repository does not carry is a path
    the image does not carry either.

    Skipped where there is no repository to ask, which is the case inside the
    image: it is built from a checkout that has already resolved this.
    """
    import shutil
    import subprocess

    if shutil.which("git") is None:
        pytest.skip("no git to ask")

    probe = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
    if probe.returncode != 0 or probe.stdout.strip() != "true":
        pytest.skip("no repository to ask")

    listed = subprocess.run(
        ["git", "ls-files", "-z", "--"] + list(NEEDED_BY_TESTS),
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    )
    tracked = set(listed.stdout.split("\0")) - {""}

    for path in NEEDED_BY_TESTS:
        # A directory in the list is carried by the files under it, so it is
        # satisfied by any one of them rather than by an entry of its own.
        held = path in tracked or any(t.startswith(path + "/") for t in tracked)
        assert held, (
            f"{path} exists but git does not track it."
            " An ignore rule is swallowing it; add the exception and commit"
            " the file, or the clone continuous integration builds will not"
            " have it."
        )
