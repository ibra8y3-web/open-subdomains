# open-subdomains

A free, open-source **pool of donated domains**. Developers get a free subdomain (`yourname.<pool-domain>`) by opening a Pull Request. Anyone who owns a domain can donate it to the pool.

> Status: **MVP / no live DNS.** Nothing here changes real DNS yet. `pool/example.org.json` is a demo placeholder.

[العربية](README.ar.md)

## Get a subdomain
1. Fork this repo.
2. Create `domains/<pool-domain>/<yourname>.json`:
```json
{
  "owner": { "github": "your-github-username" },
  "records": { "CNAME": "your-user.github.io" }
}
```
3. Open a Pull Request. A bot checks it. If it passes and a maintainer merges, it goes live (once DNS sync is enabled).

## Rules (checked automatically)
- Name: 3-63 chars, `a-z 0-9 -`, no dots, no wildcards, no `xn--`, not in `blocked-names.txt`.
- `owner.github` must be the PR author. You can only edit/delete your own files.
- Records: `A`, `AAAA`, `CNAME`, `TXT`. Max 5 records. `CNAME` cannot be mixed with others. A/AAAA must be public IPs.
- Max 3 subdomains per GitHub user across the whole pool.
- See [TERMS.md](TERMS.md). Report abuse with the **Report abuse** issue form.

## Donate a domain
See [DONOR.md](DONOR.md).

## How it works
- `pool/*.json` = donated domains (status: `pending`, `demo`, `active`, `suspended`).
- `domains/<pool>/<name>.json` = one file per subdomain.
- `.github/workflows/pr.yml` runs the **trusted** validator from `main` against the PR files (the PR's own code is never executed).
- `scripts/build_dnsconfig.py` builds a [DNSControl](https://github.com/DNSControl/dnscontrol) config. The workflow only runs `dnscontrol preview` (no changes applied).

## Develop
```
python3 -m unittest discover -s tests -v
python3 scripts/validate.py --root .
```
