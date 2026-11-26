"""FastAPI Web Server for Video Multimodal Pipeline Interactive Local Interface."""

import argparse
import json
import hashlib
import logging
import os
from pathlib import Path
import re
import sys
import threading
import subprocess
import time
from urllib.parse import quote
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

# Ensure repository root is in sys.path
PROJECT_DIR = Path(__file__).resolve().parent.parent
WORKSPACE_DIR = PROJECT_DIR
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))
if str(WORKSPACE_DIR) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_DIR))

from src.config import PipelineConfig
from src.pipeline import VideoMultimodalPipeline
from src.audio.tts import FIELDS, tts_digest
from src.audio.kazakh_numbers import normalize_tts_text
from src.audio.clips import clip_bounds, clip_key, extract_clip
from starlette.concurrency import run_in_threadpool

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("WebInterface")

app = FastAPI(title="Video Multimodal Pipeline Interface")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = Path(__file__).parent / "static"
OUTPUT_DIR = WORKSPACE_DIR / "output"
LOCAL_VOICES = ("shyraq13", "saule20")
LOCAL_TTS_MODEL = "local-til-tts-reference-v1"


def local_voice_audio_url(target: Path, profile: str, name: str, text: str) -> Optional[str]:
    if profile not in LOCAL_VOICES or not isinstance(text, str) or not text.strip():
        return None
    folder = get_video_output_dir(target) / "tts-voices" / profile
    try:
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None
    digest = tts_digest(LOCAL_TTS_MODEL, profile, text)
    if manifest.get(name) != digest or not (folder / f"{name}.wav").is_file():
        return None
    return f"/api/voice-tts/{profile}/{name}?video={quote(target.name)}&v={digest}"

# Global state tracker for asynchronous pipeline execution
pipeline_state = {
    "is_running": False,
    "progress": 0,
    "stage": "Idle",
    "details": "",
    "error": None,
    "last_result": None,
    "video_path": None,
    "tts_warning": None,
}


def find_workspace_videos() -> List[Dict[str, Any]]:
    """Scan workspace and all_video_examples for video files."""
    videos = []
    search_dirs = [WORKSPACE_DIR / "all_video_examples", WORKSPACE_DIR]
    seen_names = set()

    for sdir in search_dirs:
        if not sdir.is_dir():
            continue
        for ext in ("*.mp4", "*.mkv", "*.webm", "*.mov"):
            for f in sdir.glob(ext):
                if f.name not in seen_names:
                    seen_names.add(f.name)
                    # Check if pre-analyzed output exists
                    stem = f.stem
                    has_analysis = (
                        (OUTPUT_DIR / stem / "output.json").is_file()
                        or (
                            (OUTPUT_DIR / "output.json").is_file()
                            and _check_output_filename(OUTPUT_DIR / "output.json", f.name)
                        )
                    )
                    videos.append({
                        "filename": f.name,
                        "path": str(f),
                        "folder": sdir.name,
                        "size_mb": round(f.stat().st_size / (1024 * 1024), 2),
                        "has_analysis": has_analysis,
                    })
    return sorted(videos, key=lambda x: x["filename"])


def _check_output_filename(json_path: Path, target_name: str) -> bool:
    try:
        with open(json_path, "r", encoding="utf-8") as jf:
            d = json.load(jf)
        return d.get("metadata", {}).get("filename") == target_name
    except Exception:
        return False


def resolve_video_path(filename: Optional[str]) -> Optional[Path]:
    """Find video in all_video_examples or workspace root."""
    if not filename:
        return get_current_video_path()

    candidates = [
        WORKSPACE_DIR / "all_video_examples" / filename,
        WORKSPACE_DIR / filename,
    ]
    for c in candidates:
        if c.is_file():
            return c

    for f in WORKSPACE_DIR.rglob(filename):
        if f.is_file():
            return f

    return None


def get_current_video_path() -> Optional[Path]:
    """Get path to the active or most recently analyzed video."""
    if pipeline_state.get("video_path") and Path(pipeline_state["video_path"]).is_file():
        return Path(pipeline_state["video_path"])

    videos = find_workspace_videos()
    return Path(videos[0]["path"]) if videos else None


def get_video_output_dir(video_file: Path) -> Path:
    """Return output directory dedicated to this video."""
    # Use stem for video subfolder
    sub_dir = OUTPUT_DIR / video_file.stem
    return sub_dir


@app.get("/", response_class=HTMLResponse)
async def serve_index():
    index_file = STATIC_DIR / "index.html"
    if not index_file.is_file():
        raise HTTPException(status_code=404, detail="Frontend index.html not found")
    with open(index_file, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/api/status")
async def get_status(video: Optional[str] = None):
    """Return pipeline and workspace status."""
    videos = find_workspace_videos()
    target = resolve_video_path(video) if video else get_current_video_path()

    has_results = False
    if target:
        sub_json = OUTPUT_DIR / target.stem / "output.json"
        root_json = OUTPUT_DIR / "output.json"
        has_results = sub_json.is_file() or (root_json.is_file() and _check_output_filename(root_json, target.name))

    return {
        "is_running": pipeline_state["is_running"],
        "stage": pipeline_state["stage"],
        "progress": pipeline_state["progress"],
        "has_results": has_results,
        "current_video": target.name if target else None,
        "available_videos": videos,
    }


@app.get("/api/results")
async def get_results(video: Optional[str] = None):
    """Return analysis output.json and frame list for the specified video."""
    target = resolve_video_path(video) if video else get_current_video_path()
    if not target:
        raise HTTPException(status_code=404, detail="No video found")

    # Look in dedicated video folder first, then root output/
    json_path = OUTPUT_DIR / target.stem / "output.json"
    frames_dir = OUTPUT_DIR / target.stem / "frames"

    if not json_path.is_file():
        root_json = OUTPUT_DIR / "output.json"
        if root_json.is_file() and _check_output_filename(root_json, target.name):
            json_path = root_json
            frames_dir = OUTPUT_DIR / "frames"
        else:
            return {
                "has_results": False,
                "metadata": {
                    "filename": target.name,
                    "duration_seconds": 0,
                    "fps": 0,
                    "asr_model": "--",
                    "vlm_model": "--",
                },
                "timeline": [],
                "overall_summary": "Бұл видео бойынша талдау әлі жасалмаған. Төмендегі 'Талдауды бастау' түймесін басыңыз.",
                "available_frames": [],
            }

    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    frames = []
    if frames_dir.is_dir():
        for img in sorted(frames_dir.glob("*.jpg")):
            frames.append({
                "filename": img.name,
                "url": f"/api/frames/{quote(img.name)}?video={quote(target.name)}",
            })

    audio_dir = get_video_output_dir(target) / "tts"
    tts_cfg = PipelineConfig.from_yaml(PROJECT_DIR / "configs" / "pipeline_config.yaml").tts
    try:
        manifest = json.loads((audio_dir / "manifest.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        manifest = {}
    def audio_url(name, text):
        if not isinstance(text, str) or not text.strip():
            return None
        digest = tts_digest(tts_cfg.model, tts_cfg.voice, text)
        if manifest.get(name) != digest or not (audio_dir / f"{name}.wav").is_file():
            return None
        return f"/api/tts/{name}?video={quote(target.name)}&v={digest}"
    data["overall_summary"] = normalize_tts_text(data.get("overall_summary") or "")
    data["tts_summary_url"] = audio_url("summary", data.get("overall_summary"))
    data["voice_summary_urls"] = {profile: local_voice_audio_url(target, profile, "summary", data.get("overall_summary")) for profile in LOCAL_VOICES}
    for index, item in enumerate(data.get("timeline", [])):
        item["visual_description"] = normalize_tts_text(item.get("visual_description") or "")
        for frame in item.get("adaptive_frames", []):
            filename = Path(frame.get("filename", "")).name
            frame["image_url"] = f"/api/frames/{quote(filename)}?video={quote(target.name)}"
        item["spoken_audio_url"] = None
        if item.get("spoken_text", "").strip():
            try:
                digest = clip_key(target, item, data.get("metadata", {}).get("duration_seconds"))
                item["spoken_audio_url"] = f"/api/audio/clips/{index}?video={quote(target.name)}&v={digest}"
            except (ValueError, TypeError, KeyError):
                pass
        item["tts_urls"] = {
            field: audio_url(f"event_{index:03d}_{field}", item.get(field)) for field in FIELDS
        }
        item["voice_tts_urls"] = {
            profile: {field: local_voice_audio_url(target, profile, f"event_{index:03d}_{field}", item.get(field)) for field in FIELDS}
            for profile in LOCAL_VOICES
        }
    data["has_results"] = True
    data["available_frames"] = frames
    return data


@app.get("/api/audio/clips/{index}")
async def get_original_clip(index: int, video: str):
    if not video or Path(video).name != video or index < 0:
        raise HTTPException(404, "Audio clip not found")
    target = resolve_video_path(video)
    if not target or target.name != video:
        raise HTTPException(404, "Video not found")
    data = await get_results(video)
    events = data.get("timeline", [])
    if index >= len(events) or not events[index].get("spoken_audio_url"):
        raise HTTPException(404, "Audio clip not found")
    try:
        clip = await run_in_threadpool(extract_clip, target, events[index], get_video_output_dir(target), data.get("metadata", {}).get("duration_seconds"))
    except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        logger.warning("Original audio unavailable: %s", type(error).__name__)
        raise HTTPException(503, "Түпнұсқа аудионы дайындау мүмкін болмады.") from error
    return FileResponse(clip, media_type="audio/wav", filename=f"scene-{index+1}-original.wav", content_disposition_type="inline")


@app.get("/api/tts/{name}")
async def get_tts(name: str, video: str):
    """Serve saved speech for a selected video's summary or timeline item."""
    if name != "summary" and not re.fullmatch(r"event_\d{3}_visual_description", name):
        raise HTTPException(status_code=404, detail="Audio not found")
    target = resolve_video_path(video)
    if not target or target.name != video:
        raise HTTPException(status_code=404, detail="Video not found")
    audio_dir = get_video_output_dir(target) / "tts"
    try:
        manifest = json.loads((audio_dir / "manifest.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        raise HTTPException(status_code=404, detail="Audio not found")
    path = audio_dir / f"{name}.wav"
    if name not in manifest or not path.is_file():
        raise HTTPException(status_code=404, detail="Audio not found")
    return FileResponse(path, media_type="audio/wav", filename=path.name, content_disposition_type="inline")


@app.get("/api/voice-tts/{profile}/{name}")
async def get_local_voice_tts(profile: str, name: str, video: str):
    """Serve a completed local voice only when it matches the current text."""
    if profile not in LOCAL_VOICES or (name != "summary" and not re.fullmatch(r"event_\d{3}_visual_description", name)):
        raise HTTPException(404, "Audio not found")
    target = resolve_video_path(video)
    if not target or target.name != video:
        raise HTTPException(404, "Video not found")
    json_path = get_video_output_dir(target) / "output.json"
    if not json_path.is_file():
        raise HTTPException(404, "Audio not found")
    data = json.loads(json_path.read_text(encoding="utf-8"))
    if name == "summary":
        text = data.get("overall_summary", "")
    else:
        index = int(name[6:9])
        events = data.get("timeline", [])
        if index >= len(events):
            raise HTTPException(404, "Audio not found")
        text = events[index].get("visual_description", "")
    if not local_voice_audio_url(target, profile, name, text):
        raise HTTPException(404, "Audio not found")
    path = get_video_output_dir(target) / "tts-voices" / profile / f"{name}.wav"
    return FileResponse(path, media_type="audio/wav", filename=path.name, content_disposition_type="inline")


@app.get("/api/frames/{filename}")
async def get_frame(filename: str, video: Optional[str] = None):
    """Serve an extracted frame image."""
    candidates = []
    if video:
        v_path = resolve_video_path(video)
        if v_path:
            candidates.append(OUTPUT_DIR / v_path.stem / "frames" / filename)

    candidates.append(OUTPUT_DIR / "frames" / filename)

    # Search any subfolder of OUTPUT_DIR
    for sub in OUTPUT_DIR.glob("*/frames"):
        candidates.append(sub / filename)

    for c in candidates:
        if c.is_file():
            return FileResponse(c, media_type="image/jpeg")

    raise HTTPException(status_code=404, detail="Frame not found")


@app.get("/api/video")
async def stream_video(request: Request, filename: Optional[str] = None):
    """Stream video with HTTP 206 Partial Content (Range header) support."""
    video_path = resolve_video_path(filename)

    if not video_path or not video_path.is_file():
        raise HTTPException(status_code=404, detail="Video file not found")

    file_size = video_path.stat().st_size
    range_header = request.headers.get("range")

    if not range_header:
        return FileResponse(video_path, media_type="video/mp4")

    # Parse range header: e.g. "bytes=0-1048575"
    range_match = re.match(r"bytes=(\d+)-(\d*)", range_header)
    if not range_match:
        return FileResponse(video_path, media_type="video/mp4")

    start = int(range_match.group(1))
    end = int(range_match.group(2)) if range_match.group(2) else file_size - 1

    if start >= file_size or end >= file_size or start > end:
        return Response(
            status_code=416,
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    chunk_size = (end - start) + 1

    def iter_file(path: Path, offset: int, length: int):
        with open(path, "rb") as f:
            f.seek(offset)
            remaining = length
            buffer_size = 64 * 1024
            while remaining > 0:
                read_bytes = min(remaining, buffer_size)
                data = f.read(read_bytes)
                if not data:
                    break
                remaining -= len(data)
                yield data

    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(chunk_size),
        "Content-Type": "video/mp4",
    }
    return StreamingResponse(
        iter_file(video_path, start, chunk_size),
        status_code=206,
        headers=headers,
    )


@app.get("/api/progress")
async def get_progress():
    return pipeline_state


def _run_pipeline_worker(video_file: Path, strategy: str, threshold: float, interval: float):
    global pipeline_state
    try:
        pipeline_state["is_running"] = True
        pipeline_state["error"] = None
        pipeline_state["tts_warning"] = None
        pipeline_state["video_path"] = str(video_file)

        cfg_path = PROJECT_DIR / "configs" / "pipeline_config.yaml"
        cfg = PipelineConfig.from_yaml(cfg_path)
        # Optional GPU backend applies only to newly uploaded/analyzed videos.
        upload_tts_url = os.environ.get("SHYRAQ_UPLOAD_TTS_URL")
        if upload_tts_url:
            cfg.tts.base_url = upload_tts_url
            cfg.tts.api_key = os.environ["TIL_TTS_API_KEY"]
            cfg.tts.voice = "shyraq"
            cfg.tts.model = os.environ.get("SHYRAQ_UPLOAD_TTS_MODEL", "til-tts")
            cfg.tts.timeout = 240
        if os.environ.get("SHYRAQ_UPLOAD_VLM_URL"):
            cfg.vision.base_url = os.environ["SHYRAQ_UPLOAD_VLM_URL"]
            cfg.vision.api_key = os.environ["TIL_TTS_API_KEY"]
            cfg.vision.model = "qwen"
            cfg.vision.provider = "vllm"
            cfg.vision.fallback = None
            cfg.fusion.llm_model = "qwen"
        cfg.sampling.group_window_seconds = 10.0
        cfg.sampling.strategy = strategy
        cfg.sampling.scene_threshold = threshold
        cfg.sampling.fixed_interval_seconds = interval

        v_out_dir = get_video_output_dir(video_file)
        v_out_dir.mkdir(parents=True, exist_ok=True)
        cfg.output.output_dir = str(v_out_dir)

        pipeline_state["progress"] = 10
        pipeline_state["stage"] = "Құрамдас бөліктер іске қосылуда..."
        pipeline = VideoMultimodalPipeline(cfg)

        pipeline_state["progress"] = 25
        pipeline_state["stage"] = "Аудио ағыны 16кГц WAV форматында бөлініп алынуда..."
        time.sleep(0.4)

        pipeline_state["progress"] = 40
        pipeline_state["stage"] = "Сөйлеу тілі Til-ASR арқылы мәтінге айналдырылуда (сөздік белгілер)..."

        # The actual pipeline execution
        def tts_progress(done, total):
            pipeline_state["progress"] = 70 + round(28 * done / total)
            pipeline_state["stage"] = f"Дыбыстық нұсқалар жасалуда: {done}/{total}"
        def analysis_progress(percent, stage):
            pipeline_state["progress"] = percent
            pipeline_state["stage"] = stage
        res = pipeline.process_video(video_file, v_out_dir, tts_progress=tts_progress, progress=analysis_progress)

        if upload_tts_url:
            import shutil
            voice_dir = v_out_dir / "tts-voices" / "shyraq13"
            voice_dir.mkdir(parents=True, exist_ok=True)
            texts = {"summary": res.to_dict().get("overall_summary", "")}
            for i, item in enumerate(res.to_dict().get("timeline", [])):
                texts[f"event_{i:03d}_visual_description"] = item.get("visual_description", "")
            voice_manifest = {}
            for name, text in texts.items():
                source = v_out_dir / "tts" / f"{name}.wav"
                if text and source.is_file():
                    shutil.copy2(source, voice_dir / source.name)
                    voice_manifest[name] = tts_digest(LOCAL_TTS_MODEL, "shyraq13", text)
            (voice_dir / "manifest.json").write_text(json.dumps(voice_manifest, ensure_ascii=False), encoding="utf-8")

        pipeline_state["progress"] = 90
        pipeline_state["stage"] = "Мәтіннің дыбыстық нұсқалары сақталды"

        # Mirror to root output/ as latest
        try:
            import shutil
            shutil.copy(v_out_dir / "output.json", OUTPUT_DIR / "output.json")
            shutil.copy(v_out_dir / "report.md", OUTPUT_DIR / "report.md")
        except Exception:
            pass

        pipeline_state["progress"] = 100
        pipeline_state["tts_warning"] = pipeline.tts_error
        pipeline_state["stage"] = (
            "Талдау аяқталды, бірақ кейбір дыбыстар сақталмады"
            if pipeline.tts_error else "Талдау сәтті аяқталды!"
        )
        pipeline_state["last_result"] = res.to_dict()
    except Exception as e:
        logger.error(f"Error in pipeline background worker: {e}", exc_info=True)
        pipeline_state["error"] = str(e)
        pipeline_state["stage"] = f"Қате: {e}"
    finally:
        pipeline_state["is_running"] = False


@app.post("/api/analyze")
async def start_analysis(
    filename: Optional[str] = Form(None),
    strategy: str = Form("adaptive"),
    threshold: float = Form(27.0),
    interval: float = Form(2.5),
    file: Optional[UploadFile] = File(None),
):
    """Trigger video multimodal analysis."""
    if pipeline_state["is_running"]:
        raise HTTPException(status_code=400, detail="Талдау қазіргі уақытта орындалуда.")

    target_video: Optional[Path] = None

    if file and file.filename:
        # Save uploaded video to workspace
        safe_name = Path(file.filename).name
        if Path(safe_name).suffix.lower() not in {".mp4", ".mkv", ".webm", ".mov"}:
            raise HTTPException(status_code=400, detail="Unsupported video format")
        target_video = WORKSPACE_DIR / "all_video_examples" / safe_name
        if target_video.exists():
            raise HTTPException(status_code=409, detail="A video with this name already exists")
        with open(target_video, "wb") as f:
            while chunk := await file.read(1024 * 1024):
                f.write(chunk)
    elif filename:
        target_video = resolve_video_path(filename)
        if not target_video or not target_video.is_file():
            raise HTTPException(status_code=404, detail=f"Видео табылмады: {filename}")
    else:
        target_video = get_current_video_path()

    if not target_video or not target_video.is_file():
        raise HTTPException(status_code=400, detail="Талдау үшін видео таңдалмаған.")

    # Start background thread
    t = threading.Thread(
        target=_run_pipeline_worker,
        args=(target_video, strategy, threshold, interval),
        daemon=True,
    )
    t.start()

    return {"status": "started", "video": target_video.name}


@app.get("/api/export/json")
async def export_json(video: Optional[str] = None):
    target = resolve_video_path(video) if video else get_current_video_path()
    json_path = None
    if target:
        sub_json = OUTPUT_DIR / target.stem / "output.json"
        if sub_json.is_file():
            json_path = sub_json

    if not json_path or not json_path.is_file():
        json_path = OUTPUT_DIR / "output.json"

    if not json_path.is_file():
        raise HTTPException(status_code=404, detail="output.json табылмады")
    return FileResponse(
        json_path,
        media_type="application/json",
        filename=f"{target.stem if target else 'multimodal'}_output.json",
    )


@app.get("/api/export/report")
async def export_report(video: Optional[str] = None):
    target = resolve_video_path(video) if video else get_current_video_path()
    report_path = None
    if target:
        sub_report = OUTPUT_DIR / target.stem / "report.md"
        if sub_report.is_file():
            report_path = sub_report

    if not report_path or not report_path.is_file():
        report_path = OUTPUT_DIR / "report.md"

    if not report_path.is_file():
        raise HTTPException(status_code=404, detail="report.md табылмады")
    return FileResponse(
        report_path,
        media_type="text/markdown",
        filename=f"{target.stem if target else 'multimodal'}_report.md",
    )


# Voice commands use server-side credentials and a fixed, validated action set.
from web.assistant import create_assistant_router
app.include_router(create_assistant_router(PROJECT_DIR, OUTPUT_DIR, find_workspace_videos, get_results))

# Mount static assets
if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def main():
    parser = argparse.ArgumentParser(description="Run Video Multimodal Pipeline Web Interface")
    parser.add_argument("--host", default="127.0.0.1", help="Host address to bind")
    parser.add_argument("--port", "-p", type=int, default=8000, help="Port to listen on")
    args = parser.parse_args()

    print(f"\n========================================================")
    print(f" Video Multimodal Pipeline Local Testing Interface")
    print(f" URL: http://{args.host}:{args.port}")
    print(f"========================================================\n")

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


from web.versions import versions_router
app.include_router(versions_router(OUTPUT_DIR, resolve_video_path, PROJECT_DIR))
(OUTPUT_DIR / "versions").mkdir(parents=True, exist_ok=True)
app.mount("/version-media", StaticFiles(directory=str(OUTPUT_DIR / "versions")), name="version-media")

if __name__ == "__main__":
    main()
