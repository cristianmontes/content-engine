#!/usr/bin/env bash
# Run with bash. The caller chooses a new directory in a trusted integration tree.
set -euo pipefail
ve=$(realpath -e "${1:?path to Video Engine}")
rt=${2:?absolute destination (must not exist)}
rev=83835c4565da5d318191710eb4375bfeac89d1d2
extra=()
if [[ $# == 3 ]]; then
  [[ $3 == 1da14842ae532af68065efa935307626c5e51901 ]]
  rev=$3
  extra=(fonts)
fi
[[ $rt == /* && $(realpath -m "$rt") == "$rt" && $rt != "$ve"/* ]]
[[ $(git -C "$ve" rev-parse HEAD) == "$rev" ]]
mkdir -m 700 -- "$rt"
git -C "$ve" archive "$rev" "${extra[@]}" src scripts tests tsconfig.json tsconfig.episode-tools.json \
  package.json package-lock.json remotion.config.ts public/episodes/demo/episode.json \
  public/episodes/cronos/subtitles/cinematic.json | tar -x -C "$rt"
cmp "$rt/package-lock.json" "$ve/package-lock.json"
mv "$rt/public/episodes/cronos/subtitles/cinematic.json" "$rt/cinematic.json"
rmdir "$rt/public/episodes/cronos/subtitles" "$rt/public/episodes/cronos"
# Include the installed headless browser. Do not link back to writable caches.
tar -C "$ve" --exclude=node_modules/.cache -cf - node_modules | tar -C "$rt" -xf -
cd "$rt"
node node_modules/typescript/bin/tsc -p tsconfig.episode-tools.json
printf '%s\n' "$rev" > .content-engine-runtime
