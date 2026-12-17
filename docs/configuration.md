# Configuration

Copy [data/config-example.json](../data/config-example.json) to `data/config.json` and place your TransIP API PEM private key where `privateKeyPath` points (see [secrets/private.key.example](../secrets/private.key.example) for the expected format):

```json
{
  "transip": {
    "login": "example-user",
    "privateKeyPath": "/secrets/private.key",
    "globalKey": false
  },
  "domainsToCheck": {
    "domains": [
      {
        "domain": "example.com",
        "dnsEntries": [
          {
            "name": "@",
            "type": "A"
          },
          {
            "name": "home",
            "type": "A"
          }
        ]
      }
    ]
  },
  "wanCheckURL": "https://icanhazip.com"
}
```

## Configuration reference

| Field | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `transip.login` | string | yes | - | TransIP account username (non-empty string) |
| `transip.privateKeyPath` | string | yes | - | Path to the UTF-8 PEM-encoded TransIP API RSA private key (must exist and be non-empty) |
| `transip.globalKey` | boolean | no | `false` | Request an access token usable from any IP address (`global_key=True`); must be a JSON boolean |
| `domainsToCheck.domains` | array | yes | - | List of domains to check (at least one) |
| `domainsToCheck.domains[].domain` | string | yes | - | Domain name (for example `example.com`) |
| `domainsToCheck.domains[].dnsEntries` | array | yes | - | List of DNS entries to check (at least one) |
| `domainsToCheck.domains[].dnsEntries[].name` | string | yes | - | Record name relative to the domain (for example `@`, `home`) |
| `domainsToCheck.domains[].dnsEntries[].type` | string | yes | - | Record type (case-insensitive); only `A` records are updated, other types are skipped (at least one `A` record must be checked per run) |
| `wanCheckURL` | string | no | `https://icanhazip.com` | Endpoint returning the current public IPv4 address as plain text; must start with `http://` or `https://` |

Notes:

- Legacy v2 keys such as `logLocation`, `logLevel`, `dnsCheckInterval`, and per-entry `expire` are accepted and ignored so existing v2 configuration files continue to load.
- Existing `name`, `type`, and `expire` (TTL) values on TransIP records are preserved when an `A` record's IP address is updated.
- In loop mode (`--interval`), the config file and private key file are read once at startup. Restart the process or container after changing either file.

## Using `globalKey` with dynamic public IPs

If a TransIP API key pair was created with **"accept only whitelisted IP addresses"** enabled, TransIP restricts requests to your account's whitelisted IP addresses. When your WAN IP changes, authentication fails with `401: Remote IP is not authorized for this request`.

To allow updates from any IP address:

1. In the TransIP control panel (API settings), create a dedicated key pair for DDNS with **"accept only whitelisted IP addresses"** turned **off**.
2. Set `"globalKey": true` under `transip` in your `config.json`.

**Security trade-off**: TransIP API keys act on the whole account; with IP whitelisting turned off and `"globalKey": true`, a leaked key works from any IP address. Protect the private key file (for example `chmod 600` or a secret manager) and use a dedicated key pair for DDNS instead of relaxing an existing shared key.

If your host has a fixed IP listed in your account's IP whitelist and you prefer IP-restricted tokens, leave `"globalKey": false` (the default).

## WAN check URL rules

Before calling the TransIP API, the updater fetches and validates your current public IPv4 address from `wanCheckURL`:

- **Scheme**: must start with `http://` or `https://`. Plain `http://` is allowed for backward compatibility, but prints a warning on stderr (`Warning: wanCheckURL uses insecure HTTP (...); consider switching to HTTPS`). Prefer `https://`.
- **No redirects**: `allow_redirects=False` is enforced; any HTTP `3xx` response fails the run. Use the final endpoint URL directly.
- **Bounded response size**: the response body is streamed with a 256-byte cap. Larger responses are rejected before reading the full body.
- **Plain-text UTF-8 IPv4**: the response must decode as UTF-8 and parse as a single `ipaddress.IPv4Address` after stripping whitespace. HTML pages, IPv6 addresses, or multi-line outputs are rejected.
- **Public global non-multicast IPv4**: the parsed address must satisfy `ip.is_global and not ip.is_multicast`. Private (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), loopback (`127.0.0.0/8`), link-local (`169.254.0.0/16`), CGNAT (`100.64.0.0/10`), multicast (`224.0.0.0/4`), reserved (`240.0.0.0/4`), unspecified (`0.0.0.0`), and RFC 5737 documentation ranges (`192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`) are rejected.
- **Fail before DNS**: if WAN lookup or validation fails, no TransIP API calls are made.

If your host is dual-stack and the default `https://icanhazip.com` answers over IPv6, point `wanCheckURL` at an IPv4-only HTTPS endpoint such as `https://ipv4.icanhazip.com` or `https://api.ipify.org`.

## Timeouts and update behavior

- **WAN lookup timeout**: 15-second HTTP timeout.
- **TransIP API timeout**: 30-second HTTP timeout (connect and read) enforced on every TransIP authentication and API call via a custom `requests` `HTTPAdapter` mounted on the `python-transip` session before authentication.
- **Single fetch per domain**: each configured domain and its DNS records are fetched once per run.
- **Update only on change**: an `A` record is only updated when its current `content` differs from the detected WAN IP.
- **Complete the run before failing**: all configured domains and entries are processed even if one fails. Every configured `A` entry must match an existing `A` record at TransIP, and at least one `A` record must be checked per run; if any domain or entry fails, the run updates everything else it can and then exits with code `1` reporting all errors on stderr.

## Config file path precedence

The configuration file path is resolved in this order:

1. `--config PATH` CLI flag
2. `TRANSIP_DDNS_CONFIG` environment variable
3. `/data/config.json` (default)

## CLI options

```text
usage: transip-ddns [-h] [--config PATH] [--interval MINUTES] [--debug] [--version]

Update TransIP DNS A records with the current WAN IPv4 address.

options:
  -h, --help          show this help message and exit
  --config PATH       Path to config JSON file (default: $TRANSIP_DDNS_CONFIG or /data/config.json)
  --interval MINUTES  Run continuously every MINUTES minutes instead of exiting after one check
  --debug             Print full tracebacks on error
  --version           show program's version number and exit
```

`--interval` accepts any finite positive number of minutes (integers or decimals, for example `15`, `60`, or `0.5`). Invalid values (`0`, negative numbers, `nan`, `inf`, non-numeric strings) exit with code `2`.
