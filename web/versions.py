"""Read-only access to opt-in analysis versions, separate from legacy results."""
import json
from pathlib import Path
from urllib.parse import quote
from fastapi import APIRouter, HTTPException, Request
import threading, math
from web.version_builder import build_version
from src.audio.tts import tts_digest
from src.audio.kazakh_numbers import normalize_tts_text

LOCAL_TTS_MODEL = 'local-til-tts-reference-v1'


def versions_router(output_dir,resolve_video,project):
    router=APIRouter(prefix='/api')
    state={'running':False,'message':'','video':None,'version_id':None,'error':None}
    lock=threading.Lock()
    @router.get('/versions')
    async def versions(video:str):
        target=resolve_video(video)
        if not target or target.name!=video:raise HTTPException(404,'Video not found')
        items=[]
        for path in sorted((Path(output_dir)/'versions').glob('*/comparison.json'),key=lambda p:p.stat().st_mtime,reverse=True):
            data=json.loads(path.read_text())
            if data['sample']['video']!=video:continue
            prefix='/version-media/'+quote(path.parent.name)+'/'
            events=[]
            for index,g in enumerate(data['adaptive']):
                voice_urls = {}
                for profile in ('shyraq13','saule20'):
                    folder = path.parent / 'voices' / profile
                    try: manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
                    except (FileNotFoundError, ValueError): manifest = {}
                    voice_urls[profile] = {}
                    for field, source in (('visual_description','description'),('detailed_description','detailed_description')):
                        text = normalize_tts_text(g.get(source) or '')
                        name = f'event_{index:03d}_{field}'
                        digest = tts_digest(LOCAL_TTS_MODEL, profile, text)
                        clip = folder / f'{name}.wav'
                        voice_urls[profile][field] = prefix+f'voices/{profile}/{name}.wav?v={digest}' if text and manifest.get(name) == digest and clip.is_file() else None
                events.append({'start_time':g['start'],'end_time':g['end'],'frame_time':g.get('frame_time',g['start']),
                    'visual_description':g['description'],'detailed_description':g.get('detailed_description',''),
                    'spoken_text':g['asr_text'],'frame_url':prefix+g['image'],
                    'spoken_audio_url':prefix+g['audio'],
                    'tts_urls':{'visual_description':prefix+g['narration_audio'] if g.get('narration_audio') else None,
                                'detailed_description':prefix+g['detailed_audio'] if g.get('detailed_audio') else None},
                    'voice_tts_urls':voice_urls})
            items.append({'id':path.parent.name,'json_url':prefix+'comparison.json','label':data['sample'].get('label','Жаңа · Бейімделген 70% (24 секундтық үлгі)'),
                'mode':data['sample'].get('mode','adaptive'),'interval':data['sample'].get('interval',data['sample'].get('fixed_interval',2)),'width':data['sample'].get('width',720),'coverage_end':data['sample']['end'],'timeline':events})
        return {'versions':items}
    @router.get('/versions/job')
    async def job_status():return dict(state)
    @router.post('/versions/generate')
    async def generate(request:Request):
        body=await request.json();target=resolve_video(body.get('video',''))
        if not target or target.name!=body.get('video'):raise HTTPException(404,'Video not found')
        mode=body.get('mode','adaptive')
        try:interval=float(body.get('interval',2));width=int(body.get('width',720))
        except (TypeError,ValueError):raise HTTPException(400,'Invalid frame settings')
        if mode not in ('adaptive','fixed') or not math.isfinite(interval) or not .5<=interval<=30 or width not in (360,480,720):raise HTTPException(400,'Invalid frame settings')
        if not (Path(output_dir)/target.stem/'output.json').exists():raise HTTPException(400,'Analyze the video first to create ASR')
        with lock:
            if state['running']:raise HTTPException(409,'A version is already being generated')
            state.update(running=True,message='Жаңа нұсқа дайындалуда.',video=target.name,version_id=None,error=None)
        def work():
            try:state['version_id']=build_version(project,target,mode,interval,width,lambda text:state.update(message=text))
            except Exception as exc:state['error']=type(exc).__name__;state['message']='Жаңа нұсқа жасалмады. Бұрынғы нұсқа сақталған.'
            finally:state['running']=False
        threading.Thread(target=work,daemon=True).start()
        return dict(state)
    return router
