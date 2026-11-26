'use strict';
// Шырақ: accessible controls, an audible introduction, and opt-in voice access.
document.addEventListener('DOMContentLoaded', () => {
  const $ = id => document.getElementById(id);
  const icons = {
    headphones:'M4 14v-3a8 8 0 0 1 16 0v3M4 13H3v7h4v-7H4m16 0h1v7h-4v-7h3',
    volume:'m11 5-5 4H3v6h3l5 4V5m4 3a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14',
    play:'m8 5 11 7-11 7V5Z', stop:'M6 6h12v12H6z',
    refresh:'M20 7v5h-5M4 17v-5h5M6 7a7 7 0 0 1 12-1l2 3M4 15l2 3a7 7 0 0 0 12-1',
    mic:'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0V5Zm-3 6v1a6 6 0 0 0 12 0v-1m-6 7v4m-4 0h8',
    right:'M4 12h16m-6-6 6 6-6 6',left:'M20 12H4m6-6-6 6 6 6',
    search:'M16 16l5 5M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14Z',
    eye:'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Zm10-3a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z',
    help:'M9 8a3 3 0 0 1 6 0c0 3-3 2-3 5m0 4v.1M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Z',
    wave:'M3 10v4m4-7v10m5-15v20m5-15v10m4-7v4',check:'m5 12 4 4L19 6',down:'m6 9 6 6 6-6',pause:'M8 5v14m8-14v14'
  };
  const icon = name => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[name] || icons.play}"/></svg>`;
  document.querySelectorAll('[data-icon]').forEach(el => { el.outerHTML = icon(el.dataset.icon); });
  const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const time = seconds => { const n = Math.max(0, Math.floor(Number(seconds) || 0)); return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, '0')}`; };
  const titles = {'Shynai_dostyq_10s_demo.mp4':'Шынайы достық · он секундтық демо','etik_kigen_miciq_2_480.mp4':'Етік киген мысық','Kazak Hanlığı Sezon 2 Bölüm 3_720p.mp4':'Қазақ хандығы · 2-маусым, 3-бөлім'};
  const titleFor = filename => titles[filename] || filename.replace(/\.(mp4|mkv|webm|mov)$/i,'').replace(/_\d+p/g,'').split('#')[0].replace(/_/g,' ').trim();
  const readStored = (key, fallback) => { try { return localStorage.getItem(`shyraq.${key}`) ?? localStorage.getItem(`saule.${key}`) ?? fallback; } catch { return fallback; } };
  const save = (key, value) => { try { localStorage.setItem(`shyraq.${key}`,value); } catch {} };
  let voiceProfile = ['current','shyraq13','saule20'].includes(readStored('voiceProfile','current')) ? readStored('voiceProfile','current') : 'current';
  const voiceName = () => voiceProfile === 'current' ? 'Білге' : voiceProfile === 'saule20' ? 'Сәуле' : 'Шырақ';
  const voiceAsset = (name, original) => voiceProfile === 'current' ? original : `/static/audio/voices/${voiceProfile}/${name}.wav${name === 'arrival' ? '?v=welcome2' : ''}`;
  const selectedSummaryAudio = () => voiceProfile === 'current' ? result?.tts_summary_url : result?.voice_summary_urls?.[voiceProfile];
  const video = $('mainVideo'), audio = $('narrationAudio');
  const feedbackAudio = new Audio('/static/audio/voice-processing.wav');
  let videos = [], cache = new Map(), active = null, result = null, sceneIndex = 0, expandedScene = null, loadVersion = 0, soundVersion = 0;
  let polling = null, pollBusy = false, analysisRunning = false, pendingVideo = null;
  let assistantController = null, assistantEpoch = 0, recordingSession = null, libraryReady = false;
  let lastStage = '', libraryVersion = 0, narrationTrigger = null;
  let wake = null, voicePhase = 'idle', narrationPending = false, welcomeStarted = false, userInteracted = false;
  let bargePaused = null, spokenText = '';
  let guided = null, classicResult = null, analysisVersions = [], versionPoll = null;
  const synthesis = window.speechSynthesis;
  const helpText = "Шырақ қосымшасына қош келдіңіз. Дауыспен басқару үшін микрофон батырмасын басып, қалауыңызды айтыңыз. Мысалы: қандай видеолар бар, мысық туралы видеоны аш, қорытындысын оқы, үшінші сәтті сипатта, келесі сәтке өт. Айтып болғанда сол батырманы қайта басыңыз. Escape пернесі жазуды, өңдеуді және дыбысты тоқтатады.";
  function announce(text, error = false) { $('appStatus').textContent = text; $('appStatus').classList.toggle('error', error); }
  function reply(text) { $('assistantReply').textContent = text; }
  function focusSection(id) { $(id).focus(); $(id).scrollIntoView({block:'start',behavior:'auto'}); }
  async function fetchJson(url, options) {
    const response = await fetch(url, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Сервермен байланыс үзілді. Қайта көріңіз.');
    return data;
  }
  function stopAudio(announceStop = false, preserveAssistant = false) {
    bargePaused = null;
    spokenText = '';
    guided?.stop();
    wake?.suspend();
    if (announceStop) { wake?.disable(); save('wakeEnabled','false'); }
    narrationPending = false;
    if (!preserveAssistant) cancelAssistant();
    soundVersion++;
    $('listeningDock').hidden = true;
    video.pause(); audio.pause(); feedbackAudio.pause(); feedbackAudio.currentTime = 0; synthesis?.cancel();
    if (announceStop) { announce('Дыбыс тоқтатылды.'); reply('Дыбыс тоқтатылды.'); }
  }
  function setResultControls(enabled) {
    ['listenSummary','describeCurrent','previousScene','nextScene'].forEach(id => { $(id).disabled = !enabled; });
    $('exportReport').hidden = $('exportJson').hidden = !enabled;
  }
  async function speak(text, label) {
    if (!text?.trim()) { reply('Бұл сәттің сипаттамасы әзірге жоқ.'); return; }
    if (!synthesis || !window.SpeechSynthesisUtterance) {
      announce('Браузерде дыбыстап оқу қолжетімсіз. Мәтінді экран оқу бағдарламасымен оқуға болады.', true); return;
    }
    const speechVersion = soundVersion;
    narrationPending = true;
    try {
      const form = new FormData(); form.append('text',text);
      const normalized = await fetchJson('/api/assistant/normalize',{method:'POST',body:form});
      if (speechVersion !== soundVersion) return;
      text = normalized.text;
    } catch { if (speechVersion === soundVersion) announce('Дыбыс қолжетімсіз. Мәтінді экран оқу бағдарламасымен оқуға болады.',true); return; }
    finally { if (speechVersion === soundVersion) narrationPending = false; }
    const utterance = new SpeechSynthesisUtterance(text);
    spokenText = text;
    utterance.lang = 'kk-KZ'; utterance.rate = Number($('playbackRate').value);
    const kkVoice = synthesis.getVoices().find(voice => voice.lang.toLowerCase().startsWith('kk'));
    if (kkVoice) utterance.voice = kkVoice;
    const version = soundVersion;
    reply(`${label}. Браузер дауысы қолданылады${kkVoice ? '.' : '; қазақша айтылуы құрылғыға байланысты.'}`);
    utterance.onerror = event => { if (version === soundVersion && !['interrupted','canceled'].includes(event.error)) announce('Дыбысты оқу мүмкін болмады. Мәтін осы бетте қолжетімді.', true); };
    utterance.onend = () => { if (version === soundVersion) { $('listeningDock').hidden = true; reply('Оқу аяқталды. Келесі сәтті таңдауға болады.'); } };
    $('listeningDock').hidden = false; $('dockLabel').textContent = label; $('dockPause').textContent = 'Кідірту';
    synthesis.speak(utterance);
    wake?.sync();
  }
  async function narrate(url, text, label, fromAssistant = false) {
    narrationTrigger = document.activeElement;
    stopAudio(false, fromAssistant); const version = soundVersion;
    spokenText = text || '';
    narrationPending = true;
    $('narrationLabel').textContent = label;
    reply(`${label}. Дыбыс дайындалуда…`);
    if (!url && !fromAssistant && text?.trim()) {
      try {
        const form = new FormData(); form.append('text',text); form.append('voice_profile',voiceProfile);
        const rendered = await fetchJson('/api/assistant/speech',{method:'POST',body:form});
        if (version !== soundVersion) return false;
        if (typeof rendered.speech_url === 'string' && /^\/api\/assistant\/audio\/[a-f0-9]{64}$/.test(rendered.speech_url)) url = rendered.speech_url;
      } catch { if (version !== soundVersion) return false; announce('Таңдалған дауыс қолжетімсіз. Браузер дауысы қолданылады.',true); }
    }
    $('narrationPanel').hidden = !url;
    if (!url) { narrationPending = false; speak(text,label); return false; }
    audio.src = url; audio.playbackRate = Number($('playbackRate').value);
    try { await audio.play(); if (version === soundVersion) reply(`${label}. Тыңдап болған соң келесі сәтке өтіңіз.`); return version === soundVersion && !audio.paused; }
    catch (error) { if (version === soundVersion) { if (error.name === 'NotAllowedError') { $('listeningDock').hidden = false; $('dockLabel').textContent = label; $('dockPause').textContent = 'Жалғастыру'; reply('Дыбысты бастау үшін Жалғастыру батырмасын басыңыз.'); } else { $('narrationPanel').hidden = true; speak(text,label); } } return false; }
    finally { if (version === soundVersion) { narrationPending = false; wake?.sync(); } }
  }
  audio.addEventListener('play', () => { video.pause(); synthesis?.cancel(); $('listeningDock').hidden = false; $('dockLabel').textContent = $('narrationLabel').textContent; $('dockPause').textContent = 'Кідірту'; });
  audio.addEventListener('pause', () => { $('dockPause').textContent = 'Жалғастыру'; });
  audio.addEventListener('ended', () => { $('listeningDock').hidden = true; reply('Тыңдау аяқталды. Келесі сәтті таңдауға болады.'); });
  audio.addEventListener('error', () => { if (audio.getAttribute('src')) announce('Аудио жүктелмеді. Тыңдау батырмасын қайта басыңыз немесе мәтінді оқыңыз.', true); });
  video.addEventListener('play', () => { wake?.suspend(); $('listeningDock').hidden = true; audio.pause(); synthesis?.cancel(); soundVersion++; $('playVideo').innerHTML = `${icon('pause')} Видеоны кідірту`; });
  video.addEventListener('pause', () => { $('playVideo').innerHTML = `${icon('play')} Видеоны ойнату`; });
  video.addEventListener('error', () => { $('videoError').hidden = false; });
  video.addEventListener('timeupdate', () => {
    if (video.paused) return;
    const index = (result?.timeline || []).findIndex(item => video.currentTime >= item.start_time && video.currentTime <= item.end_time);
    if (index >= 0) { sceneIndex = index; document.querySelectorAll('.scene').forEach(el => el.classList.toggle('current',Number(el.dataset.scene) === index)); }
  });
  video.addEventListener('loadeddata', () => { $('videoError').hidden = true; });
  async function playVideo(at, fromAssistant = false) {
    if (!active) return;
    stopAudio(false, fromAssistant);
    if (Number.isFinite(at)) video.currentTime = at;
    try { await video.play(); } catch { $('videoError').hidden = false; announce('Браузер видеоны ойната алмады. Дыбыстық сипаттаманы тыңдай аласыз.', true); }
  }
  $('playVideo').addEventListener('click', () => video.paused ? playVideo() : video.pause());
  $('stopAll').addEventListener('click', () => stopAudio(true));
  $('dockStop').addEventListener('click', () => { stopAudio(true); (narrationTrigger?.isConnected ? narrationTrigger : $('stopAll')).focus(); });
  $('dockPause').addEventListener('click', async () => {
    if (synthesis?.speaking) {
      if (synthesis.paused) { synthesis.resume(); $('dockPause').textContent = 'Кідірту'; }
      else { synthesis.pause(); $('dockPause').textContent = 'Жалғастыру'; }
    } else if (audio.paused) { try { await audio.play(); } catch { announce('Дыбысты жалғастыру мүмкін болмады.',true); } }
    else audio.pause();
  });
  document.addEventListener('keydown', event => { if (event.key === 'Escape') stopAudio(true); });
  function frameFor(item, data = result) {
    if (item.frame_url) return item.frame_url;
    const frames = data?.available_frames || [];
    if (!frames.length) return null;
    // FrameSampler encodes hundredths of a second in the historical *ms filenames.
    const midpoint = (Number(item.start_time) + Number(item.end_time)) / 2;
    return [...frames].sort((a,b) => Math.abs(Number(a.filename.match(/_(\d+)ms/)?.[1] || 0)/100-midpoint) - Math.abs(Number(b.filename.match(/_(\d+)ms/)?.[1] || 0)/100-midpoint))[0]?.url;
  }
  function sceneText(item) { return $('descriptionLength').value === 'long' ? (item.detailed_description || item.visual_description) : item.visual_description; }
  function sceneAudio(item) { const field = $('descriptionLength').value === 'long' && item.detailed_description ? 'detailed_description' : 'visual_description'; return voiceProfile === 'current' ? item.tts_urls?.[field] : item.voice_tts_urls?.[voiceProfile]?.[field]; }
  async function loadAnalysisVersions(filename, version, preserveWelcome = false) {
    try {
      const response = await fetchJson(`/api/versions?video=${encodeURIComponent(filename)}`);
      if (version !== loadVersion) return;
      analysisVersions = response.versions || [];
      $('analysisVersion').innerHTML = `<option value="classic">${classicResult?.metadata?.timeline_mode==='adaptive_10s'?'Он секундтық топтар':'Бұрынғы нұсқа'}</option>` + analysisVersions.map(v=>`<option value="${escape(v.id)}">${escape(v.label)}</option>`).join('');
      const preferred=analysisVersions.find(v=>v.mode==='adaptive');
      if(preferred){$('analysisVersion').value=preferred.id;applyAnalysisVersion(preserveWelcome);}
      if(!preferred && classicResult?.metadata?.timeline_mode==='adaptive_10s') $('versionNotice').textContent='Он секундтық топтар. Әр топта жеке кадрлар мен олардың сипаттамалары бар. Тек біріктірілген мәтін дыбысталады.';
      else if(!preferred)$('versionNotice').textContent = analysisVersions.length ? 'Нұсқаны тізімнен таңдаңыз.' : 'Бұрынғы нұсқа сақталған. Бұл видеоның жаңа бейімделген нұсқасы әзірге дайын емес. Автоматты гид бұрынғы сәттермен жұмыс істейді.';
    } catch { if(version===loadVersion)$('versionNotice').textContent='Бұрынғы нұсқа қолжетімді. Жаңа нұсқалар жүктелмеді.'; }
  }
  async function pollVersionJob(){
    try{
      const job=await fetchJson('/api/versions/job');$('versionJob').textContent=job.message;$('buildVersion').disabled=job.running;
      if(job.running){versionPoll=setTimeout(pollVersionJob,2500);return;}
      versionPoll=null;
      if(job.version_id && job.video===active){await loadAnalysisVersions(active,loadVersion);$('analysisVersion').value=job.version_id;$('analysisVersion').dispatchEvent(new Event('change'));$('versionJob').textContent='Жаңа нұсқа дайын. Бұрынғы нұсқа сақталған.';}
    }catch(error){$('versionJob').textContent=error.message;$('buildVersion').disabled=false;versionPoll=null;}
  }
  $('buildVersion').addEventListener('click',async()=>{
    if(!active)return;$('buildVersion').disabled=true;
    try{await fetchJson('/api/versions/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({video:active,mode:$('frameMode').value,interval:Number($('frameInterval').value),width:Number($('frameWidth').value)})});if(versionPoll)clearTimeout(versionPoll);pollVersionJob();}
    catch(error){$('versionJob').textContent=error.message;$('buildVersion').disabled=false;}
  });
  function applyAnalysisVersion(preserveWelcome = false) {
    // Automatic initial selection must not cut off the spoken welcome.
    if (!preserveWelcome) stopAudio();
    const selected=analysisVersions.find(v=>v.id===$('analysisVersion').value);
    result=selected ? {...classicResult,timeline:selected.timeline} : classicResult;
    if(selected){$('frameMode').value=selected.mode;$('frameInterval').value=selected.interval||2;$('frameWidth').value=String(selected.width||720);}
    $('descriptionLength').options[1].disabled=!result?.timeline?.some(e=>e.detailed_description);
    if($('descriptionLength').options[1].disabled)$('descriptionLength').value='short';
    $('exportJson').href=selected?selected.json_url:`/api/export/json?video=${encodeURIComponent(active)}`;
    $('exportReport').hidden=Boolean(selected);
    sceneIndex=0;expandedScene=null;$('sceneSearch').value='';
    $('guideReport').replaceChildren();
    $('versionNotice').textContent=selected ? `Жаңа нұсқа: ${time(selected.coverage_end)} аралығына дейін. Бұрынғы нұсқа тізімде сақталған.` : 'Бұрынғы нұсқа көрсетілуде.';
    $('videoMeta').textContent=`${time(classicResult?.metadata?.duration_seconds)} · ${result?.timeline?.length||0} сәт · ${selected?'Жаңа нұсқа':'Бұрынғы нұсқа'}`;
    renderScenes();
  }
  $('analysisVersion').addEventListener('change',()=>applyAnalysisVersion());
  $('frameMode').addEventListener('change',()=>{const found=analysisVersions.find(v=>v.mode===$('frameMode').value);if(found){$('analysisVersion').value=found.id;$('analysisVersion').dispatchEvent(new Event('change'));}else{$('versionNotice').textContent='Бұл баптаулармен жаңа нұсқа жасау батырмасын басыңыз. Қазір көрсетілген нұсқа әзірге өзгерген жоқ.';}});
  $('descriptionLength').addEventListener('change',()=>{stopAudio();renderScenes();});
  $('watchMode').addEventListener('change',()=>{stopAudio();$('guideControls').hidden=$('watchMode').value!=='automatic';});
  guided = new window.GuidedWatch(video,$('guideAudio'),{
    onState:({phase,index,message})=>{
      const labels={idle:message==='Finished'?'Көру аяқталды.':'Гид тоқтатылды.',video:'Видео ойналуда.',narration:'Видео кідірді. Сипаттама оқылуда.',paused:'Гид кідіртілді.'};
      $('guideStatus').textContent=labels[phase]+(phase!=='idle'?` ${index+1}-сәт.`:'');
      if(message.includes('unavailable')||message.includes('blocked'))$('guideStatus').textContent='Дыбысты ойнату мүмкін болмады. Гид тоқтатылды. Қайта бастаңыз.';
      $('guidePause').disabled=$('guideStop').disabled=phase==='idle';$('guidePause').textContent=phase==='paused'?'Жалғастыру':'Кідірту';
    },
    onScene:index=>{wake?.suspend();sceneIndex=index;expandedScene=index;renderScenes();},
    onNarration:(index,g)=>{spokenText=g.description || '';const li=document.createElement('li');li.textContent=`${index+1}-сәт: ${g.description}`;$('guideReport').append(li);}
  });
  $('guideStart').addEventListener('click',async()=>{
    stopAudio();const version=soundVersion, selectedVoice=voiceProfile, events=result?.timeline||[];
    if(!events.length){announce('Алдымен сипаттамасы бар видео таңдаңыз.',true);return;}
    const classic=$('analysisVersion').value==='classic';
    const groups=events.map((e,i)=>({capture_time:result?.metadata?.timeline_mode==='adaptive_10s'?e.end_time:Number.isFinite(e.frame_time)?e.frame_time:(classic?Number(frameFor(e)?.match(/_(\d+)ms/)?.[1]||0)/100:e.start_time),start:result?.metadata?.timeline_mode==='adaptive_10s'?e.start_time:classic?(i?events[i-1].end_time:0):e.start_time,end:classic&&i===events.length-1?Math.max(e.end_time,result.metadata?.duration_seconds||0):e.end_time,narration_audio:sceneAudio(e),description:sceneText(e)}));
    if(groups.some(g=>!g.narration_audio)){
      $('guideStart').disabled=true;
      try{
        for(let i=0;i<groups.length;i++){
          if(version!==soundVersion)return;
          const group=groups[i];if(group.narration_audio)continue;
          $('guideStatus').textContent=`${voiceName()} дауысы дайындалуда: ${i+1}/${groups.length} сәт.`;
          const form=new FormData();form.append('text',group.description);form.append('voice_profile',selectedVoice);
          const rendered=await fetchJson('/api/assistant/speech',{method:'POST',body:form});
          if(version!==soundVersion)return;
          if(!/^\/api\/assistant\/audio\/[a-f0-9]{64}$/.test(rendered.speech_url||''))throw new Error('Дыбыс сілтемесі жарамсыз.');
          group.narration_audio=rendered.speech_url;
        }
      }catch(error){$('guideStatus').textContent=error.message;announce('Таңдалған дауысқа сипаттаманы дайындау мүмкін болмады.',true);return;}
      finally{$('guideStart').disabled=false;}
    }
    if(version!==soundVersion)return;
    if(groups.some(g=>!g.narration_audio)){announce('Осы нұсқаның таңдалған сипаттамаларына дыбыс әзірге дайын емес. Қысқа сипаттаманы таңдаңыз.',true);return;}
    $('guideAudio').playbackRate=Number($('playbackRate').value);$('guideReport').replaceChildren();guided.start(groups);
  });
  $('guidePause').addEventListener('click',()=>guided.phase==='paused'?guided.resume():guided.pause());
  $('guideStop').addEventListener('click',()=>guided.stop());
  function renderLibrary() {
    $('libraryCount').textContent = videos.length;
    $('videoLibrary').setAttribute('aria-busy','false');
    $('videoLibrary').innerHTML = videos.length ? videos.map((entry, index) => {
      const data = cache.get(entry.filename), frame = data?.available_frames?.[Math.min(2, (data?.available_frames?.length || 1)-1)]?.url;
      const selected = entry.filename === active;
      return `<button class="library-card" data-video="${index}" aria-pressed="${selected}" aria-label="${escape(titleFor(entry.filename))}, ${entry.has_analysis ? 'сипаттамасы бар' : 'талдау қажет'}"><div class="library-image">${frame ? `<img src="${escape(frame)}" alt="" loading="lazy">` : ''}${selected ? '<span class="selected-label">✓ ТАҢДАЛҒАН</span>' : ''}<span class="duration">${data?.metadata?.duration_seconds ? time(data.metadata.duration_seconds) : `${entry.size_mb} MB`}</span></div><div class="library-copy"><strong>${escape(titleFor(entry.filename))}</strong><small>${icon(entry.has_analysis ? 'headphones' : 'play')} ${entry.has_analysis ? 'Сипаттамасы бар' : 'Талдауға дайын'}</small></div></button>`;
    }).join('') : '<p class="empty">Әзірге видео жоқ. «Видео қосу» батырмасымен бірінші видеоңызды жүктеңіз.</p>';
  }
  $('videoLibrary').addEventListener('click', event => {
    const card = event.target.closest('[data-video]');
    if (card) selectVideo(videos[Number(card.dataset.video)].filename, true);
  });
  async function loadLibrary(target = null, force = false) {
    const version = ++libraryVersion;
    try {
      const status = await fetchJson('/api/status');
      if (version !== libraryVersion) return;
      videos = status.available_videos || [];
      if (force) cache.clear();
      const details = await Promise.all(videos.map(async entry => {
        try { return [entry.filename, cache.get(entry.filename) || await fetchJson(`/api/results?video=${encodeURIComponent(entry.filename)}`)]; }
        catch { return [entry.filename, null]; }
      }));
      if (version !== libraryVersion) return;
      details.forEach(([name,data]) => { if (data) cache.set(name,data); });
      const preferred = target || active || readStored('video',status.current_video);
      const chosen = videos.some(entry => entry.filename === preferred) ? preferred : videos[0]?.filename;
      renderLibrary();
      if (chosen) await selectVideo(chosen, false);
      else { $('playVideo').disabled = true; setResultControls(false); announce('Бастау үшін видео қосыңыз.'); }
      libraryReady = true;
      if (!assistantController && !recordingSession) setVoiceState('idle');
      if (status.is_running) startPolling();
    } catch (error) { $('videoLibrary').setAttribute('aria-busy','false'); announce(error.message,true); $('videoLibrary').innerHTML = '<p class="empty">Жинақ жүктелмеді. «Жаңарту» батырмасын басып көріңіз.</p>'; }
  }
  async function selectVideo(filename, moveFocus = false, fromAssistant = false) {
    guided?.stop();
    const version = ++loadVersion;
    // Initial catalog loading must not interrupt a welcome started with Enter.
    if (libraryReady || moveFocus || fromAssistant) stopAudio(false, fromAssistant);
    active = filename; result = null; sceneIndex = 0; expandedScene = null;
    save('video',filename); setResultControls(false); $('sceneSearch').value = '';
    $('narrationPanel').hidden = true; $('downloadSummary').hidden = true;
    $('summaryText').textContent = 'Сипаттама жүктелуде…'; $('sceneList').innerHTML = ''; $('sceneCount').textContent = '0';
    $('videoTitle').textContent = titleFor(filename); $('videoMeta').textContent = 'Жүктелуде…';
    $('analysisBadge').textContent = 'Жүктелуде'; $('videoError').hidden = true;
    const videoUrl = `/api/video?filename=${encodeURIComponent(filename)}`;
    if (video.getAttribute('src') !== videoUrl) { video.src = videoUrl; video.removeAttribute('poster'); video.load(); }
    video.setAttribute('aria-label', titleFor(filename)); $('playVideo').disabled = false;
    $('exportReport').href = `/api/export/report?video=${encodeURIComponent(filename)}`;
    $('exportJson').href = `/api/export/json?video=${encodeURIComponent(filename)}`;
    renderLibrary();
    if (moveFocus) focusSection('watch');
    try {
      const data = cache.get(filename) || await fetchJson(`/api/results?video=${encodeURIComponent(filename)}`);
      if (version !== loadVersion) return;
      result = data; classicResult = data; updateVoiceNotice(); $('descriptionLength').value='short';$('descriptionLength').options[1].disabled=true; cache.set(filename,data);
      analysisVersions = []; $('analysisVersion').innerHTML = '<option value="classic">Бұрынғы нұсқа</option>';
      loadAnalysisVersions(filename, version, !libraryReady);
      const events = data.timeline || [], seconds = data.metadata?.duration_seconds;
      $('videoMeta').textContent = `${seconds ? time(seconds) + ' · ' : ''}${events.length} ${data.metadata?.timeline_mode==='adaptive_10s'?'топ · 10 секунд':'сәт'} · Қазақша сипаттама`;
      $('analysisBadge').textContent = data.has_results ? '✓ Сипаттамасы дайын' : 'Сипаттама қажет';
      const poster = data.available_frames?.[Math.min(2, data.available_frames.length-1)]?.url;
      if (poster) video.poster = poster;
      $('summaryText').textContent = data.overall_summary || 'Бұл видеоға әлі сипаттама жасалмаған.';
      if (selectedSummaryAudio()) { $('downloadSummary').href = selectedSummaryAudio(); $('downloadSummary').hidden = false; }
      setResultControls(Boolean(data.has_results));
      $('listenSummary').disabled = !data.has_results || !data.overall_summary;
      $('describeCurrent').disabled = !events.length;
      $('previousScene').disabled = !events.length; $('nextScene').disabled = !events.length;
      renderScenes();
      if (!data.has_results) {
        const button = document.createElement('button'); button.className = 'button primary'; button.textContent = 'Осы видеоға сипаттама жасау'; button.disabled = analysisRunning;
        button.addEventListener('click', () => runAnalysis(null,filename)); $('sceneList').appendChild(button);
      }
      announce(`${titleFor(filename)} таңдалды. ${data.has_results ? 'Қорытындыны немесе оқиға сәттерін тыңдаңыз.' : 'Сипаттама жасауға болады.'}`);
    } catch (error) { if (version === loadVersion) { $('summaryText').textContent = 'Сипаттама жүктелмеді. Жинақты жаңартып көріңіз.'; $('analysisBadge').textContent = 'Жүктеу қатесі'; announce(error.message,true); } }
  }
  function adaptiveFrameDetails(item) {
    if (!item.adaptive_frames?.length) return '';
    return `<div class="adaptive-frame-details"><h4>Осы он секундтағы бейімделген кадрлар · ${item.adaptive_frames.length}</h4><ul class="adaptive-frame-gallery">${item.adaptive_frames.map((frame,index)=>`<li><figure><img src="${escape(frame.image_url || '')}" alt="${escape(frame.description || 'Бейімделген кадр')}" loading="lazy"><figcaption><strong>${index+1}-кадр · ${time(frame.timestamp)}</strong><p>${escape(frame.description || '')}</p></figcaption></figure></li>`).join('')}</ul></div>`;
  }
  function renderScenes() {
    const all = result?.timeline || [], query = $('sceneSearch').value.trim().toLocaleLowerCase();
    const entries = all.map((item,index) => ({item,index})).filter(({item}) => !query || `${item.visual_description || ''} ${item.spoken_text || ''}`.toLocaleLowerCase().includes(query));
    $('sceneCount').textContent = all.length;
    $('searchStatus').textContent = query ? `${entries.length} сәт табылды.` : 'Әр сәтті ашып, сипаттамасын тыңдаңыз.';
    $('sceneList').innerHTML = entries.map(({item,index}) => {
      const frame = frameFor(item);
      return `<details class="scene ${index === sceneIndex ? 'current' : ''}" data-scene="${index}" ${index === expandedScene ? 'open' : ''}><summary><span class="scene-number" aria-hidden="true">${String(index+1).padStart(2,'0')}</span><span class="scene-caption"><strong>${index+1}-сәт · ${time(item.start_time)}–${time(item.end_time)}</strong><small>${escape((item.spoken_text || 'Көрініс сипаттамасы').slice(0,75))}${(item.spoken_text?.length || 0)>75 ? '…' : ''}</small></span>${icon('down')}</summary><div class="scene-body"><div class="scene-actions"><button class="button primary" data-action="describe" data-index="${index}" aria-label="${index+1}-сәттің сипаттамасын тыңдау">${icon('headphones')} Сипаттаманы тыңдау</button><button class="button outline" data-action="seek" data-index="${index}" aria-label="Видеоны ${time(item.start_time)} уақытынан ойнату">${icon('play')} Видеода ашу</button></div>${adaptiveFrameDetails(item)}<h4>${item.adaptive_frames?.length ? 'Он секундтың біріктірілген сипаттамасы · осы мәтін дыбысталады' : 'Көрініс сипаттамасы'}</h4><p>${escape(sceneText(item) || 'Бұл сәттің көрініс сипаттамасы жоқ.')}</p>${item.detailed_description && $('descriptionLength').value === 'short' ? `<details><summary>Толық сипаттама</summary><p>${escape(item.detailed_description)}</p></details>` : ''}${frame && !item.adaptive_frames?.length ? `<img class="scene-thumb" src="${escape(frame)}" alt="${index+1}-сәттен алынған кадр. Сипаттамасы жоғарыда берілген." loading="lazy">` : ''}${item.spoken_text ? `<h4>Видеодағы сөздер</h4><p class="scene-transcript">${escape(item.spoken_text)}</p><button class="button outline" data-action="speech" data-index="${index}" aria-label="${index+1}-сәттегі түпнұсқа дыбысты тыңдау">${icon('volume')} Түпнұсқа дыбысты тыңдау</button>` : ''}</div></details>`;
    }).join('') || '<p class="empty">Сәйкес сәт табылмады.</p>';
  }
  $('sceneSearch').addEventListener('input',renderScenes);
  $('sceneList').addEventListener('toggle',event=>{const node=event.target;if(!node.matches('details.scene'))return;if(node.open)expandedScene=Number(node.dataset.scene);else if(expandedScene===Number(node.dataset.scene))expandedScene=null;},true);
  $('sceneList').addEventListener('click', event => {
    const button = event.target.closest('[data-action]');
    if (!button) return;
    const index = Number(button.dataset.index), item = result?.timeline?.[index]; if (!item) return;
    sceneIndex = index;
    if (button.dataset.action === 'seek') playVideo(Number(item.start_time));
    else if (button.dataset.action === 'speech') playOriginalClip(item,index);
    else narrate(sceneAudio(item),sceneText(item),`${index+1}-сәт. Көрініс сипаттамасы`);
  });
  async function playOriginalClip(item,index) {
    narrationTrigger = document.activeElement;
    stopAudio(); const version = soundVersion;
    if (!item.spoken_audio_url) { announce('Бұл аралықтың түпнұсқа аудиосы қолжетімсіз.',true); return; }
    const label = `${index+1}-сәт · Видеодағы түпнұсқа дыбыс`;
    $('narrationPanel').hidden = false; $('narrationLabel').textContent = label;
    audio.src = item.spoken_audio_url; audio.playbackRate = Number($('playbackRate').value);
    narrationPending = true; reply('Түпнұсқа аудио дайындалуда…');
    try { await audio.play(); if (version === soundVersion) reply('Видеодан қиылған түпнұсқа дыбысты тыңдап жатырсыз.'); }
    catch (error) {
      if (version !== soundVersion) return;
      if (error.name === 'NotAllowedError') { $('listeningDock').hidden=false; $('dockLabel').textContent=label; $('dockPause').textContent='Жалғастыру'; }
      else announce('Түпнұсқа дыбысты ашу мүмкін болмады. «Видеода ашу» батырмасын пайдаланыңыз.',true);
    } finally { if (version === soundVersion) narrationPending=false; }
  }
  function listenSummary() { if (!result?.has_results) { reply('Алдымен сипаттамасы бар видео таңдаңыз.'); return; } narrate(selectedSummaryAudio(),result.overall_summary,'Қысқаша мазмұн'); }
  function goScene(index, listen = true) {
    guided?.stop();
    const events = result?.timeline || []; if (!events.length) { reply('Бұл видеода сәттер әзірге жоқ.'); return; }
    if (index < 0 || index >= events.length) { reply(index < 0 ? 'Бұл бірінші сәт.' : 'Бұл соңғы сәт.'); return; }
    sceneIndex = index; expandedScene = index; video.currentTime = Number(events[index].start_time) || 0; $('sceneSearch').value = ''; renderScenes();
    const summary = $('sceneList').querySelector(`[data-scene="${index}"] > summary`); summary?.focus(); summary?.scrollIntoView({block:'nearest'});
    if (listen) { const item = events[index]; narrate(sceneAudio(item),sceneText(item),`${index+1}-сәттің сипаттамасы`); }
  }
  function describeCurrent() {
    const events = result?.timeline || []; if (!events.length) { reply('Алдымен сипаттамасы бар видео таңдаңыз.'); return; }
    const now = video.currentTime;
    let index = events.findIndex(item => now >= item.start_time && now <= item.end_time);
    if (index < 0) index = events.reduce((best,item,i) => Math.abs(item.start_time-now) < Math.abs(events[best].start_time-now) ? i : best,0);
    goScene(index);
  }
  $('listenSummary').addEventListener('click',listenSummary);
  $('describeCurrent').addEventListener('click',describeCurrent);
  $('previousScene').addEventListener('click',() => goScene(sceneIndex-1));
  $('nextScene').addEventListener('click',() => goScene(sceneIndex+1));
  $('refreshLibrary').addEventListener('click',() => loadLibrary(active,true));
  function guide() { narrate(voiceAsset('guide','/static/audio/shyraq-guide.wav?v=shyraq1'),helpText,'Нұсқаулық'); }
  $('welcomeListen').addEventListener('click',guide); $('helpListen').addEventListener('click',() => { $('helpDialog').close(); guide(); });
  // Dialogs use the browser's focus trap and return focus to the opening control.
  function openDialog(id, fromAssistant = false) { stopAudio(false, fromAssistant); $(id).showModal(); }
  $('uploadOpen').addEventListener('click',() => openDialog('uploadDialog'));
  $('settingsOpen').addEventListener('click',() => openDialog('settingsDialog'));
  ['helpOpen','footerHelp'].forEach(id => $(id).addEventListener('click',() => openDialog('helpDialog')));
  document.querySelectorAll('[data-close]').forEach(button => button.addEventListener('click',() => $(button.dataset.close).close()));
  function updateVoiceNotice() {
    const available = Boolean(result?.voice_summary_urls?.[voiceProfile]);
    const scenes = classicResult?.timeline || [];
    const ready = scenes.filter(item => item.voice_tts_urls?.[voiceProfile]?.visual_description).length;
    $('voiceProfileNotice').textContent = voiceProfile === 'current' ? 'Білге дауысы барлық видеода қолжетімді.' : available ? `${voiceName()} дауысы: қорытынды және ${ready}/${scenes.length} көрініс алдын ала дайын. Қалғаны сұралғанда жасалады.` : `${voiceName()} дауысы бұл видеода сұралғанда жасалады. Білге дауысы араластырылмайды.`;
  }
  function preferences() {
    document.body.dataset.size = $('textSize').value;
    document.body.classList.toggle('high-contrast',$('highContrast').checked);
    video.playbackRate = audio.playbackRate = Number($('playbackRate').value);
    ['textSize','playbackRate'].forEach(id => save(id,$(id).value)); save('highContrast',String($('highContrast').checked));
  }
  ['textSize','playbackRate'].forEach(id => { const value = readStored(id,$(id).value); if ([...$(id).options].some(option => option.value === value)) $(id).value = value; $(id).addEventListener('change',preferences); });
  $('highContrast').checked = readStored('highContrast','false') === 'true'; $('highContrast').addEventListener('change',preferences); preferences();
  for (const id of ['voiceProfile','welcomeVoiceProfile']) $(id).value = voiceProfile;
  feedbackAudio.src = voiceAsset('voice-processing','/static/audio/voice-processing.wav');
  async function refreshVoiceLinks() {
    if (!active || !classicResult) return;
    const filename = active, version = loadVersion;
    try {
      const updated = await fetchJson(`/api/results?video=${encodeURIComponent(filename)}`);
      if (filename !== active || version !== loadVersion) return;
      cache.set(filename,updated); classicResult = updated;
      result = $('analysisVersion').value === 'classic' ? updated : {...updated,timeline:result?.timeline || []};
      const summaryUrl = selectedSummaryAudio();
      $('downloadSummary').hidden = !summaryUrl; if (summaryUrl) $('downloadSummary').href = summaryUrl;
      updateVoiceNotice(); renderScenes();
    } catch { announce('Дауыс сілтемелерін жаңарту мүмкін болмады. Бетті қайта жүктеңіз.',true); }
  }
  function chooseVoice(value) {
    if (!['current','shyraq13','saule20'].includes(value)) return;
    stopAudio(); voiceProfile = value; save('voiceProfile',voiceProfile);
    for (const id of ['voiceProfile','welcomeVoiceProfile']) $(id).value = value;
    feedbackAudio.src = voiceAsset('voice-processing','/static/audio/voice-processing.wav');
    const summaryUrl = selectedSummaryAudio();
    $('downloadSummary').hidden = !summaryUrl; if (summaryUrl) $('downloadSummary').href = summaryUrl;
    updateVoiceNotice();
    updateWakeLabels();
    refreshVoiceLinks();
  }
  for (const id of ['voiceProfile','welcomeVoiceProfile']) $(id).addEventListener('change', event => chooseVoice(event.target.value));
  const processingLabels = ['Файлды жүктеу','Аудионы бөліп алу','Сөзді тану · ASR','Кадрларды таңдау','Көріністерді сипаттау','Қысқаша мазмұн','Шырақ дауысын жасау'];
  let processingClock = null, processingStarted = null, processingObserved = false, processingPhase = -1;
  function beginProcessing(filename, uploading = false) {
    $('analysisProgress').hidden = false; $('analysisProgress').setAttribute('aria-busy','true');
    $('processingTitle').textContent = 'Видео дайындалуда'; $('processingFile').textContent = filename || 'Видео';
    $('processingError').textContent = ''; $('processingSpinner').hidden = false;
    const saved = sessionStorage.getItem('shyraq-processing-start');
    processingObserved = !saved; processingStarted = Number(saved) || Date.now();
    if (!processingClock) processingClock = setInterval(() => {
      const seconds = Math.max(0,Math.floor((Date.now()-processingStarted)/1000));
      $('processingElapsed').textContent = `${processingObserved ? 'Бақылау уақыты' : 'Өткен уақыт'}: ${Math.floor(seconds/60)} мин ${seconds%60} с`;
    },1000);
    if (uploading) renderProcessing({is_running:true,progress:0,stage:'Файл серверге жүктелуде…'},0);
  }
  function processingStep(state) {
    const stage = state.stage || '', percent = Number(state.progress) || 0;
    if (!state.is_running && !state.error) return 7;
    if (/дыбыстық|дыбыстар|дауысы|дыбыстық нұсқалар/i.test(stage) || percent>=70) return 6;
    if (/мазмұн|оқиғалар тізбегі|біріктірілуде/i.test(stage) || percent>=67) return 5;
    if (/сипатталуда/i.test(stage) || percent>=45) return 4;
    if (/кадр/i.test(stage)) return 3;
    if (/сөз|таныл|мәтінге|ASR/i.test(stage)) return 2;
    return 1;
  }
  function renderProcessing(state, phase = processingStep(state)) {
    if ($('analysisProgress').hidden) beginProcessing((state.video_path || '').split('/').pop());
    if (state.video_path) { pendingVideo = state.video_path.split('/').pop(); $('processingFile').textContent = pendingVideo; }
    const percent = Math.max(0,Math.min(100,Number(state.progress)||0));
    $('processingBar').value = percent;
    $('processingPercent').textContent = phase===0 ? `Файл жүктелді: ${Math.round(percent)}%` : `Жалпы барысы: шамамен ${Math.round(percent)}%`;
    $('processingDetail').textContent = state.stage || '';
    if (phase !== processingPhase || state.error) {
      processingPhase = phase;
      $('processingStage').textContent = state.error ? 'Өңдеу қатесі' : phase===7 ? 'Дайын! Сипаттаманы тыңдауға болады.' : `Қазір: ${processingLabels[phase]}`;
    }
    $('processingSteps').replaceChildren(...processingLabels.map((label,index) => {
      const item=document.createElement('li'), icon=document.createElement('span'), text=document.createElement('span');
      item.dataset.state=index<phase?'done':index===phase?'active':'pending';
      if(index===phase)item.setAttribute('aria-current','step');
      icon.className='processing-step-icon';icon.setAttribute('aria-hidden','true');icon.textContent=index<phase?'✓':index+1;
      text.textContent=label+(index<phase?' — дайын':index===phase?' — орындалуда':' — күтілуде');
      item.append(icon,text);return item;
    }));
    if (!state.is_running) {
      clearInterval(processingClock); processingClock=null; sessionStorage.removeItem('shyraq-processing-start');
      $('processingSpinner').hidden=true;$('analysisProgress').setAttribute('aria-busy','false');
      $('processingTitle').textContent=state.error?'Өңдеу аяқталмады':'Видео дайын';
      $('processingError').textContent=state.error || '';
      if(state.tts_warning)$('processingDetail').textContent='Талдау дайын. Кейбір дыбыстар жасалмады; мәтінді оқуға болады.';
    }
  }
  function uploadAnalysis(form) {
    return new Promise((resolve,reject) => {
      const request=new XMLHttpRequest();request.open('POST','/api/analyze');request.responseType='json';
      request.upload.onprogress=event=>{
        if(event.lengthComputable)renderProcessing({is_running:true,progress:100*event.loaded/event.total,stage:event.loaded===event.total?'Файл жіберілді. Сервердің қабылдауы күтілуде…':'Файл серверге жүктелуде…'},0);
      };
      request.onload=()=>request.status>=200&&request.status<300?resolve(request.response):reject(new Error(request.response?.detail || 'Видеоны жүктеу мүмкін болмады.'));
      request.onerror=()=>reject(new Error('Сервермен байланыс үзілді. Файлды қайта жүктеп көріңіз.'));
      request.send(form);
    });
  }
  async function runAnalysis(file, filename = null) {
    if (analysisRunning) { announce('Бір видео қазір өңделіп жатыр. Аяқталғанын күтіңіз.'); return; }
    const form = new FormData(); if (file) form.append('file',file); else form.append('filename',filename);
    form.append('strategy','adaptive'); form.append('interval','2.5');
    $('uploadError').textContent = ''; $('startAnalysis').disabled = true; analysisRunning = true;
    sessionStorage.setItem('shyraq-processing-start',String(Date.now()));
    beginProcessing(file?.name || filename,true); $('uploadDialog').close(); focusSection('analysisProgress');
    try {
      const started = await uploadAnalysis(form); pendingVideo = started.video;
      renderProcessing({is_running:true,progress:10,stage:'Аудио өңдеуге дайындалуда…',video_path:started.video});
      $('uploadDialog').close(); $('videoUpload').value = ''; announce('Видео қабылданды. Сипаттамасы мен дыбысы дайындалуда…'); startPolling();
    } catch (error) { analysisRunning = false; $('startAnalysis').disabled = false; $('uploadError').textContent = error.message; renderProcessing({is_running:false,progress:0,error:error.message,stage:'Файл жүктелмеді'},0); announce(error.message,true); }
  }
  $('uploadForm').addEventListener('submit',event => { event.preventDefault(); const file = $('videoUpload').files[0]; if (file) runAnalysis(file); });
  function startPolling() {
    if (polling) return;
    analysisRunning = true; $('startAnalysis').disabled = true;
    async function poll() {
      if (pollBusy) return; pollBusy = true;
      try {
        const progress = await fetchJson('/api/progress');
        renderProcessing(progress);
        if (progress.is_running) { if (processingLabels[processingStep(progress)] !== lastStage) { announce(`Видео өңделуде. ${processingLabels[processingStep(progress)]}. Барысы төмендегі панельде көрсетілген.`); lastStage = processingLabels[processingStep(progress)]; } }
        else {
          clearInterval(polling); polling = null; analysisRunning = false; $('startAnalysis').disabled = false;
          if (progress.error) announce(`Сипаттама жасалмады: ${progress.error}`,true);
          else { await loadLibrary(pendingVideo || active,true); announce(progress.tts_warning ? 'Сипаттама дайын. Кейбір дыбыстар жасалмады; мәтінді оқуға болады.' : 'Видеоның сипаттамасы дайын. Тыңдауды бастауға болады.'); }
          pendingVideo = null;
        }
      } catch (error) { $('processingDetail').textContent='Байланыс уақытша үзілді. Өңдеу күйі қайта тексеріледі…'; announce(`Өңдеу күйін тексеру мүмкін болмады. Қайта тексеріледі. ${error.message}`,true); }
      finally { pollBusy = false; }
    }
    polling = setInterval(poll,2500); poll();
  }
  const actions = {
    summary:listenSummary,current:describeCurrent,next:() => goScene(sceneIndex+1),previous:() => goScene(sceneIndex-1),
    stop:() => stopAudio(true),play:() => playVideo(),library:() => { stopAudio(); focusSection('library'); reply('Менің видеоларым бөлімі ашылды.'); },
    help:guide,upload:() => openDialog('uploadDialog')
  };
  document.querySelectorAll('[data-command]').forEach(button => button.addEventListener('click',() => actions[button.dataset.command]()));
  // Audio is sent to our backend: Til-ASR -> constrained Qwen action -> Til-TTS.
  function setVoiceState(state) {
    voicePhase = state;
    if (state !== 'idle') wake?.suspend();
    const labels = {idle:'Басып, сөйлеңіз',requesting:'Микрофонға рұқсат күтілуде…',recording:'Айтып болдым — жіберу',processing:'Өңделуде…'};
    ['voiceStart','voiceQuick'].forEach(id => {
      $(id).setAttribute('aria-pressed',String(state === 'recording'));
      $(id).disabled = !libraryReady || state === 'requesting' || state === 'processing';
      $(id).querySelector('[data-voice-label]').textContent = labels[state];
    });
    $('voiceCapture').hidden = state === 'idle';
    if (state === 'idle') { $('liveTranscript').hidden = true; $('liveTranscript').textContent = ''; }
    $('voiceSend').hidden = state !== 'recording';
    $('voiceState').textContent = {idle:'',requesting:'Микрофонға рұқсат беріңіз.',recording:'Тыңдап тұрмын. Айтып болғанда «Жіберу» батырмасын басыңыз.',processing:'Сөзіңізді түсініп, жауап дайындап жатырмын…'}[state];
    $('commandForm').setAttribute('aria-busy',String(state === 'processing'));
    $('listVideos').disabled = !libraryReady || state === 'processing';
    $('countVideos').disabled = !libraryReady || state === 'processing';
    $('commandForm').querySelector('button').disabled = !libraryReady || state === 'processing';
  }
  function releaseMicrophone(session) {
    clearTimeout(session.timer); clearInterval(session.silenceTimer); clearInterval(session.previewTimer);
    session.previewController?.abort(); session.previewController = null;
    if (session.recognition) {
      session.recognition.onresult = null;
      session.recognition.onerror = null;
      try { session.recognition.abort(); } catch {}
      session.recognition = null;
    }
    if (session.context) { session.context.close().catch(() => {}); session.context = null; }
    session.stream?.getTracks().forEach(track => track.stop());
  }
  function cancelAssistant() {
    assistantEpoch++;
    assistantController?.abort(); assistantController = null;
    if (recordingSession) {
      const session = recordingSession; session.send = false;
      if (session.recorder?.state === 'recording') session.recorder.stop();
      releaseMicrophone(session); recordingSession = null;
    }
    setVoiceState('idle');
  }
  function finishRecording(send) {
    const session = recordingSession;
    if (!session) return;
    session.send = send;
    if (session.recorder?.state === 'recording') session.recorder.stop();
    releaseMicrophone(session);
    if (!send) { recordingSession = null; setVoiceState('idle'); reply('Дауыс жазбасы жіберілмеді.'); }
  }
  function recordingCue() {
    // Audible cue that command recording is ready.
    const AudioContext = window.AudioContext || window.webkitAudioContext;
    if (!AudioContext) return;
    try {
      const context = new AudioContext(), tone = context.createOscillator(), gain = context.createGain();
      tone.frequency.value = 660; gain.gain.value = .07; tone.connect(gain); gain.connect(context.destination);
      tone.start(); tone.stop(context.currentTime + .12); tone.onended = () => context.close();
    } catch {}
  }
  function startLiveTranscript(session) {
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) { startServerPreview(session); return; }
    try {
      const recognition = session.recognition = new Recognition();
      recognition.lang = 'kk-KZ'; recognition.interimResults = true; recognition.continuous = true;
      recognition.onresult = event => {
        if (recordingSession !== session) return;
        const words = Array.from(event.results, item => item[0]?.transcript || '').join(' ').trim();
        if (words) { $('liveTranscript').textContent = `Алдын ала мәтін: ${words}`; $('liveTranscript').hidden = false; }
      };
      recognition.onerror = () => {
        if (recordingSession === session) { session.recognition = null; startServerPreview(session); }
      };
      recognition.start();
    } catch { session.recognition = null; startServerPreview(session); }
  }
  function startServerPreview(session) {
    if (session.previewTimer || recordingSession !== session) return;
    session.previewCount = 0; session.previewBusy = false;
    session.previewTimer = setInterval(async () => {
      if (recordingSession !== session || session.previewBusy || session.previewCount >= 3 || session.chunks.length < 2) return;
      session.previewBusy = true; session.previewCount++;
      const controller = session.previewController = new AbortController();
      const data = new FormData();
      data.append('file',new Blob(session.chunks,{type:session.recorder.mimeType || 'audio/webm'}),'preview.audio');
      try {
        const answer = await fetchJson('/api/assistant/transcribe-preview',{method:'POST',body:data,signal:controller.signal});
        if (recordingSession === session && answer.text) {
          $('liveTranscript').textContent = `Алдын ала мәтін: ${answer.text}`;
          $('liveTranscript').hidden = false;
        }
      } catch { /* Final full recording remains authoritative if preview fails. */ }
      finally { session.previewBusy = false; if (session.previewController === controller) session.previewController = null; }
    },2500);
  }
  async function beginRecording(handsFree = false) {
    handsFree = handsFree === true;
    if (!libraryReady) { reply('Видео жинағы жүктелуде. Сәл күтіңіз.'); return; }
    if (recordingSession?.recorder?.state === 'recording') { finishRecording(true); return; }
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      reply('Микрофон бұл браузерде қолжетімсіз. Төменде пәрменді жазыңыз.');
      $('commandInput').focus(); return;
    }
    stopAudio(); document.querySelectorAll('dialog[open]').forEach(dialog => dialog.close()); const epoch = assistantEpoch;
    setVoiceState('requesting');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true},video:false});
      if (epoch !== assistantEpoch) { stream.getTracks().forEach(track => track.stop()); return; }
      const session = {stream,recorder:null,recognition:null,previewTimer:null,previewController:null,chunks:[],send:false,timer:null}; recordingSession = session;
      const mimeType = ['audio/webm;codecs=opus','audio/mp4','audio/webm','audio/ogg;codecs=opus'].find(type => MediaRecorder.isTypeSupported(type));
      session.recorder = new MediaRecorder(stream,mimeType ? {mimeType} : undefined);
      session.recorder.ondataavailable = event => { if (event.data.size) session.chunks.push(event.data); };
      session.recorder.onerror = () => { cancelAssistant(); reply('Микрофон жазбасында қате болды. Қайта басып көріңіз.'); };
      session.recorder.onstop = () => {
        releaseMicrophone(session);
        if (recordingSession === session) recordingSession = null;
        if (session.send && epoch === assistantEpoch) {
          const blob = new Blob(session.chunks,{type:session.recorder.mimeType || 'audio/webm'});
          if (blob.size < 500) { setVoiceState('idle'); reply('Жазба тым қысқа. Батырманы басып, бір сөйлем айтыңыз.'); return; }
          runAssistant('',blob);
        }
      };
      session.recorder.start(250); recordingCue(); setVoiceState('recording');
      startLiveTranscript(session);
      reply('Тыңдап тұрмын. Мысалы: «Қандай видеолар бар?» Айтып болғанда сол батырманы қайта басыңыз.');
      if (handsFree) {
        reply('Тыңдап тұрмын. Пәрменіңізді айтыңыз; сөйлеу аяқталғанда автоматты жіберіледі.');
        $('voiceState').textContent = 'Тыңдап тұрмын. Айтып болғанда сәл кідіріңіз.';
        watchSilence(session);
      }
      session.timer = setTimeout(() => finishRecording(true),15000);
    } catch (error) {
      if (epoch !== assistantEpoch) return;
      wake?.disable(); cancelAssistant();
      const message = error.name === 'NotAllowedError' ? 'Микрофонға рұқсат берілмеді. Браузер баптауынан рұқсат беріңіз немесе пәрменді жазыңыз.' : 'Микрофонды қосу мүмкін болмады. Пәрменді мәтінмен жазыңыз.';
      reply(message); announce(message,true); speak(message,'Микрофон хабарламасы');
    }
  }
  function watchSilence(session) {
    const Context = window.AudioContext || window.webkitAudioContext;
    if (!Context) return; // The 15-second recording limit remains in effect.
    try {
      const context = session.context = new Context();
      const analyser = context.createAnalyser(); analyser.fftSize = 2048;
      context.createMediaStreamSource(session.stream).connect(analyser);
      context.resume().catch(() => {});
      const samples = new Float32Array(analyser.fftSize);
      const detector = new ShyraqVoice.SilenceDetector(performance.now());
      session.silenceTimer = setInterval(() => {
        if (recordingSession !== session || context.state !== 'running') return;
        analyser.getFloatTimeDomainData(samples);
        const rms = Math.sqrt(samples.reduce((sum,value) => sum + value * value,0) / samples.length);
        const decision = detector.sample(rms,performance.now());
        if (decision === 'send') finishRecording(true);
        else if (decision === 'empty') { finishRecording(false); reply(`Сөз естілмеді. Қайта «${voiceName()}» деп айтыңыз.`); }
      },100);
    } catch { /* MediaRecorder can still submit after its bounded timeout. */ }
  }
  let qaHistory = [];
  async function streamConversation(text, controller, epoch, qaVideo = '') {
    const profile = voiceProfile;
    const form = new FormData();
    form.append('text',text);
    const history = qaHistory.slice(-10);
    while (history.reduce((n,item) => n+item.content.length,0) > 6000) history.splice(0,2);
    form.append('history',JSON.stringify(history));
    form.append('video',qaVideo); form.append('scene_index',String(qaVideo === active ? sceneIndex : 0));
    form.append('voice_profile',profile);
    const panel = $('qaAnswer'); panel.hidden = false; panel.textContent = '';
    reply('Жауап дайындалып жатыр…');
    let full = '', buffer = '', speechQueue = Promise.resolve(), generationQueue = Promise.resolve(), completed = false;
    const alive = () => epoch === assistantEpoch && !controller.signal.aborted;
    const waitAudio = () => new Promise(resolve => {
      if (!alive() || audio.paused) { resolve(); return; }
      const finish = () => { audio.removeEventListener('ended',finish); audio.removeEventListener('error',finish); controller.signal.removeEventListener('abort',finish); resolve(); };
      audio.addEventListener('ended',finish,{once:true}); audio.addEventListener('error',finish,{once:true});
      controller.signal.addEventListener('abort',finish,{once:true});
    });
    const queueSentence = sentence => {
      // Generate sequentially; the next clip can render while the current one plays.
      const previous = speechQueue;
      const rendered = generationQueue.then(async () => {
        if (!alive()) return null;
        const data = new FormData(); data.append('text',sentence); data.append('voice_profile',profile);
        try { return await fetchJson('/api/assistant/speech',{method:'POST',body:data,signal:controller.signal}); }
        catch (error) { if (alive()) announce('Таңдалған дауыс қолжетімсіз. Жауап мәтінмен көрсетіледі.',true); return null; }
      });
      generationQueue = rendered.then(() => {});
      speechQueue = previous.then(() => rendered).then(async clip => {
        if (!clip || !alive() || !/^\/api\/assistant\/audio\/[a-f0-9]{64}$/.test(clip.speech_url)) return;
        reply('Жауапты тыңдаңыз. Тоқтату үшін Escape басыңыз.');
        await narrate(clip.speech_url,sentence,'Көмекшінің жауабы',true);
        if (alive()) await waitAudio();
      });
    };
    const response = await fetch('/api/assistant/qa/stream',{method:'POST',body:form,signal:controller.signal});
    if (!response.ok) throw new Error('Сұрақ-жауап қызметіне қосылмады.');
    const reader = response.body.getReader(), decoder = new TextDecoder();
    try {
      while (alive()) {
        const {value,done} = await reader.read();
        buffer += decoder.decode(value || new Uint8Array(),{stream:!done});
        let boundary;
        while ((boundary = buffer.indexOf('\n\n')) !== -1) {
          const block = buffer.slice(0,boundary); buffer = buffer.slice(boundary+2);
          if (!block.startsWith('data: ')) continue;
          const event = JSON.parse(block.slice(6));
          if (event.type === 'text') { full += event.delta; panel.textContent = full; }
          else if (event.type === 'sentence') queueSentence(event.text);
          else if (event.type === 'error') throw new Error(event.message);
          else if (event.type === 'done') completed = true;
        }
        if (done) break;
      }
      if (completed && alive()) {
        qaHistory.push({role:'user',content:text},{role:'assistant',content:full});
        qaHistory = qaHistory.slice(-10);
      }
      await speechQueue;
      if (alive()) reply(completed ? 'Жауап дайын. Келесі сұрағыңызды айтыңыз.' : 'Жауап үзілді. Қайта көріңіз.');
    } finally { await reader.cancel().catch(() => {}); }
  }
  async function runAssistant(text = '', recording = null) {
    if (!libraryReady) { reply('Видео жинағы жүктелуде. Сәл күтіңіз.'); return; }
    stopAudio();
    const epoch = assistantEpoch, version = loadVersion;
    const controller = new AbortController(); assistantController = controller;
    setVoiceState('processing'); reply('Сұрауыңызды түсініп жатырмын…');
    feedbackAudio.playbackRate = Number($('playbackRate').value); feedbackAudio.play().catch(() => {});
    const data = new FormData();
    if (recording) data.append('file',recording,'command.audio'); else data.append('text',text);
    data.append('video',active || ''); data.append('scene_index',String(sceneIndex)); data.append('current_time',String(video.currentTime || 0));
    data.append('voice_profile',voiceProfile);
    const timeout = setTimeout(() => controller.abort(),150000);
    try {
      const answer = await fetchJson('/api/assistant/command',{method:'POST',body:data,signal:controller.signal});
      if (epoch !== assistantEpoch || version !== loadVersion) return;
      setVoiceState('idle');
      $('heardText').textContent = `Сіз айттыңыз: ${answer.transcript}`; $('heardText').hidden = false;
      if (answer.action === 'qa') { feedbackAudio.pause(); await streamConversation(answer.transcript,controller,epoch,answer.qa_video || ''); return; }
      // Only local, enumerated actions can run. Never evaluate model code or URLs.
      const supported = new Set(['count_videos','list_videos','select_video','summary','describe_scene','play','pause','stop','library','upload','help','settings','set_speed','clarify']);
      if (!supported.has(answer.action)) throw new Error('Бұл әрекет қолдау таппады.');
      if (answer.video && answer.video !== active) {
        if (!videos.some(entry => entry.filename === answer.video)) throw new Error('Видео жинақта табылмады. Жинақты жаңартыңыз.');
        await selectVideo(answer.video,true,true);
        if (!result || epoch !== assistantEpoch) return;
      }
      if (answer.action === 'describe_scene') {
        if (!Number.isInteger(answer.scene_index) || !result?.timeline?.[answer.scene_index]) throw new Error('Бұл сәт табылмады.');
        goScene(answer.scene_index,false);
      } else if (answer.action === 'library' || answer.action === 'list_videos') focusSection('library');
      else if (answer.action === 'upload') openDialog('uploadDialog',true);
      else if (answer.action === 'settings') openDialog('settingsDialog',true);
      else if (answer.action === 'set_speed') {
        if (![.75,1,1.25,1.5].includes(answer.speed)) throw new Error('Жылдамдық қолдау таппады.');
        $('playbackRate').value = String(answer.speed); preferences();
      } else if (answer.action === 'play') { await playVideo(undefined,true); reply('Видео ойнатылуда.'); return; }
      else if (answer.action === 'stop' || answer.action === 'pause') { stopAudio(true); return; }
      const label = answer.action === 'describe_scene' ? `${answer.scene_index+1}-сәттің сипаттамасы` : 'Дауыстық көмекшінің жауабы';
      if (answer.speech_text) {
        // Modal controls remain keyboard-accessible while a confirmation is spoken.
        const speechUrl = typeof answer.speech_url === 'string' && /^\/api\/(assistant\/audio\/|tts\/|voice-tts\/)/.test(answer.speech_url) ? answer.speech_url : null;
        await narrate(speechUrl,answer.speech_text,label,true);
        if (epoch !== assistantEpoch) return;
        reply(answer.speech_text);
        if (answer.speech_warning) announce(answer.speech_warning);
      }
    } catch (error) {
      if (epoch !== assistantEpoch) return;
      controller.abort();
      const message = error.name === 'AbortError' ? 'Жауап күту уақыты аяқталды. Қайта басып көріңіз.' : error.message;
      reply(message); announce(message,true);
      await narrate(voiceAsset('voice-error','/static/audio/voice-error.wav'),message,'Көмекші хабарламасы',true);
      if (epoch === assistantEpoch) reply(message);
    } finally {
      clearTimeout(timeout);
      if (epoch === assistantEpoch) { assistantController = null; setVoiceState('idle'); }
    }
  }
  $('clearConversation').addEventListener('click',() => { stopAudio(); qaHistory = []; $('qaAnswer').hidden = true; $('qaAnswer').textContent = ''; reply('Әңгіме тазартылды.'); });
  $('countVideos').addEventListener('click',() => runAssistant('Қанша видео бар?'));
  $('listVideos').addEventListener('click',() => runAssistant('Қандай видеолар бар?'));
  $('commandForm').addEventListener('submit',event => { event.preventDefault(); const text = $('commandInput').value.trim(); if (text) runAssistant(text); });
  ['voiceStart','voiceQuick'].forEach(id => $(id).addEventListener('click',beginRecording));
  $('voiceSend').addEventListener('click',() => finishRecording(true));
  $('voiceCancel').addEventListener('click',() => { stopAudio(true); $('voiceQuick').focus(); });
  document.addEventListener('keydown',event => { if (event.altKey && event.shiftKey && event.code === 'KeyV') { event.preventDefault(); beginRecording(); } });
  $('voiceAvailability').textContent = 'Басыңыз, сөйлеңіз, айтып болғанда қайта басыңыз. Ең көбі 15 секунд. Alt + Shift + V пернелерін де қолдануға болады.';
  const introduction = () => `Шырақ қосымшасына қош келдіңіз! Мен сіздің жеке дауыстық көмекшіңіз ${voiceProfile === 'current' ? 'Білгемін' : voiceProfile === 'saule20' ? 'Сәулемін' : 'Шырақпын'}. Видеолар немесе пәрмендер тізімін сұраңыз. Микрофонды қосу үшін Alt, Shift, S басып, рұқсат беріңіз. Сосын ${voiceName()} деп айтыңыз. Белгіден кейін сөйлеңіз. Тоқтату үшін Escape басыңыз.`;
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  // The audio listener can pause speech at the start of an utterance; browser
  // SpeechRecognition only reports the final words, after the assistant talks over them.
  let usingServerWake = Boolean(navigator.mediaDevices?.getUserMedia && window.MediaRecorder && (window.AudioContext || window.webkitAudioContext)) || !Recognition;
  function pauseForBargeIn() {
    if (bargePaused || !wake?.enabled) return;
    const guideAudio = $('guideAudio');
    if (!guideAudio.paused && guided?.phase === 'narration') {
      bargePaused = {kind:'guide',version:soundVersion}; guideAudio.pause();
    } else if (!audio.paused) {
      bargePaused = {kind:'audio',version:soundVersion}; audio.pause();
    } else if (synthesis?.speaking && !synthesis.paused) {
      bargePaused = {kind:'synthesis',version:soundVersion}; synthesis.pause();
    }
  }
  function resumeAfterNoWake() {
    const paused = bargePaused; bargePaused = null;
    if (!paused || paused.version !== soundVersion || !wake?.enabled || document.hidden || voicePhase !== 'idle') return;
    if (paused.kind === 'guide' && guided?.phase === 'narration') $('guideAudio').play().catch(() => {});
    else if (paused.kind === 'audio') audio.play().catch(() => {});
    else if (paused.kind === 'synthesis' && synthesis?.speaking) synthesis.resume();
  }
  function isPlaybackEcho(text) {
    return Boolean(bargePaused && spokenText && ShyraqVoice.isPlaybackEcho(text,spokenText));
  }
  const wakeOptions = {
    canListen: () => libraryReady && voicePhase === 'idle' && !narrationPending && !document.hidden && (!guided || ['idle','narration'].includes(guided.phase)) && video.paused && feedbackAudio.paused,
    onSpeechStart: pauseForBargeIn,
    onNoWake: resumeAfterNoWake,
    isEcho: isPlaybackEcho,
    onBargeIn: text => {
      if (!bargePaused) return false;
      bargePaused = null;
      runAssistant(text);
      return true;
    },
    onWake: (command,profile) => {
      bargePaused = null;
      if (profile && profile !== voiceProfile) {
        chooseVoice(profile);
        announce(`${voiceName()} дауысы таңдалды.`);
      }
      if (command) runAssistant(command);
      else beginRecording(true);
    },
    onState: (state,reason) => {
      if (state === 'error' && !usingServerWake && ['network','language-not-supported','unsupported','audio-capture','service-not-allowed'].includes(reason)) {
        usingServerWake = true; wake = createServerWake(); wake.enable(); return;
      }
      const enabled = wake.enabled;
      $('wakeToggle').setAttribute('aria-pressed',String(enabled));
      for (const id of ['wakeToggle','welcomeWake']) $(id).textContent = enabled ? 'Дауыспен шақыруды өшіру' : `«${voiceName()}» деп шақыруды қосу`;
      const messages = {off:'Дауыспен шақыру өшірулі.',starting:'Микрофон қосылуда. Браузер рұқсат сұраса, рұқсат беріңіз.',listening:'Тыңдап тұрмын. Көмекші сөйлегенде пәрменді бірден айтыңыз немесе «Шырақ», «Сәуле», «Білге» деп шақырыңыз.',paused:'Дауыспен шақыру кідірді. Бетке оралғанда немесе пәрмен аяқталғанда жалғасады.'};
      let message = messages[state];
      if (state === 'error') {
        save('wakeEnabled','false');
        message = reason === 'not-allowed' || reason === 'service-not-allowed' ? 'Дауыспен шақыруға рұқсат берілмеді. Браузердің микрофон баптауын тексеріңіз.' : reason === 'no-device' ? 'Микрофон табылмады. Құрылғының микрофонын тексеріңіз.' : reason === 'unsupported' ? 'Бұл браузерде микрофонмен дауыспен шақыруға қажет мүмкіндіктер жоқ.' : reason.startsWith('audio-capture:') || reason.startsWith('recorder:') ? `Микрофонды іске қосу мүмкін болмады (${reason.split(':')[1]}). Браузер мен құрылғының микрофон баптауын тексеріңіз.` : 'Бұл браузерде дауыспен шақыру қолжетімсіз немесе дауыс қызметімен байланыс жоқ.';
        message += ' Пәрмен беру үшін Alt + Shift + V басыңыз немесе «Басып, сөйлеңіз» батырмасын пайдаланыңыз.';
        announce(message,true);
        if (!document.hidden) narrate(voiceAsset('wake-unavailable','/static/audio/wake-unavailable.wav'),message,'Дауыспен шақыру хабарламасы');
      }
      $('wakeStatus').textContent = message;
      $('welcomeStatus').textContent = message;
    }
  };
  function createServerWake() { return new ShyraqVoice.AudioWakeListener({
    ...wakeOptions,
    getUserMedia: constraints => navigator.mediaDevices.getUserMedia(constraints),
    MediaRecorder: window.MediaRecorder,
    AudioContext: window.AudioContext || window.webkitAudioContext,
    transcribe: async (blob,signal) => {
      const data = new FormData(); data.append('file',blob,'wake.audio');
      const answer = await fetchJson('/api/assistant/transcribe-preview',{method:'POST',body:data,signal});
      return answer.text || '';
    }
  }); }
  wake = usingServerWake ? createServerWake() : new ShyraqVoice.WakeListener({Recognition,...wakeOptions});
  function updateWakeLabels() {
    if (!wake?.enabled) for (const id of ['wakeToggle','welcomeWake']) $(id).textContent = `«${voiceName()}» деп шақыруды қосу`;
    $('voiceWelcomeTitle').textContent = `Қош келдіңіз. Мен — ${voiceName()}.`;
  }
  updateWakeLabels();
  function toggleWake() {
    welcomeStarted = true;
    if (wake.enabled) { wake.disable(); save('wakeEnabled','false'); stopAudio(); return; }
    stopAudio(); wake.enable(); if (wake.enabled) save('wakeEnabled','true');
  }
  ['welcomeWake','wakeToggle'].forEach(id => $(id).addEventListener('click',toggleWake));
  document.addEventListener('keydown',event => {
    if (event.altKey && event.shiftKey && event.code === 'KeyS') { event.preventDefault(); toggleWake(); }
  });
  document.addEventListener('visibilitychange',() => {
    if (document.hidden) { wake.suspend(); if (voicePhase === 'recording' || voicePhase === 'requesting') stopAudio(); }
  });
  async function startWelcome() {
    welcomeStarted = true;
    $('welcomeStatus').textContent = `${voiceName()} дауысының қысқа таныстыруы. Escape — тоқтату.`;
    const playing = await narrate(voiceAsset('arrival','/static/audio/bilge-arrival.wav?v=bilge1'),introduction(),`${voiceName()} дауысына қош келдіңіз`);
    if (!playing && audio.getAttribute('src')?.includes('arrival') && !userInteracted) {
      $('welcomeStatus').textContent = 'Дыбысты бастау үшін Enter басыңыз немесе «Таныстыруды тыңдау» батырмасын түртіңіз.';
      $('welcomeStart').focus({preventScroll:true});
    }
  }
  $('welcomeStart').addEventListener('click',startWelcome);
  $('welcomeSkip').addEventListener('click',() => { welcomeStarted = true; stopAudio(); focusSection('main'); });
  $('welcomeAuto').checked = readStored('welcomeAuto','true') === 'true';
  $('welcomeAuto').addEventListener('change',() => { save('welcomeAuto',String($('welcomeAuto').checked)); if (!$('welcomeAuto').checked) stopAudio(); });
  for (const name of ['pointerdown','keydown']) document.addEventListener(name,() => { userInteracted = true; },{once:true,capture:true});
  window.addEventListener('pagehide',() => { wake.disable(); stopAudio(); clearInterval(polling); });
  setResultControls(false); setVoiceState('idle');
  if ($('welcomeAuto').checked) $('welcomeStart').focus({preventScroll:true});
  // Page-local state resets on every reload; do not wait for catalog requests.
  function autoWelcome() {
    if ($('welcomeAuto').checked && !welcomeStarted && !userInteracted && !document.hidden) startWelcome();
  }
  document.addEventListener('visibilitychange', autoWelcome);
  autoWelcome();
  loadLibrary().finally(() => {
    fetchJson('/api/versions/job').then(job=>{if(job.running)pollVersionJob();}).catch(()=>{});
    if (readStored('wakeEnabled','false') === 'true' && navigator.permissions?.query) {
      navigator.permissions.query({name:'microphone'}).then(permission => {
        if (permission.state === 'granted' && !wake.enabled) wake.enable();
      }).catch(() => {});
    }
  });
});
