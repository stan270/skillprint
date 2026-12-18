"""Unit tests for skillprint (no network)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

# Ensure the package under test is importable.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from skillprint import hashing, ledger, scan, adopt, check  # noqa: E402


class TreeHashTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, relpath, content="x"):
        full = os.path.join(self.tmp, relpath)
        os.makedirs(os.path.dirname(full), exist_ok=True) if os.path.dirname(relpath) else None
        with open(full, "w") as f:
            f.write(content)
        return full

    def test_empty_dir(self):
        self.assertEqual(hashing.tree_hash(self.tmp), hashing.tree_hash(self.tmp))

    def test_stability(self):
        self._write("a.txt", "hello")
        self._write("b.txt", "world")
        h1 = hashing.tree_hash(self.tmp)
        h2 = hashing.tree_hash(self.tmp)
        self.assertEqual(h1, h2)

    def test_sensitivity_to_content(self):
        self._write("a.txt", "hello")
        h1 = hashing.tree_hash(self.tmp)
        self._write("a.txt", "hello2")
        h2 = hashing.tree_hash(self.tmp)
        self.assertNotEqual(h1, h2)

    def test_sensitivity_to_name(self):
        self._write("a.txt", "hello")
        h1 = hashing.tree_hash(self.tmp)
        os.rename(os.path.join(self.tmp, "a.txt"), os.path.join(self.tmp, "b.txt"))
        h2 = hashing.tree_hash(self.tmp)
        self.assertNotEqual(h1, h2)

    def test_excludes_git(self):
        self._write("keep.txt", "keep")
        git_dir = os.path.join(self.tmp, ".git")
        os.makedirs(git_dir, exist_ok=True)
        with open(os.path.join(git_dir, "secret.txt"), "w") as f:
            f.write("should not matter")
        h_without_git = hashing.tree_hash(self.tmp)
        # Same content without .git dir.
        tmp2 = tempfile.mkdtemp()
        try:
            self._write_rel(tmp2, "keep.txt", "keep")
            h_no_git = hashing.tree_hash(tmp2)
            self.assertEqual(h_without_git, h_no_git)
        finally:
            shutil.rmtree(tmp2, ignore_errors=True)

    def _write_rel(self, base, relpath, content):
        full = os.path.join(base, relpath)
        os.makedirs(os.path.dirname(full), exist_ok=True) if os.path.dirname(relpath) else None
        with open(full, "w") as f:
            f.write(content)


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_immediate_skill_roots(self):
        for name in ("alpha", "beta"):
            d = os.path.join(self.tmp, name)
            os.makedirs(d)
            with open(os.path.join(d, "SKILL.md"), "w") as f:
                f.write("# " + name)
        # non-skill dir
        os.makedirs(os.path.join(self.tmp, "plain"))
        skills = scan.find_skill_roots(self.tmp)
        names = sorted(s["name"] for s in skills)
        self.assertEqual(names, ["alpha", "beta"])
        for s in skills:
            self.assertTrue(os.path.isdir(s["path"]))
            self.assertIsInstance(s["tree_hash"], str)
            self.assertEqual(len(s["tree_hash"]), 64)

    def test_nested_one_level_down(self):
        parent = os.path.join(self.tmp, "parent")
        nested = os.path.join(parent, "nested")
        os.makedirs(nested)
        with open(os.path.join(nested, "SKILL.md"), "w") as f:
            f.write("# nested")
        skills = scan.find_skill_roots(self.tmp)
        self.assertEqual(len(skills), 1)
        self.assertEqual(skills[0]["name"], "nested")

    def test_empty_dir(self):
        self.assertEqual(scan.find_skill_roots(self.tmp), [])

    def test_same_name_skills_in_two_packs_both_listed(self):
        # dedup is by path, never by name: same-named skills in two packs
        # are both listed
        a = os.path.join(self.tmp, "pack-a", "dup")
        b = os.path.join(self.tmp, "pack-b", "dup")
        os.makedirs(a)
        os.makedirs(b)
        with open(os.path.join(a, "SKILL.md"), "w") as f:
            f.write("# a")
        with open(os.path.join(b, "SKILL.md"), "w") as f:
            f.write("# b")
        skills = scan.find_skill_roots(self.tmp)
        self.assertEqual(len(skills), 2)
        paths = sorted(s["path"] for s in skills)
        self.assertEqual(paths, [os.path.abspath(a), os.path.abspath(b)])
        # results sorted by path for stable output
        self.assertEqual([s["path"] for s in skills], sorted(s["path"] for s in skills))

    def test_recursive_depth_three(self):
        # real monorepo pack layout: repo/skills/<name>/SKILL.md
        pack = os.path.join(self.tmp, "repo", "skills", "widget")
        os.makedirs(pack)
        with open(os.path.join(pack, "SKILL.md"), "w") as f:
            f.write("# widget")
        skills = scan.find_skill_roots(self.tmp)
        self.assertEqual(len(skills), 1)
        self.assertEqual(skills[0]["name"], "widget")
        self.assertEqual(skills[0]["path"], os.path.abspath(pack))
        self.assertEqual(len(skills[0]["tree_hash"]), 64)

    def test_leaf_rule(self):
        # a skill root is a leaf: SKILL.md beneath it is not scanned
        root = os.path.join(self.tmp, "root")
        skill = os.path.join(root, "skill")
        deeper = os.path.join(skill, "sub", "with-skill")
        os.makedirs(deeper)
        with open(os.path.join(skill, "SKILL.md"), "w") as f:
            f.write("# skill")
        with open(os.path.join(deeper, "SKILL.md"), "w") as f:
            f.write("# deeper")
        skills = scan.find_skill_roots(self.tmp)
        self.assertEqual(len(skills), 1)
        self.assertEqual(skills[0]["name"], "skill")

    def test_skip_dirs(self):
        # .git, node_modules, .venv, __pycache__ are never descended into
        for skip in (".git", "node_modules", ".venv", "__pycache__"):
            d = os.path.join(self.tmp, skip, "inner")
            os.makedirs(d)
            with open(os.path.join(d, "SKILL.md"), "w") as f:
                f.write("# skipped")
        real = os.path.join(self.tmp, "real")
        os.makedirs(real)
        with open(os.path.join(real, "SKILL.md"), "w") as f:
            f.write("# real")
        skills = scan.find_skill_roots(self.tmp)
        names = sorted(s["name"] for s in skills)
        self.assertEqual(names, ["real"])


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "skills-ledger.json")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_missing_file_returns_skeleton(self):
        data = ledger.load_ledger(self.path)
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["entries"], [])

    def test_round_trip(self):
        data = {
            "version": 1,
            "skills_root": self.tmp,
            "entries": [
                {
                    "name": "skill-a",
                    "path": "/x/skill-a",
                    "source": {"type": "git", "repo": "owner/repo", "subpath": "", "commit": "abc", "version": "", "note": ""},
                    "local_tree_hash": "hash1",
                },
            ],
        }
        ledger.save_ledger(self.path, data)
        loaded = ledger.load_ledger(self.path)
        self.assertEqual(loaded["version"], 1)
        self.assertEqual(len(loaded["entries"]), 1)
        self.assertEqual(loaded["entries"][0]["name"], "skill-a")


class AdoptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.ledger_path = os.path.join(self.tmp, "skills-ledger.json")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_skill(self, name, content="# skill"):
        d = os.path.join(self.tmp, name)
        os.makedirs(d)
        with open(os.path.join(d, "SKILL.md"), "w") as f:
            f.write(content)
        return d

    def test_adopt_none(self):
        self._make_skill("plain")
        ledger_data = adopt.adopt(self.tmp, self.ledger_path)
        self.assertEqual(len(ledger_data["entries"]), 1)
        entry = ledger_data["entries"][0]
        self.assertEqual(entry["name"], "plain")
        self.assertEqual(entry["source"]["type"], "none")
        self.assertEqual(entry["source"]["note"], "no recorded upstream")
        self.assertEqual(len(entry["local_tree_hash"]), 64)

    def test_adopt_git(self):
        skill_dir = self._make_skill("gitskill")
        subprocess.run(["git", "init", "-q", skill_dir], check=True)
        subprocess.run(["git", "-C", skill_dir, "config", "user.email", "t@t.com"], check=True)
        subprocess.run(["git", "-C", skill_dir, "config", "user.name", "t"], check=True)
        with open(os.path.join(skill_dir, "f.txt"), "w") as f:
            f.write("v1")
        subprocess.run(["git", "-C", skill_dir, "add", "f.txt"], check=True)
        subprocess.run(["git", "-C", skill_dir, "commit", "-q", "-m", "init"], check=True)
        origin = self._make_bare_remote()
        subprocess.run(["git", "-C", skill_dir, "remote", "add", "origin", origin], check=True)

        ledger_data = adopt.adopt(self.tmp, self.ledger_path)
        entry = ledger_data["entries"][0]
        self.assertEqual(entry["source"]["type"], "git")
        self.assertEqual(entry["source"]["commit"], subprocess.run(["git", "-C", skill_dir, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip())

    def _make_bare_remote(self):
        bare = tempfile.mkdtemp()
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
        return bare

    def test_adopt_seed_pinned_copy(self):
        skill_dir = self._make_skill("seedskill")
        seed_path = os.path.join(self.tmp, "seed.json")
        seed_data = {
            "version": 1,
            "skills_root": self.tmp,
            "entries": [
                {
                    "name": "seedskill",
                    "path": skill_dir,
                    "source": {
                        "type": "pinned-copy",
                        "repo": "owner/repo",
                        "subpath": "skills/seedskill",
                        "commit": "abc123",
                        "version": "v1.0",
                        "note": "",
                    },
                    "local_tree_hash": "old",
                }
            ],
        }
        with open(seed_path, "w") as f:
            json.dump(seed_data, f)
        ledger_data = adopt.adopt(self.tmp, self.ledger_path, seed_path=seed_path)
        entry = ledger_data["entries"][0]
        self.assertEqual(entry["source"]["type"], "pinned-copy")
        self.assertEqual(entry["source"]["commit"], "abc123")
        self.assertEqual(entry["source"]["version"], "v1.0")
        # local hash recomputed, not the seed's stale one
        self.assertNotEqual(entry["local_tree_hash"], "old")

    def test_ledger_file_written(self):
        self._make_skill("s")
        adopt.adopt(self.tmp, self.ledger_path)
        self.assertTrue(os.path.exists(self.ledger_path))
        with open(self.ledger_path) as f:
            data = json.load(f)
        self.assertEqual(data["version"], 1)

    def test_adopt_ancestor_git_nested(self):
        # skill nested inside a fixture git repo: attributed to the ancestor
        # repo with a subpath
        root = self.tmp
        subprocess.run(["git", "init", "-q", root], check=True)
        subprocess.run(["git", "-C", root, "config", "user.email", "t@t.com"], check=True)
        subprocess.run(["git", "-C", root, "config", "user.name", "t"], check=True)
        origin = self._make_bare_remote()
        subprocess.run(["git", "-C", root, "remote", "add", "origin", origin], check=True)
        with open(os.path.join(root, "f.txt"), "w") as f:
            f.write("root")
        subprocess.run(["git", "-C", root, "add", "f.txt"], check=True)
        subprocess.run(["git", "-C", root, "commit", "-q", "-m", "root"], check=True)

        skill_dir = os.path.join(root, "skills", "widget")
        os.makedirs(skill_dir)
        with open(os.path.join(skill_dir, "SKILL.md"), "w") as f:
            f.write("# widget")

        head = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        ledger_data = adopt.adopt(root, self.ledger_path)
        self.assertEqual(len(ledger_data["entries"]), 1)
        entry = ledger_data["entries"][0]
        self.assertEqual(entry["name"], "widget")
        self.assertEqual(entry["path"], skill_dir)
        self.assertEqual(entry["source"]["type"], "git")
        self.assertEqual(entry["source"]["repo"], origin)
        self.assertEqual(entry["source"]["subpath"], "skills/widget")
        self.assertEqual(entry["source"]["commit"], head)

    def test_adopt_ancestor_git_beats_seed_none(self):
        root = self.tmp
        subprocess.run(["git", "init", "-q", root], check=True)
        subprocess.run(["git", "-C", root, "config", "user.email", "t@t.com"], check=True)
        subprocess.run(["git", "-C", root, "config", "user.name", "t"], check=True)
        with open(os.path.join(root, "f.txt"), "w") as f:
            f.write("root")
        subprocess.run(["git", "-C", root, "add", "f.txt"], check=True)
        subprocess.run(["git", "-C", root, "commit", "-q", "-m", "root"], check=True)

        skill_dir = os.path.join(root, "skills", "widget")
        os.makedirs(skill_dir)
        with open(os.path.join(skill_dir, "SKILL.md"), "w") as f:
            f.write("# widget")
        seed_path = os.path.join(self.tmp, "seed.json")
        seed_data = {
            "version": 1,
            "skills_root": self.tmp,
            "entries": [
                {
                    "name": "widget",
                    "path": "skills/widget",
                    "source": {
                        "type": "none",
                        "repo": "",
                        "subpath": "",
                        "commit": "",
                        "version": "",
                        "note": "seed none",
                    },
                }
            ],
        }
        with open(seed_path, "w") as f:
            json.dump(seed_data, f)
        head = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        ledger_data = adopt.adopt(root, self.ledger_path, seed_path=seed_path)
        entry = ledger_data["entries"][0]
        self.assertEqual(entry["source"]["type"], "git")
        self.assertEqual(entry["source"]["subpath"], "skills/widget")
        self.assertEqual(entry["source"]["commit"], head)

    def test_adopt_seed_pinned_copy_beats_ancestor_git(self):
        root = self.tmp
        subprocess.run(["git", "init", "-q", root], check=True)
        subprocess.run(["git", "-C", root, "config", "user.email", "t@t.com"], check=True)
        subprocess.run(["git", "-C", root, "config", "user.name", "t"], check=True)
        with open(os.path.join(root, "f.txt"), "w") as f:
            f.write("root")
        subprocess.run(["git", "-C", root, "add", "f.txt"], check=True)
        subprocess.run(["git", "-C", root, "commit", "-q", "-m", "root"], check=True)

        skill_dir = os.path.join(root, "skills", "widget")
        os.makedirs(skill_dir)
        with open(os.path.join(skill_dir, "SKILL.md"), "w") as f:
            f.write("# widget")
        seed_path = os.path.join(self.tmp, "seed.json")
        seed_data = {
            "version": 1,
            "skills_root": self.tmp,
            "entries": [
                {
                    "name": "widget",
                    "path": "skills/widget",
                    "source": {
                        "type": "pinned-copy",
                        "repo": "seed/repo",
                        "subpath": "skills/widget",
                        "commit": "seed-commit",
                        "version": "v9",
                        "note": "seed",
                    },
                }
            ],
        }
        with open(seed_path, "w") as f:
            json.dump(seed_data, f)
        ledger_data = adopt.adopt(root, self.ledger_path, seed_path=seed_path)
        entry = ledger_data["entries"][0]
        self.assertEqual(entry["source"]["type"], "pinned-copy")
        self.assertEqual(entry["source"]["repo"], "seed/repo")
        self.assertEqual(entry["source"]["commit"], "seed-commit")
        self.assertEqual(entry["source"]["subpath"], "skills/widget")
        self.assertEqual(entry["source"]["version"], "v9")
        # source block copied verbatim, ancestor git ignored
        self.assertNotEqual(entry["source"]["commit"],
                            subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip())

    def test_adopt_seed_path_beats_name(self):
        # seed match by relative path beats falling back to matching by name
        skill_dir = os.path.join(self.tmp, "pkg", "widget")
        os.makedirs(skill_dir)
        with open(os.path.join(skill_dir, "SKILL.md"), "w") as f:
            f.write("# widget")
        seed_path = os.path.join(self.tmp, "seed.json")
        seed_data = {
            "version": 1,
            "skills_root": self.tmp,
            "entries": [
                # matches by name ("widget") only
                {
                    "name": "widget",
                    "path": "other/place",
                    "source": {
                        "type": "pinned-copy",
                        "repo": "name-match/repo",
                        "subpath": "",
                        "commit": "nnn",
                        "version": "v1",
                        "note": "",
                    },
                },
                # matches by relative path "pkg/widget"
                {
                    "name": "something-else",
                    "path": "pkg/widget",
                    "source": {
                        "type": "pinned-copy",
                        "repo": "path-match/repo",
                        "subpath": "pkg/widget",
                        "commit": "ppp",
                        "version": "v2",
                        "note": "",
                    },
                },
            ],
        }
        with open(seed_path, "w") as f:
            json.dump(seed_data, f)
        ledger_data = adopt.adopt(self.tmp, self.ledger_path, seed_path=seed_path)
        entry = ledger_data["entries"][0]
        self.assertEqual(entry["source"]["type"], "pinned-copy")
        self.assertEqual(entry["source"]["repo"], "path-match/repo")
        self.assertEqual(entry["source"]["commit"], "ppp")
        self.assertEqual(entry["source"]["subpath"], "pkg/widget")
        self.assertEqual(entry["source"]["version"], "v2")


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.ledger_path = os.path.join(self.tmp, "skills-ledger.json")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_skill(self, name, content="# skill"):
        d = os.path.join(self.tmp, name)
        os.makedirs(d)
        with open(os.path.join(d, "SKILL.md"), "w") as f:
            f.write(content)
        return d

    def _make_git_skill(self, name, remote_url=None):
        skill_dir = self._make_skill(name)
        subprocess.run(["git", "init", "-q", skill_dir], check=True)
        subprocess.run(["git", "-C", skill_dir, "config", "user.email", "t@t.com"], check=True)
        subprocess.run(["git", "-C", skill_dir, "config", "user.name", "t"], check=True)
        with open(os.path.join(skill_dir, "f.txt"), "w") as f:
            f.write("v1")
        subprocess.run(["git", "-C", skill_dir, "add", "f.txt"], check=True)
        subprocess.run(["git", "-C", skill_dir, "commit", "-q", "-m", "init"], check=True)
        head = subprocess.run(["git", "-C", skill_dir, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        if remote_url:
            subprocess.run(["git", "-C", skill_dir, "remote", "add", "origin", remote_url], check=True)
        return skill_dir, head

    def _write_ledger(self, entries):
        data = {"version": 1, "skills_root": self.tmp, "entries": entries}
        with open(self.ledger_path, "w") as f:
            json.dump(data, f)

    def test_no_upstream(self):
        self._make_skill("nosrc")
        entry = {
            "name": "nosrc",
            "path": os.path.join(self.tmp, "nosrc"),
            "source": {"type": "none", "repo": "", "subpath": "", "commit": "", "version": "", "note": "no recorded upstream"},
            "local_tree_hash": hashing.tree_hash(os.path.join(self.tmp, "nosrc")),
        }
        self._write_ledger([entry])
        code, results = check.check(self.ledger_path)
        self.assertEqual(code, 0)
        self.assertEqual(results[0]["status"], "no-upstream")

    def test_up_to_date(self):
        bare = tempfile.mkdtemp()
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
        skill_dir, head = self._make_git_skill("uptodate", bare)
        # push to bare
        subprocess.run(["git", "-C", skill_dir, "push", "-q", bare, "HEAD:refs/heads/main"], check=True)
        entry = {
            "name": "uptodate",
            "path": skill_dir,
            "source": {"type": "git", "repo": bare, "subpath": "", "commit": head, "version": "", "note": ""},
            "local_tree_hash": hashing.tree_hash(skill_dir),
        }
        self._write_ledger([entry])
        code, results = check.check(self.ledger_path)
        self.assertEqual(code, 0)
        self.assertEqual(results[0]["status"], "up-to-date")

    def test_outdated(self):
        bare = tempfile.mkdtemp()
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
        skill_dir, head = self._make_git_skill("oldskill", bare)
        subprocess.run(["git", "-C", skill_dir, "push", "-q", bare, "HEAD:refs/heads/main"], check=True)
        # Advance the bare remote directly (simulate upstream moved).
        # Use git update-ref on the bare repo.
        subprocess.run(["git", "--git-dir", bare, "symbolic-ref", "HEAD", "refs/heads/main"], check=True)
        # Create a new commit object in the bare repo.
        # Easier: just push a new commit from a fresh clone with force.
        clone_dir = tempfile.mkdtemp()
        try:
            subprocess.run(["git", "clone", "-q", bare, clone_dir], check=True)
            subprocess.run(["git", "-C", clone_dir, "config", "user.email", "t@t.com"], check=True)
            subprocess.run(["git", "-C", clone_dir, "config", "user.name", "t"], check=True)
            with open(os.path.join(clone_dir, "f.txt"), "w") as f:
                f.write("v2")
            subprocess.run(["git", "-C", clone_dir, "add", "f.txt"], check=True)
            subprocess.run(["git", "-C", clone_dir, "commit", "-q", "-m", "v2"], check=True)
            subprocess.run(["git", "-C", clone_dir, "push", "-f", "-q", "origin", "HEAD:refs/heads/main"], check=True)
        finally:
            shutil.rmtree(clone_dir, ignore_errors=True)
        # Now the bare has the new commit, but ledger still records old head.
        entry = {
            "name": "oldskill",
            "path": skill_dir,
            "source": {"type": "git", "repo": bare, "subpath": "", "commit": head, "version": "", "note": ""},
            "local_tree_hash": hashing.tree_hash(skill_dir),
        }
        self._write_ledger([entry])
        code, results = check.check(self.ledger_path)
        self.assertEqual(code, 1)
        self.assertEqual(results[0]["status"], "outdated")

    def test_locally_modified(self):
        bare = tempfile.mkdtemp()
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
        skill_dir, head = self._make_git_skill("modskill", bare)
        subprocess.run(["git", "-C", skill_dir, "push", "-q", bare, "HEAD:refs/heads/main"], check=True)
        # modify a file locally without committing -> hash differs from ledger
        with open(os.path.join(skill_dir, "SKILL.md"), "a") as f:
            f.write("\n---\nlocal edit")
        entry = {
            "name": "modskill",
            "path": skill_dir,
            "source": {"type": "git", "repo": bare, "subpath": "", "commit": head, "version": "", "note": ""},
            "local_tree_hash": "stale-hash",
        }
        self._write_ledger([entry])
        code, results = check.check(self.ledger_path)
        self.assertEqual(code, 1)
        self.assertEqual(results[0]["status"], "locally-modified")

    def test_upstream_gone(self):
        entry = {
            "name": "gone",
            "path": os.path.join(self.tmp, "gone"),
            "source": {"type": "git", "repo": "https://github.com/nonexistent/repo.git", "subpath": "", "commit": "abc", "version": "", "note": ""},
            "local_tree_hash": "x",
        }
        self._write_ledger([entry])
        code, results = check.check(self.ledger_path)
        self.assertEqual(code, 1)
        self.assertEqual(results[0]["status"], "upstream-gone")

    def test_json_output(self):
        self._make_skill("s")
        entry = {
            "name": "s",
            "path": os.path.join(self.tmp, "s"),
            "source": {"type": "none", "repo": "", "subpath": "", "commit": "", "version": "", "note": "no recorded upstream"},
            "local_tree_hash": hashing.tree_hash(os.path.join(self.tmp, "s")),
        }
        self._write_ledger([entry])
        code, results = check.check(self.ledger_path, json_out=True)
        self.assertIsInstance(results, list)


if __name__ == "__main__":
    unittest.main()
