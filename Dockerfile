# Runs the test suite and the measurement without the host's Python.
#
# The image exists to make one claim checkable: that a reader can reproduce
# the measurement without matching this machine. NFR-07 asks for that, and a
# README listing the steps is a description of reproducibility rather than a
# demonstration of it.
#
# Two choices here carry weight.
#
# The default command is the test suite. An image whose first act is to prove
# itself is one a reader can trust before running anything else, and because
# no test in this project calls a model, that proof needs no key, no network
# and no budget. The same property is why continuous integration runs with no
# secret configured.
#
# It runs as a non-root user. Nothing in the pipeline needs root, and the
# dashboard serves caller records, so the process that reads them should not
# be able to write outside its own work area. The copy is made before the
# user is switched so the source is owned by root and read-only to the
# process using it.

FROM python:3.11-slim

# Match the version continuous integration uses. A container that reproduces
# the figures on a different interpreter than CI would leave two environments
# to reason about instead of one.

# The source is copied before the user is switched, so it belongs to root and
# the process using it cannot write to it. Two things would try: bytecode
# caches and the pytest cache directory. Both are turned off here rather than
# by loosening the ownership, because a read-only source tree is the property
# worth keeping and the caches buy nothing in a container that runs once.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTEST_ADDOPTS="-p no:cacheprovider"

WORKDIR /keepcheck

# Dependencies first, so editing a source file does not reinstall them. They
# are pinned in requirements.txt, which is what makes two builds of the same
# commit hold the same packages.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN useradd --create-home --uid 10001 keepcheck
USER keepcheck

# The suite, by default. Verbose, because the point of running it here is to
# read the result rather than to gate a script on the exit code.
CMD ["pytest", "-v"]
