# Donating a domain / التبرع بدومين

**Safest method (recommended):** do NOT give us your registrar login. Add a **separate Cloudflare zone** for the domain (or for a sub-zone), and give the maintainers a **scoped API token** with `Zone:DNS:Edit` for that zone only. You can revoke it any time.

Rules:
- Use a domain with a clean reputation, not your main/business domain. Prefer a dedicated one, because abuse by one user can hurt the whole domain.
- You stay the owner. We never receive ownership.
- You can leave any time: set `"status": "suspended"` (PR) or revoke the token. Users get moved to another pool domain.
- A domain whose users cause repeated abuse is suspended.
- Ask to list the domain on the Public Suffix List only after the pool is big; each donor domain should be isolated.
- Check your registrar's terms allow giving subdomains to third parties. (Some free-domain providers do not state this clearly.)

Then open the "Donate a domain" issue.
