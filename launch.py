"""把依赖安装到程序目录的独立环境，不修改系统 Python 包。"""
from pathlib import Path
import os
import subprocess
import sys
import venv

ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)
VENV=ROOT/".venv"
PY=VENV/("Scripts/python.exe" if os.name=="nt" else "bin/python")

def launch():
    if sys.version_info<(3,9):
        print("请安装 Python 3.10 至 3.13，推荐 3.12。")
        return 1
    if not PY.exists():
        print("首次启动，创建独立的 Python 环境…",flush=True)
        venv.EnvBuilder(with_pip=True).create(VENV)
    if subprocess.call([str(PY),"-c","import playwright.sync_api, xlsxwriter"],
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL):
        print("正在安装 Playwright 和 XlsxWriter。首次安装需要联网…",flush=True)
        subprocess.check_call([str(PY),"-m","pip","install","--disable-pip-version-check","-r","requirements.txt"])
    return subprocess.call([str(PY),"main.py",*sys.argv[1:]])

if __name__=="__main__":
    try:
        sys.exit(launch())
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print("启动失败。请检查 Python 版本、网络和文件夹写入权限，或按使用说明手动安装。")
        print(exc)
        sys.exit(1)
