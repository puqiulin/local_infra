# Media stack

The media stack keeps one host directory as the source of truth:

```text
/srv/media/
├── downloads/
│   ├── complete/
│   └── incomplete/
├── movies/
└── tv/
```

- qBittorrent writes only below `/srv/media/downloads`.
- Samba exposes `/srv/media` to authenticated LAN clients.
- Nextcloud exposes `/srv/media` as the `Media` local external storage.
- Jellyfin mounts `/srv/media` read-only and indexes `movies` and `tv`.

Runtime credentials and host-specific addresses belong in `.env`. Keep
non-secret placeholders in `.example.env`; never commit `.env` or `.env.*`.

The Web UIs and SMB port are bound to `MEDIA_BIND_IP`. Use a stable LAN address
or DHCP reservation. Do not bind qBittorrent or SMB to a public interface.

After changing the media bind mounts, recreate only the affected services:

```sh
docker compose up -d nextcloud nextcloud-cron jellyfin qbittorrent samba
```

LAN endpoints:

```text
Jellyfin:    http://MEDIA_BIND_IP:8096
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
2. Move completed files into `movies` or `tv` over SMB or Nextcloud.
3. Trigger a scoped Nextcloud refresh after an out-of-band SMB, SSH, or
   qBittorrent change:

```sh
docker compose exec -T -u www-data nextcloud \
  php occ files_external:scan 1
```

Do not move files directly out of Nextcloud's internal Docker volume. Move them
through the `Media` external storage instead so its database index stays valid.

Public Jellyfin access requires a separate authenticated HTTPS reverse proxy or
VPN. Do not publish the local HTTP port directly through FRP.
