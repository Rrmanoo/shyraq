"""Voice action validation and HTTP pipeline tests, without paid API calls."""
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import wave

from fastapi import FastAPI
from fastapi.testclient import TestClient
import requests
from web.assistant import AssistantService, MAX_AUDIO, create_assistant_router, fast_decision, resolve_action, validate_decision

CATALOG = [{'id':'v1','title':'Бірінші видео','filename':'one.mp4'}, {'id':'v2','title':'Мысық','filename':'cat.mp4'}]
DATA = {'has_results':True,'overall_summary':'Видеода мысық ойнап жүр.', 'tts_summary_url':'/api/tts/summary?video=cat.mp4',
        'timeline':[{'start_time':0,'end_time':5,'visual_description':'Бірінші сәт.','tts_urls':{'visual_description':'/api/tts/event_000_visual_description?video=cat.mp4'}},
                    {'start_time':5,'end_time':10,'visual_description':'Екінші сәт.','tts_urls':{}}]}


def decision(action, **kwargs):
    return dict(action=action,video_id=None,scene_number=None,speed=None,confidence=.95,**{}) | kwargs


class ValidationTest(unittest.TestCase):
    def test_fast_route_only_matches_unambiguous_complete_commands(self):
        self.assertEqual(fast_decision('Қанша видео бар?')['action'], 'count_videos')
        self.assertEqual(fast_decision('Келесі сәтке өт.')['action'], 'next_scene')
        self.assertIsNone(fast_decision('Мысық видеосын аш'))
        self.assertIsNone(fast_decision('Қанша видео бар және аттарын ата'))

    def test_model_cannot_invent_actions_targets_or_parameters(self):
        cases = [decision('delete_video'), decision('select_video',video_id='../../secret'),
                 decision('summary',url='https://evil.invalid'), decision('set_speed',speed=20),
                 decision('describe_scene',scene_number=True), decision('summary',confidence=.3),
                 decision('summary',confidence=float('nan')), dict(decision('summary'),action=['play']),
                 decision('list_videos',video_id='v1')]
        for value in cases:
            with self.subTest(value=value):
                self.assertEqual(validate_decision(value,CATALOG)['action'],'clarify')

    def test_one_based_scene_request_resolves_to_safe_existing_audio(self):
        answer=resolve_action(decision('describe_scene',scene_number=1),CATALOG,'cat.mp4',DATA,1,8)
        self.assertEqual(answer['scene_index'],0)
        self.assertIn('event_000',answer['speech_url'])

    def test_out_of_range_scene_does_not_silently_select_a_different_scene(self):
        answer=resolve_action(decision('describe_scene',scene_number=50),CATALOG,'cat.mp4',DATA,0,0)
        self.assertEqual(answer['action'],'clarify')
        self.assertIsNone(answer['scene_index'])

    def test_next_and_previous_boundaries(self):
        self.assertEqual(resolve_action(decision('next_scene'),CATALOG,'cat.mp4',DATA,0,0)['scene_index'],1)
        self.assertEqual(resolve_action(decision('previous_scene'),CATALOG,'cat.mp4',DATA,0,0)['action'],'clarify')

    def test_catalog_actions_only_say_requested_information(self):
        count = resolve_action(decision('count_videos'), CATALOG, None, {}, 0, 0)
        self.assertEqual(count['speech_text'], 'екі видео бар.')
        names = resolve_action(decision('list_videos'), CATALOG, None, {}, 0, 0)
        self.assertEqual(names['speech_text'], 'Видеолар: Бірінші видео; Мысық.')
        for action in ('count_videos', 'list_videos'):
            self.assertEqual(validate_decision(decision(action), CATALOG)['action'], action)
            self.assertEqual(validate_decision(decision(action, video_id='v1'), CATALOG)['action'], 'clarify')
            self.assertEqual(resolve_action(decision(action), [], None, {}, 0, 0)['speech_text'], 'Әзірге видео жоқ.')

    def test_summary_reuses_saved_audio(self):
        answer=resolve_action(decision('summary'),CATALOG,'cat.mp4',DATA,0,0)
        self.assertEqual(answer['speech_url'],DATA['tts_summary_url'])


class EndpointTest(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.loaded=[]
        async def results(video):
            self.loaded.append(video)
            return DATA
        app=FastAPI()
        app.include_router(create_assistant_router(Path(self.directory.name),Path(self.directory.name),lambda:[{'filename':v['filename']} for v in CATALOG],results))
        self.client=TestClient(app)
    def tearDown(self):
        self.client.close()
        self.directory.cleanup()

    def test_audio_passes_through_stt_llm_and_tts(self):
        with patch.object(AssistantService,'transcribe',return_value='Мысық видеосын аш') as stt, patch.object(AssistantService,'classify',return_value=decision('select_video',video_id='v2')) as llm, patch.object(AssistantService,'speech',return_value='/api/assistant/audio/'+'a'*64) as tts:
            response=self.client.post('/api/assistant/command',files={'file':('input.webm',b'audio','audio/webm')},data={'video':'one.mp4'})
        self.assertEqual(response.status_code,200)
        answer=response.json()
        self.assertEqual(answer['transcript'],'Мысық видеосын аш')
        self.assertEqual(answer['video'],'cat.mp4')
        self.assertEqual(answer['action'],'select_video')
        stt.assert_called_once_with(b'audio')
        self.assertEqual(llm.call_args.args[0],'Мысық видеосын аш')
        tts.assert_called_once()
        self.assertEqual(self.loaded,['cat.mp4'])

    def test_common_command_skips_remote_classifier(self):
        with patch.object(AssistantService,'classify') as llm, patch.object(AssistantService,'speech',return_value='/api/assistant/audio/'+'a'*64):
            response=self.client.post('/api/assistant/command',data={'text':'Қанша видео бар?'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['action'],'count_videos')
        llm.assert_not_called()

    def test_selected_voice_is_sent_to_speech_generation(self):
        with patch.object(AssistantService,'speech',return_value='/api/assistant/audio/'+'a'*64) as tts:
            response=self.client.post('/api/assistant/command',data={'text':'Қанша видео бар?','voice_profile':'saule20'})
        self.assertEqual(response.status_code,200)
        tts.assert_called_once_with('екі видео бар.','saule20')

    def test_selected_voice_does_not_reuse_bilge_summary(self):
        with patch.object(AssistantService,'speech',return_value='/api/assistant/audio/'+'a'*64) as tts:
            response=self.client.post('/api/assistant/command',data={'text':'Қорытындыны оқы','video':'cat.mp4','voice_profile':'shyraq13'})
        self.assertEqual(response.status_code,200)
        self.assertTrue(response.json()['speech_url'].startswith('/api/assistant/audio/'))
        tts.assert_called_once_with('Видеода мысық ойнап жүр.','shyraq13')

    def test_selected_voice_uses_matching_saved_clip(self):
        data={**DATA,'voice_summary_urls':{'saule20':'/api/voice-tts/saule20/summary?video=cat.mp4'}}
        async def results(video): return data
        app=FastAPI()
        app.include_router(create_assistant_router(Path(self.directory.name),Path(self.directory.name),lambda:[{'filename':v['filename']} for v in CATALOG],results))
        with TestClient(app) as client, patch.object(AssistantService,'speech') as tts:
            response=client.post('/api/assistant/command',data={'text':'Қорытындыны оқы','video':'cat.mp4','voice_profile':'saule20'})
        self.assertEqual(response.json()['speech_url'],data['voice_summary_urls']['saule20'])
        tts.assert_not_called()

    def test_selected_voice_uses_saved_scene_instead_of_bilge(self):
        data={**DATA,'timeline':[{**DATA['timeline'][0],
            'voice_tts_urls':{'shyraq13':{'visual_description':'/api/voice-tts/shyraq13/event_000_visual_description?video=cat.mp4'}}}]}
        async def results(video): return data
        app=FastAPI()
        app.include_router(create_assistant_router(Path(self.directory.name),Path(self.directory.name),lambda:[{'filename':v['filename']} for v in CATALOG],results))
        with TestClient(app) as client, patch.object(AssistantService,'speech') as tts:
            response=client.post('/api/assistant/command',data={'text':'Осы сәтті сипатта','video':'cat.mp4','voice_profile':'shyraq13'})
        self.assertIn('/api/voice-tts/shyraq13/',response.json()['speech_url'])
        tts.assert_not_called()

    def test_invalid_voice_profile_is_rejected(self):
        self.assertEqual(self.client.post('/api/assistant/command',data={'text':'Қанша видео бар?','voice_profile':'other'}).status_code,400)

    def test_gpu_speech_uses_selected_voice_and_keeps_key_server_side(self):
        service=AssistantService(Path('unused'),Path(self.directory.name))
        config=SimpleNamespace(tts=SimpleNamespace(model='til-tts',voice='default'))
        audio=b'RIFF'+b'0'*64
        response=SimpleNamespace(content=audio,raise_for_status=lambda:None)
        with patch.object(service,'config',return_value=config), patch.dict('os.environ',{'TIL_TTS_API_KEY':'test-secret','TIL_TTS_GPU_BASE_URL':'https://tts.example.invalid/v1'}), patch('web.assistant.requests.post',return_value=response) as post:
            url=service.speech('Сәлем.','shyraq13')
        self.assertTrue(url.startswith('/api/assistant/audio/'))
        self.assertEqual(post.call_args.args[0], 'https://tts.example.invalid/v1/audio/speech')
        self.assertEqual(post.call_args.kwargs['json']['voice'],'shyraq')
        self.assertEqual(post.call_args.kwargs['headers']['Authorization'],'Bearer test-secret')
        self.assertNotIn('test-secret',url)

    def test_missing_saved_clip_can_be_rendered_in_selected_voice(self):
        with patch.object(AssistantService,'speech',return_value='/api/assistant/audio/'+'a'*64) as tts:
            response=self.client.post('/api/assistant/speech',data={'text':'Жаңа көрініс.','voice_profile':'saule20'})
        self.assertEqual(response.status_code,200)
        self.assertTrue(response.json()['speech_url'].startswith('/api/assistant/audio/'))
        tts.assert_called_once_with('Жаңа көрініс.','saule20')
        with patch.object(AssistantService,'speech',return_value='/api/assistant/audio/'+'b'*64):
            self.assertEqual(self.client.post('/api/assistant/speech',data={'text':'Жаңа көрініс.','voice_profile':'current'}).status_code,200)

    def test_live_preview_only_transcribes_and_never_classifies(self):
        with patch.object(AssistantService,'transcribe',return_value='Келесі сәт') as stt, patch.object(AssistantService,'classify') as llm:
            response=self.client.post('/api/assistant/transcribe-preview',files={'file':('preview.webm',b'audio','audio/webm')})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json(),{'text':'Келесі сәт'})
        stt.assert_called_once_with(b'audio')
        llm.assert_not_called()

    def test_tts_failure_keeps_valid_action_with_explicit_fallback(self):
        with patch.object(AssistantService,'classify',return_value=decision('help')), patch.object(AssistantService,'speech',side_effect=requests.Timeout):
            response=self.client.post('/api/assistant/command',data={'text':'Көмектесші'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['action'],'help')
        self.assertIsNone(response.json()['speech_url'])
        self.assertTrue(response.json()['speech_warning'])

    def test_no_inputs_and_ambiguous_inputs_are_rejected(self):
        self.assertEqual(self.client.post('/api/assistant/command').status_code,400)
        self.assertEqual(self.client.post('/api/assistant/command',data={'text':'hello'},files={'file':('x',b'audio')}).status_code,400)

    def test_unknown_context_filename_cannot_read_a_server_file(self):
        response=self.client.post('/api/assistant/command',data={'text':'Оқы','video':'../../private'})
        self.assertEqual(response.status_code,400)
        self.assertEqual(self.loaded,[])

    def test_upstream_error_does_not_expose_response_or_credentials(self):
        with patch.object(AssistantService,'classify',side_effect=requests.HTTPError('secret upstream details')):
            response=self.client.post('/api/assistant/command',data={'text':'Оқы'})
        self.assertEqual(response.status_code,502)
        self.assertNotIn('secret',response.text)

    def test_audio_path_is_digest_only(self):
        self.assertEqual(self.client.get('/api/assistant/audio/not-a-digest').status_code,404)

    def test_audio_size_is_bounded_before_decoding(self):
        service=AssistantService(Path('unused'),Path(self.directory.name))
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as error:
            service.transcribe(b'x'*(MAX_AUDIO+1))
        self.assertEqual(error.exception.status_code,413)

    def test_invalid_and_overlong_recordings_never_reach_stt(self):
        service=AssistantService(Path('unused'),Path(self.directory.name))
        buffer=io.BytesIO()
        with wave.open(buffer,'wb') as audio:
            audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(8000)
            audio.writeframes(b'\x00\x00' * (8000*31))
        from fastapi import HTTPException
        with patch('web.assistant.requests.post') as upstream:
            for payload in (b'not an audio recording',buffer.getvalue()):
                with self.assertRaises(HTTPException) as error:
                    service.transcribe(payload)
                self.assertEqual(error.exception.status_code,400)
            upstream.assert_not_called()


if __name__=='__main__': unittest.main()
