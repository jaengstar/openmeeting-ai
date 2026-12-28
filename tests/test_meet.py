import asyncio
import base64
import unittest
from types import SimpleNamespace

from meet_bridge import Bridge
from meet_worker import run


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
        task = asyncio.create_task(run(provider,queue.get,lambda *args: replies.append(args)))
        for op in ("join","unmute","play"):
            queue.put_nowait(dict(id=op,op=op,name="guest",url="mock",generation=1,
                                   pcm=base64.b64encode(bytes(4800))))
        await asyncio.wait_for(started.wait(),1)
        queue.put_nowait(dict(id=4,op="mute",generation=2))
        queue.put_nowait(None)
        await asyncio.wait_for(task,1)
        self.assertIn(("play","stopped"),replies)
        self.assertIn((4,"muted"),replies)
        self.assertEqual(len(writes),1)
