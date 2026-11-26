(function(root){
class GuidedWatch {
 constructor(video,audio,{onState=()=>{},onScene=()=>{},onNarration=()=>{}}={}){
  Object.assign(this,{video,audio,onState,onScene,onNarration,phase:'idle',resumePhase:null,index:0,epoch:0,groups:[]});
  video.addEventListener('timeupdate',()=>this.checkCue());
  video.addEventListener('ended',()=>{if(this.phase==='video'){if(this.index<this.groups.length)this.describe();else this.stop('Finished');}});
  audio.addEventListener('ended',()=>{if(this.phase==='narration'){this.index++;this.playScene();}});
  video.addEventListener('error',()=>{if(this.phase!=='idle')this.stop('Video unavailable. Playback stopped.');});
  audio.addEventListener('error',()=>{if(this.phase!=='idle')this.stop('Description audio unavailable. Playback stopped.');});
 }
 emit(message){this.onState({phase:this.phase,index:this.index,message});}
 start(groups){this.stop();this.groups=groups;if(!groups.length)return;this.index=0;this.video.currentTime=0;this.playScene();}
 async playMedia(media){const epoch=this.epoch;try{await media.play();if(epoch!==this.epoch||this.phase==='paused'||this.phase==='idle')media.pause();}catch{if(epoch===this.epoch&&this.phase!=='idle')this.stop('Playback blocked. Press Watch with descriptions to retry.');}}
 cue(){return this.groups[this.index]?.capture_time ?? this.groups[this.index]?.start;}
 checkCue(){if(this.phase!=='video')return;if(this.index<this.groups.length){if(this.video.currentTime>=this.cue())this.describe();}else if(this.video.currentTime>=this.groups.at(-1).end)this.stop('Finished');}
 watchCue(){if(typeof requestAnimationFrame==='undefined')return;cancelAnimationFrame(this.tick);this.tick=requestAnimationFrame(()=>{this.checkCue();if(this.phase==='video')this.watchCue();});}
 playScene(){this.phase='video';if(this.index<this.groups.length)this.onScene(this.index);this.checkCue();if(this.phase!=='video')return;this.emit('Playing video');this.playMedia(this.video);this.watchCue();}
 describe(){if(this.phase!=='video')return;this.phase='narration';this.video.pause();const g=this.groups[this.index];this.video.currentTime=this.cue();this.audio.src=g.narration_audio;this.audio.currentTime=0;this.onNarration(this.index,g);this.emit('Video paused · speaking description');this.playMedia(this.audio);}
 pause(){if(this.phase==='idle'||this.phase==='paused')return;this.resumePhase=this.phase;this.phase='paused';this.video.pause();this.audio.pause();this.emit('Paused');}
 resume(){if(this.phase!=='paused')return;this.phase=this.resumePhase;this.emit(this.phase==='video'?'Playing video':'Speaking description');this.playMedia(this.phase==='video'?this.video:this.audio);if(this.phase==='video')this.watchCue();}
 stop(message='Stopped'){if(typeof cancelAnimationFrame!=='undefined')cancelAnimationFrame(this.tick);this.epoch++;this.video.pause();this.audio.pause();this.phase='idle';this.resumePhase=null;this.emit(message);}
}
if(typeof module!=='undefined')module.exports=GuidedWatch;else root.GuidedWatch=GuidedWatch;
})(typeof window!=='undefined'?window:globalThis);
