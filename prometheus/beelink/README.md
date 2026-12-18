# Beelink monitoring

Prometheus evaluates 14 rules every 30 seconds. Alerts stay local on the server.
The Compose stack exposes Prometheus on 127.0.0.1 only. To view it from a
workstation, run `ssh -N -L 127.0.0.1:19090:127.0.0.1:9090 beelink` and open
http://127.0.0.1:19090/alerts. The Grafana Prometheus data source also serves
the query `ALERTS{alertstate="firing"}`.

## Service layout

- Node Exporter uses the host network namespace to count physical traffic. It
  listens on the local-infra Docker bridge at 172.18.0.1:9100. Its original
  instance label is preserved for dashboard continuity.
- The systemd unit beelink-metrics.service runs an unprivileged Python process
  on 172.18.0.1:9399. The /jenkins endpoint reads the Jenkins HTTP API on
  127.0.0.1:8085. A failed API call returns HTTP 503 to Prometheus. The
  /metrics endpoint measures the last output modification of active FFmpeg
  processes writing to /data/encoded-video under
  `$DATA_ROOT/immich/assets` on the host. The systemd service defaults
  to `/srv/appdata` for DATA_ROOT. If you use a custom data root, set
  DATA_ROOT in a service override and restart beelink-metrics.service.
  Keep the project environment file private and out of this service.
  It reads process and file metadata only. No media filenames are exported.
- Uptime Kuma uses a dedicated API key for /metrics. It is stored in the
  Git-ignored prometheus/uptime_kuma.key with mode 0640, root and GID 65534.
  Restore this key together with its matching Kuma database. Prometheus
  discards the monitor_url label on ingestion.
- The active stack uses Alloy. The legacy Promtail profile and undeployed etcd
  have no active scrape jobs. If those services are deployed, add matching
  jobs to prometheus.yml.
- The rules cover target availability, CPU utilization and temperature, memory,
  OOM kills, filesystem capacity, I/O wait, network counters, PostgreSQL and
  Redis connectivity, Kuma status and missing data, Immich stalls and probe
  errors, and rule evaluation failures.

## Validation on the server

Run from the Compose project root.

```sh
docker compose config --quiet
docker exec prometheus promtool check config /etc/prometheus/prometheus.yml
docker exec -i prometheus promtool test rules /dev/stdin < prometheus/beelink/rules.test.yml
systemctl is-active beelink-metrics.service
docker network inspect local-infra --format '{{json .IPAM.Config}}'
```

Check /targets and /alerts after startup. Give the five-minute availability
rules time to settle. A website monitor can report a failed check while its
metrics endpoint is healthy. Confirm the expected URL and HTTP status before
changing a check.

## Recovery notes

The deployed copies of metrics.py and beelink-metrics.service are at
/usr/local/lib/beelink-monitor/metrics.py and
/etc/systemd/system/beelink-metrics.service. Keep them root-owned, mode 0644.
After restoring them on a replacement host, reload the systemd units and
enable beelink-metrics.service. If the Docker bridge subnet changes, review
metrics.py, compose/monitoring.yml and prometheus/prometheus.yml together
before starting monitoring. Keep the original configuration and SQLite backup
under /var/backups/beelink-20261217-1535 private. Restore application data
only from a verified backup and only when necessary.
