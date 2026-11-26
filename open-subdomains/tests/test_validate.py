import json, os, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import validate, build_dnsconfig

REPO = os.path.join(os.path.dirname(__file__), "..")

def make_repo(extra=None):
    d = tempfile.mkdtemp()
    for item in ("pool", "domains", "blocked-names.txt", "MAINTAINERS"):
        s = os.path.join(REPO, item)
        (shutil.copytree if os.path.isdir(s) else shutil.copy)(s, os.path.join(d, item))
    return d

def put(root, name, data, pool="example.org"):
    p = os.path.join(root, "domains", pool, name + ".json")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w").write(data if isinstance(data, str) else json.dumps(data))

def run(root, base=None, author=None):
    a = ["--root", root]
    if base: a += ["--base-root", base, "--author", author]
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = validate.main(a)
    return rc, buf.getvalue()

def rec(owner="bob", **r):
    return {"owner": {"github": owner}, "records": r}

class T(unittest.TestCase):
    def setUp(self): self.r = make_repo()
    def tearDown(self): shutil.rmtree(self.r)
    def bad(self, name, data, text, pool="example.org"):
        put(self.r, name, data, pool)
        rc, out = run(self.r)
        self.assertEqual(rc, 1, out); self.assertIn(text, out)

    def test_repo_as_shipped_is_valid(self):
        rc, out = run(REPO); self.assertEqual(rc, 0, out)
    def test_good_records(self):
        put(self.r, "bob-app", rec(A=["8.8.8.8"], AAAA="2606:4700::1111", TXT="hello"))
        rc, out = run(self.r); self.assertEqual(rc, 0, out)
    def test_wildcard_name(self): self.bad("*", rec(A="8.8.8.8"), "wildcard")
    def test_wildcard_value(self): self.bad("bob-x", rec(CNAME="*.evil.com"), "wildcard")
    def test_blocked_exact(self): self.bad("admin", rec(A="8.8.8.8"), "reserved")
    def test_blocked_contains(self): self.bad("my-paypal-login", rec(A="8.8.8.8"), "blocked word")
    def test_short_name(self): self.bad("ab", rec(A="8.8.8.8"), "characters")
    def test_uppercase(self): self.bad("Bob-App", rec(A="8.8.8.8"), "lowercase")
    def test_dot_name(self): self.bad("a.b.c", rec(A="8.8.8.8"), "no dots")
    def test_punycode(self): self.bad("xn--abc", rec(A="8.8.8.8"), "punycode")
    def test_bad_type(self): self.bad("bob-mx", rec(MX="mail.x.com"), "not allowed")
    def test_private_ip(self): self.bad("bob-ip", rec(A="192.168.1.1"), "public")
    def test_loopback(self): self.bad("bob-ip", rec(A="127.0.0.1"), "public")
    def test_bad_ip(self): self.bad("bob-ip", rec(A="999.1.1.1"), "valid IPv4")
    def test_cname_plus_other(self): self.bad("bob-c", rec(CNAME="a.example.net", TXT="x"), "cannot be combined")
    def test_cname_into_pool(self): self.bad("bob-c", rec(CNAME="alice-site.example.org"), "inside the pool")
    def test_too_many(self): self.bad("bob-m", rec(A=[f"8.8.8.{i}" for i in range(1, 7)]), "too many")
    def test_long_txt(self): self.bad("bob-t", rec(TXT="x" * 300), "255")
    def test_no_owner(self): self.bad("bob-o", {"records": {"A": "8.8.8.8"}}, "owner.github")
    def test_extra_field(self): self.bad("bob-e", {**rec(A="8.8.8.8"), "x": 1}, "unknown fields")
    def test_broken_json(self): self.bad("bob-j", "{nope", "invalid JSON")
    def test_unknown_pool(self): self.bad("bob-p", rec(A="8.8.8.8"), "not a pool domain", pool="nope.com")
    def test_suspended_pool(self):
        p = os.path.join(self.r, "pool", "example.org.json"); d = json.load(open(p)); d["status"] = "suspended"; json.dump(d, open(p, "w"))
        rc, out = run(self.r); self.assertEqual(rc, 1); self.assertIn("not accepting", out)
    def test_per_user_limit(self):
        for i in range(4): put(self.r, f"carol-{i}x", rec("carol", A="8.8.8.8"))
        rc, out = run(self.r); self.assertEqual(rc, 1); self.assertIn("max is 3", out)
    def test_limit_ok_at_three(self):
        for i in range(3): put(self.r, f"carol-{i}x", rec("carol", A="8.8.8.8"))
        rc, out = run(self.r); self.assertEqual(rc, 0, out)

class PR(unittest.TestCase):
    def setUp(self):
        self.base = make_repo(); self.pr = make_repo()
    def tearDown(self): shutil.rmtree(self.base); shutil.rmtree(self.pr)
    def test_new_file_by_owner_ok(self):
        put(self.pr, "bob-app", rec("bob", A="8.8.8.8"))
        rc, out = run(self.pr, self.base, "Bob"); self.assertEqual(rc, 0, out)
    def test_new_file_wrong_owner(self):
        put(self.pr, "bob-app", rec("someoneelse", A="8.8.8.8"))
        rc, out = run(self.pr, self.base, "bob"); self.assertEqual(rc, 1); self.assertIn("must be your GitHub", out)
    def test_edit_other_users_file(self):
        put(self.pr, "alice-site", rec("mallory", CNAME="evil.example.net"))
        rc, out = run(self.pr, self.base, "mallory"); self.assertEqual(rc, 1); self.assertIn("not the owner", out)
    def test_steal_by_claiming_owner(self):
        put(self.pr, "alice-site", rec("mallory", CNAME="evil.example.net"))
        rc, out = run(self.pr, self.base, "mallory"); self.assertEqual(rc, 1)
    def test_delete_other_users_file(self):
        os.remove(os.path.join(self.pr, "domains/example.org/alice-site.json"))
        rc, out = run(self.pr, self.base, "mallory"); self.assertEqual(rc, 1); self.assertIn("not the owner", out)
    def test_owner_can_edit_own(self):
        put(self.pr, "alice-site", rec("alice", CNAME="other.github.io"))
        rc, out = run(self.pr, self.base, "alice"); self.assertEqual(rc, 0, out)
    def test_owner_can_delete_own(self):
        os.remove(os.path.join(self.pr, "domains/example.org/alice-site.json"))
        rc, out = run(self.pr, self.base, "alice"); self.assertEqual(rc, 0, out)
    def test_non_maintainer_changes_scripts(self):
        os.makedirs(os.path.join(self.pr, "scripts")); open(os.path.join(self.pr, "scripts", "validate.py"), "w").close()
        rc, out = run(self.pr, self.base, "bob"); self.assertEqual(rc, 1); self.assertIn("maintainers", out)
    def test_non_maintainer_changes_blocklist(self):
        open(os.path.join(self.pr, "blocked-names.txt"), "w").write("")
        put(self.pr, "admin", rec("bob", A="8.8.8.8"))
        rc, out = run(self.pr, self.base, "bob"); self.assertEqual(rc, 1)  # blocklist from trusted base still applies
        self.assertIn("reserved", out)
    def test_non_maintainer_adds_self_to_maintainers(self):
        open(os.path.join(self.pr, "MAINTAINERS"), "a").write("bob\n")
        rc, out = run(self.pr, self.base, "bob"); self.assertEqual(rc, 1)
    def test_maintainer_may_change_files(self):
        open(os.path.join(self.pr, "README.md"), "w").write("x")
        rc, out = run(self.pr, self.base, "ibra8y3-web"); self.assertEqual(rc, 0, out)

class DNS(unittest.TestCase):
    def test_demo_pool_emits_nothing(self):
        d = make_repo(); out = os.path.join(d, "dnsconfig.js")
        build_dnsconfig.main(d, out); self.assertNotIn("alice-site", open(out).read()); shutil.rmtree(d)
    def test_active_pool_emits_records(self):
        d = make_repo(); p = os.path.join(d, "pool", "example.org.json"); x = json.load(open(p)); x["status"] = "active"; json.dump(x, open(p, "w"))
        put(d, "bob-app", rec("bob", A=["8.8.8.8"], TXT="hi"))
        out = os.path.join(d, "dnsconfig.js"); build_dnsconfig.main(d, out); s = open(out).read()
        self.assertIn('CNAME("alice-site", "alice.github.io.")', s); self.assertIn('A("bob-app", "8.8.8.8")', s)
        self.assertIn("NO_PURGE", s); shutil.rmtree(d)

if __name__ == "__main__":
    unittest.main()
