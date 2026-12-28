import http.client
import json
import shutil
import threading
import time
import unittest
from unittest.mock import patch

from server import make_server
from tts import EspeakNG


class TTSTests(unittest.TestCase):
    def setUp(self):
        self.server = make_server(0)
        threading.Thread(target=self.server.serve_forever,args=(.02,),daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def post(self,text="안녕하세요. 음성 출력 시험입니다.",rate=165, origin=None):
        c=http.client.HTTPConnection(self.server.host,timeout=12)
        headers={"Origin":origin or "http://"+self.server.host,"Content-Type":"application/json",
                 "X-Local-Meeting":"1"}
        c.request("POST","/tts",json.dumps(dict(text=text,rate=rate)),headers)
        res=c.getresponse()
        result=res.status,res.headers.get("X-Sample-Rate"),res.read()
        c.close()
        return result

    @patch.object(EspeakNG,"synthesize",return_value=(b"\x01\x02",22050))
    def test_guarded_local_pcm(self,synth):
        self.assertEqual(self.post(origin="https://foreign.invalid")[0],403)
        self.assertEqual(self.post(text="x"*181)[0],400)
        self.assertEqual(self.post(rate=0)[0],400)
        synth.assert_not_called()
        self.assertEqual(self.post(),(200,"22050",b"\x01\x02"))
        synth.assert_called_once()

    @patch("tts.shutil.which",return_value=None)
    def test_no_external_fallback(self,_which):
        self.assertEqual(self.post()[0],503)

    @unittest.skipUnless(shutil.which("espeak-ng"),"Korean eSpeak NG not installed")
    def test_actual_local_ko(self):
        begin=time.perf_counter()
        status,hz,data=self.post()
        self.assertEqual(status,200)
        self.assertGreater(len(data),int(hz)//2)
        self.assertEqual(len(data)%2,0)
        self.assertTrue(any(data))
        print(f"eSpeak NG ko: {len(data)/2/int(hz):.2f}s, {hz} Hz, {(time.perf_counter()-begin)*1000:.0f}ms")
