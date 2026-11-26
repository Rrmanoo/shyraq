"""Generate and cache spoken versions of the text shown in the studio."""

import hashlib
import json
import logging
import os
import shutil
from pathlib import Path
import time
import wave
from io import BytesIO

import requests
from src.audio.kazakh_numbers import normalize_tts_text

logger = logging.getLogger(__name__)
FIELDS = ("visual_description",)

def tts_digest(model, voice, text):
    normalized = normalize_tts_text(text)
    return hashlib.sha256(f"{model}\n{voice}\n{normalized}".encode()).hexdigest()


class TTSClient:
    def __init__(self, base_url: str, api_key: str, model: str = "til-tts", voice: str = "default", timeout: int = 120):
        self.url = base_url.rstrip("/") + "/audio/speech"
        self.api_key = api_key
        self.model = model
        self.voice = voice
        self.timeout = timeout

    def synthesize(self, text: str) -> bytes:
        """Split long descriptions at sentence boundaries and join WAV parts."""
        chunks = []
        remaining = normalize_tts_text(text)
        while remaining:
            if len(remaining) <= 400:
                chunks.append(remaining)
                break
            split_at = max(remaining.rfind(mark, 0, 380) for mark in (". ", "! ", "? ", "\n", "; "))
            if split_at < 120:
                split_at = remaining.rfind(" ", 0, 380)
            if split_at < 120:
                split_at = 380
            else:
                split_at += 1
            chunks.append(remaining[:split_at].strip())
            remaining = remaining[split_at:].strip()

        params = None
        frames = []
        for chunk in chunks:
            response = requests.post(
                self.url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "voice": self.voice, "input": chunk},
                timeout=self.timeout,
            )
            response.raise_for_status()
            try:
                with wave.open(BytesIO(response.content), "rb") as wav:
                    if wav.getnframes() == 0:
                        raise ValueError("TTS returned an empty WAV")
                    current = (wav.getnchannels(), wav.getsampwidth(), wav.getframerate())
                    if params is None:
                        params = current
                    elif params != current:
                        raise ValueError("TTS returned inconsistent WAV formats")
                    frames.append(wav.readframes(wav.getnframes()))
            except (wave.Error, EOFError) as exc:
                raise ValueError("TTS response is not a valid WAV") from exc
        if not frames:
            raise ValueError("TTS text is empty")
        output = BytesIO()
        with wave.open(output, "wb") as wav:
            wav.setnchannels(params[0])
            wav.setsampwidth(params[1])
            wav.setframerate(params[2])
            wav.writeframes(b"".join(frames))
        return output.getvalue()

    def generate_for_result(self, result: dict, output_dir: Path, progress=None) -> dict:
        """Save one WAV per displayed text; skip unchanged, completed files."""
        output_dir = Path(output_dir)
        audio_dir = output_dir / "tts"
        audio_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = audio_dir / "manifest.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            manifest = {}
        manifest = {name: digest for name, digest in manifest.items() if not name.endswith("_spoken_text")}
        expected = {}
        jobs = [("summary", result.get("overall_summary", ""))]
        for index, item in enumerate(result.get("timeline", [])):
            for field in FIELDS:
                jobs.append((f"event_{index:03d}_{field}", item.get(field, "")))
        jobs = [
            (name, text.strip()) for name, text in jobs
            if isinstance(text, str) and text.strip()
        ]

        for position, (name, text) in enumerate(jobs, 1):
            digest = tts_digest(self.model, self.voice, text)
            path = audio_dir / f"{name}.wav"
            expected[name] = digest
            if manifest.get(name) == digest and path.is_file() and path.stat().st_size > 44:
                if progress:
                    progress(position, len(jobs))
                continue
            matching = next(
                (audio_dir / f"{other}.wav" for other, value in manifest.items()
                 if other != name and value == digest
                 and (audio_dir / f"{other}.wav").is_file()),
                None,
            )
            if matching:
                shutil.copyfile(matching, path)
                manifest[name] = digest
                manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
                if progress:
                    progress(position, len(jobs))
                continue
            for attempt in range(3):
                try:
                    data = self.synthesize(text)
                    temp = path.with_suffix(".wav.tmp")
                    temp.write_bytes(data)
                    os.replace(temp, path)
                    manifest[name] = digest
                    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
                    logger.info("TTS saved %s (%d/%d)", path, position, len(jobs))
                    break
                except (requests.RequestException, ValueError) as exc:
                    if attempt == 2:
                        raise RuntimeError(f"TTS failed for {name}: {exc}") from exc
                    time.sleep(2 * (attempt + 1))
            if progress:
                progress(position, len(jobs))
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return {name: digest for name, digest in manifest.items() if name in expected and digest == expected[name]}
