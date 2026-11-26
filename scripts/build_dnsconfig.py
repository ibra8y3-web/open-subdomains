#!/usr/bin/env python3
"""Generate dnsconfig.js for DNSControl from pool/ and domains/. Offline.
Only 'active' pool domains are emitted. NO_PURGE keeps the donor's own records safe."""
import json, os, sys

def main(root=".", out="dnsconfig.js", provider="cloudflare"):
    pool = {}
    for fn in sorted(os.listdir(os.path.join(root, "pool"))):
        if fn.endswith(".json"):
            d = json.load(open(os.path.join(root, "pool", fn), encoding="utf-8"))
            if d.get("status") == "active":
                pool[d["domain"]] = d
    lines = ['var REG = NewRegistrar("none");', f'var DSP = NewDnsProvider({json.dumps(provider)});', ""]
    for dom, meta in pool.items():
        lines.append(f'D({json.dumps(dom)}, REG, DnsProvider(DSP), NO_PURGE,')
        recs = []
        ddir = os.path.join(root, "domains", dom)
        if os.path.isdir(ddir):
            for fn in sorted(os.listdir(ddir)):
                name = fn[:-5]
                data = json.load(open(os.path.join(ddir, fn), encoding="utf-8"))
                for t, v in sorted(data["records"].items()):
                    for x in (v if isinstance(v, list) else [v]):
                        if t == "CNAME":
                            x = x.rstrip(".") + "."
                        recs.append(f'  {t}({json.dumps(name)}, {json.dumps(x)})')
        lines.append(",\n".join(recs) if recs else "  // no records yet")
        lines.append(");\n")
    open(out, "w", encoding="utf-8").write("\n".join(lines))
    print(f"wrote {out}: {len(pool)} active pool domain(s)")

if __name__ == "__main__":
    main(*sys.argv[1:4])
