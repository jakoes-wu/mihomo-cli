#!/usr/bin/env python3
"""公开前隐私扫描：防止真实 IP、节点凭据、邮箱、个人标识进入公开仓库。

前置条件：在本仓库 git 工作区里运行；python3.8+，不装第三方库。只读，不改文件。
检查：
  1. IPv4 只允许回环、文档专用网段、fake-ip 网段、公共 DNS 和测试里固定用的几个占位地址，其余都算问题；
  2. 公网 IPv6、带令牌的订阅地址、节点链接（测试里 ss://a@1.2.3.4:1 这种短占位除外）、UUID、私钥、邮箱、别人电脑上的用户目录；
  3. 本地黑名单（可选）：~/.config/ai-toolkit-dev/denylist，每行一个词，不分大小写。名单放在仓库外，提交它等于公开它。
命中只打印位置和类别，不打印内容，免得日志自己泄密。

用法：
  python3 scripts/check_public.py              扫描已跟踪和已暂存的文件
  python3 scripts/check_public.py --history [提交 [远端分支或标签名]]
                                               扫描该提交或标签里 BASELINE 之后的改动、提交说明、作者邮箱和标签说明；给了名字就连名字一起查；
                                               不给提交时扫描本机所有分支和标签，指向 BASELINE 及更早提交的除外
  python3 scripts/check_public.py --path 目录  扫描任意目录（如下载回来的日志）
提交和推送前自动扫描（每个克隆运行一次）：git config core.hooksPath .githooks
退出码：0 通过；1 发现问题；2 参数或环境错误。
"""
import argparse
import ipaddress
import os
import re
import subprocess
import sys
from pathlib import Path

DENYLIST = Path(os.environ.get("AI_TOOLKIT_DENYLIST", Path.home() / ".config/ai-toolkit-dev/denylist"))
OK_NETS = [ipaddress.ip_network(n) for n in (
    "127.0.0.0/8", "0.0.0.0/32", "192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "198.18.0.0/15",
    "1.1.1.1/32", "8.8.8.8/32", "223.5.5.5/32", "119.29.29.29/32",
    # 测试与帮助示例里的占位地址；新写的示例请用 203.0.113.x，不要再往这里加
    "1.2.3.4/32", "2.2.2.2/32", "3.3.3.3/32", "5.6.7.8/32", "10.0.0.2/32", "192.168.0.1/32",
    # fix-boot-dns-takeover 里记录的 DNS 污染结果，不是任何人的服务器
    "104.244.42.197/32")]
# 加扫描之前的提交早已公开、改不回来，历史扫描从它之后开始；往后挪会漏查新提交
BASELINE = "102082613f8f8f704f0d15e015676f3e1ecc278f"
IPV4 = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.]*\d)")
# 只找 2 或 3 开头的公网段，免得把时间、C++ 的 :: 之类当成地址
IPV6 = re.compile(r"(?<![0-9a-f])[23][0-9a-f]{3}:[0-9a-f:]+", re.I)
# 前面紧挨着“十六进制段 + 冒号”或“::”的，是一个更长地址（如 fe80::）的后半截
IPV6_TAIL = re.compile(r"(?:(?<![0-9a-z])[0-9a-f]{1,4}|:):$", re.I)
# 中文也算 \w，直接用 \b 会漏掉紧挨着中文的内容，所以边界只认英文字母和数字；
# 也不能整条改用 re.A，那样中文用户名、中文密码、中文域名又会漏
B, E = r"(?<![A-Za-z0-9_])", r"(?![A-Za-z0-9_])"
RULES = [
    # 一键导入、转换链接里的地址是编码过的：%3A 是 :，%2F 是 /，%3F 是 ?，%26 是 &，%3D 是 =，可能不止编码一次
    ("订阅地址", re.compile(
        # JSON 里 / 可能写成 \/，& 可能写成 \u0026
        r"https?(?::|%(?:25)*3A)(?:\\?/|%(?:25)*2F){2}\S{0,2000}?"
        r"(?:(?:[?&]|&amp;|\\u0026|%(?:25)*(?:3F|26))(?:access_token|token|key|secret|password|uuid)(?:=|%(?:25)*3D)"
        r"|(?:/|%(?:25)*2F)(?:sub|subscribe|s)(?:\\?/|%(?:25)*2F))[\w.~%-]{8,}"
        # link 是常见目录名，后面是一长串字母数字才算，免得误拦普通文档链接
        r"|https?://\S{0,2000}?/link/[A-Za-z0-9]{12,}(?![\w.-])", re.I)),
    ("节点链接", re.compile(
        # 凭据不超过 4 个字符、主机是 IP 或不带点的名字，才当作测试占位；真实凭据远比这长，IP 另由上面的名单把关
        B + r"(?:vless|vmess|trojan|ssr?|hysteria2?|hy2|tuic)://"
        r"(?![A-Za-z0-9_]{1,4}@(?:\d{1,3}(?:\.\d{1,3}){3}|[A-Za-z0-9_]+):\d)[\w%]", re.I)),
    ("UUID", re.compile(B + r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}" + E, re.I)),
    ("私钥", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY")),
    # noreply@github.com 是 GitHub 自己的公用地址，它为合并请求自动生成的提交都用这个，不算个人信息
    ("邮箱", re.compile(
        r"\b(?!noreply@github\.com(?!\.?[A-Za-z0-9_-]))[\w.+-]+"
        r"@(?!(?:users\.noreply\.github|example)\.com(?!\.?[A-Za-z0-9_-]))[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}" + E, re.I)),
    ("用户目录", re.compile(r"/(?:Users|home)/(?!(?:you|u|runner|Shared)" + E + r")\w+")),
]
# 仓库地址里的用户名本来就是公开的，不算个人标识
PUBLIC_WORDS = re.compile(r"jakoes-wu", re.I)


def public_ipv6(text, m):
    if IPV6_TAIL.search(text[max(0, m.start() - 6):m.start()]):
        return False
    addr = m.group()
    if addr.endswith(":") and not addr.endswith("::"):
        addr = addr[:-1]                              # “地址: 说明”里的冒号
    if "::" not in addr:
        addr = ":".join(addr.split(":")[:8])          # 第 9 段是端口
    for a in (addr, addr.rpartition(":")[0]):         # 缩写地址后面直接跟五位端口时，去掉最后一段再认一次
        try:
            return ipaddress.IPv6Address(a).is_global
        except ValueError:
            continue
    return False


def findings(text, deny):
    for m in IPV4.finditer(text):
        try:
            ip = ipaddress.ip_address(m.group())
        except ValueError:
            continue
        if not any(ip in n for n in OK_NETS):
            yield "IPv4 地址"
    for name, rule in RULES:
        if rule.search(text):
            yield name
    if any(public_ipv6(text, m) for m in IPV6.finditer(text)):
        yield "IPv6 地址"
    low = PUBLIC_WORDS.sub("", text).lower()
    if any(w in low for w in deny):
        yield "本地黑名单词"


def git(*args):
    r = subprocess.run(["git", *args], capture_output=True)
    if r.returncode:
        print(r.stderr.decode("utf-8", "replace"), file=sys.stderr)
        sys.exit(2)
    return r.stdout.decode("utf-8", "replace")


def index_blob(path):
    # 查暂存区里的内容：暂存之后又改过的文件，要提交的是暂存的那份，不是磁盘上的
    r = subprocess.run(["git", "cat-file", "blob", ":" + path], capture_output=True)
    if r.returncode:
        raise FileNotFoundError(path)     # 子模块、合并冲突中的文件没有这份内容
    return r.stdout


def file_lines(paths, read=lambda p: Path(p).read_bytes()):
    for p in paths:
        yield str(p), str(p)          # 文件名本身也要查
        try:
            data = read(p)
        except (FileNotFoundError, IsADirectoryError):
            continue
        if b"\0" in data[:8000]:
            print(f"[注意] 二进制文件没有扫描内容，请人工看一眼：{p}")
            continue
        for i, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
            yield f"{p}:{i}", line


def history_lines(rev=None, name=""):
    # 带说明的标签有自己的作者邮箱和说明，git log 只看得到它指向的提交
    if rev:
        refs = [f"{git('cat-file', '-t', rev).strip()} {git('rev-parse', rev).strip()} {name}"]
    else:
        # 旧标签早已公开，不排除会一直报；以后打在旧提交上的新标签、新分支名，靠推送前的检查拦
        refs = git("for-each-ref", "--no-merged=" + BASELINE, "--format=%(objecttype) %(objectname) %(refname)").splitlines()
    for ref in refs:
        kind, sha, name = ref.split(" ", 2)
        yield f"{sha[:7]} 的分支或标签名", name
        if kind == "tag":
            for line in git("cat-file", "tag", sha).splitlines():
                yield f"标签 {sha[:7]}", line
    revs = [rev or "--all", "^" + BASELINE, "--"]
    # 参数写全，不受个人 git 配置影响：颜色、根提交、合并提交的显示方式、中文路径转义都会让内容查不到
    log = ["-c", "log.showRoot=true", "-c", "core.quotePath=false", "log", "--no-color"]
    # 只按换行切：splitlines() 遇到回车、换页也会切，切出来的后半行若以 - 开头，会被当成删除行跳过
    # 说明和改动分两次读：说明里也可能有以 - 或 diff --git 开头的行，混在一起会被当成改动而漏查
    sha = "?"
    for line in git(*log, "-s", "--format=%x00%h%x09%an <%ae> %cn <%ce>%n%B", *revs).split("\n"):
        if line.startswith("\0"):
            sha, who = line[1:].split("\t", 1)
            yield f"{sha} 作者", who
        else:
            yield f"{sha} 提交说明", line
    where = "?"
    # 合并提交也逐个父提交展开，否则解决冲突时写进去的内容看不到
    patch = [*log, "-p", "--diff-merges=separate", "-U0", "--no-renames", "--no-textconv", "--format=%x00%h", *revs]
    for line in git(*patch).split("\n"):
        if line.startswith("\0"):
            sha = line[1:]
            continue
        if line.startswith("-"):
            continue    # 被删掉的行在加进来的那次提交里已经查过；这里再报会拦住清理旧内容的提交
        if line.startswith("diff --git "):
            where = sha + " " + line.rsplit(" b/", 1)[-1]
        yield where, line


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--history", nargs="*", metavar="提交")
    g.add_argument("--path", type=Path)
    a = ap.parse_args()
    deny = []
    if DENYLIST.is_file():
        deny = [w.strip().lower() for w in DENYLIST.read_text("utf-8").splitlines() if w.strip() and not w.startswith("#")]
    else:
        print("[注意] 没有本地黑名单，只做通用检查")
    if a.history and len(a.history) > 2:
        ap.error("--history 最多给一个提交和一个名字")
    if a.path:
        if not a.path.is_dir():
            ap.error(f"没有这个目录：{a.path}")
        lines = file_lines(sorted(p for p in a.path.rglob("*") if p.is_file() and ".git" not in p.parts))
    elif a.history is not None:
        lines = history_lines(*a.history)
    else:
        os.chdir(git("rev-parse", "--show-toplevel").strip())
        lines = file_lines((p for p in git("ls-files", "--cached", "-z").split("\0") if p), index_blob)
    bad = 0
    n = 0
    for where, text in lines:
        n += 1
        for kind in findings(text, deny):
            bad += 1
            print(f"[不通过] {where}：{kind}")
    print(f"[{'不通过' if bad else '通过'}] 扫描 {n} 行，黑名单 {len(deny)} 个词，命中 {bad} 处")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
