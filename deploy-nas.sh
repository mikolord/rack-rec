#!/usr/bin/env bash
# Run in the private job directory. Keep both containers for a reversible switch.
set -eu
version=$1
root=/volume1/docker/rackrec
suffix=${PWD##*.}
old=$(cat original)
image=$(cat image)
new=
origin=
alias_origin=
migrating=0
previous=rackrec-previous-$suffix
candidate=rackrec-candidate-$suffix

status() {
    echo "$1" > status.tmp
    mv status.tmp status
}

recent_recorders() {
    docker exec "$1" python -c '
from datetime import datetime, timedelta
from pathlib import Path
import json, time
days = [(datetime.now() - timedelta(days=i)).date().isoformat() for i in (0, 1)]
def writing(camera):
    for day in days:
        files = (Path("/recordings") / camera["id"] / day).glob("*.mp4")
        for path in sorted(files, reverse=True):
            try:
                stat = path.stat()
                if stat.st_size > 1024 and stat.st_mtime >= time.time() - 30:
                    return True
                if stat.st_mtime < time.time() - 30:
                    break
            except FileNotFoundError:
                continue
    return False
cameras = json.load(open("/data/config.json"))["cameras"]
print(sum(writing(c) for c in cameras if c.get("enabled", True) and c.get("record") == "continuous"))
'
}

rollback() {
    trap - EXIT
    set +e
    if [ -n "$new" ]; then
        docker stop -t 20 "$new" >/dev/null
        if [ "$(docker inspect -f '{{.Name}}' "$new")" = /rackrec ]; then
            docker rename "$new" "$candidate"
        fi
    fi
    # The old image rejects a changed pin. Only undo this switch, never
    # restore an earlier copy of the complete configuration.
    if [ "$migrating" = 1 ]; then
        if [ "$(docker inspect -f '{{.State.Running}}' "$new")" != false ] ||
           ! docker run --rm --network none -v "$root/data:/data" --entrypoint python "$image" \
                -c 'from rackrec.identity import restore_origin; import sys; restore_origin("/data", *sys.argv[1:])' \
                "$alias_origin" "$origin"; then
            status rollback_failed
            exit 1
        fi
    fi
    if [ "$(docker inspect -f '{{.Name}}' "$old")" = "/$previous" ]; then
        docker rename "$old" rackrec
    fi
    docker tag "$base" rackrec:1
    if [ "$(docker inspect -f '{{.State.Running}}' "$old")" != true ]; then
        docker start "$old" >/dev/null
    fi
    if [ "$(docker inspect -f '{{.Id}} {{.State.Running}}' rackrec)" = "$old true" ]; then
        status rolled_back
    else
        status rollback_failed
    fi
}

exec 9<"$root"
flock -n 9 || exit 1
test ! -e status
trap 'status preflight_failed' EXIT
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
[[ "$old" =~ ^[a-f0-9]{64}$ && "$image" =~ ^sha256:[a-f0-9]{64}$ ]]
test "$(docker inspect -f '{{.Id}} {{.State.Health.Status}} {{.HostConfig.NetworkMode}}' rackrec)" = "$old healthy host"
test "$(docker inspect -f '{{range .Mounts}}{{.Source}}:{{.Destination}}{{println}}{{end}}' "$old" | sed '/^$/d' | sort)" = "$(printf '%s\n' "$root/data:/data" "$root/recordings:/recordings")"
test -f "$root/data/config.json"
test -d "$root/recordings"
base=$(docker inspect -f '{{.Image}}' "$old")
test "$image" != "$base"
docker exec "$old" python -c '
import json, sys, urllib.request
from rackrec.server import VERSION
from rackrec.update_boot import read_state
with urllib.request.urlopen("http://127.0.0.1:9996/api/state", timeout=5) as response:
    state = json.load(response)
assert state["version"] == VERSION and not state["setupNeeded"] and not read_state().get("active")
assert tuple(map(int, VERSION.split("."))) < tuple(map(int, sys.argv[1].split(".")))
' "$version"
# Per-installation proxy details stay outside Git and the release archive.
# Treat lines as literal Docker arguments, never as shell commands.
runtime=(-e RR_PORT=9996 -e TZ=Europe/Moscow)
envfile="$root/viora.env"
if [ -e "$envfile" ]; then
    test -f "$envfile" && test ! -L "$envfile" || exit 1
    while IFS= read -r setting || [ -n "$setting" ]; do
        case "$setting" in
            ""|"#"*) continue ;;
            RR_PUBLIC_ORIGIN=https://*) test -z "$origin" || exit 1; origin=${setting#*=} ;;
            RR_PUBLIC_ALIAS=https://*) test -z "$alias_origin" || exit 1; alias_origin=${setting#*=} ;;
            RR_TRUSTED_PROXIES=?*|RR_HUB_ENABLED=[01]|RR_DEMO_RECORDERS=[01]) ;;
            *) echo "Unsupported setting in viora.env" >&2; exit 1 ;;
        esac
        [[ "$setting" =~ ^[A-Za-z0-9.:_,/=-]+$ ]] || exit 1
        runtime+=(-e "$setting")
    done < "$envfile"
fi
if [ -n "$alias_origin" ]; then
    # Refuse a conflicting migration before stopping the working recorder.
    migrating=$(docker exec "$old" python -c '
import json, sys
from rackrec.identity import origin_of
alias, target = map(origin_of, sys.argv[1:])
assert target and alias and target != alias
with open("/data/config.json", encoding="utf-8") as source:
    data = json.load(source)
identity = data.get("identity", {})
saved = identity.get("origin")
assert saved in (alias, target)
if saved == alias:
    assert not data.get("hub", {}).get("sites")
    assert not identity.get("mail")
    assert not any(v.get("enabled") for v in identity.get("providers", {}).values())
print(int(saved == alias))
' "$alias_origin" "$origin")
    [[ "$migrating" = 0 || "$migrating" = 1 ]]
fi
before=$(recent_recorders "$old")
docker tag "$base" rackrec:1-prev
new=$(docker create --name "$candidate" --restart unless-stopped --network host \
    "${runtime[@]}" -v "$root/data:/data" -v "$root/recordings:/recordings" "$image")
status switching
trap rollback EXIT
docker stop -t 20 "$old" >/dev/null
docker rename "$old" "$previous"
docker rename "$new" rackrec
docker start "$new" >/dev/null
for i in {1..45}; do
    sleep 2
    state=$(docker inspect -f '{{.State.Health.Status}} {{.RestartCount}}' "$new")
    case "$state" in
        'healthy 0') break ;;
        'starting 0') continue ;;
        *) exit 1 ;;
    esac
done
test "$state" = 'healthy 0'
docker exec "$new" python -c '
import json, sys, urllib.request
with urllib.request.urlopen("http://127.0.0.1:9996/api/state", timeout=5) as response:
    state = json.load(response)
assert state["version"] == sys.argv[1] and not state["setupNeeded"]
' "$version"
if docker logs "$new" 2>&1 | grep -Eq 'Traceback|extensions failed:'; then
    exit 1
fi
after=$(recent_recorders "$new")
test "$after" -ge "$before"
echo "Continuous recordings: $before before, $after after"
docker tag "$image" rackrec:1
# Mirror only the package that passed the checks, never the data or recordings.
tar -xf source.tar -C "$root"
trap - EXIT
status healthy
