import http.client
import threading
import unittest
import json
from server import make_server


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.audio = []
        self.server = make_server(0, lambda blob: self.audio.append(blob) or "결제 일정")
        self.host = self.server.host
        self.headers = {"Content-Type": "audio/x-pcm", "Origin": "http://" + self.host,
                        "X-Local-Meeting": "1"}
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def request(self, verb, path, data=None, **headers):
        conn = http.client.HTTPConnection(self.host,timeout=3)
        conn.request(verb, path, data, headers)
        res = conn.getresponse()
        out = res.status, res.read()
        conn.close()
        return out

    def test_routes(self):
        self.assertEqual(self.request("GET", "/")[0], 200)
        self.assertEqual(self.request("GET", "/../server.py")[0], 404)
        self.assertEqual(self.request("GET", "/health", Host="foreign.test")[0], 403)
        self.assertTrue(json.loads(self.request("GET", "/health")[1])["stt"])

    def test_same_origin_only(self):
        for override in [{"Origin":"https://elsewhere.invalid"}, {"X-Local-Meeting":""}]:
            self.assertEqual(self.request("POST","/stt",b"demo",**(self.headers|override))[0],403)
        self.assertEqual(self.audio, [])
        status, data = self.request("POST","/stt",b"demo",**self.headers)
        self.assertEqual(status,200)
        self.assertEqual(json.loads(data)["text"],"결제 일정")
        self.assertEqual(self.audio[0][:4], b"RIFF")
        self.assertEqual(self.audio[0][44:], b"demo")

    def test_busy_invalid_or_disabled(self):
        with self.server.lock:
            self.assertEqual(self.request("POST","/stt",b"demo",**self.headers)[0],429)
        self.assertEqual(self.request("POST","/stt",b"",**self.headers)[0],400)
        self.server.transcribe = None
        self.assertEqual(self.request("POST","/stt",b"demo",**self.headers)[0],503)
        self.assertEqual(self.audio,[])
