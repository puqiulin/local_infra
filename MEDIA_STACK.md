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
`/data` mount. The library is part of the application data copied during
a move and is included by `scripts/backup.sh`. Allow enough backup space
for your ZIM files. The Media SMB share is separate.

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
