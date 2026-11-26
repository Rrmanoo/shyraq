import unittest
from src.audio.kazakh_numbers import integer_words, normalize_tts_text
from src.audio.tts import tts_digest

class KazakhNumbersTest(unittest.TestCase):
    def test_cardinals(self):
        examples={0:'нөл',12:'он екі',105:'жүз бес',1000:'мың',2026:'екі мың жиырма алты',1500000:'бір миллион бес жүз мың'}
        for n,expected in examples.items():self.assertEqual(integer_words(n),expected)

    def test_prose_and_ordinals(self):
        self.assertEqual(normalize_tts_text('3-сәтте 12 адам және 2 бала бар.'),'үшінші сәтте он екі адам және екі бала бар.')
        self.assertEqual(normalize_tts_text('2-ші орын, 5-ке дейін.'),'екінші орын, беске дейін.')

    def test_decimal_percent_and_grouping(self):
        self.assertEqual(normalize_tts_text('1,5 және 1.25; 25%; 1 500 теңге.'),'бір бүтін оннан бес және бір бүтін жүзден жиырма бес; жиырма бес пайыз; мың бес жүз теңге.')
        self.assertEqual(normalize_tts_text('-3.5'), 'минус үш бүтін оннан бес')

    def test_dates_and_timestamps(self):
        self.assertEqual(normalize_tts_text('25.09.2026'), 'екі мың жиырма алтыншы жылғы жиырма бес қыркүйек')
        self.assertEqual(normalize_tts_text('2026-09-25'), normalize_tts_text('25.09.2026'))
        self.assertEqual(normalize_tts_text('00:05 және 01:02:03'), 'нөл минут бес секунд және бір сағат екі минут үш секунд')

    def test_idempotence_and_cache(self):
        text='3-сәт. 12,5 пайыз. 2026 жылы.'
        words=normalize_tts_text(text)
        self.assertFalse(any(c.isdigit() for c in words))
        self.assertEqual(normalize_tts_text(words),words)
        self.assertEqual(tts_digest('til-tts','default',text),tts_digest('til-tts','default',words))
