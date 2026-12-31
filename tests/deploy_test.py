"""Model Docker state locally. No SSH, Docker daemon, cameras or real mounts are used."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / 'deploy-nas.sh').read_text()
MOCK = r'''
flock() { return 0; }
sleep() { return 0; }
docker() {
    local cmd=$1
    shift
    case "$cmd" in
      inspect)
        key=$2
        id=$3
        if [ "$id" = rackrec ]; then
            id=$(cat owner)
        fi
        case "$key" in
          *'{{.Id}} {{.State.Health.Status}}'*) echo "$id healthy host" ;;
          *'range .Mounts'*) printf '%s\n' "$root/data:/data" "$root/recordings:/recordings" '' ;;
          *'{{.Image}}'*) echo base ;;
          *'{{.State.Health.Status}}'*) if [ "$scenario" = bad_health ] || [ "$scenario" = alias_failure ]; then echo 'unhealthy 0'; else echo 'healthy 0'; fi ;;
          *'{{.Name}}'*) echo "/$(cat "$id.name")" ;;
          *'{{.Id}} {{.State.Running}}'*) echo "$id $(cat "$id.up")" ;;
          *'{{.State.Running}}'*) cat "$id.up" ;;
          *) exit 91 ;;
        esac ;;
      create) printf '%s\n' "$@" > candidate.args; echo "$2" > new.name; echo false > new.up; echo new ;;
      stop) echo false > "$3.up" ;;
      rename)
        if [ "$scenario" = bad_rename ] && [ "$1" = new ] && [ "$2" = rackrec ]; then return 1; fi
        echo "$2" > "$1.name"
        if [ "$2" = rackrec ]; then echo "$1" > owner; fi ;;
      start)
        if [ "$scenario" = bad_start ] && [ "$1" = new ]; then return 1; fi
        echo true > "$1.up" ;;
      run)
        [[ "$*" == *"restore_origin"* ]] || exit 94
        [[ "$(cat new.up)" = false ]] || exit 95
        echo restored > origin.status ;;
      exec)
        if [[ "$*" == *"print(int(saved == alias))"* ]]; then echo 1; return 0; fi
        if [ "$scenario" = bad_version ] && [ "$1" = new ]; then return 1; fi
        if [ "$scenario" = recording_lost ] && [ "$1" = new ]; then echo 1; else echo 2; fi ;;
      tag) echo "$1" > "$2" ;;
      logs) if [ "$scenario" = traceback ]; then echo Traceback; fi ;;
      *) exit 92 ;;
    esac
}
'''


def test(scenario):
    with tempfile.TemporaryDirectory() as temp:
        job = Path(temp)
        old = 'a' * 64
        image = 'sha256:' + 'b' * 64
        for path, content in {'original': old, 'image': image, 'owner': old, old + '.name': 'rackrec',
                              old + '.up': 'true', 'data/config.json': 'untouched', 'recordings/sample': 'video'}.items():
            (job / path).parent.mkdir(exist_ok=True)
            (job / path).write_text(content)
        subprocess.run(['tar', '-cf', 'source.tar', '-T', '/dev/null'], cwd=job, check=True)
        script = SCRIPT.replace('root=/volume1/docker/rackrec', 'root="$PWD"')
        if scenario in ('alias', 'alias_failure'):
            (job / 'viora.env').write_text('RR_PUBLIC_ORIGIN=https://video.example.org\nRR_PUBLIC_ALIAS=https://old.example.org\nRR_DEMO_RECORDERS=1\n')
        if scenario == 'proxy':
            (job / 'viora.env').write_text('RR_PUBLIC_ORIGIN=https://video.example.org\nRR_TRUSTED_PROXIES=127.0.0.1,192.0.2.9\nRR_HUB_ENABLED=1\n')
        if scenario == 'unexpected':
            (job / 'viora.env').write_text('RR_PORT=1234\n')
        result = subprocess.run(['bash', '-c', MOCK + '\nscenario=' + scenario + '\n' + script, 'test', '0.56.4'], cwd=job)
        if scenario == 'unexpected':
            assert result.returncode != 0 and (job / 'status').read_text().strip() == 'preflight_failed'
            assert (job / 'owner').read_text().strip() == old
            assert not (job / 'candidate.args').exists()
            print('ok refused unexpected runtime setting')
            return
        if scenario in ('proxy', 'alias', 'alias_failure'):
            args = (job / 'candidate.args').read_text().splitlines()
            for item in (job / 'viora.env').read_text().splitlines():
                assert args[args.index(item) - 1] == '-e'
        assert (job / 'origin.status').exists() == (scenario == 'alias_failure')
        success = scenario in ('ok', 'proxy', 'alias')
        assert (result.returncode == 0) == success
        assert (job / 'status').read_text().strip() == ('healthy' if success else 'rolled_back')
        assert (job / 'owner').read_text().strip() == ('new' if success else old)
        assert (job / 'rackrec:1').read_text().strip() == (image if success else 'base')
        assert (job / 'rackrec:1-prev').read_text().strip() == 'base'
        assert (job / (old + '.up')).read_text().strip() == ('false' if success else 'true')
        assert (job / 'new.up').read_text().strip() == ('true' if success else 'false')
        assert (job / 'recordings/sample').read_text() == 'video'
        assert (job / 'data/config.json').read_text() == 'untouched'
        print('ok', scenario)


if __name__ == '__main__':
    for name in ('ok', 'proxy', 'alias', 'alias_failure', 'unexpected', 'bad_rename', 'bad_start', 'bad_health', 'bad_version', 'recording_lost', 'traceback'):
        test(name)
