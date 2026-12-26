"""Install explicitly requested user-level integrations. Never install on a server."""
import argparse
import os
import plistlib
import subprocess
import sys
from pathlib import Path

from editorial.codex import executable
from .client import Client, HOME

ROOT = Path(__file__).resolve().parents[1]
LABEL = "ru.gorodpozadi.editorial"
PLIST = Path.home()/"Library"/"LaunchAgents"/(LABEL+".plist")
SKILL = Path.home()/".codex"/"skills"/"gorod-pozadi-blog"


def install_skill():
    src=ROOT/"skills"/SKILL.name
    if SKILL.is_symlink() and SKILL.resolve()==src:
        return
    SKILL.parent.mkdir(parents=True,exist_ok=True)
    SKILL.symlink_to(src,target_is_directory=True)


def launch():
    if sys.platform!="darwin" or not executable():
        sys.exit("Требуются macOS и Codex CLI.")
    Client.load("worker")
    domain=f"gui/{os.getuid()}"
    args=[sys.executable,"-m","local_editor.client","worker"]
    if PLIST.exists() and plistlib.loads(PLIST.read_bytes()).get("ProgramArguments")!=args:
        sys.exit("Уже зарегистрирован другой обработчик. Проверьте конфигурацию.")
    PLIST.parent.mkdir(exist_ok=True,parents=True)
    process={"Label":LABEL,"ProgramArguments":args,"WorkingDirectory":str(ROOT),
             "EnvironmentVariables":{"PATH":"/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin",
                                     "EDITORIAL_CODEX_BIN":executable(),"HOME":str(Path.home())},
             "RunAtLoad":True,"KeepAlive":True,"ThrottleInterval":30,
             "StandardErrorPath":str(HOME/"worker-errors.log")}
    if os.getenv("CODEX_HOME"):
        process["EnvironmentVariables"]["CODEX_HOME"]=os.environ["CODEX_HOME"]
    if PLIST.exists():
        subprocess.run(["launchctl","bootout",domain,str(PLIST)],check=False)
    PLIST.write_bytes(plistlib.dumps(process))
    subprocess.run(["launchctl","bootstrap",domain,str(PLIST)],check=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("component",choices=["skill","launchd"])
    args=parser.parse_args()
    if args.component=="skill":
        install_skill()
    else:
        launch()
