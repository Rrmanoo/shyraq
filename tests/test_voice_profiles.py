import unittest
from unittest.mock import patch
from dataclasses import replace
from src.audio.voice_profiles import VOICES, get_voice, speech_digest


class VoiceProfileTests(unittest.TestCase):
    def test_hf_generation_controls(self):
        self.assertEqual(get_voice('Сәуле').generation_kwargs(), {'language':'Kazakh','instruct':'female, young adult, moderate pitch'})
        self.assertEqual(get_voice('Шырақ').generation_kwargs(), {'language':'Kazakh','instruct':'male, middle-aged, low pitch'})

    def test_unrecognized_voice_cannot_be_forwarded(self):
        with self.assertRaises(ValueError): get_voice('unknown')

    def test_cache_separates_voice_model_and_instruction(self):
        text='Сәлем! Бұл дауыс үлгісі.'
        baseline=speech_digest(text, 'til-tts', 'saule')
        self.assertNotEqual(baseline, speech_digest(text, 'til-tts', 'shyraq'))
        self.assertNotEqual(baseline, speech_digest(text, 'other-model', 'saule'))
        with patch.dict(VOICES, {'saule':replace(VOICES['saule'],pitch='low pitch')}):
            self.assertNotEqual(baseline,speech_digest(text,'til-tts','saule'))
        self.assertEqual(baseline,speech_digest('  '+text+'  ','til-tts','Сәуле'))
