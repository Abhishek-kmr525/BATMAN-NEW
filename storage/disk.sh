#!/bin/bash
# Moves the media storage onto its own, new disk. Run once, after the disk is attached to the server in AWS.
#
#   bash storage/disk.sh /dev/nvme1n1       an EMPTY disk (see: lsblk -f)
#   bash storage/disk.sh --grow             after the disk was made bigger in AWS
#
# It formats the disk only if there is nothing on it.
set -euo pipefail
DATA=/srv/media-storage NAME=media-storage
if [ "${1:-}" = --grow ]; then
    sudo resize2fs "$(findmnt -no SOURCE --mountpoint $DATA)"; df -h $DATA; exit 0
fi
DISK="${1:?Which disk? See: lsblk -f}"
[[ "$(lsblk -dno TYPE "$DISK")" =~ ^(disk|loop)$ ]] || { echo "$DISK is not a disk."; exit 1; }
! findmnt --mountpoint $DATA >/dev/null || { echo "$DATA already has its own disk."; exit 1; }
[ "$(lsblk -no NAME "$DISK" | wc -l)" = 1 ] || { echo "$DISK has partitions. Nothing was changed."; exit 1; }
rc=0; sudo blkid -p "$DISK" >/dev/null || rc=$?
[ $rc = 2 ] || { echo "$DISK is not empty. Nothing was changed."; exit 1; }      # 2: blkid found nothing at all

sudo mkfs.ext4 -q -m 0 -L media-storage "$DISK"
uuid=$(sudo blkid -s UUID -o value "$DISK")
new=$(mktemp -d)
sudo mount "$DISK" "$new"
sudo systemctl stop $NAME
trap 'sudo systemctl start $NAME' EXIT
sudo cp -a $DATA/. "$new"/
sudo chown $NAME:$NAME "$new"; sudo chmod 750 "$new"
sudo diff -rq $DATA "$new" | grep -v 'lost+found' && { echo "The copy is not the same. The old folder is still in use."; exit 1; }
sudo umount "$new"; rmdir "$new"
sudo mv $DATA $DATA.old; sudo mkdir $DATA
echo "UUID=$uuid $DATA ext4 defaults,nofail,noatime 0 2" | sudo tee -a /etc/fstab >/dev/null
sudo systemctl daemon-reload
sudo mount $DATA
df -h $DATA
echo "Done. Check the page, then delete the old copy: sudo rm -rf $DATA.old"
