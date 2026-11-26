const {test} = require('node:test');
const assert = require('node:assert/strict');
const {wakeCommand,wakeInvocation,isPlaybackEcho,WakeListener,SilenceDetector,WakeSegmentDetector,AudioWakeListener} = require('../web/static/voice-access.js');
function setup(supported=true) {
  const instances=[],states=[],wakes=[],profiles=[]; let allowed=true,tick=null;
  class Recognition {
    constructor(){ instances.push(this); }
    start(){ this.onstart(); }
    abort(){ this.aborted=true; }
    result(text,isFinal=true){ const result=[{transcript:text}]; result.isFinal=isFinal; this.onresult({resultIndex:0,results:[result]}); }
  }
  const listener=new WakeListener({Recognition:supported?Recognition:null,canListen:()=>allowed,onWake:(text,profile)=>{wakes.push(text);profiles.push(profile);},onState:(...state)=>states.push(state),schedule:fn=>{tick=fn;return 1},unschedule:()=>{tick=null}});
  return {listener,instances,states,wakes,profiles,allow:value=>allowed=value,tick:()=>tick?.()};
}
test('whole wake words, case, Cyrillic/Latin, punctuation and attached command',()=>{
  assert.equal(wakeCommand('Шырақ'), '');
  assert.equal(wakeCommand('ШЫРАК, видеолар тізімін оқы.'),'видеолар тізімін оқы.');
  assert.equal(wakeCommand('Hey Shyraq! келесі сәт'),'келесі сәт');
  assert.equal(wakeCommand('shyrak'),'');
  assert.equal(wakeCommand('Білге, келесі сәт'),'келесі сәт');
  assert.equal(wakeCommand('Bilge! Қорытындыны оқы'),'Қорытындыны оқы');
  assert.equal(wakeCommand('Білгенің кеңесі'),null);
  assert.equal(wakeCommand('Шырақтың нұсқаулығы'),null);
  assert.equal(wakeCommand('shyshyraq'),null);
});
test('wake names identify the voice independently of the selected profile',()=>{
  assert.deepEqual(wakeInvocation('Шырақ, келесі сәт'),{profile:'shyraq13',command:'келесі сәт'});
  assert.deepEqual(wakeInvocation('Білге! қорытындыны оқы'),{profile:'current',command:'қорытындыны оқы'});
  assert.deepEqual(wakeInvocation('Сәуле'),{profile:'saule20',command:''});
  assert.equal(wakeInvocation('Шырақтың нұсқаулығы'),null);
  const s=setup();s.listener.enable();s.instances[0].result('Білге, келесі сәт');s.instances[0].onend();
  assert.deepEqual(s.wakes,['келесі сәт']);assert.deepEqual(s.profiles,['current']);
});
test('assistant playback echo is rejected without rejecting a short spoken wake name',()=>{
  const intro='Шырақ қосымшасына қош келдіңіз. Мен сіздің жеке көмекшіңіз Шырақпын.';
  assert.equal(isPlaybackEcho('қосымшасына қош келд',intro),true);
  assert.equal(isPlaybackEcho('Шырақ',intro),false);
  assert.equal(isPlaybackEcho('Шырақ, келесі сәт',intro),false);
});
test('no recognition until explicit enable; one recognizer at a time',()=>{
  const s=setup(); s.tick(); assert.equal(s.instances.length,0);
  s.listener.enable();s.tick();s.listener.enable(); assert.equal(s.instances.length,1);
});
test('wake releases recognizer before command capture and delivers once',()=>{
  const s=setup(); s.listener.enable();const r=s.instances[0];r.result('Шырақ');
  assert.equal(r.aborted,true);assert.deepEqual(s.wakes,[]);r.onend();r.onend();assert.deepEqual(s.wakes,['']);
});
test('ignores unrelated and interim speech; preserves one-utterance command',()=>{
  const s=setup();s.listener.enable();const r=s.instances[0];r.result('Шырақ',false);r.result('басқа сөз');assert.equal(r.aborted,undefined);
  r.result('Шырақ, екінші видеоны аш');r.onend();assert.deepEqual(s.wakes,['екінші видеоны аш']);
});
test('Escape/disable cancels a pending wake and rejects late callbacks',()=>{
  const s=setup();s.listener.enable();const r=s.instances[0];r.result('Шырақ');s.listener.disable();r.onend();r.result('Шырақ');s.tick();
  assert.deepEqual(s.wakes,[]);assert.equal(s.instances.length,1);assert.equal(s.listener.enabled,false);
});
test('playback or hidden page suspends recognition and rejects its results; resumes idle',()=>{
  const s=setup();s.listener.enable();const r=s.instances[0];s.allow(false);s.tick();r.result('Шырақ');r.onend();assert.deepEqual(s.wakes,[]);assert.equal(r.aborted,true);
  s.allow(true);s.tick();assert.equal(s.instances.length,2);
});
test('permission, network and unsupported-language failures stop retries',()=>{
  for(const error of ['not-allowed','network','language-not-supported','audio-capture']) {
    const s=setup();s.listener.enable();const r=s.instances[0];r.onerror({error});r.onend();s.tick();assert.equal(s.listener.enabled,false);assert.deepEqual(s.states.at(-1),['error',error]);assert.equal(s.instances.length,1);
  }
});
test('unsupported browser has a graceful fallback without opening a microphone',()=>{
  const s=setup(false);s.listener.enable();assert.equal(s.listener.enabled,false);assert.deepEqual(s.states.at(-1),['error','unsupported']);
});
test('service ending repeatedly is bounded, while normal no-speech can restart',()=>{
  const s=setup();s.listener.enable();s.instances[0].onerror({error:'no-speech'});assert.equal(s.listener.enabled,true);
  for(let i=0;i<5;i++){s.instances.at(-1).onend();s.tick();} assert.equal(s.listener.enabled,false);
});
test('silence detector ignores cue, submits after speech then pause, rejects silence',()=>{
  const d=new SilenceDetector(0);assert.equal(d.sample(.5,100),null);
  for(const t of [500,600,700]) assert.equal(d.sample(.04,t),null);
  assert.equal(d.sample(0,2000),null);assert.equal(d.sample(0,2100),'send');
  const empty=new SilenceDetector(0);empty.sample(.4,100);assert.equal(empty.sample(0,8000),'empty');
});

test('wake segment detector sends speech after a pause, not ambient silence',()=>{
  const speech=new WakeSegmentDetector(0);
  for(const t of [300,400,500]) assert.equal(speech.sample(.04,t),null);
  assert.equal(speech.sample(0,1500),'send');
  const silence=new WakeSegmentDetector(0);
  assert.equal(silence.sample(0,10000),'reset');
});

test('fallback wake listener waits for opt-in and recognizes one spoken command',async()=>{
  let now=0,rms=0,micCalls=0,stopped=0,heard='Шырақ, келесі сәт',speechStarts=0,noWake=0,bargeEnabled=false;
  const timers=new Map(),wakes=[],profiles=[],bargeIns=[];
  let nextTimer=0;
  class Recorder {
    static isTypeSupported(){return true;}
    constructor(){this.state='inactive';this.mimeType='audio/webm';}
    start(){this.state='recording';}
    stop(){this.state='inactive';this.ondataavailable({data:new Blob([Buffer.alloc(700)])});this.onstop?.();}
  }
  class Context {
    state='running';
    createAnalyser(){return {fftSize:64,getFloatTimeDomainData:samples=>samples.fill(rms)};}
    createMediaStreamSource(){return {connect(){}};}
    async resume(){}
    async close(){}
  }
  const listener=new AudioWakeListener({
    getUserMedia:async()=>{micCalls++;return {getTracks:()=>[{stop:()=>stopped++}]};},
    MediaRecorder:Recorder,AudioContext:Context,transcribe:async()=> heard,
    canListen:()=>true,onWake:(command,profile)=>{wakes.push(command);profiles.push(profile);},onState:()=>{},
    onSpeechStart:()=>speechStarts++,onNoWake:()=>noWake++,
    onBargeIn:text=>{if(!bargeEnabled)return false;bargeIns.push(text);return true;},
    now:()=>now,schedule:fn=>{timers.set(++nextTimer,fn);return nextTimer;},unschedule:id=>timers.delete(id)
  });
  assert.equal(micCalls,0);
  listener.enable();
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(micCalls,1);
  const sample=timers.get(2);
  for(const t of [300,400,500]) {now=t;rms=.04;sample();}
  now=1500;rms=0;sample();
  await new Promise(resolve=>setImmediate(resolve));
  assert.deepEqual(wakes,['келесі сәт']);
  assert.deepEqual(profiles,['shyraq13']);
  assert.equal(speechStarts,1);
  assert.equal(noWake,0);
  assert.equal(stopped,1);
  heard='жай басқа сөз';
  now=2000;timers.get(1)();
  await new Promise(resolve=>setImmediate(resolve));
  const secondSample=timers.get(3);
  for(const t of [2300,2400,2500]) {now=t;rms=.04;secondSample();}
  now=3500;rms=0;secondSample();
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(speechStarts,2);
  assert.equal(noWake,1);
  assert.deepEqual(wakes,['келесі сәт']);
  bargeEnabled=true;heard='Қанша видео бар?';
  now=4000;timers.get(1)();
  await new Promise(resolve=>setImmediate(resolve));
  const thirdSample=timers.get(4);
  for(const t of [4300,4400,4500]) {now=t;rms=.04;thirdSample();}
  now=5500;rms=0;thirdSample();
  await new Promise(resolve=>setImmediate(resolve));
  assert.deepEqual(bargeIns,['Қанша видео бар?']);
  assert.equal(noWake,1);
  listener.disable();
});

test('default browser timers do not receive the controller as their receiver',()=>{
  const vm=require('node:vm'), fs=require('node:fs');
  const sandbox={module:{exports:{}},setInterval:function(){'use strict';assert.equal(this,undefined);return 1;},clearInterval:function(){'use strict';assert.equal(this,undefined);}};
  vm.runInNewContext(fs.readFileSync(require.resolve('../web/static/voice-access.js'),'utf8'),sandbox);
  const s=new sandbox.module.exports.WakeListener({Recognition:class {},canListen:()=>false,onWake:()=>{},onState:()=>{}});
  s.enable();s.disable();assert.equal(s.enabled,false);
});
