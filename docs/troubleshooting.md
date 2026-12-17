# Troubleshooting

Normal progress is printed unbuffered to stdout (`WAN IP: ...`, `Updated ...`, `Unchanged ...`, `Skipping ...`). Configuration and runtime errors are printed as a single line on stderr prefixed with `Error: ` (invalid CLI arguments print standard `argparse` usage and `transip-ddns: error: ...` on stderr and exit with code `2`).

## 401 "Remote IP is not authorized for this request"

```text
Error: TransIP API error: 401: Remote IP is not authorized for this request
```

**Cause**: TransIP rejected authentication from your current public IP. If the key pair was created with **"accept only whitelisted IP addresses"** enabled, TransIP restricts calls to your account's whitelisted IPs (and `transip.globalKey` defaults to `false`).

**Fix**:

- For dynamic public IPs: in the TransIP control panel (API settings), create a dedicated key pair for DDNS with **"accept only whitelisted IP addresses"** turned **off** and set `"globalKey": true` in `config.json`. Keep the key protected because TransIP API keys act on the whole account and an unwhitelisted key works from any IP if leaked. See [Using `globalKey` with dynamic public IPs](configuration.md#using-globalkey-with-dynamic-public-ips).
- For a static IP: add your current public IP to your account's IP whitelist in the TransIP control panel.

## Permission denied on the private key file

```text
Error: Cannot read private key file '/secrets/private.key': Permission denied
```

**Cause**: The container runs as UID/GID `65532` by default. If the host key file has mode `0600` owned by another user (such as your login user or root), UID `65532` cannot read it. This fails at startup with exit code `2`.

**Fix**:

- **Docker**: keep the key at mode `0600` and run with your host UID and GID instead of loosening permissions (or `chown 65532:65532` with mode `0400`/`0600` to run without `--user`):

  ```sh
  docker run --rm --read-only --user "$(id -u):$(id -g)" \
    -v "$(pwd)/data/config.json:/data/config.json:ro" \
    -v "$(pwd)/secrets/private.key:/secrets/private.key:ro" \
    ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0
  ```

  With rootless Docker or Podman, `--user` maps to a subordinate UID; with Podman pass `--userns=keep-id`, or make the key readable to the mapped UID.

- **Docker Compose**: set `user:` to your literal `id -u` and `id -g` values (for example `user: "1000:1000"`).
- **Kubernetes**: Secret volumes default to mode `0644`, which is readable by UID `65532`. If you set a tighter `defaultMode` (such as decimal `288`, the unambiguous equivalent of octal `0440`), set `fsGroup: 65532` in the pod template's `spec.securityContext` (`runAsGroup` alone does not change volume file group ownership).

Other exit code `2` file errors include `Config file not found`, `Private key file not found`, `Private key file is empty`, and `... is not valid UTF-8`. Verify the mount paths (`-v ...:/data/config.json:ro`, `-v ...:/secrets/private.key:ro`) match `privateKeyPath` and `--config` / `TRANSIP_DDNS_CONFIG`, and ensure both files are plain UTF-8 text.

## "No matching A record" or "No A records were checked"

```text
Error: No matching A record 'home' found for domain 'example.com'
```

**Cause**: The updater only modifies existing `A` records at TransIP; it does not create new records. Common reasons:

- The record does not exist yet in the TransIP DNS panel for that domain.
- `name` was set to the full hostname (`home.example.com`) instead of the relative record name (`home`), or empty instead of `@` for the apex record.
- The record exists at TransIP with a different type (such as `CNAME` or `AAAA`).

All other configured domains and entries in the same run are still processed and updated before the command exits with code `1`.

If you see:

```text
Error: No A records were checked; configure at least one A entry
```

Every configured entry had a type other than `A` (non-`A` entries are skipped). Add at least one entry with `"type": "A"`.

## WAN check failures

WAN lookup errors always abort the run with exit code `1` before calling the TransIP API.

- **Non-public IPv4 address** (`Error: Non-public IPv4 address from <url>: <ip>`): the endpoint returned a private (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), loopback (`127.0.0.0/8`), link-local (`169.254.0.0/16`), CGNAT (`100.64.0.0/10`), multicast, reserved, or RFC 5737 documentation IP (`192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`). Check whether an HTTP proxy, captive portal, VPN, or carrier-grade NAT is in the path.
- **Invalid IPv4 address** (`Error: Invalid IPv4 address from <url>: ...`): the endpoint returned HTML, an IPv6 address (for example `2001:db8::1`), an empty body, or multiple lines. On dual-stack hosts where `https://icanhazip.com` answers over IPv6, set `wanCheckURL` to an IPv4-only HTTPS endpoint such as `https://ipv4.icanhazip.com` or `https://api.ipify.org`.
- **Redirect rejected** (`Error: WAN IP lookup redirected (<url>): HTTP 301`): redirects are disabled (`allow_redirects=False`). Update `wanCheckURL` to the final HTTPS URL directly.
- **Oversized or non-UTF-8 response** (`exceeded 256 bytes` or `Invalid non-UTF-8 response`): the endpoint is returning a web page or binary payload instead of a plain-text IPv4 address.
- **Insecure HTTP warning** (`Warning: wanCheckURL uses insecure HTTP (<url>); consider switching to HTTPS`): printed to stderr on every check without failing the run. Switch `wanCheckURL` to `https://` to silence it and protect the lookup in transit.

## Timeouts

- **WAN lookup timeout (15s)**: `Error: WAN IP lookup failed (<url>): ... timed out`. Verify outbound HTTPS connectivity and DNS resolution from the host, container, or pod, or test an alternate `wanCheckURL`.
- **TransIP API timeout (30s)**: `Error: TransIP API error: ...` (during auth) or `Error: TransIP API error for domain '<domain>': ...` / `Error: TransIP API error updating <record>.<domain>: ...`. Verify outbound TCP 443 access to `api.transip.nl`.
- **Kubernetes `CronJob` deadline**: if you manage many domains, ensure `jobTemplate.spec.activeDeadlineSeconds` (120s in the example) gives enough headroom for the WAN check and TransIP API calls.

## Reading exit codes

| Code | Category | Typical cause |
| --- | --- | --- |
| `0` | Success | All configured `A` records were checked and are up to date or updated |
| `1` | Runtime error | WAN lookup/validation failure, TransIP API error (including HTTP 401/404/500), missing `A` record at TransIP, or zero `A` records checked |
| `2` | Configuration or CLI error | Missing/unreadable/non-UTF-8/invalid `config.json`, missing/unreadable/non-UTF-8/empty private key, missing required key, wrong field type, or invalid CLI flags (for example `--interval 0`) |

In loop mode (`--interval`):

- Config and private key validation happens once at startup; any error exits immediately with code `2`.
- Runtime errors during an iteration are printed to stderr and the loop sleeps until the next interval instead of exiting.
- Stopping the loop with `SIGINT` (`Ctrl-C`) exits with code `0`.

## Using `--debug`

By default, configuration and runtime errors are collapsed to a single line on stderr so cron and container logs stay readable (invalid CLI arguments always print `argparse` usage and `transip-ddns: error: ...`). Pass `--debug` to print full Python tracebacks on stderr for configuration and runtime errors:

```sh
docker run --rm --read-only \
  --user "$(id -u):$(id -g)" \
  -v "$(pwd)/data/config.json:/data/config.json:ro" \
  -v "$(pwd)/secrets/private.key:/secrets/private.key:ro" \
  ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0 --debug
```
