import io, math, struct, tempfile, unittest, wave
from pathlib import Path
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from src.audio.clips import clip_bounds, extract_clip
from web import server

class AudioClipsTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.source=self.root/'source.wav'
        self.frames=b''.join(struct.pack('<h',int(12000*math.sin(2*math.pi*(100+100*(i//24000))*i/24000))) for i in range(72000))
        with wave.open(str(self.source),'wb') as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(self.frames)
    def tearDown(self): self.tmp.cleanup()

    def test_exact_original_interval_and_cache(self):
        event={'start_time':1,'end_time':2}
        clip=extract_clip(self.source,event,self.root,3)
        with wave.open(str(clip)) as w:
            self.assertEqual(w.getnframes(),24000)
            self.assertEqual(w.readframes(24000),self.frames[48000:96000])
        with patch('src.audio.clips.subprocess.run') as run:
            self.assertEqual(extract_clip(self.source,event,self.root,3),clip);run.assert_not_called()

    def test_bounds_and_video_end(self):
        for event in [{'start_time':-1,'end_time':1},{'start_time':1,'end_time':1},{'start_time':float('nan'),'end_time':2}]:
            with self.assertRaises(ValueError):clip_bounds(event)
        self.assertEqual(clip_bounds({'start_time':2,'end_time':4},3),(2,3))

    def test_http_clip_uses_original_audio_not_tts(self):
        event={'start_time':1,'end_time':2,'spoken_text':'12 адам','spoken_audio_url':'/api/audio/clips/0?video=source.wav'}
        data={'metadata':{'duration_seconds':3},'timeline':[event]}
        with patch.object(server,'resolve_video_path',return_value=self.source),patch.object(server,'get_results',new=AsyncMock(return_value=data)),patch.object(server,'get_video_output_dir',return_value=self.root),patch('src.audio.tts.TTSClient.synthesize') as tts:
            with TestClient(server.app) as client:
                response=client.get('/api/audio/clips/0',params={'video':'source.wav'})
                self.assertEqual(response.status_code,200)
                with wave.open(io.BytesIO(response.content)) as w:self.assertEqual(w.getnframes(),24000)
                self.assertEqual(client.get('/api/audio/clips/1',params={'video':'source.wav'}).status_code,404)
                self.assertEqual(client.get('/api/audio/clips/0',params={'video':'../source.wav'}).status_code,404)
                self.assertEqual(client.get('/api/tts/event_000_spoken_text',params={'video':'source.wav'}).status_code,404)
            tts.assert_not_called()
