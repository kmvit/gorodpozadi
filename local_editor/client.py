"""Outbound-only client. No Django initialization or database credentials needed."""
import argparse
import getpass
import hashlib
import json
import os
import re
import sys
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import requests

from editorial import codex

HOME = Path(os.environ.get("GOROD_CONFIG_DIR", Path.home()/".config"/"gorod-pozadi"))
FORUM = codex.obj(title=codex.TEXT, body=codex.TEXT, checks=codex.TEXT, expert={"type":"boolean"})


class Problem(Exception):
    pass


class Conflict(Problem):
    pass


def private_write(path, data):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w",dir=path.parent,delete=False) as out:
        json.dump(data,out,ensure_ascii=False)
    os.replace(out.name,path)


class Client:
    def __init__(self, base, token):
        parts=urlsplit(base)
        loopback = parts.scheme=="http" and parts.hostname in ("localhost","127.0.0.1","::1")
        if (not loopback and parts.scheme!="https") or not parts.hostname or parts.username is not None or (
                parts.query or parts.fragment or parts.path not in ("","/")):
            raise Problem("Укажите HTTPS-адрес сайта без пути. HTTP разрешён только локально.")
        self.base=base.rstrip("/")
        self.token=token
        self.pending=HOME/("outbox-"+hashlib.sha256(token.encode()).hexdigest()[:16]+".json")

    @classmethod
    def load(cls, role):
        path=HOME/(role+".json")
        if not path.is_file() or path.stat().st_mode & 0o077:
            raise Problem(f"Подключите {role} командой connect. Настройки должны быть доступны только владельцу.")
        return cls(**json.loads(path.read_text()))

    def call(self, operation, payload=None, files=None):
        headers={"Authorization":"Bearer "+self.token}
        url=self.base+"/api/editorial/v1/"+operation+"/"
        args={"json":payload or {}}
        if files:
            args={"data":{"data":json.dumps(payload,ensure_ascii=False)},
                  "files":{name:("image",Path(path).read_bytes()) for name,path in files.items()}}
        with requests.Session() as session:
            session.trust_env=False
            response=session.post(url,headers=headers,timeout=(6,75),allow_redirects=False,**args)
        if response.status_code in (401,403,404,409):
            try:
                message=response.json().get("error")
            except ValueError:
                message=None
            error = Conflict if response.status_code in (404,409) else Problem
            raise error(message or f"HTTP {response.status_code}")
        if response.status_code!=200:
            raise requests.RequestException(f"HTTP {response.status_code}")
        return response.json()


@contextmanager
def renew(client, receipt):
    done=threading.Event()
    def beat():
        while not done.wait(45):
            try:
                client.call("heartbeat", receipt)
            except Problem:
                return
            except requests.RequestException:
                continue
    thread=threading.Thread(target=beat,daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()


def generate(task):
    kind=task["kind"]
    model=task["model"]
    if model and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}",model):
        raise ValueError("Недопустимый идентификатор модели.")
    prompt=task["prompt"]
    if not isinstance(prompt,str) or len(prompt)>180000:
        raise ValueError("Проверьте размер запроса.")
    if kind=="art":
        return {},{"image":str(codex.picture_file(prompt,model))}
    schema={"draft":codex.ARTICLE,"forum":FORUM}[kind]
    usage={}
    result=codex.run(prompt,schema,model,usage=usage)
    if kind=="draft":
        codex.validate(result)
    return {"output":result,"usage":usage},{}


def deliver(client):
    data=json.loads(client.pending.read_text())
    try:
        result=client.call("complete",data["body"],data["files"])
    except Conflict as exc:
        # Keep a local copy for manual recovery; never block subsequent tasks.
        body=data["body"]
        receipt={key:body[key] for key in ("job","lease")}
        try:
            client.call("complete",dict(receipt,error="Результат не принят. Проверьте изменения материала."))
        except Conflict:
            pass
        client.pending.replace(client.pending.with_suffix(f'.{body["job"]}.rejected'))
        print(f'№{body["job"]}: результат отклонён',file=sys.stderr)
        return False
    client.pending.unlink(missing_ok=True)
    print(f'№{data["body"]["job"]}: {result["state"]}',flush=True)
    return True


def once(client):
    if client.pending.exists():
        return deliver(client)
    if not codex.executable():
        raise Problem("Не найден Codex CLI.")
    task=client.call("claim")
    if "job" not in task:
        return False
    receipt={key:task[key] for key in ("job","lease")}
    with renew(client,receipt):
        try:
            body,files=generate(task)
        except Exception as exc:
            body,files={"error":str(exc)[:180] if type(exc) is ValueError else type(exc).__name__},{}
        private_write(client.pending,{"body":dict(receipt,**body),"files":files})
        return deliver(client)


def worker(single):
    while True:
        try:
            handled=once(Client.load("worker"))
        except (Problem,OSError,ValueError) as error:
            if single:
                raise
            print("Очередь недоступна:",type(error).__name__,file=sys.stderr,flush=True)
            handled=False
        if single:
            return
        time.sleep(2 if handled else 25)


def send(client, path):
    data=json.loads(path.read_text())
    files=data.pop("files",{})
    if not isinstance(files,dict) or len(files)>5:
        raise Problem("Укажите до 5 локальных изображений.")
    paths={}
    for name,filename in files.items():
        local=(path.parent/filename).resolve()
        if not local.is_relative_to(path.parent.resolve()) or local.suffix.lower() not in (".webp",".png",".jpg",".jpeg"):
            raise Problem("Изображения должны лежать рядом с JSON или в его подпапках.")
        if local.stat().st_size>25000000:
            raise Problem("Размер изображения превышает 25 МБ.")
        paths[name]=local
    codex.validate(data["output"])
    data.setdefault("idempotency",str(uuid.uuid5(uuid.NAMESPACE_URL,client.base+"/"+hashlib.sha256(path.read_bytes()).hexdigest())))
    return client.call("submit",data,paths)


def main():
    parser=argparse.ArgumentParser(description="Город позади · локальная редакция")
    commands=parser.add_subparsers(dest="command",required=True)
    connect=commands.add_parser("connect")
    connect.add_argument("role",choices=["worker","skill"])
    connect.add_argument("base")
    commands.add_parser("worker").add_argument("--once",action="store_true")
    commands.add_parser("status").add_argument("role",choices=["worker","skill"])
    catalog=commands.add_parser("catalog")
    catalog.add_argument("query",nargs="?",default="")
    catalog.add_argument("--offset",type=int,default=0)
    commands.add_parser("article").add_argument("pk",type=int)
    commands.add_parser("submit").add_argument("path",type=Path)
    commands.add_parser("schema")
    args=parser.parse_args()
    if args.command=="worker":
        return worker(args.once)
    if args.command=="connect":
        client=Client(args.base,getpass.getpass("Ключ Wagtail: ").strip())
        result=client.call("status")
        if result["role"]!=args.role:
            raise Problem("Нужен ключ другой роли.")
        if args.role == "worker" and (HOME/"worker.json").exists() and Client.load("worker").pending.exists():
            raise Problem("Дождитесь доставки текущего результата перед сменой сервера.")
        private_write(HOME/(args.role+".json"),dict(base=client.base,token=client.token))
    elif args.command=="status":
        client=Client.load(args.role)
        result=dict(client.call("status"),site=client.base)
    elif args.command=="schema":
        result=codex.ARTICLE
    else:
        client=Client.load("skill")
        if args.command=="catalog":
            result=client.call("catalog",{"query":args.query,"offset":args.offset})
        elif args.command=="article":
            result=client.call("article",{"article":args.pk})
        else:
            result=send(client,args.path)
            result.update({k:client.base+result[k] for k in ("edit","preview")})
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    try:
        main()
    except (Problem,OSError,ValueError,KeyError) as error:
        sys.exit(str(error) if isinstance(error,(Problem,ValueError)) else type(error).__name__)
