"""Windows 首次启动分步安装。运行 python launch.py --setup 可重新检查环境。"""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import venv

ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)
VENV=ROOT/".venv"
PY=VENV/("Scripts/python.exe" if os.name=="nt" else "bin/python")

def ready():
    if not PY.is_file():
        return False
    return subprocess.call(
        [str(PY), "-c", "import playwright.sync_api, xlsxwriter"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    ) == 0


def confirm(prompt):
    while True:
        choice = input(prompt + "  [回车继续 / Q 退出] ").strip().lower()
        if choice in ("", "y", "yes"):
            return True
        if choice in ("q", "n", "no"):
            return False
        print("请按回车继续，或输入 Q 后回车退出。")


def install():
    subprocess.check_call([
        str(PY), "-m", "pip", "install", "--disable-pip-version-check",
        "-r", str(ROOT / "requirements.txt")
    ])


def verify_local():
    """在项目虚拟环境里检查导出，不打开浏览器或使用实际任务库。"""
    from io import BytesIO
    from zipfile import ZipFile
    import playwright.sync_api
    import main
    import archive_db as db

    with tempfile.TemporaryDirectory() as tmp:
        db.DATA = Path(tmp)
        db.init()
        config = db.settings({"platforms": ["dy"], "keywords": ["安装检查"]})
        task = db.new_run(config)
        with ZipFile(BytesIO(db.export(task, "xlsx"))) as sheet:
            if sheet.testzip() is not None or "xl/workbook.xml" not in sheet.namelist():
                raise RuntimeError("Excel 文件校验失败")
    print("本地检查通过。请在采集时使用 Chrome 或 Edge。")
    return 0


def setup():
    print("\n[1/3] 检查 Python 和安装位置")
    print("Python", sys.version.split()[0], sys.executable)
    print("独立环境目录", VENV)
    if not confirm("使用这个目录创建或复用虚拟环境？"):
        return False
    with tempfile.TemporaryFile(dir=ROOT):
        pass
    if not PY.is_file():
        venv.EnvBuilder(with_pip=True).create(VENV)
    subprocess.check_call([str(PY), "-m", "pip", "--version"])

    print("\n[2/3] 检查项目依赖")
    print((ROOT / "requirements.txt").read_text(encoding="utf-8").strip())
    if not ready():
        if not confirm("需要联网安装以上依赖，是否继续？"):
            return False
        install()
    else:
        print("依赖已安装，跳过下载。")

    print("\n[3/3] 检查依赖兼容性、本地数据库和表格导出", flush=True)
    subprocess.check_call([str(PY), "-m", "pip", "check"])
    subprocess.check_call([str(PY), "launch.py", "--check-local"])
    return confirm("安装完成。现在打开采集程序？")


def launch():
    if sys.version_info < (3, 9):
        print("请安装 Python 3.10 至 3.13，推荐 3.12。")
        return 1
    args = sys.argv[1:]
    if args == ["--check-local"]:
        return verify_local()
    manual = "--setup" in args
    if manual:
        args.remove("--setup")
    if manual or not ready():
        if manual or (os.name == "nt" and sys.stdin.isatty()):
            if not setup():
                print("已退出。已完成的安装步骤会保留。")
                return 0
        else:
            if not PY.is_file():
                venv.EnvBuilder(with_pip=True).create(VENV)
            install()
    return subprocess.call([str(PY), "main.py", *args])

if __name__=="__main__":
    try:
        sys.exit(launch())
    except (KeyboardInterrupt, EOFError):
        pass
    except Exception as exc:
        print("启动失败。请检查 Python 版本、网络和文件夹写入权限，或按使用说明手动安装。")
        print(exc)
        sys.exit(1)
