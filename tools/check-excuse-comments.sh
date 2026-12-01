#!/bin/bash
# Fails on comments that excuse unfinished code (the phrases below). Finish the
# code, or open an issue and link it on the same line, like TODO(#12).
set -uo pipefail
cd "$(git rev-parse --show-toplevel)"

phrases='for now|temporar(y|ily)|placeholder|stopgap|quick (fix|hack)|hacky?|kludge|band-?aid|good enough|not (yet )?implemented|todo|fixme|xxx|will (fix|enhance|implement|handle|clean up)\b.*\blater'
comment='(^|\s)(#|//|/\*|<!--|\*)\s'
linked='TODO\(#[0-9]+\)|github\.com/[^ ]+/issues/[0-9]+'

status=0
git grep -nIiP -e "$comment.*\b($phrases)\b" --and --not -e "$linked" -- '*.py' '*.sh' '*.js' '*.css' '*.html' '.githooks/*' 'system/*' || status=$?
case $status in
  0) echo "excuse comments above: finish the code, or open an issue and write TODO(#N)"; exit 1 ;;
  1) exit 0 ;;
  *) echo "check-excuse-comments: git grep failed ($status)"; exit "$status" ;;
esac
