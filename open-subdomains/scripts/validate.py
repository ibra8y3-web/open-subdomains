#!/usr/bin/env python3
"""Validate the registry. Offline, standard library only.

Usage:
  validate.py --root .                       # validate everything
  validate.py --root pr --base-root base --author alice
      # validate everything in pr/, and check that the PR author only touched
      # files they own (compared against base/). Never runs code from pr/.
"""
import argparse, hashlib, ipaddress, json, os, re, sys

ALLOWED_TYPES = {"A", "AAAA", "CNAME", "TXT"}
MAX_PER_USER = 3          # subdomains per GitHub user, across the whole pool
MAX_RECORDS = 5           # records per subdomain
MIN_LABEL, MAX_LABEL = 3, 63
LABEL_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")
GH_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
OK_POOL_STATUS = {"active", "demo"}
ALL_POOL_STATUS = {"active", "demo", "pending", "suspended"}


def load_json(path, errs):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:  # noqa
        errs.append(f"{path}: invalid JSON ({e})")
        return None


def read_lines(path):
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for l in f:
            l = l.strip().lower()
            if l and not l.startswith("#"):
                out.append(l)
    return out


def valid_hostname(h):
    h = h.rstrip(".").lower()
    if not h or len(h) > 253 or "*" in h:
        return False
    parts = h.split(".")
    return len(parts) >= 2 and all(LABEL_RE.match(p) and len(p) <= 63 for p in parts)


def check_name(name, blocked):
    e = []
    if "*" in name:
        return ["wildcards are not allowed"]
    if not (MIN_LABEL <= len(name) <= MAX_LABEL):
        e.append(f"name must be {MIN_LABEL}-{MAX_LABEL} characters")
    if not LABEL_RE.match(name):
        e.append("name must be lowercase a-z, 0-9 and hyphens, not starting/ending with a hyphen (no dots)")
    if name.startswith("xn--") or "--" in name[2:4]:
        e.append("punycode / xn-- names are not allowed")
    for b in blocked:
        if b.startswith("~"):
            if b[1:] in name:
                e.append(f"name contains blocked word '{b[1:]}'")
        elif name == b:
            e.append(f"name '{name}' is reserved")
    return e


def is_public_ip(ip):
    return ip.is_global and not ip.is_multicast


def check_records(records, pool_domains):
    e = []
    if not isinstance(records, dict) or not records:
        return ["'records' must be a non-empty object"]
    total = 0
    for rtype, val in records.items():
        if rtype not in ALLOWED_TYPES:
            e.append(f"record type '{rtype}' is not allowed (allowed: {', '.join(sorted(ALLOWED_TYPES))})")
            continue
        vals = val if isinstance(val, list) else [val]
        if rtype == "CNAME" and (isinstance(val, list) or len(vals) != 1):
            e.append("CNAME must be a single string")
            continue
        for v in vals:
            total += 1
            if not isinstance(v, str) or not v:
                e.append(f"{rtype}: value must be a non-empty string")
                continue
            if "*" in v and rtype != "TXT":
                e.append(f"{rtype}: wildcards are not allowed")
            elif rtype == "A":
                try:
                    ip = ipaddress.IPv4Address(v)
                    if not is_public_ip(ip):
                        e.append(f"A {v}: must be a public IPv4 address")
                except ValueError:
                    e.append(f"A {v}: not a valid IPv4 address")
            elif rtype == "AAAA":
                try:
                    ip = ipaddress.IPv6Address(v)
                    if not is_public_ip(ip):
                        e.append(f"AAAA {v}: must be a public IPv6 address")
                except ValueError:
                    e.append(f"AAAA {v}: not a valid IPv6 address")
            elif rtype == "CNAME":
                if not valid_hostname(v):
                    e.append(f"CNAME {v}: not a valid hostname")
                else:
                    h = v.rstrip(".").lower()
                    if any(h == p or h.endswith("." + p) for p in pool_domains):
                        e.append(f"CNAME {v}: pointing inside the pool is not allowed")
            elif rtype == "TXT":
                if len(v) > 255 or any(ord(c) < 32 for c in v):
                    e.append("TXT: max 255 characters, no control characters")
    if total > MAX_RECORDS:
        e.append(f"too many records ({total}), max {MAX_RECORDS}")
    if "CNAME" in records and len(records) > 1:
        e.append("CNAME cannot be combined with other record types")
    return e


def load_pool(root, errs):
    pool = {}
    d = os.path.join(root, "pool")
    if not os.path.isdir(d):
        return pool
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".json"):
            continue
        p = os.path.join(d, fn)
        data = load_json(p, errs)
        if not isinstance(data, dict):
            continue
        dom = data.get("domain")
        if not isinstance(dom, str) or not valid_hostname(dom) or fn != dom + ".json":
            errs.append(f"{p}: 'domain' must be a valid domain and match the file name")
            continue
        if data.get("status") not in ALL_POOL_STATUS:
            errs.append(f"{p}: status must be one of {sorted(ALL_POOL_STATUS)}")
        if not isinstance(data.get("donor"), dict) or not GH_RE.match(str(data["donor"].get("github", ""))):
            errs.append(f"{p}: donor.github is required")
        pool[dom] = data
    return pool


def collect(root, pool, blocked, errs):
    """Returns {(pool_domain, name): (path, data)}"""
    entries = {}
    base = os.path.join(root, "domains")
    if not os.path.isdir(base):
        return entries
    for dom in sorted(os.listdir(base)):
        ddir = os.path.join(base, dom)
        if not os.path.isdir(ddir):
            errs.append(f"{ddir}: only folders allowed in domains/")
            continue
        if dom not in pool:
            errs.append(f"{ddir}: '{dom}' is not a pool domain (no pool/{dom}.json)")
            continue
        if pool[dom].get("status") not in OK_POOL_STATUS:
            errs.append(f"{ddir}: pool domain '{dom}' is {pool[dom].get('status')}, not accepting registrations")
        for fn in sorted(os.listdir(ddir)):
            p = os.path.join(ddir, fn)
            if not fn.endswith(".json"):
                errs.append(f"{p}: only .json files allowed")
                continue
            name = fn[:-5]
            fe = [f"{p}: {m}" for m in check_name(name, blocked)]
            data = load_json(p, fe)
            if isinstance(data, dict):
                extra = set(data) - {"owner", "records"}
                if extra:
                    fe.append(f"{p}: unknown fields {sorted(extra)}")
                gh = (data.get("owner") or {}).get("github") if isinstance(data.get("owner"), dict) else None
                if not isinstance(gh, str) or not GH_RE.match(gh):
                    fe.append(f"{p}: owner.github is required")
                fe += [f"{p}: {m}" for m in check_records(data.get("records"), set(pool))]
            elif data is not None:
                fe.append(f"{p}: file must be a JSON object")
            errs.extend(fe)
            if isinstance(data, dict):
                entries[(dom, name)] = (p, data)
    return entries


def owner_of(d):
    o = d.get("owner")
    return o.get("github", "").lower() if isinstance(o, dict) and isinstance(o.get("github"), str) else ""


def tree_hashes(root):
    out = {}
    for dp, dn, fns in os.walk(root):
        dn[:] = [d for d in dn if d != ".git"]
        for fn in fns:
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            out[rel] = hashlib.sha256(open(p, "rb").read()).hexdigest()
    return out


def check_pr(root, base_root, author, pool_base, errs):
    author = author.lower()
    maint = set(read_lines(os.path.join(base_root, "MAINTAINERS")))
    a, b = tree_hashes(base_root), tree_hashes(root)
    changed = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
    for rel in changed:
        m = re.match(r"^domains/([^/]+)/([^/]+)\.json$", rel)
        if not m:
            if author not in maint:
                errs.append(f"{rel}: only maintainers may change files outside domains/")
            continue
        if rel in a:  # modified or deleted: must be owned by author in the BASE version
            old = load_json(os.path.join(base_root, rel), [])
            if not isinstance(old, dict) or owner_of(old) != author:
                if author not in maint:
                    errs.append(f"{rel}: you ({author}) are not the owner of this subdomain")
        if rel in b:  # added or modified: owner must equal PR author
            new = load_json(os.path.join(root, rel), [])
            if isinstance(new, dict) and owner_of(new) != author and author not in maint:
                errs.append(f"{rel}: owner.github must be your GitHub username ({author})")
    return changed


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--base-root")
    ap.add_argument("--author")
    ap.add_argument("--blocked-from", help="blocked-names.txt location (default: trusted root)")
    args = ap.parse_args(argv)
    trusted = args.base_root or args.root
    errs = []
    blocked = read_lines(args.blocked_from or os.path.join(trusted, "blocked-names.txt"))
    pool = load_pool(args.root, errs)
    entries = collect(args.root, pool, blocked, errs)
    counts = {}
    for (_, name), (p, d) in entries.items():
        counts.setdefault(owner_of(d), []).append(p)
    maint = set(read_lines(os.path.join(trusted, "MAINTAINERS")))
    for who, files in counts.items():
        if who and who not in maint and len(files) > MAX_PER_USER:
            errs.append(f"user '{who}' has {len(files)} subdomains, max is {MAX_PER_USER}")
    changed = []
    if args.base_root:
        if not args.author:
            errs.append("--author is required with --base-root")
        else:
            changed = check_pr(args.root, args.base_root, args.author, pool, errs)
    if errs:
        print("FAILED:")
        for e in errs:
            print(" -", e)
        return 1
    print(f"OK: {len(pool)} pool domain(s), {len(entries)} subdomain(s)" + (f", {len(changed)} changed file(s)" if args.base_root else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
