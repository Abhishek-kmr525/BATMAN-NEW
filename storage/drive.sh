#!/bin/bash
# Connects the media storage page to a Google Drive. Run once, after install.sh. See README.md.
#
#   bash storage/drive.sh client.json       the file from "Download JSON" in the Google Cloud console
#
# It shows a code. The owner of the Drive enters it at google.com/device within 30 minutes and allows the access.
# The page is off while this runs. Files that were uploaded before are moved into the Drive.
set -euo pipefail
CODE=/opt/media-storage CONF=/etc/media-storage NAME=media-storage
[ -s "${1:?Which file?}" ] || { echo "$1 is not there or empty."; exit 1; }
title=$(sudo sed -n 's/^STORE_TITLE="\(.*\)"$/\1/p' $CONF/env)
sudo systemctl stop $NAME
trap 'sudo systemctl start $NAME' EXIT
sudo -u $NAME env STORE_DIR=/srv/media-storage STORE_TITLE="$title" bash -c "umask 027; cd $CODE && .venv/bin/python drive.py connect" < "$1"
echo "Now delete $1: the page has its own copy."
