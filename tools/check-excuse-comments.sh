#!/bin/bash
# Fails on comments that excuse unfinished code (the phrases below, the same ones
# the excuse-comments standard bans). Finish the code, or open an issue and link
# it on the same line, like TODO(#12).
set -uo pipefail
cd "$(git rev-parse --show-toplevel)" || exit

comment='(?:^|\s)(?:#|//|/\*|\*|<!--)\s?'
excuse="(?i:\b(?:for now\b|hacky?\b|kludge|stopgap|band-?aid|quick (?:fix|hack)|good enough|not (?:yet )?implemented|temporar(?:y|ily) (?:fix|workaround|hack|solution|measure|patch|disabl|skip|bypass|hard-?cod)|(?:will|we'll|to) (?:fix|enhance|implement|handle|clean up|improve)(?: (?:this|it|that))? later))"
marker='\b(?:TODO|FIXME|XXX)\b'   # case-sensitive: "the todo list" is prose
placeholder='(?i:placeholder\b.*|.*\bplaceholder (?:implementation|logic|code|until)\b)'
tracked='#\d+|https?://'

status=0
git grep -nIP -e "$comment(?:.*(?:$excuse|$marker)|$placeholder)" --and --not -e "$tracked" -- '*.py' '*.sh' '*.js' '*.css' '*.html' '.githooks/*' 'system/*' || status=$?
case $status in
  0) echo "excuse comments above: finish the code, or open an issue and write TODO(#N)"; exit 1 ;;
  1) exit 0 ;;
  *) echo "check-excuse-comments: git grep failed ($status)"; exit "$status" ;;
esac
