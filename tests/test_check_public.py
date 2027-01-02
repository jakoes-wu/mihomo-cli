"""隐私扫描的自测。样例都是现拼的虚构内容，免得扫描把本文件也报出来。运行：pytest tests/test_check_public.py"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts/check_public.py"
NOREPLY = "1+t@users.noreply.github.com"
BAD = {
    "IPv4 地址": "出口是" + ".".join(["100", "64", "7", "9"]) + "，",
    "IPv6 地址": "出口是" + ":".join(["2606", "4700", "", "1111"]) + "，",
    "订阅地址": "https" + "://sub.example.com/api?token" + "=abcdef123456",
    "节点链接": "vless" + "://abc",
    "UUID": "-".join(["0" * 8, "1" * 4, "2" * 4, "3" * 4, "4" * 12]),
    "私钥": "-----BEGIN " + "RSA PRIVATE KEY-----",
    "邮箱": "someone" + "@" + "mail.test",
    "用户目录": "/Users/" + "somebody/x",
    "本地黑名单词": "前缀Secret-Node后缀",
}


@unittest.skipUnless(SCRIPT.is_file(), "源码包里不带扫描脚本")
class T(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.d = Path(self.t.name) / "repo"
        self.d.mkdir()
        deny = Path(self.t.name) / "deny"
        deny.write_text("secret-node\n")
        self.env = {**os.environ, "AI_TOOLKIT_DENYLIST": str(deny)}
        self.git("init", "-q")
        # 临时仓库里没有真实的基线提交，另造一个并换进脚本副本；它和它之前的内容应当不查
        self.put(BAD["UUID"], "old.txt")
        self.git("commit", "-qm", "baseline")
        self.git("tag", "-am", BAD["本地黑名单词"], "old")
        base = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.d, text=True).strip()
        text, n = re.subn(r'^BASELINE = "\w+"', 'BASELINE = "%s"' % base, SCRIPT.read_text("utf-8"), flags=re.M)
        self.assertEqual(n, 1)
        self.script = Path(self.t.name) / "check_public.py"
        self.script.write_text(text, "utf-8")
        self.git("rm", "-q", "old.txt")

    def git(self, *a, email=NOREPLY):
        subprocess.run(["git", "-c", "user.name=t", "-c", f"user.email={email}", *a], cwd=self.d, check=True, capture_output=True)

    def scan(self, *a):
        r = subprocess.run([sys.executable, str(self.script), *a], cwd=self.d, env=self.env, capture_output=True, text=True)
        return r.returncode, r.stdout

    def put(self, text, name="a.txt"):
        (self.d / name).write_text(text, "utf-8")
        self.git("add", "-A")

    def test_clean(self):
        self.put("127.0.0.1 203.0.113.5 198.18.0.1/16 版本 1.2.3 https://example.com /Users/you/x a@example.com")
        self.git("commit", "-qm", "ok")
        for a in ([], ["--history"], ["--path", str(self.d)]):
            self.assertEqual(self.scan(*a)[0], 0, self.scan(*a)[1])

    def test_each_kind(self):
        for kind, text in BAD.items():
            with self.subTest(kind):
                self.put("中文" + text + "中文" if kind != "用户目录" else text)
                rc, out = self.scan()
                self.assertEqual(rc, 1)
                self.assertIn(kind, out)
                self.assertNotIn(text, out)

    def test_near_misses(self):
        self.put("2001:db8::1 ::1 12:30:45 std::map https://example.com/?token=x a@example.com. jakoes-wu /Users/you中文")
        self.assertEqual(self.scan()[0], 0, self.scan()[1])
        for text in ("a@example.com" + ".evil.org", "noreply@github.com" + ".evil.org", "jakoes-wu@" + "mail.test",
                     "/Users/" + "jakoes-wu/x", "/Users/" + "张三/x", "/Users/" + "your/x"):
            with self.subTest(text):
                self.put(text)
                self.assertEqual(self.scan()[0], 1)

    def test_other_spellings(self):
        ip6 = ":".join(["2606", "4700", "", "1111"])
        full = ":".join(["2606", "4700", "1", "2", "3", "4", "5", "6"])
        enc = "https%3A%2F%2F" + "s.test"
        cases = {
            "邮箱": ["张三@" + "mail.test", "jos\u00e9@" + "mail.test", "zhang@" + "公司.cn"],
            "节点链接": ["trojan" + "://密码@h"],
            "IPv6 地址": ["ping " + ip6 + ": timeout", "IPv6:" + ip6, "addr:" + ip6 + ",", full + ":443", full,
                        "ip_" + ip6, "\\n" + ip6, "[" + ip6 + "]:443", ip6 + "/64", ip6 + ".", ip6 + "%en0", ip6 + ":52000"],
            "订阅地址": [
                "https://h.test/sub?target=clash&url=" + enc + "%2Fapi%3Ftoken" + "%3Dabcdef123456",
                "clash://install-config?url=" + enc + "%2Fsub" + "%2Fabcdef123456",
                "https://s.test/link" + "/abcdef1234567890?mu=2", "https://s.test/a?access_token" + "=abcdef123456",
                "https://s.test/a?x=1&amp;token" + "=abcdef123456", "https://s.test/a?token" + "=ab.cdefghijk",
                "https:\\/\\/s.test\\/a?x=1\\u0026token" + "=abcdef123456"],
        }
        for kind, texts in cases.items():
            for text in texts:
                with self.subTest(text):
                    self.put(text)
                    self.assertIn(kind, self.scan()[1])
        # 这些不是公网地址，不能误拦
        self.put("fe80::" + full[:14] + " ::" + ip6[:9] + " 2027:01:02 2001:db8::1: x https://example.com/docs/link/getting-started.html"
                 " https://github.com/o/r/blob/main/link/README.md")
        self.assertEqual(self.scan()[0], 0, self.scan()[1])

    def test_history_odd_line_breaks(self):
        for sep in "\r", "\f", "\u2028":
            with self.subTest(repr(sep)):
                self.put("x" + sep + "- " + BAD["UUID"])
                self.git("commit", "-qm", "1")
                self.assertEqual(self.scan("--history", "HEAD")[0], 1)
                self.git("update-ref", "-d", "HEAD")

    def test_history_ignores_git_config(self):
        self.put(BAD["UUID"])
        self.put("干净", "secret-node中文.txt")
        self.git("update-ref", "-d", "HEAD")     # 让下面成为没有父提交的第一个提交
        self.git("commit", "-qm", "1")
        for k, v in ("color.ui", "always"), ("log.showRoot", "false"):
            self.git("config", k, v)
        out = self.scan("--history")[1]
        self.assertIn("UUID", out)
        self.assertIn("本地黑名单词", out)

    def test_scans_staged_content(self):
        self.put(BAD["UUID"])
        (self.d / "a.txt").write_text("干净", "utf-8")
        self.assertEqual(self.scan()[0], 1)

    def test_annotated_tag(self):
        self.put("干净")
        self.git("commit", "-qm", "ok")
        self.git("tag", "-am", "ok", "v1")
        self.assertEqual(self.scan("--history", "v1")[0], 0)
        self.git("tag", "-am", BAD["本地黑名单词"], "v2")
        self.assertIn("标签", self.scan("--history", "v2")[1])
        self.git("tag", "-am", "ok", "v3", email=BAD["邮箱"])
        self.assertIn("邮箱", self.scan("--history", "v3")[1])
        # 不给提交时，所有标签都要查到
        out = self.scan("--history")[1]
        self.assertRegex(out, "标签 .*本地黑名单词")
        self.assertRegex(out, "标签 .*邮箱")
        self.git("tag", BAD["本地黑名单词"])
        out = self.scan("--history")[1]
        self.assertIn("分支或标签名", out)
        self.assertNotIn(BAD["本地黑名单词"], out)

    def test_history_covers_other_branches(self):
        self.put("干净")
        self.git("commit", "-qm", "1")
        self.git("checkout", "-qb", "side")
        self.put(BAD["UUID"])
        self.git("commit", "-qm", "2")
        self.git("checkout", "-q", "-")
        self.assertEqual(self.scan("--history", "HEAD")[0], 0)
        self.assertEqual(self.scan("--history")[0], 1)

    def test_merge_resolution(self):
        self.put("干净")
        self.git("commit", "-qm", "1")
        self.git("checkout", "-qb", "side")
        self.put("b", "b.txt")
        self.git("commit", "-qm", "2")
        self.git("checkout", "-q", "-")
        self.git("merge", "-q", "--no-ff", "--no-commit", "side")
        self.put(BAD["UUID"], "c.txt")
        self.git("commit", "-qm", "merge")
        self.git("rm", "-q", "c.txt")
        self.git("commit", "-qm", "3")
        self.git("config", "log.diffMerges", "off")
        self.assertEqual(self.scan()[0], 0)
        self.assertEqual(self.scan("--history")[0], 1)

    def test_link_placeholder(self):
        scheme = "vless" + "://"
        self.put(scheme + "u1@203.0.113.5:443#n")
        self.assertEqual(self.scan()[0], 0)
        for link in ("longcred@203.0.113.5:443", "u" + "@node.example.net:443", "Y2hhY2hh", "密码@203.0.113.5:443"):
            with self.subTest(link):
                self.put(scheme + link)
                self.assertIn("节点链接", self.scan()[1])

    def test_history_of_given_commit(self):
        self.put("干净")
        self.git("commit", "-qm", "1")
        self.put(BAD["UUID"])
        self.git("commit", "-qm", "2")
        self.assertEqual(self.scan("--history", "HEAD~1")[0], 0)
        self.assertEqual(self.scan("--history", "HEAD")[0], 1)
        self.assertEqual(self.scan("--history", "nosuch")[0], 2)

    def test_hooks_block(self):
        hooks = SCRIPT.parent.parent / ".githooks"
        (self.d / "scripts").mkdir()
        shutil.copy(str(self.script), str(self.d / "scripts/check_public.py"))
        remote = Path(self.t.name) / "remote.git"
        self.git("init", "-q", "--bare", str(remote))
        self.git("add", "-A")
        self.git("commit", "-qm", "ok")
        self.git("config", "core.hooksPath", str(hooks))

        def run(*a, email=NOREPLY):
            return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=" + email, *a],
                                  cwd=self.d, env=self.env, capture_output=True).returncode
        self.assertEqual(run("push", "-q", str(remote), "HEAD:refs/heads/x"), 0)
        self.assertNotEqual(run("push", "-q", str(remote), "HEAD:refs/heads/secret-node"), 0)
        self.put(BAD["UUID"])
        self.assertNotEqual(run("commit", "-qm", "bad"), 0)
        self.put("干净")
        self.assertNotEqual(run("commit", "-qm", "bad author", email=BAD["邮箱"]), 0)
        self.assertEqual(run("commit", "-qm", "ok"), 0)
        self.assertEqual(run("commit", "--allow-empty", "-qm", BAD["本地黑名单词"]), 0)
        self.assertNotEqual(run("push", "-q", str(remote), "HEAD:refs/heads/x"), 0)
        self.assertEqual(run("push", "-q", str(remote), ":refs/heads/x"), 0)

    def test_history_keeps_deleted(self):
        self.put(BAD["UUID"])
        self.git("commit", "-qm", "1")
        self.put("干净")
        self.git("commit", "-qm", "2")
        self.assertEqual(self.scan()[0], 0)
        self.assertEqual(self.scan("--history")[0], 1)

    def test_message_and_author(self):
        self.put("干净")
        self.git("commit", "-qm", BAD["本地黑名单词"])
        self.assertIn("提交说明", self.scan("--history")[1])
        self.git("commit", "--amend", "-qm", "标题\n\ndiff --git a/x b/x\n- " + BAD["本地黑名单词"])
        self.assertIn("提交说明", self.scan("--history")[1])
        self.git("commit", "--amend", "-qm", "ok", "--reset-author", email=BAD["邮箱"])
        self.assertIn("作者", self.scan("--history")[1])
        self.git("commit", "--amend", "-qm", "ok", "--reset-author", email="noreply" + "@" + "github.com")
        self.assertNotIn("邮箱", self.scan("--history")[1])
        self.git("commit", "--amend", "-qm", "ok", "--reset-author", email="me.noreply" + "@" + "github.com")
        self.assertIn("邮箱", self.scan("--history")[1])


if __name__ == "__main__":
    unittest.main()
