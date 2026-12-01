#!/bin/sh
# Publishes the wiki checkout to a GitHub wiki.
#
#   tools/deploy-wiki.sh <wiki-remote-url> [wiki-dir] [branch]
#
#   wiki-remote-url  e.g. git@github.com:<owner>/<repo>.wiki.git
#   wiki-dir         the wiki checkout (default: ../bitedj-user-wiki next to
#                    this repository, or $BITEDJ_WIKI)
#   branch           the branch to publish (default: main)
#
# Pushes the branch to the wiki repository's master branch, which is the one
# GitHub renders. The wiki repository only exists once the wiki is enabled and
# has at least one page created in the browser.
set -eu

remote=${1:?usage: $0 <wiki-remote-url> [wiki-dir] [branch]}
here=$(cd "$(dirname "$0")/.." && pwd)
wiki=${2:-${BITEDJ_WIKI:-$here/../bitedj-user-wiki}}
branch=${3:-main}

if ! git -C "$wiki" rev-parse --git-dir >/dev/null 2>&1; then
    echo "No wiki checkout at $wiki." >&2
    exit 1
fi
if [ -n "$(git -C "$wiki" status --porcelain)" ]; then
    echo "Uncommitted changes in $wiki; commit them first." >&2
    exit 1
fi
if ! "$here/tools/check-links.py" "$wiki"; then
    echo "Fix the broken links first." >&2
    exit 1
fi

echo "Publishing '$branch' of $wiki to $remote (master)."
if git ls-remote --exit-code "$remote" master >/dev/null 2>&1; then
    printf "This replaces the wiki's current contents. Continue? [y/N] "
    read -r answer
    case $answer in
        y | Y) ;;
        *) echo "Cancelled."; exit 1 ;;
    esac
fi
git -C "$wiki" push --force "$remote" "$branch:master"
