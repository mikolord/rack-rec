#!/bin/sh
# every test, inside the Docker image (where ffmpeg exists). Exit code 0 = all passed.
set -e
cd "$(dirname "$0")/.."
for t in smoke discover creds recorder archive events motion notify users ptz storage schedule onvif_events thumbs health locks camtime camconfig camadmin timelapse report backup discover_extra; do
  f=tools/${t}_test.py; [ "$t" = smoke ] && f=tools/smoke.py
  echo "== $t"
  python "$f"
done
echo "ALL TESTS OK"
