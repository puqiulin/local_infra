# LunaTV on beelink

Source: https://github.com/MoonTechLab/LunaTV

Public URL: **http://8.137.169.225:18080**

Traffic: cd Nginx port 18080 (IP host) → cd FRP 127.0.0.1:7012 → beelink
127.0.0.1:3004 → LunaTV port 3000. The public entry uses HTTP.
Port 7012 is restricted to loopback on cd. Public connectivity on 7012 failed,
and the public entry is configured on port 18080. The cloud firewall must allow inbound TCP 18080. No domain is required.

## Operation

Run on beelink in `/home/oneday/work/self/local_infra`:

```sh
docker compose up -d lunatv lunatv-kvrocks
docker compose ps lunatv lunatv-kvrocks
docker compose logs --tail=100 lunatv lunatv-kvrocks
```

The main Compose file includes `docker-compose.lunatv.yml`. You can also run:

```sh
docker compose -p local_infra -f docker-compose.lunatv.yml up -d
```

Do not use `--remove-orphans` with the independent command, because the other
local_infra services share this project. Do not use `down -v`, which deletes data.
Both containers use `restart: unless-stopped`.

## Credentials and data

The existing admin username/password remain in ignored `.env` keys
`LUNATV_USERNAME` and `LUNATV_PASSWORD` (0600). Update the password there and
run `docker compose up -d lunatv` to rotate it.

Kvrocks has no published port. Its named volume is
`local_infra_lunatv_kvrocks_data`, mounted at `/var/lib/kvrocks` so a fresh
volume inherits UID 999 ownership. Database files live under `db`.
Stop both services before making a consistent volume filesystem backup.
No video or live sources were installed; add your own in the admin panel.

## Tunnel and IP entry

- `frp/lunatv.toml` is installed as `~/.config/frp/proxies/lunatv.toml`.
- Existing user `frpc.service` runs it and probes `/login`.
- cd `/etc/frp/frps.toml` permits port 7012.
- cd `/etc/nginx/sites-available/lunatv-ip` serves the public IP on port 18080.
- cd `lunatv-frp-guard.service` restricts backend port 7012 to loopback.
- The original `sprite3366.cn` Nginx config was restored. Its WeChat validation
  path is preserved; the domain no longer proxies to LunaTV.
- The now-unused apex certificate renewal config was moved to
  `/etc/letsencrypt/renewal-disabled/sprite3366.cn.conf`. Other certificates
  and their renewal timer remain unchanged.
- Homepage points to the public IP URL.

## Updates

Images are pinned by digest. Set `LUNATV_IMAGE` / `LUNATV_KVROCKS_IMAGE` in
`.env` to the desired new versions, then run:

```sh
docker compose pull lunatv lunatv-kvrocks
docker compose up -d lunatv lunatv-kvrocks
```

The repository's pre-existing unmerged index entries and user changes were
preserved; deployment changes were not staged or committed.
