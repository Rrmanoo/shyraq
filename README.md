# Shyraq · Шырақ

Shyraq makes video easier to follow in Kazakh. It samples scenes, transcribes speech, describes visual changes, and aligns the results into a timestamped timeline. The web interface supports keyboard navigation, playback of original transcript clips, and optional spoken descriptions.

## Try the demo

From a checkout of the repository, run the following with Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[web]'
mkdir -p output/synthetic-demo
cp examples/synthetic-demo.json output/synthetic-demo/output.json
python -m web.server
```

Open http://127.0.0.1:8000 and select **synthetic-demo**. The eight-second clip contains colored shapes and a silent audio track. Its two Kazakh descriptions were written for this example. Playback, the summary, and the timeline work without API credentials. Live narration and the voice assistant require a configured speech service.

## Analyze a video

Set `TILQAZYNA_API_KEY` in your shell, then run from the repository root.

```bash
python -m src.pipeline --video path/to/video.mp4 --output-dir output/my-video
```

The pipeline sends audio and sampled frames to the ASR and vision endpoints configured in `configs/pipeline_config.yaml`. It exports JSON and a Markdown report. For the local web interface, upload a video or place it under `all_video_examples/`; the web app stores results in `output/`.

The configuration in this repository is an example. Optional reference voices use `TIL_TTS_GPU_BASE_URL` and `TIL_TTS_API_KEY` with a compatible service. Keep the web server bound to loopback for local use.

## Tests

```bash
python -m pip install -e '.[web,test]'
python -m unittest discover -s tests
node --test tests/test_voice_access.cjs
```

The bundled Speakable library retains its [license and notice](web/static/vendor/speakable/).
