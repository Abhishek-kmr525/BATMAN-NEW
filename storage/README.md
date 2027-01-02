# storage/ - media storage page

A private page to upload, preview and download photos, videos and documents. It runs on the same server as the trading portal and is separate from it: own program, own Linux user, own password, own folder. The people who use it can't get into the portal with their password.

- Drag and drop files or whole folders. Folders keep their structure.
- An upload that breaks off continues where it stopped. After a reload, choose the same files again: what is already there is skipped.
- Preview: photos, videos, audio, PDF, Word (.docx), Excel (.xlsx) and text. The browser decides which photo and video formats it can show; the rest can be downloaded.
- Deleted files go to the trash and take up space until the trash is emptied.
- Uploads stop while 8 GB of the disk is still free, so they can't fill it.

## Install or update

On the server, in the repository folder:

```bash
bash storage/install.sh my-storage "My storage"
bash deploy/linux/public.sh
```

The page is then at `https://SERVER_IP/my-storage/`. The password is in `/etc/media-storage/password`; `install.sh --new-password` changes it and logs everyone out. New code from GitHub is **not** installed by itself: run `install.sh` again.

## More space: an own disk

1. AWS console → EC2 → Volumes → Create volume: type **Cold HDD (sc1)**, size 1000 GiB, **the same Availability Zone as the server**. Then Actions → Attach volume.
2. On the server: `lsblk -f` shows the new, empty disk. Then `bash storage/disk.sh /dev/nvme1n1`.

Later the disk can be made bigger in AWS while it is in use (then `disk.sh --grow`), but never smaller. AWS charges for the size of the disk, not for what is on it. There is no backup unless you make snapshots.

## Try it on your own computer

```bash
cd storage && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
echo a-long-test-password > /tmp/pw
STORE_DIR=/tmp/store STORE_PASSWORD_FILE=/tmp/pw STORE_INSECURE=1 .venv/bin/gunicorn --threads 8 -b 127.0.0.1:8070 app:app
.venv/bin/python -m unittest discover tests
```

`static/vendor` holds pdf.js 6.5.438 (Apache 2.0), docx-preview 0.4.1 (Apache 2.0), JSZip 3.10.2 (MIT) and ExcelJS 4.4.0 (MIT), unchanged.
