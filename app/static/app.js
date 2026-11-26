const $ = id => document.getElementById(id);
let config = {}, latest = null, stage = 'result';
let live = false, liveAbort = null, liveTimer = null, generation = 0, webcamStream = null;
const isWebcam = () => $('cameraChoice').value === 'webcam';
const fa = n => Number(n).toLocaleString('fa-IR', {maximumFractionDigits: 1});
function notice(message, error = false) { const el = $('notice'); el.textContent = message; el.className = `notice${error ? ' error' : ''}`; el.hidden = false; }
async function api(url, options) { const response = await fetch(url, options); if (!response.ok) { let data; try { data = await response.json(); } catch { data = {}; } const detail = data.detail; throw new Error(typeof detail === 'string' ? detail : (Array.isArray(detail) ? detail.map(x => x.msg).join('، ') : `خطای ${response.status}`)); } return response.json(); }
function renderCalibration(cal) { $('calStatus').textContent = cal.calibrated ? 'کالیبره شده' : 'کالیبره نشده'; if (cal.settings) { $('workWidth').value = cal.settings.workspace_width_mm; $('workHeight').value = cal.settings.workspace_height_mm; document.querySelectorAll('.point-row').forEach((row,i) => { const a=cal.settings.image_points[i], b=cal.settings.workspace_points[i]; if (a && b) [a.x,a.y,b.x,b.y].forEach((v,j)=>row.querySelectorAll('input')[j].value=v); }); } }
function clearDetection() { latest=null; $('objectCount').textContent='—'; $('duration').textContent='—'; $('resolution').textContent='—'; $('detectionId').textContent='آماده دریافت تصویر'; $('objectBadge').textContent='۰ شیء'; $('preview').hidden=true; $('empty').hidden=false; $('objectList').innerHTML='<div class="object-empty"><span>◇</span><strong>لیست اشیاء خالی است</strong><p>پس از پردازش تصویر، نتایج اینجا نمایش داده می‌شوند.</p></div>'; }
function renderDetection(data) { latest=data; $('objectCount').textContent=fa(data.object_count); $('duration').textContent=fa(data.processing_duration_ms); $('resolution').textContent=`${data.image_size.width} × ${data.image_size.height}`; $('detectionId').textContent=`شناسه: ${data.detection_id.slice(0,8)}`; $('objectBadge').textContent=`${fa(data.object_count)} شیء`; $('calStatus').textContent=data.calibrated?'کالیبره شده':'کالیبره نشده'; $('empty').hidden=true; $('preview').hidden=live && !isWebcam() && stage==='result'; $('livePreview').hidden=!live || isWebcam() || stage!=='result'; if (!live || isWebcam() || stage!=='result') showStage(); const list=$('objectList'); list.innerHTML=''; if (!data.objects.length) { list.innerHTML='<div class="object-empty"><span>◇</span><strong>شیئی پیدا نشد</strong><p>تصویر یا تنظیمات پردازش را بررسی کنید.</p></div>'; return; } data.objects.forEach(o=>{const card=document.createElement('div'); card.className='object-card'; const p=o.pixel_coordinates, w=o.workspace_coordinates; card.innerHTML=`<div class="object-title">شیء ${fa(o.id)} <span>●</span></div><div class="object-details"><div>مرکز تصویر <b>${fa(p.x)} , ${fa(p.y)} px</b></div><div>مختصات فضای کاری <b>${w ? `${fa(w.x)} , ${fa(w.y)} mm` : 'در دسترس نیست'}</b></div><div>مساحت <b>${fa(o.area)} px²</b></div><div>زاویه تصویر <b>${fa(o.orientation_degrees)}°</b></div></div>`; list.appendChild(card); }); }
function showStage(){ if(latest) $('preview').src=`/api/v1/detection/latest/images/${stage}?id=${encodeURIComponent(latest.detection_id)}`; }
async function detect(options){ $('captureBtn').disabled=true; try { notice('در حال پردازش تصویر...'); const data=await api(options.url, options.fetch); renderDetection(data); notice('تصویر با موفقیت پردازش شد.'); } catch(e){notice(e.message.includes('CAMERA_SOURCE') ? 'ابتدا آدرس ESP32-CAM را در بخش تنظیمات پردازش وارد و ذخیره کنید.' : e.message,true);} finally{$('captureBtn').disabled=false;} }

function stopLive() {
  live = false; generation++;
  clearTimeout(liveTimer);
  if (liveAbort) liveAbort.abort();
  liveAbort = null;
  if (webcamStream) webcamStream.getTracks().forEach(track => track.stop());
  webcamStream = null; $('webcamVideo').srcObject = null;
  $('livePreview').removeAttribute('src');
  $('livePreview').hidden = true;
  $('preview').hidden = !latest;
  if (latest) showStage();
  $('liveBtn').innerHTML = '<span>▶</span> شروع نمایش زنده';
  $('liveBtn').setAttribute('aria-pressed', 'false');
  $('liveStatus').textContent = 'پردازش تصویر';
}
async function updateLiveStats(token) {
  if (!live || token !== generation) return;
  try { const data = await api('/api/v1/detection/latest'); if (live && token === generation) renderDetection(data); } catch (_) {}
  if (live && token === generation) liveTimer = setTimeout(() => updateLiveStats(token), 500);
}
function showStream() {
  $('empty').hidden = true;
  $('livePreview').hidden = stage !== 'result';
  $('preview').hidden = stage === 'result';
  $('livePreview').src = `/api/v1/detection/stream?stage=result&t=${Date.now()}`;
  if (stage !== 'result') showStage();
}
$('livePreview').addEventListener('load', () => { if (live) $('notice').hidden = true; });
$('livePreview').addEventListener('error', () => { if (live) { stopLive(); notice('اتصال به استریم دوربین برقرار نشد. آدرس، شبکه و روشن بودن دوربین را بررسی کنید.', true); } });
$('liveBtn').addEventListener('click', async () => {
  if (live) { stopLive(); notice('نمایش زنده متوقف شد.'); return; }
  live = true; const token = ++generation;
  $('liveBtn').innerHTML = '<span>■</span> توقف نمایش زنده';
  $('liveBtn').setAttribute('aria-pressed', 'true');
  $('liveStatus').textContent = 'نمایش زنده';
  notice('در حال اتصال به استریم دوربین...');
  if (isWebcam()) { await startWebcam(token, false); } else { showStream(); updateLiveStats(token); }
});

async function startWebcam(token, single) {
  try {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error('وب‌کم به localhost یا HTTPS نیاز دارد.');
    notice('در حال دریافت دسترسی به وب‌کم...');
    const stream = await navigator.mediaDevices.getUserMedia({video: true, audio: false});
    if (token !== generation) { stream.getTracks().forEach(t=>t.stop()); return; }
    webcamStream = stream;
    const video = $('webcamVideo'); video.srcObject = stream;
    await video.play();
    if (token !== generation) return;
    const canvas = document.createElement('canvas');
    async function frame() {
      if (token !== generation) return;
      try {
        if (!video.videoWidth || !video.videoHeight) throw new Error('تصویر وب‌کم آماده نیست.');
        canvas.width = video.videoWidth; canvas.height = video.videoHeight;
        canvas.getContext('2d').drawImage(video, 0, 0);
        const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.85));
        if (!blob) throw new Error('ساخت تصویر وب‌کم ناموفق بود.');
        if (token !== generation) return;
        const body = new FormData(); body.append('file', blob, 'webcam.jpg');
        const controller = new AbortController(); liveAbort = controller;
        const data = await api('/api/v1/detection/image?apply_calibration=false', {method:'POST', body, signal:controller.signal});
        if (token !== generation) return;
        renderDetection(data);
        notice('وب‌کم متصل است؛ مختصات واقعی برای وب‌کم غیرفعال است.');
        if (single) { stopLive(); } else { liveTimer = setTimeout(frame, 250); }
      } catch (err) {
        if (token !== generation || err.name === 'AbortError') return;
        stopLive(); notice('خطای وب‌کم: ' + err.message, true);
      }
    }
    await frame();
  } catch (err) {
    if (token !== generation) return;
    stopLive(); notice('اتصال به وب‌کم ممکن نشد؛ دسترسی دوربین را در مرورگر بررسی کنید. ' + err.message, true);
  }
}
$('cameraChoice').addEventListener('change', () => { stopLive(); clearDetection(); notice(isWebcam() ? 'وب‌کم انتخاب شد. برای دریافت تصویر، دسترسی دوربین را تأیید کنید. مختصات واقعی وب‌کم غیرفعال است.' : 'ESP32-CAM انتخاب شد.'); });
window.addEventListener('pagehide', stopLive);

$('fileInput').addEventListener('change',e=>{const file=e.target.files[0]; if(!file)return; stopLive(); const body=new FormData();body.append('file',file);detect({url:'/api/v1/detection/image',fetch:{method:'POST',body}}); e.target.value='';});
$('captureBtn').addEventListener('click',async()=>{stopLive(); if (isWebcam()) { const token=++generation; await startWebcam(token, true); } else { return detect({url:'/api/v1/detection/capture',fetch:{method:'POST'}}); }});
document.querySelectorAll('.tab').forEach(tab=>tab.addEventListener('click',()=>{document.querySelectorAll('.tab').forEach(t=>t.classList.remove('active'));tab.classList.add('active');stage=tab.dataset.stage; if (live && !isWebcam()) { $('livePreview').hidden=stage!=='result'; $('preview').hidden=stage==='result'; if (stage!=='result') showStage(); } else { $('preview').hidden=!latest; showStage(); }}));
$('cameraForm').addEventListener('submit',async e=>{e.preventDefault();try{await api('/api/v1/camera',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({source:$('cameraUrl').value})});notice('آدرس دوربین ذخیره شد. حالا روی دریافت از دوربین بزنید.');}catch(err){notice(err.message,true);}});
$('configForm').addEventListener('submit',async e=>{e.preventDefault(); const next={...config}; for(const input of e.currentTarget.querySelectorAll('input')) next[input.name]=Number(input.value); try{config=await api('/api/v1/config',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(next)});notice('تنظیمات ذخیره شد. برای مشاهده تغییرات، تصویر را دوباره پردازش کنید.');}catch(err){notice(err.message,true);}});
for(let i=0;i<4;i++){const row=document.createElement('div');row.className='point-row';row.innerHTML=`<span>${fa(i+1)}</span>${['تصویر X','تصویر Y','فضا X','فضا Y'].map(name=>`<input type="number" step="any" min="0" required aria-label="${name} نقطه ${i+1}">`).join('')}`;$('points').appendChild(row);}
$('calForm').addEventListener('submit',async e=>{e.preventDefault();stopLive();const image_points=[],workspace_points=[];document.querySelectorAll('.point-row').forEach(row=>{const n=[...row.querySelectorAll('input')].map(x=>Number(x.value));image_points.push({x:n[0],y:n[1]});workspace_points.push({x:n[2],y:n[3]});});try{const res=await api('/api/v1/calibration',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({image_points,workspace_points,workspace_width_mm:Number($('workWidth').value),workspace_height_mm:Number($('workHeight').value),image_width:config.width,image_height:config.height})});renderCalibration(res);clearDetection();notice('کالیبراسیون ذخیره شد. تصویر را دوباره پردازش کنید.');}catch(err){notice(err.message,true);}});
$('resetCal').addEventListener('click',async()=>{if(!confirm('کالیبراسیون فعلی حذف شود؟'))return;stopLive();try{renderCalibration(await api('/api/v1/calibration',{method:'DELETE'}));clearDetection();notice('کالیبراسیون حذف شد.');}catch(err){notice(err.message,true);}});
async function init(){try{const [health,c,cal,camera]=await Promise.all([api('/health'),api('/api/v1/config'),api('/api/v1/calibration'),api('/api/v1/camera')]); $('cameraUrl').value=camera.source; $('serverStatus').textContent='سرور متصل است';$('serverDot').classList.remove('off');config=c;document.querySelectorAll('#configForm input').forEach(input=>input.value=c[input.name]);renderCalibration(cal); try{renderDetection(await api('/api/v1/detection/latest'));}catch{} }catch(err){$('serverStatus').textContent='اتصال برقرار نیست';$('serverDot').classList.add('off');notice('اتصال به سرور برقرار نشد: '+err.message,true);}}
init();
