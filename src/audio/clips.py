"""Cached original audio clips, bounded by the stored ASR event timestamps."""
import hashlib,json,math,os,subprocess,tempfile,threading,wave
from pathlib import Path
import imageio_ffmpeg

_LOCK=threading.Lock()


def clip_bounds(event, duration=None):
    start=float(event['start_time']);end=float(event['end_time'])
    if not math.isfinite(start) or not math.isfinite(end) or start<0 or end<=start:
        raise ValueError('Invalid audio interval')
    if duration is not None and math.isfinite(float(duration)) and float(duration)>0:
        end=min(end,float(duration))
    if end<=start:raise ValueError('Audio interval lies outside the video')
    return start,end


def clip_key(video_path,event,duration=None):
    video=Path(video_path).resolve();stat=video.stat();start,end=clip_bounds(event,duration)
    source=[str(video),stat.st_size,stat.st_mtime_ns,start,end,'pcm-s16le-24000-mono-v1']
    return hashlib.sha256(json.dumps(source).encode()).hexdigest()


def extract_clip(video_path,event,output_dir,duration=None):
    video=Path(video_path).resolve();start,end=clip_bounds(event,duration)
    directory=Path(output_dir)/'audio_clips';target=directory/(clip_key(video,event,duration)+'.wav')
    with _LOCK:
        if target.is_file() and target.stat().st_size>44:return target
        directory.mkdir(parents=True,exist_ok=True)
        fd,name=tempfile.mkstemp(suffix='.wav',dir=directory);os.close(fd)
        temporary=Path(name)
        try:
            process=subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-nostdin','-hide_banner','-loglevel','error','-y',
                '-ss',str(start),'-i',str(video),'-t',str(end-start),'-map','0:a:0','-vn','-ac','1','-ar','24000','-c:a','pcm_s16le',str(temporary)],
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=max(30,min(300,(end-start)*2)))
            if process.returncode:raise RuntimeError('Could not extract original audio')
            with wave.open(str(temporary),'rb') as wav:
                if wav.getnframes()==0:raise ValueError('Original audio interval is empty')
            os.replace(temporary,target)
        finally:temporary.unlink(missing_ok=True)
    return target


def generate_clips(video_path,result,output_dir):
    duration=result.get('metadata',{}).get('duration_seconds')
    return [extract_clip(video_path,event,output_dir,duration) for event in result.get('timeline',[]) if event.get('spoken_text','').strip()]
