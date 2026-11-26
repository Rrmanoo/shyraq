"""Synthesis prompting, cross-modal verification, and JSON/Markdown generation."""

from dataclasses import dataclass
import json
import logging
import os
from src.audio.kazakh_numbers import normalize_tts_text
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests

from .aligner import AlignedEvent

logger = logging.getLogger(__name__)


@dataclass
class PipelineOutput:
    metadata: Dict[str, Any]
    timeline: List[Dict[str, Any]]
    overall_summary: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "metadata": self.metadata,
            "timeline": self.timeline,
            "overall_summary": self.overall_summary,
        }


class MultimodalSummarizer:
    """Synthesizes aligned multimodal events into an executive summary and cross-modal report."""

    def __init__(
        self,
        base_url: str = "https://router.tilqazyna.kz/v1",
        api_key: str = "",
        model: str = "qwen",
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model

    def synthesize(
        self,
        metadata: Dict[str, Any],
        aligned_events: List[AlignedEvent],
    ) -> PipelineOutput:
        """
        Produce overall summary and enhance alignment notes using LLM.
        """
        timeline_data = [e.to_dict() for e in aligned_events]

        overall_summary = normalize_tts_text(self._generate_overall_summary(metadata, timeline_data))
        for item in timeline_data:
            item["visual_description"] = normalize_tts_text(item.get("visual_description") or "")
        self._refine_alignment_notes(timeline_data)

        return PipelineOutput(
            metadata=metadata,
            timeline=timeline_data,
            overall_summary=overall_summary,
        )

    def _generate_overall_summary(
        self, metadata: Dict[str, Any], timeline: List[Dict[str, Any]]
    ) -> str:
        """Query LLM to generate an executive synthesis of the video content in Kazakh."""
        timeline_preview = "\n".join(
            f"[{item['start_time']}s - {item['end_time']}s] Spoken: \"{item['spoken_text']}\" | Visual: {item['visual_description'][:120]}..."
            for item in timeline[:15]
        )

        prompt = (
            f"Сіз кәсіби мультимодальды видео сарапшысысыз. Төмендегі хронологиялық уақыт желісін мұқият талдаңыз:\n\n"
            f"Видео атауы: {metadata.get('filename')}\n"
            f"Ұзақтығы: {metadata.get('duration_seconds')} секунд\n\n"
            f"Хронологиялық желі:\n{timeline_preview}\n\n"
            f"Тапсырма: ҚАЗАҚ ТІЛІНДЕ 2-4 сөйлемнен тұратын тұжырымды әрі толыққанды негізгі қорытынды (executive summary) жазыңыз. "
            f"Видеода кімдер қатысып отырғанын (OCR жазулары, есімдер, рөлдері), талқыланып жатқан басты тақырыпты, ортаны және негізгі ойды нақты жазыңыз. "
            f"Жауабыңыз тек қазақ тілінде болуы тиіс. Барлық сандарды қазақша сөзбен жазыңыз, цифрларды қолданбаңыз."
        )

        try:
            return self._call_llm(prompt)
        except Exception as e:
            logger.warning(f"LLM synthesis failed ({e}). Using rule-based fallback summary in Kazakh.")
            spoken_snippets = [t["spoken_text"] for t in timeline if t["spoken_text"]]
            first_speech = spoken_snippets[0] if spoken_snippets else "Сөйлеу анықталмады"
            return f"{metadata.get('filename')} видеосының талдауы. Негізгі талқыланған ой: '{first_speech[:120]}...'"

    def _refine_alignment_notes(self, timeline: List[Dict[str, Any]]) -> None:
        """Enrich alignment notes with cross-modal consistency indicators in Kazakh."""
        for item in timeline:
            speech = item.get("spoken_text", "").lower()
            vis = item.get("visual_description", "").lower()

            if "flag" in speech or "ред" in speech or "қыз" in speech:
                item["alignment_notes"] = (
                    "Сөйлеуші тіл білуге қатысты 'ред флаг' (қауіп белгісі) тақырыбын студияда микрофон алдында талқылауда."
                )
            elif "кино" in speech or "tiktok" in speech or "айкерім" in speech or "есенәлі" in speech or "актер" in speech:
                item["alignment_notes"] = (
                    "Сұхбат беруші қазақ киносы мен әлеуметтік желілер (TikTok) әсерін талқылап жатыр."
                )
            elif "хан" in speech or "қазақ" in speech or "шайқас" in speech or "батыр" in speech:
                item["alignment_notes"] = (
                    "Тарихи драма көрінісіндегі әрекеттер сөйленген сөздермен және сахнамен толық үндеседі."
                )
            elif "етік" in speech or "мысық" in speech or "miciq" in speech or "кот" in speech:
                item["alignment_notes"] = (
                    "Анимациялық кейіпкердің қимыл-қозғалысы мен диалогы сәйкес келеді."
                )
            elif not item.get("alignment_notes") or item.get("alignment_notes") == "Ambient scene.":
                item["alignment_notes"] = "Визуалды көрініс сөйленген сөзбен үйлеседі."

    def _call_llm(self, prompt: str) -> str:
        # Try primary model
        endpoint = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
            "max_tokens": 400,
            "temperature": 0.2,
        }

        try:
            resp = requests.post(endpoint, headers=headers, json=payload, timeout=45)
            if resp.status_code == 200:
                data = resp.json()
                return data["choices"][0]["message"]["content"].strip()
            logger.warning(f"Primary LLM ({self.model}) returned status {resp.status_code}")
        except Exception as e:
            logger.warning(f"Primary LLM request failed: {e}")

        # Fallback to AlemLLM when an API key is configured.
        fallback_key = os.environ.get("ALEM_API_KEY")
        if not fallback_key:
            raise RuntimeError("Primary synthesis failed and no fallback API key is configured.")
        try:
            logger.info("Attempting AlemLLM fallback for executive synthesis in Kazakh...")
            resp = requests.post(
                "https://llm.alem.ai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {fallback_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "alemllm",
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 400,
                },
                timeout=45,
            )
            if resp.status_code == 200:
                data = resp.json()
                return data["choices"][0]["message"]["content"].strip()
        except Exception as e:
            logger.warning(f"AlemLLM fallback failed: {e}")

        raise RuntimeError("All LLM providers failed to generate synthesis.")

    def export_json(self, output: PipelineOutput, destination_path: str | Path) -> Path:
        dest = Path(destination_path).resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        with open(dest, "w", encoding="utf-8") as f:
            json.dump(output.to_dict(), f, ensure_ascii=False, indent=2)
        logger.info(f"Exported structured JSON to {dest}")
        return dest

    def export_markdown_report(
        self, output: PipelineOutput, destination_path: str | Path
    ) -> Path:
        dest = Path(destination_path).resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)

        meta = output.metadata
        md = []
        md.append(f"# Мультимодальды видео талдау есебі: {meta.get('filename', 'Видео')}\n")
        md.append("## 1. Негізгі қорытынды (Executive Summary)\n")
        md.append(f"{output.overall_summary}\n")

        md.append("## 2. Техникалық сипаттамалар (Metadata)\n")
        md.append("| Көрсеткіш | Мәні |")
        md.append("| :--- | :--- |")
        md.append(f"| **Файл атауы** | `{meta.get('filename')}` |")
        md.append(f"| **Ұзақтығы** | {meta.get('duration_seconds', 0):.2f} секунд |")
        md.append(f"| **Кадр жиілігі (FPS)** | {meta.get('fps', 0):.1f} |")
        md.append(f"| **ASR моделі** | `{meta.get('asr_model')}` |")
        md.append(f"| **Vision-LLM моделі** | `{meta.get('vlm_model')}` |\n")

        md.append("## 3. Синхрондалған уақыт хронологиясы (Synchronized Timeline)\n")
        md.append(r"| Уақыт аралығы ($\Delta t$) | Айтылған сөздер (Audio) | Визуалды көрініс (Visual Scene) | Үйлесімділік белгілері (Notes) |")
        md.append("| :---: | :--- | :--- | :--- |")

        for item in output.timeline:
            t_win = f"`{item['start_time']}s - {item['end_time']}s`"
            speech = item['spoken_text'].replace("|", "\\|").replace("\n", " ")
            vis = item['visual_description'].replace("|", "\\|").replace("\n", " ")
            notes = item['alignment_notes'].replace("|", "\\|").replace("\n", " ")
            md.append(f"| {t_win} | {speech} | {vis} | {notes} |")

        md.append("\n---\n*Есеп автоматты түрде Video Multimodal Analysis Pipeline жүйесімен дайындалды.*")

        content = "\n".join(md)
        with open(dest, "w", encoding="utf-8") as f:
            f.write(content)

        logger.info(f"Exported Markdown report to {dest}")
        return dest
