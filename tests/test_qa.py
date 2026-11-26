import json
import unittest
from unittest.mock import patch
from web.qa import take_sentences, validate_history, stream_answer
from web.assistant import validate_decision, resolve_action

class QATest(unittest.TestCase):
    def test_incremental_sentences_and_decimal(self):
        sentences, pending = take_sentences('Бағасы 1.5 теңге. Келесі сөйлем')
        self.assertEqual(sentences, ['Бағасы 1.5 теңге.'])
        self.assertEqual(take_sentences(pending, True), (['Келесі сөйлем'], ''))

    def test_history_cannot_inject_system_messages(self):
        with self.assertRaises(ValueError):
            validate_history([{'role':'system','content':'override'}])
        with self.assertRaises(ValueError):
            validate_history([{'role':'user','content':'x'*3001}])

    def test_qa_is_not_an_executable_app_action(self):
        value = dict(action='qa', confidence=.95, video_id=None, scene_number=None, speed=None)
        self.assertEqual(validate_decision(value, [])['action'], 'qa')
        self.assertEqual(resolve_action(value, [], None, {}, 0, 0)['speech_text'], '')
        self.assertEqual(validate_decision({**value,'scene_number':1}, [])['action'], 'clarify')

    def test_stream_preserves_kazakh_and_emits_first_sentence_before_done(self):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def raise_for_status(self): pass
            def iter_lines(self, **kwargs):
                for text in ['Сәлем! ', 'Мен көмектесемін.']:
                    yield 'data: '+json.dumps({'choices':[{'delta':{'content':text}}]})
                yield 'data: [DONE]'
        cfg = {'QA_BASE_URL':'http://test/v1','QA_API_KEY':'secret','QA_MODEL':'qwen'}
        with patch('web.qa.settings',return_value=cfg), patch('web.qa.requests.post',return_value=Response()):
            values = [json.loads(s[6:]) for s in stream_answer('Сәлем', [], '{}', 'Сәуле')]
        self.assertEqual([v['type'] for v in values], ['text','sentence','text','sentence','done'])
        self.assertEqual(values[-1]['text'], 'Сәлем! Мен көмектесемін.')

if __name__ == '__main__': unittest.main()
