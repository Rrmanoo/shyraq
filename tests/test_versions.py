import sys,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fastapi import FastAPI
from fastapi.testclient import TestClient
from web.versions import versions_router
from src.audio.tts import tts_digest
class VersionsTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.video=self.root/'video.mp4';self.video.touch();(self.root/'video').mkdir();(self.root/'video/output.json').write_text('{"timeline":[]}');self.before=(self.root/'video/output.json').read_bytes()
  app=FastAPI();app.include_router(versions_router(self.root,lambda name:self.video if name=='video.mp4' else None,self.root));self.client=TestClient(app)
 def tearDown(self):self.temp.cleanup()
 def test_legacy_results_untouched_when_no_version(self):
  self.assertEqual(self.client.get('/api/versions',params={'video':'video.mp4'}).json(),{'versions':[]});self.assertEqual((self.root/'video/output.json').read_bytes(),self.before)
 def test_invalid_frame_settings_rejected_before_job(self):
  for setting in ({'mode':'invalid'},{'interval':0},{'interval':'nan'},{'width':10000}):
   r=self.client.post('/api/versions/generate',json={'video':'video.mp4',**setting});self.assertEqual(r.status_code,400)
 def test_path_is_validated(self):self.assertEqual(self.client.get('/api/versions',params={'video':'../video.mp4'}).status_code,404)
 def test_short_and_long_audio_are_exposed_separately(self):
  p=self.root/'versions/test';p.mkdir(parents=True);(p/'comparison.json').write_text(json.dumps({'sample':{'video':'video.mp4','end':4,'mode':'adaptive'},'adaptive':[{'start':0,'end':4,'description':'short','detailed_description':'long','asr_text':'original','image':'fixed/a.jpg','audio':'clips/a.wav','narration_audio':'narration/s.wav','detailed_audio':'narration/l.wav'}]}))
  voice=p/'voices/saule20';voice.mkdir(parents=True);(voice/'event_000_visual_description.wav').write_bytes(b'RIFF'+b'0'*64)
  (voice/'manifest.json').write_text(json.dumps({'event_000_visual_description':tts_digest('local-til-tts-reference-v1','saule20','short')}))
  r=self.client.get('/api/versions',params={'video':'video.mp4'}).json()['versions'][0];self.assertEqual(r['mode'],'adaptive');self.assertEqual(r['timeline'][0]['detailed_description'],'long');self.assertNotEqual(*r['timeline'][0]['tts_urls'].values())
  self.assertIn('/voices/saule20/event_000_visual_description.wav',r['timeline'][0]['voice_tts_urls']['saule20']['visual_description'])
  self.assertIsNone(r['timeline'][0]['voice_tts_urls']['saule20']['detailed_description'])
if __name__=='__main__':unittest.main()
