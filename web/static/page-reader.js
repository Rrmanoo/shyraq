/* Shyraq in-page reader. Text parsing adapted from Speakable, MIT. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const audio = new Audio();
  let controller = null, sequence = 0, focusTimer, paused = false;
  const status = text => { $('readerStatus').textContent = text; };
  function stop(message = '') {
    sequence++; controller?.abort(); controller = null;
    audio.pause(); audio.removeAttribute('src'); audio.load(); paused = false;
    $('readerPause').disabled = $('readerStop').disabled = true;
    $('readerPause').textContent = 'Кідірту';
    if (message) status(message);
  }
  function visible(el) {
    return !!el && !el.closest('[hidden],[inert],[aria-hidden="true"]') && el.getClientRects().length > 0;
  }
  function label(el) {
    const ids = (el.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean);
    let name = ids.map(id => $(id)?.textContent || '').join(' ').trim() || el.getAttribute('aria-label') ||
      Array.from(el.labels || []).map(l => l.textContent).join(' ').trim() || el.innerText || el.getAttribute('title') || '';
    name = name.trim().replace(/\s+/g, ' ');
    if (!name) return '';
    const role = ['BUTTON','SUMMARY'].includes(el.tagName) ? 'батырма' : el.tagName === 'A' ? 'сілтеме' : el.tagName === 'SELECT' ? 'таңдау тізімі' : el.type === 'checkbox' ? 'құсбелгі' : 'енгізу өрісі';
    let state = el.disabled ? ', қолжетімсіз' : '';
    if (el.type === 'checkbox') state += el.checked ? ', белгіленген' : ', белгіленбеген';
    if (el.tagName === 'SUMMARY') state += el.parentElement.open ? ', ашылған' : ', жабылған';
    if (['range','number'].includes(el.type)) state += ', ' + el.value;
    if (el.hasAttribute('aria-expanded')) state += el.getAttribute('aria-expanded') === 'true' ? ', ашылған' : ', жабылған';
    if (el.tagName === 'SELECT') state += ', ' + (el.selectedOptions[0]?.textContent || '');
    return `${name}, ${role}${state}.`;
  }
  function texts(target) {
    // Parse a clone with private/editable values and invisible content removed.
    const clone = target.cloneNode(true);
    const originals = [target, ...target.querySelectorAll('*')];
    const copies = [clone, ...clone.querySelectorAll('*')];
    originals.forEach((el, i) => {
      const copy = copies[i];
      if (!visible(el) || el.matches('script,style,textarea,input,video,audio,img,select')) copy.remove();
      else if (el.matches('button,a')) copy.textContent = label(el);
    });
    const parser = new window.ShyraqReaderParser('kk', false);
    const result = parser.chunked(clone).map(x => x.text.trim()).filter(Boolean);
    return result.flatMap(t => t.match(/[^.!?]+[.!?]*(?:\s|$)/g) || [t])
      .flatMap(t => { const chunks = []; while (t.length > 350) { let at = t.lastIndexOf(' ',350); if (at < 1) at=350; chunks.push(t.slice(0,at)); t=t.slice(at).trim(); } if(t.trim())chunks.push(t.trim()); return chunks; });
  }
  async function read(items) {
    stop();
    // Stop Shyraq narration through its existing stop control.
    $('stopAll').click();
    const epoch = sequence;
    controller = new AbortController(); const signal = controller.signal;
    const profile = $('voiceProfile').value;
    $('readerPause').disabled = $('readerStop').disabled = false;
    try {
      for (let i=0;i<items.length;i++) {
        if (epoch !== sequence) return;
        status(`Дыбыс дайындалуда: ${i+1}/${items.length}.`);
        const form = new FormData(); form.append('text',items[i]); form.append('voice_profile',profile);
        const response = await fetch('/api/assistant/speech',{method:'POST',body:form,signal});
        if (!response.ok) throw new Error('Таңдалған дауыс қазір қолжетімсіз.');
        const clip = await response.json();
        if (!/^\/api\/assistant\/audio\/[a-f0-9]{64}$/.test(clip.speech_url)) throw new Error('Аудио сілтемесі жарамсыз.');
        if (epoch !== sequence) return;
        audio.src=clip.speech_url;
        while (paused && !signal.aborted) await new Promise(resolve => setTimeout(resolve,100));
        if(signal.aborted)return;
        const ended = new Promise((resolve,reject) => {
          const cleanup=()=>{audio.removeEventListener('ended',done);audio.removeEventListener('error',failed);signal.removeEventListener('abort',done);};
          const done=()=>{cleanup();resolve();}; const failed=()=>{cleanup();reject(new Error('Аудио ойнатылмады.'));};
          audio.addEventListener('ended',done);audio.addEventListener('error',failed);signal.addEventListener('abort',done,{once:true});
        });
        await audio.play(); status(`Оқылуда: ${i+1}/${items.length}.`); await ended;
      }
      if(epoch===sequence)stop('Оқу аяқталды.');
    } catch(error) { if(epoch===sequence && error.name!=='AbortError')stop(error.message); }
  }
  $('readerStart').addEventListener('click',()=>{
    const target=$($('readerSection').value); const items=target && visible(target) ? texts(target) : [];
    if(items.length)read(items);else status('Бұл бөлімде оқылатын мәтін жоқ.');
  });
  $('readerStop').addEventListener('click',()=>stop('Оқу тоқтатылды.'));
  $('readerPause').addEventListener('click',()=>{ paused=!paused; if(paused)audio.pause();else if(audio.src)audio.play().catch(()=>stop('Жалғастыру мүмкін болмады.')); $('readerPause').textContent=paused?'Жалғастыру':'Кідірту'; });
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape'){clearTimeout(focusTimer);stop('Оқу тоқтатылды.');}
    if(event.altKey && event.shiftKey && event.code==='KeyR'){event.preventDefault();$('readerStart').click();}
  });
  document.addEventListener('focusin',event=>{
    clearTimeout(focusTimer);
    const el=event.target;
    if(!$('readerFocus').checked || el.closest('#pageReader') || !el.matches('button,a,input,select,textarea,summary'))return;
    stop(); const text=label(el);
    if(text)focusTimer=setTimeout(()=>read([text]),300);
  });
  document.addEventListener('click',event=>{if(!event.target.closest('#pageReader')){clearTimeout(focusTimer);stop();}},true);
  $('voiceProfile').addEventListener('change',()=>stop('Дауыс өзгертілді.'));
})();
