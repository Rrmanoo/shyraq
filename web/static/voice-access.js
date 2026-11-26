'use strict';
// Small, independently testable controller. Recognition is opt-in for this page session.
(function (root) {
  function wakeInvocation(text) {
    const match = String(text).normalize('NFKC').match(/(?:^|[^\p{L}\p{N}])(шырақ|шырак|ширак|shyraq|shyrak|сәуле|сауле|saule|säule|білге|билге|bilge)(?=$|[^\p{L}\p{N}])/iu);
    if (!match) return null;
    const name = match[1].toLowerCase();
    const profile = ['сәуле','сауле','saule','säule'].includes(name) ? 'saule20' : ['білге','билге','bilge'].includes(name) ? 'current' : 'shyraq13';
    const command = String(text).normalize('NFKC').slice(match.index + match[0].length).replace(/^[\s,.:;!?—-]+/u,'').trim();
    return {profile,command};
  }
  function wakeCommand(text) { return wakeInvocation(text)?.command ?? null; }
  function isPlaybackEcho(transcript,spokenText) {
    const normalize = value => String(value || '').toLocaleLowerCase('kk').replace(/[^\p{L}\p{N}]+/gu,' ').trim();
    const words = normalize(transcript).split(/\s+/);
    return words.length >= 2 && normalize(spokenText).includes(words.slice(0,2).join(' '));
  }
  class WakeListener {
    constructor({Recognition, canListen, onWake, onState, schedule = (fn, ms) => setInterval(fn, ms), unschedule = id => clearInterval(id)}) {
      Object.assign(this,{Recognition,canListen,onWake,onState,schedule,unschedule});
      this.enabled = false; this.current = null; this.timer = null; this.pending = null; this.state = ''; this.shortEnds = 0;
    }
    status(state, reason = '') { if (state !== this.state || reason) { this.state = state; this.onState(state,reason); } }
    enable() {
      if (this.enabled) return;
      if (!this.Recognition) { this.status('error','unsupported'); return; }
      this.enabled = true; this.shortEnds = 0;
      this.timer = this.schedule(() => this.sync(),600); this.sync();
    }
    disable(reason = '') {
      this.enabled = false; this.unschedule(this.timer); this.timer = null; this.suspend();
      this.status(reason ? 'error' : 'off',reason);
    }
    suspend() {
      const previous = this.current; this.current = null; this.pending = null;
      if (previous) { try { previous.abort(); } catch {} }
      if (this.enabled) this.status('paused');
    }
    sync() {
      if (!this.enabled) return;
      if (!this.canListen()) { this.suspend(); return; }
      if (this.current) return;
      const recognition = new this.Recognition(); this.current = recognition;
      recognition.lang = 'kk-KZ'; recognition.continuous = false; recognition.interimResults = false;
      let started = Date.now();
      recognition.onstart = () => { if (this.current === recognition) this.status('listening'); };
      recognition.onresult = event => {
        if (this.current !== recognition || !this.enabled || !this.canListen()) return;
        this.shortEnds = 0;
        for (let i = event.resultIndex; i < event.results.length; i++) {
          if (!event.results[i].isFinal) continue;
          const invocation = wakeInvocation(event.results[i][0].transcript);
          if (invocation !== null) {
            this.pending = invocation; this.status('paused');
            // Wait for onend before handing the microphone to MediaRecorder.
            try { recognition.abort(); } catch { this.disable('audio-capture'); }
            break;
          }
        }
      };
      recognition.onerror = event => {
        if (this.current !== recognition) return;
        if (!['aborted','no-speech'].includes(event.error)) this.disable(event.error);
      };
      recognition.onend = () => {
        if (this.current !== recognition) return;
        this.current = null;
        const invocation = this.pending; this.pending = null;
        if (invocation !== null && this.enabled && this.canListen()) { this.onWake(invocation.command,invocation.profile); return; }
        this.shortEnds = Date.now() - started < 1500 ? this.shortEnds + 1 : 0;
        if (this.shortEnds >= 5) { this.disable('network'); return; }
        if (this.enabled) this.status('paused');
      };
      this.status('starting');
      try { recognition.start(); } catch { this.disable('audio-capture'); }
    }
  }
  class SilenceDetector {
    constructor(start) { this.start = start; this.lastSpeech = start; this.speechSamples = 0; }
    sample(rms, now) {
      if (now - this.start < 400) return null; // Ignore the ready chime.
      if (rms > .018) { this.lastSpeech = now; this.speechSamples++; }
      if (this.speechSamples >= 3 && now - this.lastSpeech >= 1400) return 'send';
      if (this.speechSamples < 3 && now - this.start >= 8000) return 'empty';
      return null;
    }
  }
  class WakeSegmentDetector {
    constructor(start) { this.start = start; this.lastSpeech = start; this.speechSamples = 0; }
    sample(rms, now) {
      if (now - this.start < 200) return null;
      if (rms > .018) { this.lastSpeech = now; this.speechSamples++; }
      if (this.speechSamples >= 3 && now - this.lastSpeech >= 900) return 'send';
      if (now - this.start >= 10000) return this.speechSamples >= 3 ? 'send' : 'reset';
      return null;
    }
  }
  class AudioWakeListener {
    constructor({getUserMedia,MediaRecorder,AudioContext,transcribe,canListen,onWake,onState,onSpeechStart=()=>{},onNoWake=()=>{},onBargeIn=()=>false,isEcho=()=>false,
                 schedule = (fn, ms) => setInterval(fn, ms),unschedule = id => clearInterval(id),now = () => performance.now()}) {
      Object.assign(this,{getUserMedia,MediaRecorder,AudioContext,transcribe,canListen,onWake,onState,onSpeechStart,onNoWake,onBargeIn,isEcho,schedule,unschedule,now});
      this.enabled = false; this.current = null; this.controller = null; this.timer = null;
      this.busy = false; this.generation = 0; this.state = '';
    }
    status(state, reason = '') { if (state !== this.state || reason) { this.state = state; this.onState(state,reason); } }
    enable() {
      if (this.enabled) return;
      if (!this.getUserMedia || !this.MediaRecorder || !this.AudioContext) { this.status('error','unsupported'); return; }
      this.enabled = true; this.timer = this.schedule(() => this.sync(),600); this.sync();
    }
    disable(reason = '') {
      this.enabled = false; this.unschedule(this.timer); this.timer = null; this.suspend();
      this.status(reason ? 'error' : 'off',reason);
    }
    close(session) {
      this.unschedule(session.timer);
      if (session.recorder.state === 'recording') { try { session.recorder.stop(); } catch {} }
      session.stream.getTracks().forEach(track => track.stop());
      session.context.close().catch(() => {});
    }
    suspend() {
      this.generation++;
      this.controller?.abort(); this.controller = null;
      const session = this.current; this.current = null; this.busy = false;
      if (session) { session.recorder.onstop = null; this.close(session); }
      if (this.enabled) this.status('paused');
    }
    async sync() {
      if (!this.enabled) return;
      if (!this.canListen()) { if (this.current || this.busy) this.suspend(); return; }
      if (this.current || this.busy) return;
      const generation = this.generation; this.busy = true; this.status('starting');
      let stream, context;
      try {
        stream = await this.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true},video:false});
        if (!this.enabled || generation !== this.generation || !this.canListen()) { stream.getTracks().forEach(track => track.stop()); return; }
        context = new this.AudioContext();
        const analyser = context.createAnalyser(); analyser.fftSize = 2048;
        context.createMediaStreamSource(stream).connect(analyser);
        await context.resume();
        const type = ['audio/webm;codecs=opus','audio/mp4','audio/webm','audio/ogg;codecs=opus'].find(value => this.MediaRecorder.isTypeSupported(value));
        const recorder = new this.MediaRecorder(stream,type ? {mimeType:type} : undefined);
        const session = {stream,context,analyser,recorder,chunks:[],timer:null,detector:new WakeSegmentDetector(this.now()),speechNotified:false};
        recorder.ondataavailable = event => { if (event.data.size) session.chunks.push(event.data); };
        recorder.onerror = event => { if (this.current === session) this.disable(`recorder:${event.error?.name || 'unknown'}`); };
        this.current = session; this.busy = false;
        recorder.start(250);
        const samples = new Float32Array(analyser.fftSize);
        session.timer = this.schedule(() => {
          if (this.current !== session || context.state !== 'running') return;
          analyser.getFloatTimeDomainData(samples);
          let sum = 0; for (const value of samples) sum += value * value;
          const decision = session.detector.sample(Math.sqrt(sum / samples.length),this.now());
          if (!session.speechNotified && session.detector.speechSamples >= 3) {
            session.speechNotified = true;
            this.onSpeechStart();
          }
          if (decision) this.finish(session,decision === 'send');
        },100);
        this.status('listening');
      } catch (error) {
        stream?.getTracks().forEach(track => track.stop()); context?.close().catch(() => {});
        if (this.enabled && generation === this.generation) this.disable(error?.name === 'NotAllowedError' ? 'not-allowed' : error?.name === 'NotFoundError' ? 'no-device' : `audio-capture:${error?.name || 'unknown'}`);
      } finally { if (generation === this.generation && !this.current && !this.controller) this.busy = false; }
    }
    finish(session,send) {
      if (this.current !== session) return;
      this.current = null; this.busy = send; this.status('paused');
      session.recorder.onstop = async () => {
        if (!send || !this.enabled) { this.busy = false; return; }
        const generation = this.generation;
        const controller = this.controller = new AbortController();
        let recognized = false;
        try {
          const blob = new Blob(session.chunks,{type:session.recorder.mimeType || 'audio/webm'});
          if (blob.size < 500) return;
          const text = await this.transcribe(blob,controller.signal);
          if (generation !== this.generation || !this.enabled || !this.canListen()) return;
          if (!this.isEcho(text)) {
            const invocation = wakeInvocation(text);
            if (invocation !== null) { recognized = true; this.onWake(invocation.command,invocation.profile); }
            else if (text.trim()) recognized = this.onBargeIn(text.trim()) === true;
          }
        } catch { /* Ignore incidental speech and transient recognition failures. */ }
        finally {
          if (!recognized && generation === this.generation && this.enabled) this.onNoWake();
          if (this.controller === controller) this.controller = null;
          this.busy = false;
        }
      };
      this.close(session);
    }
  }
  const api = {wakeCommand,wakeInvocation,isPlaybackEcho,WakeListener,SilenceDetector,WakeSegmentDetector,AudioWakeListener};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.ShyraqVoice = api;
})(typeof window !== 'undefined' ? window : globalThis);
