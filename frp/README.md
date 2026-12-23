# FRP tunnels

## Syncthing

Start the local application with:

```sh
docker compose up -d syncthing
```

The local FRP client includes `~/.config/frp/proxies/*.toml`. Install
`syncthing.toml` in that directory and restart the user service:

```sh
install -m 600 frp/syncthing.toml ~/.config/frp/proxies/syncthing.toml
systemctl --user restart frpc
```

The `cd` FRP server must include `{ single = 7008 }` in its `allowPorts` list.
Restrict port `7008` to loopback on `cd` and serve the Web GUI over HTTPS via
Nginx (`https://syncthing.sprite3366.cn`) with GUI authentication enabled in
Syncthing.

The FRP tunnel exposes only the Web GUI (`8384/tcp`). Fast LAN sync runs
directly on `22000/tcp`, `22000/udp`, and `21027/udp`; off-LAN peers sync via
Syncthing global discovery and encrypted relays.

## OpenCloud

[OpenCloud](https://opencloud.sprite3366.cn/) uses its own OpenID Connect
sign-in. Nginx must pass the Authorization header through for sync clients
and WebDAV. Demo accounts and guest links are disabled. Public shares
require a password.

On a fresh host, set `OPENCLOUD_ADMIN_PASSWORD` in the private `.env`
and keep the encrypted `.env.enc` in sync. Run `scripts/bootstrap.sh` to
prepare the private directories, then `docker compose up -d opencloud`.
The first run creates the `admin` account. Change its password in OpenCloud.
Editing the environment later does not reset an existing account.

Keep `$DATA_ROOT/opencloud/config` and `$DATA_ROOT/opencloud/data` together
when backing up or restoring. Both are under the existing Restic backup
root. The thumbnail worker runs on an internal network with no file mounts.

1. On `cd`, install [opencloud-guard.nft](opencloud-guard.nft) in `/etc/frp/`
   and [opencloud-frp-guard.service](opencloud-frp-guard.service) in
   `/etc/systemd/system/`. Run `systemctl daemon-reload` and
   `systemctl enable --now opencloud-frp-guard.service`. Check
   `nft list table inet opencloud_guard` before allowing TCP 7024 in FRP.
   Keep the port closed in the cloud firewall.
2. Add `{ single = 7024 }` to `allowPorts` in `/etc/frp/frps.toml` and run
   `frps verify -c /etc/frp/frps.toml`. Restart `frps` to apply the change.
   This briefly disconnects all tunnels, including SSH to Beelink.
3. On Beelink, install [opencloud.toml](opencloud.toml) as
   `~/.config/frp/proxies/opencloud.toml` with mode `0600`. Verify with
   `~/.local/bin/frpc verify -c ~/.config/frp/frpc.toml` and run
   `systemctl --user restart frpc`. The TLS-enabled client forwards
   `127.0.0.1:7024` on `cd` to `127.0.0.1:9200` on Beelink.
4. On `cd`, use the OpenCloud section of the [Nginx example](../nginx/cd-server.conf.example)
   with `opencloud.example.com` replaced by `opencloud.sprite3366.cn`.
   Enable the HTTP block first and create `/var/www/opencloud-acme`. Run
   `certbot certonly --webroot -w /var/www/opencloud-acme -d opencloud.sprite3366.cn`,
   then enable the map and HTTPS block. Test with `nginx -t` before each reload.

Verify that `/.well-known/openid-configuration` advertises the HTTPS site as
issuer and that an anonymous GET to `/graph/v1.0/me` returns HTTP 401.

## Portainer

Start Portainer and install its proxy definition:

```sh
docker compose up -d portainer
install -m 600 frp/portainer.toml ~/.config/frp/proxies/portainer.toml
systemctl --user restart frpc
```

The `cd` FRP server must include `{ single = 7009 }` in its `allowPorts` list,
and the cloud provider's security group must permit inbound TCP port `7009`.
Portainer is then available at:

```text
https://8.137.169.225:7009
```

Portainer uses a self-signed TLS certificate by default. Because Portainer has
control of the Docker socket, restrict public port `7009` to trusted source IPs
or access it through a VPN rather than exposing it to the whole internet.

## Homepage

Start Homepage and its read-only Docker API proxy, then install the FRP proxy:

```sh
docker compose up -d homepage
install -m 600 frp/homepage.toml ~/.config/frp/proxies/homepage.toml
systemctl --user restart frpc
```

The `cd` FRP server must include `{ single = 7010 }` in its `allowPorts` list,
and the cloud provider's security group must permit inbound TCP port `7010`.
Homepage is then available at:

```text
http://8.137.169.225:7010
```

Homepage does not provide authentication. Restrict public port `7010` to
trusted source IPs or put the dashboard behind an authenticated HTTPS proxy.

## LunaTV

See [LUNATV.md](../LUNATV.md) for the IP-based deployment at
http://8.137.169.225:18080. cd Nginx forwards the IP host to FRP port 7012,
which is restricted to loopback. No domain is used for LunaTV.

## Immich

Start Immich and its dedicated database/Valkey/ML services, then install the FRP proxy:

```sh
docker compose up -d immich-postgres immich-redis immich-machine-learning immich-server
install -m 600 frp/immich.toml ~/.config/frp/proxies/immich.toml
systemctl --user restart frpc
```

The `cd` FRP server must include `{ single = 7018 }` in its `allowPorts` list.
Restrict port `7018` to loopback on `cd` and serve Immich over HTTPS via Nginx
(`https://immich.sprite3366.cn`) with large upload limits and WebSocket support.

## Backrest

Start Backrest with login authentication configured, then install the FRP proxy:

```sh
docker compose up -d backrest
install -m 600 frp/backrest.toml ~/.config/frp/proxies/backrest.toml
systemctl --user restart frpc
```

The `cd` FRP server must include `{ single = 7019 }` in its `allowPorts` list.
Restrict port `7019` to loopback on `cd` and serve Backrest over HTTPS via Nginx
(`https://backrest.sprite3366.cn`) with Backrest login authentication enabled.

## Navidrome

Start Navidrome and initialize the admin account, then install the FRP proxy:

```sh
docker compose up -d navidrome
install -m 600 frp/navidrome.toml ~/.config/frp/proxies/navidrome.toml
systemctl --user restart frpc
```

The `cd` FRP server must include `{ single = 7020 }` in its `allowPorts` list.
Restrict port `7020` to loopback on `cd` and serve Navidrome over HTTPS via
Nginx (`https://navidrome.sprite3366.cn`).

## Jellyfin

Ensure Jellyfin is initialized (`StartupWizardCompleted: true`) and dual-bound
to `127.0.0.1:8096`, then install the FRP proxy:

```sh
docker compose up -d jellyfin
install -m 600 frp/jellyfin.toml ~/.config/frp/proxies/jellyfin.toml
systemctl --user restart frpc
```

The `cd` FRP server must include `{ single = 7021 }` in its `allowPorts` list.
Restrict port `7021` to loopback on `cd` and serve Jellyfin over HTTPS via
Nginx (`https://jellyfin.sprite3366.cn`) with WebSocket support (`/socket`) and
`proxy_buffering off`.

## Kiwix

[HTTPS library](https://kiwix.sprite3366.cn/) · [Media setup](../MEDIA_STACK.md#kiwix-offline-library)

Nginx on `cd` requires HTTP Basic authentication over TLS for the entire
site, including the catalog and article URLs. The hash file is separate from
the Beelink data. On a new edge host, provision `/etc/nginx/kiwix.htpasswd`
with a crypt-compatible hash, owner `root:www-data` and mode `0640` before
reloading Nginx. Keep the password out of the repository. Nginx strips
the Authorization header before forwarding requests to Kiwix.

1. On `cd`, enable `kiwix-frp-guard.service` before opening the tunnel. Its
   nftables rule drops TCP traffic to port 7023 arriving outside loopback
   for both IPv4 and IPv6. Keep this port closed in the cloud firewall.
2. Include `{ single = 7023 }` in `allowPorts` in `/etc/frp/frps.toml`.
   Verify with `frps verify -c /etc/frp/frps.toml`. Restarting frps briefly
   interrupts other tunnels, including SSH to Beelink.
3. On Beelink, start `docker compose up -d kiwix` and install
   [kiwix.toml](kiwix.toml) as `~/.config/frp/proxies/kiwix.toml` with mode
   `0600`. Run `~/.local/bin/frpc verify -c ~/.config/frp/frpc.toml` and
   `systemctl --user restart frpc`. Reconnect if using the SSH tunnel.
4. On `cd`, Nginx redirects HTTP to HTTPS except for Certbot challenges
   under `/var/www/kiwix-acme`. The HTTPS site forwards to
   `127.0.0.1:7023`, which reaches `127.0.0.1:8080` on Beelink.
   See the [Nginx example](../nginx/cd-server.conf.example).

An anonymous request should return HTTP 401. To check the catalog,
run `curl -fsS --user oneday https://kiwix.sprite3366.cn/catalog/v2/entries`
and enter the password when prompted.
