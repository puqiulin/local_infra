# Media stack

The four media services share `${DATA_ROOT:-/srv/appdata}/media`. Keep
the Samba share limited to this subdirectory. Jellyfin stores its private
configuration and cache separately under `$DATA_ROOT/jellyfin`.

On a new host, set `DATA_ROOT`, `PUID` and `PGID`, then run
`scripts/bootstrap.sh` before starting Compose. For an existing library,
pause writers and copy the media folders with their permissions and ACLs
before switching mounts. Check the copy first. The old `MEDIA_ROOT`
variable is ignored. Container paths remain `/media/movies`, `/media/tv`,
`/music` and `/downloads`.

Default layout

```text
/srv/appdata/media/
├── downloads/
│   ├── complete/
│   └── incomplete/
├── movies/
├── music/
└── tv/
```

- qBittorrent writes only below `/srv/appdata/media/downloads`.
- Samba exposes `/srv/appdata/media` to authenticated LAN clients.
- Jellyfin mounts `/srv/appdata/media` read-only and indexes `movies` and `tv`.
- Navidrome mounts `/srv/appdata/media/music` read-only and serves the music library.

Runtime credentials and host-specific addresses belong in `.env`. Keep
non-secret placeholders in `.example.env`; never commit `.env` or `.env.*`.

The Web UIs and SMB port are bound to `LAN_BIND_IP`. Use a stable LAN address
or DHCP reservation. Do not bind qBittorrent or SMB to a public interface.

The scheduled backup includes this media directory, including incomplete
downloads. Plan for its growth. The Jellyfin cache is excluded.

After changing mounts, recreate the four services together.

```sh
docker compose up -d --no-deps --wait jellyfin navidrome qbittorrent samba
```

LAN endpoints:

```text
Jellyfin:    http://LAN_BIND_IP:8096
Navidrome:   http://LAN_BIND_IP:4533
qBittorrent: http://LAN_BIND_IP:QBITTORRENT_WEBUI_PORT
SMB:         smb://LAN_BIND_IP/Media
```

This deployment initializes Jellyfin and qBittorrent once from the corresponding
values in `.env`; changing `.env` later does not rotate an application password.
Samba reads its account hash from `.env` whenever its container is recreated;
the client password remains only in `.env` for the owner to retrieve.

Retrieve the three client credentials locally on the server:

```sh
grep -E '^(JELLYFIN_ADMIN_USER|JELLYFIN_ADMIN_PASSWORD|QBITTORRENT_USERNAME|QBITTORRENT_PASSWORD|SMB_PASSWORD)=' .env
```

Normal ingest workflow:

1. Download into `/srv/appdata/media/downloads/complete` with qBittorrent.
2. Move completed files into `movies` or `tv` over SMB or SSH.

Public Jellyfin access is served over HTTPS via `cd` Nginx reverse proxy
(`https://jellyfin.sprite3366.cn`) backed by a loopback-guarded FRP tunnel on
port `7021` (do not expose the raw HTTP FRP port directly).

## Kiwix offline library

Kiwix reads `${DATA_ROOT:-/srv/appdata}/kiwix` through a read-only
`/data` mount. The Media SMB share is separate. Restic backs up the subscription
list and keeps private archives. See the update policy below for exclusions.

1. Set `DATA_ROOT`, `PUID` and `PGID` in `.env` before running
   `scripts/bootstrap.sh`. Restore the library under that data root.
   The configured user needs read access to the files and directory.
2. Copy complete `.zim` files from the [Kiwix library](https://library.kiwix.org/)
   directly into the directory. Subdirectories are not scanned.
3. On a new Linux host with systemd and nftables, install the included
   firewall rule before starting Kiwix. It blocks routed connections
   to the dedicated `br-kiwix` bridge, including on older Docker engines.

```sh
sudo install -m 0644 scripts/kiwix-lan-guard.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now kiwix-lan-guard.service
docker compose up -d kiwix
```

After changing the collection, run `docker compose restart kiwix`.
Check `docker compose ps kiwix` for HTTP health and
`docker compose logs --tail=50 kiwix` for skipped files.

### Access

Use [the HTTPS library](https://kiwix.sprite3366.cn/) and sign in.
[FRP and Nginx setup](frp/README.md#kiwix) runs separately from the
library. Keep the password file on the HTTPS server when moving Beelink.

Only the loopback address on Beelink publishes port 8080. For a local
check over SSH, run
`curl -fsS http://127.0.0.1:8080/catalog/v2/entries` on Beelink.
This local endpoint is used by FRP and has no login prompt.

### Automatic updates and backups

`kiwix/subscriptions.yml` lists the only series that the updater manages.
Use the Kiwix category and the exact filename without `_YYYY-MM.zim`.
Choose `every_months` of 1, 3, 6 or 12 and set a per-download limit in MiB.
The timer runs on the first day of each month at 05:30 Taipei time plus
up to 15 minutes. Longer intervals count from January. A manual run
without `--scheduled` checks all subscriptions.

The service runs as `oneday` and reads `DATA_ROOT` from the project
`.env`. On a replacement Linux host, check the user and project path in
the service file, install Python 3.11+ with PyYAML, curl and Docker Compose,
then start Kiwix before enabling updates. Run these commands from the
repository root on a new installation.

```sh
python3 -IB scripts/kiwix-update.py --check
sudo install -m 0644 scripts/kiwix-update.service scripts/kiwix-update.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start kiwix-update.service
sudo systemctl enable --now kiwix-update.timer
systemctl list-timers kiwix-update.timer
journalctl -u kiwix-update.service -n 30
```

Downloads go to `.downloads` under the library. The updater checks the
published size and SHA-256 before switching editions. It checks the Kiwix
catalog after a restart and restores the previous edition if loading fails.
Only a single matching edition can be active per series. Existing files
are never overwritten. Within a run, interrupted downloads retry from
the partial byte count on HTTPS mirrors. Failed runs leave their unique
`.tmp` files. A new download must leave at least 1 GiB available.

The active subscriptions include Python and other DevDocs, Chinese and
English Wikipedia Maxi, Linux wikis, Stack Exchange including Stack
Overflow, Wiktionary, iFixit, Wikivoyage, Wikibooks and Chinese Gutenberg.
English Gutenberg is disabled. Run `python3 -IB scripts/kiwix-update.py`
for all subscriptions or append `--only devdocs_en_git devdocs_en_go`
to check and install a subset. For a read-only preview use `--check`.

Up to three workers prepare and verify downloads in parallel. The
`.downloads` lock prevents duplicate batches. Only the final switch
needs the exclusive library lock, so the existing library stays readable
while a batch downloads. A failed download leaves its live edition alone.
Other verified files can still install, and the job reports failure with
the names that need another attempt. Check the journal before retrying.

The updater checks the prepared files again under the library lock,
moves them into place and runs `docker compose restart kiwix` once per
changed batch. A fully current and visible batch requires no restart.
The container opens `/data/*.zim` on startup. A single catalog response
must include all expected new and unchanged entries. If switching fails,
the updater reverses the moves and, if a restart was attempted, restarts
Kiwix again to restore the previous catalog. Older editions are retired
only after all replacement entries and verification records are confirmed.

On Beelink, only the following previous editions are permanently deleted
after the batch succeeds. These paths are explicitly listed in the
updater's `MANAGED_SERIES` policy. Adding a subscription to YAML alone
does not grant permission to delete its previous editions.

- `/srv/appdata/kiwix/.previous/devdocs_en_python.zim`
- `/srv/appdata/kiwix/.previous/wikipedia_zh_all_maxi.zim`
- `/srv/appdata/kiwix/.previous/wikipedia_en_all_maxi.zim`
- `/srv/appdata/kiwix/.previous/devdocs_en_docker.zim`
- `/srv/appdata/kiwix/.previous/devdocs_en_kubernetes.zim`
- `/srv/appdata/kiwix/.previous/devdocs_en_nginx.zim`
- `/srv/appdata/kiwix/.previous/devdocs_en_bash.zim`
- `/srv/appdata/kiwix/.previous/devdocs_en_git.zim`
- `/srv/appdata/kiwix/.previous/devdocs_en_go.zim`
- `/srv/appdata/kiwix/.previous/devdocs_en_postgresql.zim`
- `/srv/appdata/kiwix/.previous/devdocs_en_redis.zim`
- `/srv/appdata/kiwix/.previous/devdocs_en_sqlite.zim`
- `/srv/appdata/kiwix/.previous/devdocs_en_javascript.zim`
- `/srv/appdata/kiwix/.previous/devdocs_en_rust.zim`
- `/srv/appdata/kiwix/.previous/devdocs_en_ansible.zim`
- `/srv/appdata/kiwix/.previous/devdocs_en_http.zim`
- `/srv/appdata/kiwix/.previous/archlinux_en_all_maxi.zim`
- `/srv/appdata/kiwix/.previous/alpinelinux_en_all_maxi.zim`
- `/srv/appdata/kiwix/.previous/devops.stackexchange.com_en_all.zim`
- `/srv/appdata/kiwix/.previous/networkengineering.stackexchange.com_en_all.zim`
- `/srv/appdata/kiwix/.previous/security.stackexchange.com_en_all.zim`
- `/srv/appdata/kiwix/.previous/dba.stackexchange.com_en_all.zim`
- `/srv/appdata/kiwix/.previous/unix.stackexchange.com_en_all.zim`
- `/srv/appdata/kiwix/.previous/serverfault.com_en_all.zim`
- `/srv/appdata/kiwix/.previous/askubuntu.com_en_all.zim`
- `/srv/appdata/kiwix/.previous/superuser.com_en_all.zim`
- `/srv/appdata/kiwix/.previous/ell.stackexchange.com_en_all.zim`
- `/srv/appdata/kiwix/.previous/english.stackexchange.com_en_all.zim`
- `/srv/appdata/kiwix/.previous/wikivoyage_zh_all_maxi.zim`
- `/srv/appdata/kiwix/.previous/wikivoyage_en_all_maxi.zim`
- `/srv/appdata/kiwix/.previous/wikibooks_zh_all_maxi.zim`
- `/srv/appdata/kiwix/.previous/wikibooks_en_all_maxi.zim`
- `/srv/appdata/kiwix/.previous/ifixit_zh_all.zim`
- `/srv/appdata/kiwix/.previous/ifixit_en_all.zim`
- `/srv/appdata/kiwix/.previous/wiktionary_zh_all_nopic.zim`
- `/srv/appdata/kiwix/.previous/wiktionary_en_all_nopic.zim`
- `/srv/appdata/kiwix/.previous/gutenberg_zh_all.zim`
- `/srv/appdata/kiwix/.previous/stackoverflow.com_en_all.zim`

These fixed paths are used only during a verified upgrade. No previous
edition is kept after success. No Trash is used. A pre-existing file at
one of these paths blocks the upgrade for that series. Inspect the file
before retrying. The updater does not sweep old files or failed downloads.
Other series and other library roots keep dated previous editions.

The backup job saves the subscription list and checks the updater status.
It skips an exact active or previous ZIM only if the series is subscribed,
the file still matches its local verification record in `.verified`, and
Kiwix still publishes matching metadata and a mirror. If the timer is
disabled, verification fails, or an edition is no longer listed for download,
Restic keeps that archive. Private and manually added books without
verification records stay covered. A previously excluded edition may
disappear from Kiwix, so keep a separate copy if that exact date matters.

To restore, recover the project, subscription list and private books,
start Kiwix, then run `python3 -IB scripts/kiwix-update.py` to download
the newest available editions. Run the offline checks with
`python3 -IB scripts/test_kiwix_update.py`. Tests use new private
directories and leave their small test files in place.
