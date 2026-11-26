"""Experimental adjacent-frame grouping; never deletes fixed samples."""
import cv2
import numpy as np


def features(image):
    resized=cv2.resize(image,(256,144),interpolation=cv2.INTER_AREA)
    gray=cv2.cvtColor(resized,cv2.COLOR_BGR2GRAY).astype(np.float64)
    tiny=cv2.resize(gray,(32,32),interpolation=cv2.INTER_AREA).astype(np.float32)
    dct=cv2.dct(tiny)[:8,:8].flatten()[1:]
    return gray,resized.astype(float),dct>np.median(dct)


def similarity(a,b):
    x,cx,hx=a;y,cy,hy=b
    mu_x=cv2.GaussianBlur(x,(11,11),1.5);mu_y=cv2.GaussianBlur(y,(11,11),1.5)
    vx=cv2.GaussianBlur(x*x,(11,11),1.5)-mu_x*mu_x
    vy=cv2.GaussianBlur(y*y,(11,11),1.5)-mu_y*mu_y
    cov=cv2.GaussianBlur(x*y,(11,11),1.5)-mu_x*mu_y
    ssim=((2*mu_x*mu_y+6.5025)*(2*cov+58.5225))/((mu_x**2+mu_y**2+6.5025)*(vx+vy+58.5225))
    return {'ssim':float(ssim.mean()),'phash_distance':int(np.sum(hx!=hy)),
            'color_difference':float(np.abs(cx-cy).mean()/255),
            'changed_area':float(np.mean(ssim<0.65))}


def is_duplicate(metrics,ssim_threshold=.60):
    return (metrics['ssim']>=ssim_threshold and metrics['phash_distance']<=24
            and metrics['color_difference']<=.15 and metrics['changed_area']<=.45)


def group_frames(images,timestamps,end,ssim_threshold=.60):
    if not images:return [],[]
    if len(images)!=len(timestamps) or timestamps!=sorted(set(timestamps)) or end<=timestamps[-1]:
        raise ValueError('Frames require unique increasing timestamps and a later end')
    values=[features(im) for im in images];groups=[];comparisons=[]
    anchor=0
    for i in range(len(images)):
        metrics=similarity(values[anchor],values[i])
        duplicate=i>0 and is_duplicate(metrics,ssim_threshold)
        comparisons.append({'index':i,'compared_with':anchor,'duplicate':duplicate,**metrics})
        if not duplicate:
            if groups:groups[-1]['end']=timestamps[i]
            groups.append({'start':timestamps[i],'end':end,'representative':i,'members':[i]})
            anchor=i
        else:groups[-1]['members'].append(i)
    return groups,comparisons


def merge_asr(groups,segments):
    """Keep each intact ASR segment once, using greatest interval overlap.

    Saved analyses lack word timings. We preserve source bounds and flag text
    crossing a visual boundary rather than inventing word-level timing.
    """
    for group in groups:group['asr_segments']=[]
    for index,seg in enumerate(segments):
        overlaps=[max(0,min(g['end'],seg['end_time'])-max(g['start'],seg['start_time'])) for g in groups]
        if not overlaps or max(overlaps)<=0:continue
        target=groups[max(range(len(groups)),key=lambda i:overlaps[i])]
        target['asr_segments'].append({'source_index':index,'start':seg['start_time'],'end':seg['end_time'],
            'text':seg['spoken_text'],'crosses_boundary':seg['start_time']<target['start'] or seg['end_time']>target['end']})
    for group in groups:
        group['asr_text']=' '.join(seg['text'] for seg in group['asr_segments'])
    return groups
