#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
path=$(mktemp -d /tmp/dg-test-XXXXXXXX)
export ANSIBLE_NOCOLOR=1 ANSIBLE_REMOTE_TEMP="$path/remote" ANSIBLE_HOME="$path/tools"
play() {
  ansible-playbook -i 'lab,' -c local ops/ansible/bootstrap.yml     -e dg_sandbox=true -e "dg_path=$path" -e "ansible_python_interpreter=$(command -v python)"
}
play
printf demo > "$path/repo/marker"
play > "$path/again"
cat "$path/again"
grep -Eq 'changed=0 .*failed=0' "$path/again"
test "$(cat "$path/repo/marker")" = demo
