"""Voice-design controls supported by the Til-TTS / OmniVoice checkpoint."""
from dataclasses import dataclass
import hashlib
import json

MODEL_REPOSITORY = 'Rmano-Rudeson/Til-TTS'
MODEL_REVISION = 'ff82b5401bc6474ee41524e1d46c4ccd177a8f72'


@dataclass(frozen=True)
class VoiceProfile:
    id: str
    name: str
    gender: str
    age: str
    pitch: str
    language: str = 'Kazakh'

    @property
    def instruct(self):
        return f'{self.gender}, {self.age}, {self.pitch}'

    def generation_kwargs(self):
        return {'language': self.language, 'instruct': self.instruct}


VOICES = {
    'saule': VoiceProfile('saule', 'Сәуле', 'female', 'young adult', 'moderate pitch'),
    'shyraq': VoiceProfile('shyraq', 'Шырақ', 'male', 'middle-aged', 'low pitch'),
}


def get_voice(value='shyraq'):
    aliases = {'default': 'shyraq', 'сәуле': 'saule', 'säule': 'saule', 'шырақ': 'shyraq', 'shyrak': 'shyraq'}
    key = str(value).strip().lower()
    key = aliases.get(key, key)
    if key not in VOICES:
        raise ValueError('Voice must be saule or shyraq')
    return VOICES[key]


def speech_digest(text, model, voice):
    profile = get_voice(voice)
    identity = {'model': model, 'repository': MODEL_REPOSITORY, 'revision': MODEL_REVISION,
                'voice': profile.id, **profile.generation_kwargs(), 'text': text.strip()}
    return hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
