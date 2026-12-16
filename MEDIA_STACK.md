# Media stack

The media stack keeps one host directory as the source of truth:

```text
/srv/media/
├── downloads/
│   ├── complete/
│   └── incomplete/
├── movies/
├── music/
└── tv/
```

- qBittorrent writes only below `/srv/media/downloads`.
- Samba exposes `/srv/media` to authenticated LAN clients.
- Jellyfin mounts `/srv/media` read-only and indexes `movies` and `tv`.
- Navidrome mounts `/srv/media/music` read-only and serves the music library.

Runtime credentials and host-specific addresses belong in `.env`. Keep
non-secret placeholders in `.example.env`; never commit `.env` or `.env.*`.

The Web UIs and SMB port are bound to `MEDIA_BIND_IP`. Use a stable LAN address
or DHCP reservation. Do not bind qBittorrent or SMB to a public interface.

After changing the media bind mounts, recreate only the affected services:

```sh
docker compose up -d jellyfin navidrome qbittorrent samba
```

LAN endpoints:

```text
Jellyfin:    http://MEDIA_BIND_IP:8096
Navidrome:   http://LAN_BIND_IP:4533
qBittorrent: http://MEDIA_BIND_IP:QBITTORRENT_WEBUI_PORT
SMB:         smb://MEDIA_BIND_IP/Media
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

1. Download into `/srv/media/downloads/complete` with qBittorrent.
2. Move completed files into `movies` or `tv` over SMB or SSH.

Public Jellyfin access is served over HTTPS via `cd` Nginx reverse proxy
(`https://jellyfin.sprite3366.cn`) backed by a loopback-guarded FRP tunnel on
port `7021` (do not expose the raw HTTP FRP port directly).
