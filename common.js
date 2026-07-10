/* ===================================================================
   CCTV HP-KE-HP — common.js
   Helper library shared by camera.html and monitor.html.
   No external server required: pairing uses PeerJS's free public
   broker (WebRTC signalling only — video/audio/data travel directly
   phone-to-phone once connected).
   =================================================================== */

const CCTV = (() => {

  function peerIdFor(role, code){
    return `cctv-hpcctv-${code.trim().toLowerCase()}-${role}`;
  }

  function randomCode(){
    const chars = 'abcdefghjkmnpqrstuvwxyz23456789';
    let out = '';
    for (let i = 0; i < 5; i++) out += chars[Math.floor(Math.random() * chars.length)];
    return out;
  }

  // ---------------- Toast ----------------
  let toastEl = null, toastTimer = null;
  function toast(msg, ms = 2600){
    if (!toastEl){
      toastEl = document.createElement('div');
      toastEl.className = 'toast';
      document.body.appendChild(toastEl);
    }
    toastEl.textContent = msg;
    requestAnimationFrame(() => toastEl.classList.add('show'));
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.remove('show'), ms);
  }

  // ---------------- Alert beep (no external audio file needed) ----------------
  let actx = null;
  function beep({freq = 880, duration = 0.18, times = 2, gap = 0.16} = {}){
    try{
      actx = actx || new (window.AudioContext || window.webkitAudioContext)();
      if (actx.state === 'suspended') actx.resume();
      let t = actx.currentTime;
      for (let i = 0; i < times; i++){
        const osc = actx.createOscillator();
        const gain = actx.createGain();
        osc.type = 'square';
        osc.frequency.value = freq;
        gain.gain.setValueAtTime(0.0001, t);
        gain.gain.exponentialRampToValueAtTime(0.35, t + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, t + duration);
        osc.connect(gain).connect(actx.destination);
        osc.start(t);
        osc.stop(t + duration + 0.02);
        t += duration + gap;
      }
    }catch(e){ /* audio not available yet — needs a user gesture first on some browsers */ }
  }

  function unlockAudio(){
    try{
      actx = actx || new (window.AudioContext || window.webkitAudioContext)();
      if (actx.state === 'suspended') actx.resume();
    }catch(e){}
  }

  // ---------------- Wake Lock ----------------
  let wakeLock = null;
  async function requestWakeLock(){
    try{
      if ('wakeLock' in navigator){
        wakeLock = await navigator.wakeLock.request('screen');
        wakeLock.addEventListener('release', () => { wakeLock = null; });
        document.addEventListener('visibilitychange', async () => {
          if (wakeLock === null && document.visibilityState === 'visible'){
            try{ wakeLock = await navigator.wakeLock.request('screen'); }catch(e){}
          }
        });
        return true;
      }
    }catch(e){ /* not supported / denied */ }
    return false;
  }
  function releaseWakeLock(){
    if (wakeLock){ wakeLock.release().catch(()=>{}); wakeLock = null; }
  }

  // ---------------- IndexedDB recording storage ----------------
  const DB_NAME = 'cctv_hpcctv_db';
  const STORE = 'recordings';
  function openDB(){
    return new Promise((resolve, reject) => {
      const req = indexedDB.open(DB_NAME, 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(STORE)){
          db.createObjectStore(STORE, { keyPath: 'id' });
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  }
  async function saveRecording(blob, meta = {}){
    const db = await openDB();
    const id = 'rec_' + Date.now();
    const entry = { id, blob, createdAt: Date.now(), ...meta };
    return new Promise((resolve, reject) => {
      const tx = db.transaction(STORE, 'readwrite');
      tx.objectStore(STORE).put(entry);
      tx.oncomplete = () => resolve(id);
      tx.onerror = () => reject(tx.error);
    });
  }
  async function listRecordings(){
    const db = await openDB();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(STORE, 'readonly');
      const req = tx.objectStore(STORE).getAll();
      req.onsuccess = () => resolve(req.result.sort((a,b) => b.createdAt - a.createdAt));
      req.onerror = () => reject(req.error);
    });
  }
  async function deleteRecording(id){
    const db = await openDB();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(STORE, 'readwrite');
      tx.objectStore(STORE).delete(id);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
  }
  async function clearRecordings(){
    const db = await openDB();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(STORE, 'readwrite');
      tx.objectStore(STORE).clear();
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
  }

  function fmtTime(ts){
    const d = new Date(ts);
    return d.toLocaleTimeString('id-ID', { hour12:false }) ;
  }
  function fmtDate(ts){
    const d = new Date(ts);
    return d.toLocaleDateString('id-ID');
  }
  function fmtDuration(sec){
    sec = Math.round(sec);
    const m = Math.floor(sec/60), s = sec%60;
    return `${m}:${s.toString().padStart(2,'0')}`;
  }

  return {
    peerIdFor, randomCode, toast, beep, unlockAudio,
    requestWakeLock, releaseWakeLock,
    saveRecording, listRecordings, deleteRecording, clearRecordings,
    fmtTime, fmtDate, fmtDuration
  };
})();
