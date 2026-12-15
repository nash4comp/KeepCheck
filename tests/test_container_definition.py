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
