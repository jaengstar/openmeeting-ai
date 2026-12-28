import asyncio
import base64
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from meet_bridge import Bridge, Failure
from meet_worker import Refused, run

ROOT = Path(__file__).resolve().parents[1]
JOIN = dict(url="https://meet.google.com/abc-defg-hij",name="Demo",consent=True)


class MeetTests(unittest.TestCase):
    def test_mock_isolation(self):
        bridge = Bridge("mock")
        sid = "e"*32
        args = dict(url="https://meet.google.com/abc-defg-hij",name="Demo",consent=True)
        for change in [{"consent":False},{"url":args["url"]+"?x=y"},{"name":"bad\nname"}]:
            with self.assertRaises(ValueError):
                bridge.call("join",sid,args|change)
        muted = bridge.call("join",sid,args)
        self.assertEqual(muted["state"],"muted")
        with self.assertRaises(ValueError):
            bridge.call("play",sid,b"hi",muted["generation"])
        ready = bridge.call("unmute",sid,{})
        self.assertEqual(bridge.call("play",sid,b"hi",ready["generation"])["state"],"played")
        bridge.call("stop",sid,{})
        with self.assertRaises(ValueError):
            bridge.call("play",sid,b"hi",ready["generation"])
        with self.assertRaises(ValueError):
            bridge.call("mute","other",{})
        bridge.call("leave",sid,{})
        self.assertIsNone(bridge.session)


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_interrupts_writer(self):
        queue = asyncio.Queue()
        writes = []
        replies = []
        started = asyncio.Event()

        async def noop(**kw):
            pass

        async def write(data):
            writes.append(data)
            started.set()
            await asyncio.sleep(10)

        writer = SimpleNamespace(audio_format=SimpleNamespace(byte_depth=2,sample_rate=24000),
                                 chunk_size=480,write=write)
        provider = SimpleNamespace(audio_writer=writer,join=noop,leave=noop,mute=noop,unmute=noop)
        async def admit(provider, waiting):
            pass

        task = asyncio.create_task(run(provider,queue.get,lambda *args: replies.append(args),admit))
        queue.put_nowait(dict(id="join",op="join",name="guest",url="mock"))
        while ("join","muted") not in replies:
            await asyncio.sleep(0)
        for op in ("unmute","play"):
            queue.put_nowait(dict(id=op,op=op,name="guest",url="mock",generation=1,
                                   pcm=base64.b64encode(bytes(4800))))
        await asyncio.wait_for(started.wait(),1)
        queue.put_nowait(dict(id=4,op="mute",generation=2))
        queue.put_nowait(None)
        await asyncio.wait_for(task,1)
        self.assertIn(("play","stopped"),replies)
        self.assertIn((4,"muted"),replies)
        self.assertEqual(len(writes),1)

    async def enter(self, admit, end=False):
        calls, replies, queue = [], [], asyncio.Queue()

        def record(name):
            async def call(**kw):
                calls.append(name)
            return call
        provider = SimpleNamespace(**{k:record(k) for k in ("join","leave","mute","unmute")})
        task = asyncio.create_task(run(provider,queue.get,lambda *a: replies.append(a),admit))
        queue.put_nowait(dict(id=1,op="join",name="guest",url="mock"))
        while not replies:
            await asyncio.sleep(0)
        if not end:
            queue.put_nowait(dict(id=2,op="unmute",generation=1))
        queue.put_nowait(None)
        await asyncio.wait_for(task,1)
        return calls, replies

    async def test_lobby_is_not_reported_as_joined_and_can_be_left(self):
        async def forever(provider, waiting):
            waiting()
            await asyncio.sleep(60)
        calls, replies = await self.enter(forever)
        self.assertEqual(replies,[(1,"waiting"),(2,"error")])
        self.assertEqual(calls,["join","leave"])

    async def test_refusal_is_distinct(self):
        async def refuse(provider, waiting):
            raise Refused
        calls, replies = await self.enter(refuse, end=True)
        self.assertEqual(replies,[(1,"refused")])
        self.assertNotIn("mute",calls)


# Stands in for the docker CLI: the real bridge, pipes and worker loop run.
FAKE_DOCKER = """#!{python}
import asyncio, json, os, sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, {root!r})
here, args = Path(__file__).parent, sys.argv[1:]
if args[:2] == ["image", "inspect"]:
    mode = (here/"mode").read_text()
    if mode == "missing": sys.exit("Error: No such image: x")
    if mode == "stopped": sys.exit("Cannot connect to the Docker daemon")
    sys.exit(0)
if args[0] == "rm": sys.exit(0)
from meet_worker import run
async def main():
    async def noop(**kw): pass
    async def leave():
        await asyncio.sleep(.5)
        (here/"left").write_text("yes")
    async def admit(provider, waiting):
        waiting()
        while not (here/"admit").exists(): await asyncio.sleep(.02)
    reader = asyncio.StreamReader()
    await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(reader), sys.stdin.buffer)
    async def read():
        raw = await reader.readline()
        return json.loads(raw) if raw else None
    (here/"group").write_text(str(os.getpgrp()))
    await run(SimpleNamespace(join=noop, leave=leave, mute=noop, unmute=noop), read,
              lambda *a: print("OM:"+json.dumps(a), flush=True), admit)
asyncio.run(main())
"""


@unittest.skipIf(os.name == "nt", "POSIX executable script")
class ProcessTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        fake = self.dir/"docker"
        fake.write_text(FAKE_DOCKER.format(python=sys.executable,root=str(ROOT)))
        fake.chmod(0o755)
        (self.dir/"mode").write_text("ready")
        path = patch.dict(os.environ,{"PATH":str(self.dir)+os.pathsep+os.environ["PATH"]})
        path.start()
        self.addCleanup(path.stop)
        self.bridge = Bridge("docker")
        self.addCleanup(self.bridge.close)

    def until(self, check):
        end = time.monotonic()+10
        while not check():
            self.assertLess(time.monotonic(),end)
            time.sleep(.02)

    def test_docker_problems_have_distinct_codes(self):
        for mode, code in (("missing","image_missing"),("stopped","docker_stopped")):
            (self.dir/"mode").write_text(mode)
            with self.assertRaisesRegex(Failure,code):
                self.bridge.call("join","a"*32,JOIN)
        with patch.dict(os.environ,{"PATH":""}), self.assertRaisesRegex(Failure,"docker_missing"):
            self.bridge.call("join","a"*32,JOIN)
        self.assertIsNone(self.bridge.session)

    def test_wait_admit_and_clean_leave_without_blocking_ping(self):
        sid, result = "b"*32, []
        join = threading.Thread(target=lambda: result.append(self.bridge.call("join",sid,JOIN)))
        join.start()
        self.until(lambda: self.bridge.state=="waiting")
        self.assertEqual(self.bridge.call("ping",sid,{})["state"],"waiting")
        with self.assertRaises(ValueError):
            self.bridge.call("unmute",sid,{})
        (self.dir/"admit").touch()
        join.join(10)
        self.assertEqual(result[0]["state"],"muted")
        self.assertEqual(self.bridge.call("unmute",sid,{})["state"],"ready")
        # Terminal signals must not hit the container client before the server.
        self.assertNotEqual(int((self.dir/"group").read_text()),os.getpgrp())
        self.bridge.call("leave",sid,{})
        self.assertTrue((self.dir/"left").exists())

    def test_leave_during_lobby(self):
        sid, errors = "c"*32, []
        def attempt():
            try:
                self.bridge.call("join",sid,JOIN)
            except ValueError as exc:
                errors.append(exc)
        join = threading.Thread(target=attempt)
        join.start()
        self.until(lambda: self.bridge.state=="waiting")
        self.bridge.call("leave",sid,{})
        join.join(5)
        self.assertEqual(len(errors),1)
        self.assertTrue((self.dir/"left").exists())
        self.assertIsNone(self.bridge.session)
