# -*- coding: utf-8 -*-
"""
自动更新模块（纯标准库，不依赖 PyQt，方便单独测试）。

思路
----
桌宠是「一堆 .py + 立绘素材」的纯源码项目，没有编译产物，所以更新很简单：
  1. 去 GitHub 读远端 version.py，拿到远端版本号
  2. 比本地版本新，就下载分支 zip（codeload）
  3. 解压到临时目录，只替换「白名单」里的文件（绝不碰 config.json）
  4. 覆盖前把旧文件备份到 _backup_v<旧版本>/
  5. 由主程序提示用户重启（或自动重启）

为什么用 zip 而不是 git pull
---------------------------
用户电脑上不一定装了 git，也不一定是 git clone 下来的。
直接下 zip 只需要标准库 urllib，零依赖、零配置。

安全约定
--------
· 只认 HTTPS，且域名必须是 github.com / raw.githubusercontent.com / codeload.github.com
· 只覆盖白名单文件，config.json（用户数据）永远不动
· 覆盖前一定备份，出问题可以手工回滚
· 版本号严格解析，远端版本不高于本地就不做任何事
"""

import base64
import io
import json
import os
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

# --------------------------------------------------------------------------- #
# 常量
# --------------------------------------------------------------------------- #
DEFAULT_REPO = "muxingtong/Nailong"
DEFAULT_BRANCH = "main"

# 取 version.py 的方式（按顺序尝试，前面的不通就换下一个）
#
# 为什么要用 API：raw.githubusercontent.com 国内常连不上，而 github.com/xxx/raw/
# 会 302 到 raw，且 CDN 有约 5 分钟缓存 —— 刚发版时会读到旧版本号，造成
# 「检查不到更新」。api.github.com 是实时的，所以放第一位。
# 未登录的 API 每小时 60 次限额，每 6 小时查一次完全够用。
API_VERSION_URL = ("https://api.github.com/repos/{repo}/contents/version.py?ref={branch}")
VERSION_URLS = (
    "https://github.com/{repo}/raw/{branch}/version.py",
    "https://raw.githubusercontent.com/{repo}/{branch}/version.py",
)
# 取分支 zip 的地址（github.com/archive 会 302 到 codeload，两条路都留着）
ZIP_URLS = (
    "https://github.com/{repo}/archive/refs/heads/{branch}.zip",
    "https://codeload.github.com/{repo}/zip/refs/heads/{branch}",
)
# 兼容旧名字（测试脚本会改写这两个变量）
RAW_VERSION_URL = VERSION_URLS[0]
ZIP_URL = ZIP_URLS[0]

# 允许被更新覆盖的文件（相对路径）。config.json 不在其中 —— 用户数据不能被覆盖。
WHITELIST_FILES = {
    "main.py",
    "characters.py",
    "keywatch.py",
    "sensors.py",
    "updater.py",
    "version.py",
    "README.md",
    "启动桌宠.vbs",
    "启动桌宠-调试.bat",
}
WHITELIST_DIRS = ("assets",)          # 目录内文件允许更新（立绘素材）
ALLOWED_HOSTS = ("github.com", "raw.githubusercontent.com", "codeload.github.com",
                 "objects.githubusercontent.com", "api.github.com")

USER_AGENT = "NailongDesktopPet-Updater/1.0"
BACKUP_PREFIX = "_backup_v"
MARKER_NAME = "_update_applied.json"


class UpdateError(Exception):
    """更新过程中的可预期错误（网络、格式、校验）。"""


# --------------------------------------------------------------------------- #
# 版本号
# --------------------------------------------------------------------------- #
def parse_version(text):
    """把 '1.5.2' / 'v1.5.2' / '1.5' 解析成可比较的元组。

    非数字部分忽略；解析不出任何数字时抛 UpdateError。
    """
    if not text:
        raise UpdateError("版本号为空")
    m = re.search(r"(\d+(?:\.\d+)*)", str(text))
    if not m:
        raise UpdateError("无法解析版本号: %r" % (text,))
    parts = [int(p) for p in m.group(1).split(".")]
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts[:4])


def read_version_from_source(source):
    """从 version.py 的源码文本里取出 __version__ 的值。"""
    m = re.search(r"__version__\s*=\s*['\"]([^'\"]+)['\"]", source or "")
    if not m:
        raise UpdateError("远端 version.py 里找不到 __version__")
    return m.group(1)


def read_version_from_file(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return read_version_from_source(f.read())
    except (IOError, OSError):
        return None


def local_version(base_dir):
    """本地版本号；读不到就返回 None（当作未知，不参与更新判断）。"""
    return read_version_from_file(os.path.join(base_dir, "version.py"))


def is_newer(remote, local):
    """远端版本是否比本地新。"""
    if local is None:
        return False
    return parse_version(remote) > parse_version(local)


# --------------------------------------------------------------------------- #
# 网络
# --------------------------------------------------------------------------- #
def _check_url(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise UpdateError("只允许 https 地址")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise UpdateError("不允许的下载域名: %s" % host)


def _open(url, timeout=12):
    _check_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(req, timeout=timeout)


def fetch_remote_version(repo=DEFAULT_REPO, branch=DEFAULT_BRANCH, timeout=12):
    """读取远端 version.py 里的版本号。

    先走 API（实时、不受 CDN 缓存影响），失败再退回 raw 通道。
    多个通道依次尝试，全部失败才报错。
    """
    errors = []

    # 通道 0：GitHub API（返回 JSON，内容 base64）
    url = API_VERSION_URL.format(repo=repo, branch=branch)
    try:
        with _open(url, timeout) as resp:
            raw = resp.read()
        info = json.loads(raw.decode("utf-8", "replace"))
        content = info.get("content") or ""
        if info.get("encoding") == "base64" and content:
            text = base64.b64decode(content).decode("utf-8", "replace")
        else:
            text = content
        return read_version_from_source(text)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError("远端仓库或 version.py 不存在（404）")
        errors.append("API HTTP %d" % e.code)
    except UpdateError:
        raise
    except urllib.error.URLError as e:
        errors.append("API %s" % (getattr(e, "reason", e),))
    except Exception as e:
        errors.append("API %s" % (e,))

    # 通道 1/2：raw
    for tmpl in VERSION_URLS:
        url = tmpl.format(repo=repo, branch=branch)
        try:
            with _open(url, timeout) as resp:
                raw = resp.read()
            return read_version_from_source(raw.decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise UpdateError("远端仓库或 version.py 不存在（404）")
            errors.append("HTTP %d" % e.code)
        except UpdateError:
            raise
        except urllib.error.URLError as e:
            errors.append(str(getattr(e, "reason", e)))
        except Exception as e:
            errors.append(str(e))
    raise UpdateError("获取版本失败：%s" % ("；".join(errors) or "未知原因"))


def download_zip(repo=DEFAULT_REPO, branch=DEFAULT_BRANCH, timeout=40,
                 max_bytes=60 * 1024 * 1024):
    """下载分支 zip，返回内存中的字节。带体积上限，防止意外大文件。"""
    errors = []
    for tmpl in ZIP_URLS:
        url = tmpl.format(repo=repo, branch=branch)
        try:
            with _open(url, timeout) as resp:
                buf = io.BytesIO()
                total = 0
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise UpdateError("更新包过大（> %d MB），已中止"
                                          % (max_bytes // 1048576))
                    buf.write(chunk)
                data = buf.getvalue()
            if data:
                return data
            errors.append("空响应")
        except UpdateError:
            raise
        except urllib.error.HTTPError as e:
            errors.append("HTTP %d" % e.code)
        except urllib.error.URLError as e:
            errors.append(str(getattr(e, "reason", e)))
        except Exception as e:
            errors.append(str(e))
    raise UpdateError("下载更新包失败：%s" % ("；".join(errors) or "未知原因"))


# --------------------------------------------------------------------------- #
# 解包与替换
# --------------------------------------------------------------------------- #
def _is_allowed(rel_path):
    rel_path = rel_path.replace("\\", "/")
    if rel_path in WHITELIST_FILES:
        return True
    for d in WHITELIST_DIRS:
        if rel_path.startswith(d + "/") and ".." not in rel_path.split("/"):
            return True
    return False


def _strip_root(name):
    """GitHub 的 zip 里所有文件都在 'Nailong-main/' 前缀下，去掉它。"""
    parts = name.replace("\\", "/").split("/")
    if len(parts) <= 1:
        return None
    return "/".join(parts[1:])


def list_update_files(zip_bytes):
    """返回更新包里符合白名单的文件（相对路径列表），用于展示与校验。"""
    out = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel = _strip_root(info.filename)
            if rel and _is_allowed(rel):
                out.append(rel)
    return sorted(out)


def verify_package(zip_bytes, expect_version=None):
    """校验更新包：必须含 version.py / main.py，且版本号符合预期。

    返回 (远端版本, 文件清单)。
    """
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        names = {}
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel = _strip_root(info.filename)
            if rel:
                names[rel] = info
        if "version.py" not in names:
            raise UpdateError("更新包缺少 version.py，可能是无效包")
        if "main.py" not in names:
            raise UpdateError("更新包缺少 main.py，可能是无效包")
        src = zf.read(names["version.py"]).decode("utf-8", "replace")
    ver = read_version_from_source(src)
    if expect_version is not None:
        if parse_version(ver) != parse_version(expect_version):
            raise UpdateError("更新包版本 %s 与远端声明 %s 不一致" % (ver, expect_version))
    files = list_update_files(zip_bytes)
    if not files:
        raise UpdateError("更新包里没有可更新的文件")
    return ver, files


def backup_files(base_dir, files, version):
    """把即将被覆盖的旧文件备份到 _backup_v<version>/，返回备份目录。"""
    stamp = version or "unknown"
    bdir = os.path.join(base_dir, "%s%s" % (BACKUP_PREFIX, stamp))
    if os.path.exists(bdir):
        bdir = bdir + "_" + time.strftime("%Y%m%d%H%M%S")
    for rel in files:
        src = os.path.join(base_dir, rel.replace("/", os.sep))
        if not os.path.exists(src):
            continue
        dst = os.path.join(bdir, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
    return bdir


def apply_package(zip_bytes, base_dir, old_version=None, backup=True):
    """把更新包里的白名单文件写入 base_dir。

    返回 dict：{version, written:[...], backup_dir}
    """
    ver, files = verify_package(zip_bytes)

    if backup:
        backup_dir = backup_files(base_dir, files, old_version)
    else:
        backup_dir = None

    written = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel = _strip_root(info.filename)
            if not rel or not _is_allowed(rel):
                continue
            data = zf.read(info)
            dst = os.path.join(base_dir, rel.replace("/", os.sep))
            os.makedirs(os.path.dirname(dst) or base_dir, exist_ok=True)
            # 先写临时文件再替换：避免写到一半断电留下半个文件
            tmp = dst + ".tmp_update"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, dst)
            written.append(rel)

    return {"version": ver, "written": sorted(written), "backup_dir": backup_dir}


# --------------------------------------------------------------------------- #
# 更新标记（下次启动时告诉用户「已更新」）
# --------------------------------------------------------------------------- #
def write_marker(base_dir, old_version, new_version):
    try:
        path = os.path.join(base_dir, MARKER_NAME)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"from": old_version, "to": new_version,
                       "at": time.strftime("%Y-%m-%d %H:%M:%S")},
                      f, ensure_ascii=False, indent=2)
    except (IOError, OSError):
        pass


def consume_marker(base_dir):
    """读出并删除更新标记；没有就返回 None。"""
    path = os.path.join(base_dir, MARKER_NAME)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (IOError, OSError, ValueError):
        data = None
    try:
        os.remove(path)
    except (IOError, OSError):
        pass
    return data


# --------------------------------------------------------------------------- #
# 一站式检查
# --------------------------------------------------------------------------- #
def check(base_dir, repo=DEFAULT_REPO, branch=DEFAULT_BRANCH, timeout=12):
    """检查是否有新版本，不下载更新包。

    返回 dict：
      {"status": "up_to_date"|"available"|"unknown", "local":.., "remote":..}
    """
    local = local_version(base_dir)
    remote = fetch_remote_version(repo, branch, timeout)
    if local is None:
        return {"status": "unknown", "local": None, "remote": remote}
    if is_newer(remote, local):
        return {"status": "available", "local": local, "remote": remote}
    return {"status": "up_to_date", "local": local, "remote": remote}


def download_and_apply(base_dir, remote_version, repo=DEFAULT_REPO,
                       branch=DEFAULT_BRANCH, timeout=40):
    """下载并应用更新。返回 apply_package 的结果。

    注意：zip 下载走 CDN，可能比 API 读到的版本慢几分钟。所以这里不要求
    包内版本「等于」远端声明，只要「高于本地」就应用 —— 否则刚发版时会因为
    缓存对不上而一直更新失败。
    """
    local = local_version(base_dir)
    data = download_zip(repo, branch, timeout)
    ver, _files = verify_package(data)          # 只校验包结构，版本以包内为准
    if local is not None and not is_newer(ver, local):
        raise UpdateError(
            "更新包版本 %s 不高于本地 %s，已跳过（可能是下载缓存，稍后再试）"
            % (ver, local))
    result = apply_package(data, base_dir, old_version=local, backup=True)
    write_marker(base_dir, local, result["version"])
    return result
