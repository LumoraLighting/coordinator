set -eu
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
export COORD_DB=$d/test.db
q(){ python3 coord.py "$@"; }
q init
q init
if q claim Bob LUM-002; then exit 1; fi
(q claim A LUM-001 && echo A > "$d/a") &
(q claim B LUM-001 && echo B > "$d/b") &
wait
owner=$(cat "$d"/? )
q handover "$owner" LUM-001 'feature/1 abc123 tests pass; next add cases'
q next C LUM | grep abc123
q review C LUM-001 PR1
q merged Matias LUM-001 PR1
q next D LUM | grep Working
python3 -c 'import coord;assert "LUM-002" in coord.board()'
echo PASS
python3 -m unittest test_dispatch test_drive
