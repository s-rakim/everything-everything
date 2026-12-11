#!/usr/bin/env bash
# Puts files on this version's GitHub release, creating the release if it isn't there yet.
# The Windows and Android builds both call this, sometimes at the same moment, and GitHub's
# API now and then answers 500 for a bit, so it tries a few times.
#   packaging/publish-release.sh dist/VoiceType-Setup-0.4.0.exe
set -u
version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' voicetype/__init__.py)
tag="v$version"
for attempt in 1 2 3 4; do
  if gh release view "$tag" >/dev/null 2>&1; then
    # already there (or a draft a failed attempt left): add ours, make sure it's published
    gh release upload "$tag" "$@" --clobber &&
      gh release edit "$tag" --draft=false >/dev/null && exit 0
  else
    gh release create "$tag" "$@" --target "$GITHUB_SHA" \
      --title "VoiceType $version" --notes-file packaging/release-notes.md && exit 0
  fi
  echo "Publishing didn't go through (attempt $attempt of 4), trying again in 30 seconds"
  sleep 30
done
exit 1
