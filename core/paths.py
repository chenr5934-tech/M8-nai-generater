"""插件用到的所有路径，集中在这里。

运行时会往 data/ 里写两样东西：密钥（credentials.json）和临时图（cache/）。
两个都不进版本库，各自由 .gitignore 兜住。
"""

from __future__ import annotations

from pathlib import Path

# core/ 的上一层就是插件根目录
ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = ROOT / "data"
CACHE_DIR = DATA_DIR / "cache"
CREDENTIALS_FILE = DATA_DIR / "credentials.json"


def ensure_dirs() -> None:
    """第一次用到数据目录时再建，导入阶段不碰磁盘。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)


def cred_file_mode() -> int:
    """密钥文件权限位。

    POSIX 上落实成 0600（只有属主可读写）。Windows 忽略这个参数，靠 %LOCALAPPDATA%
    那一层的 ACL —— 所以这里只是尽力而为，不能当成唯一防护。
    """
    return 0o600
