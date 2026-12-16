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
