#!/bin/sh
# every test, inside the Docker image (where ffmpeg exists). Exit code 0 = all passed.
set -e
cd "$(dirname "$0")/.."
for t in smoke sessions tv connections analytics ai_worker managed pwa archive_ui archive_remove cameras_ui fastarchive mfa sso_providers identity public_origin hub_media hub_nvr hub hub_admin live_audio ext users_api invitations invitations_ui discover creds recorder snapgrab archive events retention motion notify notify2 notify_rules actions eventclip journal patrol users ptz perms storage schedule onvif_events thumbs health locks camtime camconfig video snapcaps upload watch objects camadmin timelapse report backup discover_extra channels channels_api recorders nvr nvr_stream smartsearch activate problems racklive share fsck quota recopts tools_api guard light update; do
  f=tools/${t}_test.py; [ "$t" = smoke ] && f=tools/smoke.py; [ "$t" = users_api ] && f=tools/users_api_test.py
  echo "== $t"
  python "$f"
done
echo "ALL TESTS OK"
