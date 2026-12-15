#!/bin/sh
# Run the CI checks locally in a clean Ubuntu container, the same way
# GitHub Actions does. Safe on your desktop: nothing touches your session
# bus, document portal, profile or settings.
#
#   tools/ci-docker.sh                  everything
#   tools/ci-docker.sh suite tabs       only scenarios whose name has "tabs"
#   CI_IMAGE=ubuntu:26.04 tools/ci-docker.sh
#
# The first run builds an image with the packages (eolie-ci:<tag>), later
# runs reuse it. Screenshots land in _ci_shots/.
set -eu
cd "$(dirname "$0")/.."
IMAGE="${CI_IMAGE:-ubuntu:24.04}"
TAG="eolie-ci:$(echo "$IMAGE" | tr ':/' '--')"

if ! docker image inspect "$TAG" >/dev/null 2>&1; then
    docker run --name eolie-ci-build -v "$PWD/tools/ci.sh:/ci.sh:ro" \
        "$IMAGE" sh /ci.sh deps
    docker commit eolie-ci-build "$TAG" >/dev/null
    docker rm eolie-ci-build >/dev/null
fi

# A copy of the tree, so the container can't leave root-owned files
# (schemas, __pycache__, _ci_build) in your checkout
# (as you, not root: real users aren't root, and the screenshots stay yours)
mkdir -p _ci_shots
exec docker run --rm -t --user "$(id -u):$(id -g)" -e HOME=/tmp \
    -v "$PWD:/src:ro" -v "$PWD/_ci_shots:/shots" \
    -e EXERCISE_SHOTS=/shots -e EXERCISE_VERBOSE "$TAG" sh -c \
    'cp -r /src /tmp/work && cd /tmp/work && rm -rf _ci_build _build && \
     exec sh tools/ci.sh "$@"' ci "$@"
