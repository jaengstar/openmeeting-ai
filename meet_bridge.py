"""Loopback-only, single-participant Joinly bridge. No shell or published ports."""
import base64
import json
import queue
import re
import secrets
import subprocess
import threading
import time
from pathlib import Path

COMPOSE = Path(__file__).with_name("compose.meet.yaml")


class Bridge:
    def __init__(self, mode):
        self.mode = mode
        self.lock = threading.RLock()
        self.state = "idle"
        self.session = None
        self.generation = 0
        self.worker = None
        self.pending = {}
        self.last_seen = 0

    def _reader(self, proc):
        try:
            for line in proc.stdout:
                if line.startswith(b"OM:"):
                    job, status = json.loads(line[3:])
                    with self.lock:
                        if job in self.pending:
                            self.pending[job].put(status)
        finally:
            with self.lock:
                if self.worker is proc:
                    self.close()

    def close(self):
        with self.lock:
            proc, self.worker = self.worker, None
            self.session = None
            self.state = "idle"
            self.generation += 1
            for channel in self.pending.values():
                channel.put("error")
            self.pending.clear()
        if proc:
            try:
                proc.stdin.close()
                proc.wait(timeout=7)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()
                proc.wait()
                try:
                    subprocess.run(["docker","rm","-f",proc.container], timeout=8,
                                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                except (OSError, subprocess.TimeoutExpired):
                    pass

    def _watch(self, sid):
        while True:
            time.sleep(10)
            with self.lock:
                if self.session != sid:
                    return
                if time.monotonic() - self.last_seen > 120:
                    self.close()
                    return

    def _start(self):
        name = "openmeeting-" + secrets.token_hex(12)
        proc = subprocess.Popen(["docker","compose","-f",str(COMPOSE),"run","--rm","-T",
                                 "--name",name,"--no-deps","participant"],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        proc.container = name
        self.worker = proc
        threading.Thread(target=self._reader,args=(proc,),daemon=True).start()

    def call(self, op, sid, data, generation=0):
        with self.lock:
            if op == "join":
                if self.session or not re.fullmatch(r"[a-f0-9]{32}",sid):
                    raise ValueError()
                if not re.fullmatch(r"https://meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}",data["url"]):
                    raise ValueError()
                if not re.fullmatch(r"[\w .-]{1,35}",data["name"]) or not data["name"].strip():
                    raise ValueError()
                if data.get("consent") is not True:
                    raise ValueError()
                if self.mode == "docker":
                    self._start()
                self.session, self.state = sid, "joining"
                self.generation += 1
                threading.Thread(target=self._watch,args=(sid,),daemon=True).start()
                payload = {"url":data["url"],"name":data["name"].strip()+" · AI"}
            elif sid != self.session or not sid:
                raise ValueError()
            elif op == "leave":
                self.close()
                return {"state":"idle"}
            elif op == "ping":
                self.last_seen = time.monotonic()
                return {"state":self.state}
            elif self.state not in ("ready","muted"):
                raise ValueError()
            elif op == "play":
                if self.state != "ready" or generation != self.generation:
                    raise ValueError()
                payload = {"pcm":base64.b64encode(data).decode()}
            elif op in ("stop","mute","unmute"):
                self.generation += 1
                payload = {}
            else:
                raise ValueError()
            self.last_seen = time.monotonic()
            job = secrets.token_hex(10)
            version = self.generation
            if self.mode == "mock":
                status = {"join":"muted","play":"played","unmute":"ready","mute":"muted"}.get(op,self.state)
            else:
                channel = self.pending[job] = queue.Queue()
                try:
                    raw = json.dumps(dict(payload,op=op,id=job,generation=version)).encode()
                    self.worker.stdin.write(raw+b"\n")
                    self.worker.stdin.flush()
                except OSError:
                    self.close()
                    raise
        if self.mode != "mock":
            try:
                status = channel.get(timeout={"join":110,"play":40}.get(op,8))
            except queue.Empty:
                with self.lock:
                    if self.session == sid:
                        self.close()
                raise ValueError() from None
            finally:
                with self.lock:
                    self.pending.pop(job,None)
        with self.lock:
            if sid != self.session or version != self.generation or status in ("stopped","error"):
                raise ValueError()
            if op != "play":
                self.state = status
            return {"state":status,"generation":version}


def handle(http):
    bridge = http.server.participant
    if not bridge:
        return http.reply({},404)
    try:
        http.connection.settimeout(8)
        op = http.path[len("/participant/"):]
        size = int(http.headers.get("Content-Length",0))
        sid = http.headers.get("X-Participant-Session","")
        if op == "play":
            if (http.headers.get_content_type()!="audio/x-pcm" or size%2 or not 0 < size <= 1440000):
                raise ValueError()
            data = http.rfile.read(size)
            if len(data) != size:
                raise ValueError()
        elif http.headers.get_content_type()=="application/json" and 0<size<=1024:
            data = json.loads(http.rfile.read(size))
        else:
            raise ValueError()
        result = bridge.call(op,sid,data,int(http.headers.get("X-Output-Generation",0)))
    except (KeyError,ValueError,TypeError,OSError,RecursionError):
        return http.reply({"error":"participant"},409)
    return http.reply(result)
