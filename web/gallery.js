const $ = id => document.getElementById(id);
const icons = {
  grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  dense:'M4 4h2v2H4z M11 4h2v2h-2z M18 4h2v2h-2z M4 11h2v2H4z M11 11h2v2h-2z M18 11h2v2h-2z M4 18h2v2H4z M11 18h2v2h-2z M18 18h2v2h-2z',
  list:'M3 5h3m4 0h11M3 12h3m4 0h11M3 19h3m4 0h11',
  heart:'M12 21 3.8 13C-2 6.4 6 0 12 6.3 18 0 26 6.4 20.2 13Z',
  package:'M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5',
  compare:'M3 4h7v16H3zM14 4h7v16h-7z',
  db:'M3 6a9 3.4 0 1 0 18 0 9 3.4 0 1 0-18 0M3 6v12c0 4.5 18 4.5 18 0V6M3 12c0 4.5 18 4.5 18 0',
  search:'M17.5 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0ZM16 16l5 5',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM9.4 9a2.7 2.7 0 1 1 4.2 2.3C12 12.3 12 12.8 12 14m0 3h.01',
  github:'M9 21.5v-3.6c-3.4 1-4.3-1.4-4.3-1.4-.5-1.2-1.3-1.5-1.3-1.5M15 21.5v-4a3 3 0 0 0-1-2.2c3.2-.4 6.4-1.6 6.4-7a5 5 0 0 0-1.5-3.5 5 5 0 0 0-.2-3C17.2 1.6 15 3 15 3a15 15 0 0 0-6 0S6.8 1.6 5.3 1.8a5 5 0 0 0-.2 3 5 5 0 0 0-1.5 3.5c0 5.4 3.2 6.6 6.4 7a3 3 0 0 0-1 2.2',
  play:'M7 4v16l13-8z',pause:'M7 5h2v14H7zM15 5h2v14h-2z',close:'m6 6 12 12M18 6 6 18',
  up:'m5 15 7-7 7 7',down:'m5 9 7 7 7-7',left:'m15 5-7 7 7 7',right:'m9 5 7 7-7 7',
  download:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',upload:'M12 15V3m-5 5 5-5 5 5M4 16v5h16v-5',
  full:'M4 10V4h6m4 0h6v6m0 4v6h-6m-4 0H4v-6',zoom:'M14 4h6v6m0-6-7 7M4 14v6h6m-6 0 7-7',
  back:'M5 5v14m14-14L8 12l11 7z',forward:'M19 5v14M5 5l11 7-11 7z',refresh:'M20 9a8 8 0 0 0-14-3L3 9m0-6v6h6m-5 6a8 8 0 0 0 14 3l3-3m0 6v-6h-6',
  replay:'M3 10a9 9 0 1 1 1.8 8M3 4v6h6',repeat:'M18 2l4 4-4 4M22 6H8q-5 0-5 6m3 10-4-4 4-4M2 18h14q5 0 5-6',
  全部:'m2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  火焰:'M12 2c4 4-1 7 3 10 2-1 3-4 3-4 8 15-12 19-13 7C4 10 11 9 12 2ZM12 14q-5 6 0 7 5-1 0-7Z',
  刀光:'M8 14 18 3l3-1-1 5-10 10M5 12l7 7m-4-4-6 6m0-3 3 3',雷电:'M13 2 4 14h7l-1 8 10-13h-8z',
  法阵:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 4l7 12H5zm0 16L5 8h14z',
  冰霜:'M12 2v20m-3-18 3 3 3-3M9 20l3-3 3 3M3 7l18 10M4 11l4-1-1-5m13 8-4 1 1 5M3 17 21 7M4 13l4 1-1 5m13-8-4-1 1-5',
  投射物:'M3 13 21 3l-9 18-2-9zM10 12 21 3M3 21l4-5',首领:'M3 7l5 4 4-7 4 7 5-4-2 11H5ZM6 21h12',
  光束:'M3 20 21 2M8 21l13-13M3 15 15 3',混沌:'M21 11a9 9 0 1 0-9 10 7 7 0 1 0-7-7 5 5 0 1 0 5-5 3 3 0 1 0 3 3',
  爆破:'m12 1 2 7 7-3-4 6 6 3-7 1 2 7-6-5-6 5 2-7-7-1 6-3-4-6 7 3z',
  能量:'M10 3q0 8 8 9-8 1-8 9-1-8-8-9 7-1 8-9ZM19 2v6m-3-3h6m-2 11v5m-2.5-2.5h5'
};
function icon(name){
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');
  path.setAttribute('d',icons[name]||icons.能量);svg.append(path);svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');return svg;
}
document.querySelectorAll('[data-i]').forEach(el=>el.replaceWith(icon(el.dataset.i)));
function el(tag,cls,txt){const n=document.createElement(tag);if(cls)n.className=cls;if(txt!=null)n.textContent=txt;return n}
function btn(cls,name,symbol,fn){const n=el('button',cls);n.type='button';n.title=name;n.setAttribute('aria-label',name);if(symbol)n.append(icon(symbol));n.onclick=fn;return n}
const grid=$('grid'), dialog=$('viewer'), film=$('film'), search=$('search'), seek=$('seek');
const key='exile.gallery.v1.';
function read(name,fallback){try{return JSON.parse(localStorage.getItem(key+name))??fallback}catch{return fallback}}
function write(name,value){try{localStorage.setItem(key+name,JSON.stringify(value))}catch{notify('浏览器未允许保存，本次操作仅在当前页面有效')}}
function favoriteIds(data){return Array.isArray(data)?data.filter(s=>typeof s==='string'&&/^[A-Z0-9_-]{2,70}$/.test(s)):[]}
const fromUrl=new URLSearchParams(location.search);
const embedded=document.getElementById('offline');
const readback=$('readback'), sourceModes=['original','native','compare'];
let onlyNative=fromUrl.get('native')==='1', source='original', preferredSource='original';
let items=[], filtered=[],current=null, shown=0, catalog=false, failed=false, playing=!matchMedia('(prefers-reduced-motion:reduce)').matches;
let favs=new Set(favoriteIds(read('favs',[]))), onlyFav=fromUrl.get('scope')==='favorites',category=fromUrl.get('tag')||'全部';
let layout=read('layout','grid'), timer, openingFocus, loadSeq=0;
const step=24, activeCards=new Map(), held=new Set(), viewModes=['grid','dense','list'];
search.value=fromUrl.get('q')||'';
if(!viewModes.includes(layout)) layout='grid';
$('rate').replaceChildren(...Array.from($('speed').options,option=>option.cloneNode(true)));
$('speed').value=String(read('speed',1));if(!$('speed').value)$('speed').value='1';
function notify(s){clearTimeout(timer);$('toast').textContent=s;$('toast').hidden=false;timer=setTimeout(()=>$('toast').hidden=true,2700)}
function saveUrl(){
  if(embedded)return;
  const p=new URLSearchParams();
  if(search.value)p.set('q',search.value);
  if(onlyFav)p.set('scope','favorites');
  if(onlyNative)p.set('native','1');
  if(category!=='全部')p.set('tag',category);
  if(current){p.set('work',current.id);if(source!=='original')p.set('source',source)}
  history.replaceState(null,'',location.pathname+(p.size?'?'+p:''));
}
function view(mode){layout=mode;grid.dataset.mode=mode;document.querySelectorAll('[data-view]').forEach(n=>n.setAttribute('aria-pressed',n.dataset.view===mode));write('layout',mode)}
document.querySelectorAll('[data-view]').forEach(n=>n.onclick=()=>view(n.dataset.view));view(layout);
const pinned=['全部','刀光','火焰','雷电','法阵','冰霜','投射物','爆破','光束','混沌','首领'];
function makeFilters(){
  const tags=new Set(items.flatMap(w=>w.tags));tags.add('全部');
  if(!tags.has(category))category='全部';
  const main=pinned.filter(t=>tags.has(t));const rest=Array.from(tags).filter(t=>!main.includes(t));
  $('chips').replaceChildren();$('subchips').replaceChildren();
  for(const t of [...main,...rest]){
    const b=btn('filter',t,t,()=>{category=t;render()});b.append(t);b.dataset.tag=t;
    (main.includes(t)?$('chips'):$('subchips')).append(b);
  }
  $('expand').hidden=!rest.length;setExtra(rest.includes(category));
}
function setExtra(value){$('subchips').hidden=!value;$('expand').setAttribute('aria-expanded',value);$('expand').replaceChildren(value?'收起':'更多',icon('down'))}
$('expand').onclick=()=>{if(!$('subchips').hidden&&$('subchips').querySelector('[aria-pressed=true]')){category='全部';render()}setExtra($('subchips').hidden)};
function heart(b,w){const on=favs.has(w.id);b.replaceChildren(icon('heart'));b.setAttribute('aria-pressed',on);b.title=(on?'取消收藏':'收藏')+' '+w.zh;b.setAttribute('aria-label',b.title)}
function syncFavs(){
  $('favCount').textContent=favs.size||'';
  for(const [node,w] of activeCards)heart(node.querySelector('.heart'),w);
  if(current)heart($('like'),current);
  if(onlyFav&&!dialog.open)render();
}
function toggleFav(w){if(favs.has(w.id))favs.delete(w.id);else favs.add(w.id);write('favs',[...favs]);syncFavs()}
window.addEventListener('storage',e=>{if(e.key===key+'favs'||!e.key){favs=new Set(favoriteIds(read('favs',[])));syncFavs()}});
$('export').onclick=()=>{const a=el('a');a.download='Exile-VFX-favorites.json';a.href=URL.createObjectURL(new Blob([JSON.stringify({format:'exile-vfx/1',items:[...favs]},null,2)],{type:'application/json'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)};
$('import').onclick=()=>$('upload').click();
$('upload').onchange=async e=>{const file=e.target.files[0];if(!file)return;e.target.value='';try{
  if(file.size>2e6)throw Error();const object=JSON.parse(await file.text()),ids=favoriteIds(object.items);
  if(object.format!=='exile-vfx/1'||!Array.isArray(object.items)||ids.length!==object.items.length)throw Error();
  const old=favs.size;ids.forEach(id=>favs.add(id));write('favs',[...favs]);syncFavs();notify('新增 '+(favs.size-old)+' 件收藏');
}catch{notify('请使用从本画廊导出的收藏 JSON 文件')}};
function clipsPaused(){return document.hidden||dialog.open||$('guide').open}
function playUI(){const label=playing?'全部暂停':'全部播放';$('toggle').replaceChildren(icon(playing?'pause':'play'),label);$('toggle').setAttribute('aria-label',label)}
function playCard(node){
  const w=activeCards.get(node);if(!w)return;
  const v=node.querySelector('video'),button=node.querySelector('.quick'),on=playing!==held.has(w.id);
  button.replaceChildren(icon(on?'pause':'play'));button.title=on?'暂停预览':'播放预览';button.setAttribute('aria-label',button.title+' '+w.zh);button.dataset.pin=String(!on&&playing);
  if(clipsPaused()||node.dataset.visible!=='1'||!on){
    v.pause();
    if(!on && (v.readyState<2||v.currentTime<.12||v.currentTime>v.duration-.16))v.classList.remove('running');
    return;
  }
  if(!v.hasAttribute('src')){v.src=w.media.video;v.muted=true;v.loop=true;v.playsInline=true}
  v.playbackRate=Number($('speed').value);
  v.play().catch(err=>{if(err.name!=='AbortError')v.classList.remove('running')});
}
function syncPlayback(){playUI();activeCards.forEach((_,n)=>playCard(n))}
const observed=new IntersectionObserver(entries=>{for(const entry of entries){
  const n=entry.target;if(!activeCards.has(n))continue;n.dataset.visible=entry.isIntersecting?'1':'0';clearTimeout(n.evict);playCard(n);
  if(!entry.isIntersecting)n.evict=setTimeout(()=>{if(n.dataset.visible!=='1')detach(n)},4000);
}},{threshold:0});
function detach(n){const v=n.querySelector('video');v.pause();v.classList.remove('running');if(v.hasAttribute('src')){v.removeAttribute('src');v.load()}}
function makeCard(w){
  const node=el('article','card'),visual=el('div','visual'),poster=el('img'),v=el('video');node.dataset.id=w.id;
  poster.alt='';poster.loading='lazy';poster.decoding='async';poster.src=w.media.cover;poster.onerror=()=>poster.remove();
  v.preload='none';v.muted=true;v.playsInline=true;
  const peak=Math.max(0,(w.cover-1)/w.fps);
  v.onloadedmetadata=()=>{v.currentTime=Math.max(0,peak-(w.num*0.173)%0.45)};
  v.onplaying=()=>{if(!v.paused)v.classList.add('running')};
  v.onerror=()=>v.classList.remove('running');
  const number=el('span','number','#'+String(w.num).padStart(3,'0'));
  const like=btn('heart','收藏',null,()=>toggleFav(w));heart(like,w);
  const quick=btn('quick','播放预览','play',()=>{if(held.has(w.id))held.delete(w.id);else held.add(w.id);playCard(node)});
  const duration=(w.frames/w.fps).toFixed(1)+'s';visual.append(poster,v,number,like,quick,el('span','timing',duration));
  if(w.native)visual.append(el('span','paired','原生包'));
  const body=el('div','card-body'),open=btn('open',w.zh,null,()=>show(w,open));open.append(el('span','',w.zh));open.setAttribute('aria-haspopup','dialog');
  visual.onclick=e=>{if(!e.composedPath().includes(like)&&!e.composedPath().includes(quick))show(w,open)};
  const zoom=icon('zoom');zoom.classList.add('zoom');body.append(open,el('span','badge',w.tags.find(t=>pinned.includes(t))||w.category),el('span','list-info',[w.en,w.fps+' fps',w.status].filter(Boolean).join('　·　')),zoom);
  node.append(visual,body);activeCards.set(node,w);observed.observe(node);return node;
}
function more(){const frag=document.createDocumentFragment();const end=Math.min(filtered.length,shown+step);while(shown<end)frag.append(makeCard(filtered[shown++]));grid.append(frag);
  $('more').hidden=shown===filtered.length;$('progress').textContent=shown?'已显示 '+shown+' / '+filtered.length+' 件原创作品':'';
}
function compact(t){return t.toLowerCase().replace(/[\s_·.\-]/gu,'')}
function render(){
  const q=search.value.trim().toLowerCase().split(/\s+/g).map(compact);
  const matches=items.filter(w=>(!onlyFav||favs.has(w.id))&&(category==='全部'||w.tags.includes(category))&&q.every(token=>w.index.includes(token)));
  const paired=matches.filter(w=>w.native);
  filtered=onlyNative?paired:matches;
  $('nativeCount').textContent=paired.length;
  $('nativeOnly').setAttribute('aria-pressed',onlyNative);
  for(const node of activeCards.keys()){clearTimeout(node.evict);detach(node)}observed.disconnect();activeCards.clear();grid.replaceChildren();shown=0;
  $('title').textContent=onlyFav?'我的收藏':'流放之路特效库';$('count').textContent=filtered.length;$('favTools').hidden=!onlyFav;
  $('favCount').textContent=favs.size||'';$('fav').setAttribute('aria-pressed',onlyFav);$('all').setAttribute('aria-pressed',!onlyFav);
  document.querySelectorAll('[data-tag]').forEach(n=>n.setAttribute('aria-pressed',n.dataset.tag===category));
  $('empty').hidden=filtered.length>0;
  if(!filtered.length){const clear=!search.value&&category==='全部'&&!onlyNative;const none=!items.length;
    $('empty').querySelector('h2').textContent=failed?'画廊暂时无法连接':none?'还没有可播放的作品':onlyFav&&clear?'还没有可用的收藏':'未找到匹配的特效';
    $('empty').querySelector('p').textContent=failed?'请确认本地服务正在运行。':none?'完成 Blender 渲染并生成预览后，刷新即可查看。':onlyFav&&clear?'点击卡片右上角的爱心，可将作品加入这里。':'换个关键词或清除筛选条件。';
    if(onlyNative&&matches.length){
      $('empty').querySelector('h2').textContent='当前范围内没有原生包';
      $('empty').querySelector('p').textContent='关闭“只看原生包”，即可查看 '+matches.length+' 件原作。';
    }
    $('reset').textContent=none?'重新加载':'查看全部特效';
  }
  grid.setAttribute('aria-busy','false');more();saveUrl();playUI();
}
function scope(f){onlyFav=f;onlyNative=false;category='全部';search.value='';setExtra(false);$('chips').scrollLeft=0;render()}
$('nativeOnly').onclick=()=>{onlyNative=!onlyNative;render()};
$('all').onclick=()=>scope(false);$('fav').onclick=()=>scope(true);$('reset').onclick=()=>items.length?scope(false):load();
$('more').onclick=more;$('top').onclick=()=>window.scrollTo(0,0);$('toggle').onclick=()=>{playing=!playing;held.clear();syncPlayback()};
$('speed').onchange=()=>{write('speed',$('speed').value);syncPlayback()};
search.oninput=e=>{if(!e.isComposing)render()};search.oncompositionend=render;
$('help').onclick=()=>{$('guide').showModal();syncPlayback()};$('dismiss').onclick=()=>$('guide').close();$('guide').onclose=syncPlayback;
// Both clips in a published pair have the same frame range and fps. The original
// drives the clock in compare mode. Seek inside the frame to avoid WebM rounding.
let wantsPlay=false, tick=0;
function clips(){return source==='compare'?[film,readback]:[film]}
function setTime(time){for(const v of clips())v.currentTime=time}
function frameAt(time){return Math.min(current.frames,Math.floor(time*current.fps+.001)+1)}
function seekTo(frame){
  if(!current)return;
  const f=Math.max(1,Math.min(current.frames,frame));
  wantsPlay=false;syncFilm();setTime((f-.5)/current.fps);update(f);
}
function update(f){if(!current)return;const n=f||frameAt(film.currentTime);seek.value=n;$('frame').textContent=n+' / '+current.frames+' 帧';
  const points=Array.from($('steps').querySelectorAll('button'));points.forEach((b,i)=>b.setAttribute('aria-current',n>=+b.dataset.frame&&(!points[i+1]||n<+points[i+1].dataset.frame)));
}
function filmUI(){const label=wantsPlay?'暂停':'播放';$('play').replaceChildren(icon(wantsPlay?'pause':'play'));$('play').setAttribute('aria-label',label);$('play').title=label+'（空格）'}
function followFilm(){
  tick=0;
  if(!current||source!=='compare'||film.paused)return;
  const time=film.currentTime;
  if(!readback.seeking&&!film.seeking&&Math.abs(time-readback.currentTime)*current.fps>.8)readback.currentTime=time;
  if(+seek.value!==frameAt(time))update();
  tick=requestAnimationFrame(followFilm);
}
function syncFilm(){
  cancelAnimationFrame(tick);tick=0;
  filmUI();
  const pair=source==='compare';
  if(!current||!wantsPlay||document.hidden||(pair&&clips().some(v=>v.readyState<3))){
    for(const v of clips())v.pause();
    return;
  }
  const work=current, mode=source;
  for(const v of clips())if(v.paused)v.play().catch(e=>{
    if(e.name!=='AbortError'&&current===work&&source===mode){
      wantsPlay=false;syncFilm();
    }
  });
  if(pair)tick=requestAnimationFrame(followFilm);
}
function toggleFilm(){
  wantsPlay=!wantsPlay;
  if(wantsPlay&&film.ended)setTime(0);
  syncFilm();
  if(!wantsPlay&&source==='compare')readback.currentTime=film.currentTime;
}
function release(v){
  v.pause();
  if(v.hasAttribute('src')){v.removeAttribute('src');v.load()}
}
function setSource(mode,time=0){
  const w=current;
  source=w.native?mode:'original';
  const pair=source==='compare', native=source==='native';
  for(const id of sourceModes)$(id).setAttribute('aria-pressed',id===source);
  $('fault').hidden=true;
  $('comparison').hidden=!pair;
  $('full').hidden=!$('player').requestFullscreen&&(pair||!film.webkitEnterFullscreen);
  dialog.classList.toggle('comparing',pair);
  film.setAttribute('aria-label',native?'原生包回读':'Blender 原作');
  if(native)film.removeAttribute('poster');else film.poster=w.media.cover;
  if(!pair)release(readback);
  for(const v of clips()){
    v.pause();
    const target=(v===readback||native)?w.media.native:w.media.video;
    // Keep the decoded original when entering/leaving the two-panel view.
    if(v.getAttribute('src')!==target||v.error){v.preload='auto';v.src=target;v.load()}
    v.muted=true;v.loop=$('repeat').getAttribute('aria-pressed')==='true';
    v.defaultPlaybackRate=v.playbackRate=+$('rate').value;
    if(v.currentTime!==time)v.currentTime=time;
  }
  update(frameAt(time));saveUrl();syncFilm();
}
for(const mode of sourceModes)$(mode).onclick=()=>{
  if(!current?.native||source===mode)return;
  preferredSource=mode;
  setSource(mode,Math.min(film.currentTime,(current.frames-.5)/current.fps));
};
function configureBridge(w){
  const info=w.native;
  $('sources').hidden=$('nativeFiles').hidden=!info;
  for(const [button,key] of [['saveRig','rig'],['savePackage','package']]){
    $(button).hidden=!w.media[key];
    if(w.media[key]) $(button).href=w.media[key];
    else $(button).removeAttribute('href');
  }
  if(!info)return;
  $('nativeStats').textContent=[info.layers+' 层',info.bones+' 骨骼',info.triangles.toLocaleString()+' 三角面',info.fileCount+' 文件'].join(' · ');
  $('sourceHint').textContent='离线近似回读 · 材质、光晕与原作有差异';
}
function show(w,focus){
  if(!w)return;
  configureBridge(w);
  if(focus)openingFocus=focus;
  current=w;if(!dialog.open){$('rate').value=$('speed').value;dialog.showModal();syncPlayback()}
  dialog.scrollTop=0;$('name').textContent=w.zh;$('en').textContent=[w.en,w.id].filter(Boolean).join('　/　');heart($('like'),w);
  seek.max=w.frames;$('prev').hidden=$('next').hidden=filtered.length<=1;
  $('spec').textContent=w.fps+' fps　·　'+(w.frames/w.fps).toFixed(2)+' 秒　·　'+w.status;
  $('tags').replaceChildren(...w.tags.map(t=>el('span','badge',t)));
  $('steps').replaceChildren(...(w.markers.length?w.markers.map(([f,s])=>{const b=btn('',s+'（第 '+f+' 帧）',null,()=>seekTo(+f));b.dataset.frame=f;b.textContent=s;return b}):w.labels.map(s=>el('span','',s))));
  $('by').textContent=[w.author,w.license].join('　·　');
  $('lookup').hidden=!catalog||!(w.path||w.lookup);$('lookup').href='/catalog?'+new URLSearchParams(w.path?{path:w.path}:{q:w.lookup});
  $('note').hidden=!w.lookup;$('note').textContent=w.lookup?['候选关联',w.boss,w.aliases[0]||w.lookup,w.reason].filter(Boolean).join('　·　'):'';
  $('saveVid').href=w.media.video;
  if(embedded){
    $('saveVid').removeAttribute('download');$('saveVid').target='_blank';$('saveVid').rel='noopener';
    $('saveVid').textContent='查看 WebM ↗';
  }else $('saveVid').download=w.id+'.webm';
  $('saveBlend').hidden=!w.media.blend;
  if(w.media.blend){$('saveBlend').href=w.media.blend;$('saveBlend').download=w.id+'.blend'}else $('saveBlend').removeAttribute('href');
  wantsPlay=true;setSource(preferredSource);
}
function jump(d){const i=filtered.indexOf(current);show(filtered[(i+d+filtered.length)%filtered.length])}
$('like').onclick=()=>toggleFav(current);$('prev').onclick=()=>jump(-1);$('next').onclick=()=>jump(1);$('close').onclick=()=>dialog.close();
film.onclick=readback.onclick=$('play').onclick=toggleFilm;
film.ontimeupdate=film.onseeked=()=>update();
film.onended=()=>{if(current&&film.ended&&!film.loop){wantsPlay=false;syncFilm();if(source==='compare')readback.currentTime=film.currentTime}};
for(const v of [film,readback]){
  v.oncanplay=v.onwaiting=()=>{if(current&&source==='compare'&&wantsPlay)syncFilm()};
  v.onerror=()=>{
    if(!current||!clips().includes(v)||!v.error)return;
    wantsPlay=false;syncFilm();
    $('faultText').textContent=v===readback||source==='native'?'原生包回读加载失败。':'原作视频加载失败。';
    $('fault').hidden=false;
  };
}
$('retry').onclick=()=>show(current);
$('replay').onclick=()=>{setTime(0);wantsPlay=true;syncFilm()};
seek.oninput=()=>seekTo(+seek.value);$('forward').onclick=()=>seekTo(+seek.value+1);$('back').onclick=()=>seekTo(+seek.value-1);
$('rate').onchange=()=>{for(const v of clips())v.defaultPlaybackRate=v.playbackRate=+$('rate').value};
$('repeat').onclick=()=>{const loop=!film.loop;for(const v of clips())v.loop=loop;$('repeat').setAttribute('aria-pressed',loop)};
$('full').onclick=async()=>{
  try{
    if(document.fullscreenElement)await document.exitFullscreen();
    else if($('player').requestFullscreen)await $('player').requestFullscreen();
    else film.webkitEnterFullscreen();
  }catch{$('full').hidden=true}
};
dialog.onclose=()=>{
  current=null;wantsPlay=false;syncFilm();release(film);release(readback);
  source=preferredSource='original';dialog.classList.remove('comparing');$('comparison').hidden=true;
  saveUrl();if(onlyFav)render();syncPlayback();if(openingFocus?.isConnected)openingFocus.focus({preventScroll:true});openingFocus=null;
};
for(const d of [dialog,$('guide')])d.addEventListener('click',e=>{if(e.target!==d)return;const b=d.getBoundingClientRect();if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)d.close()});
document.addEventListener('keydown',e=>{
  if(e.ctrlKey||e.metaKey||e.altKey||e.isComposing||$('guide').open)return;
  if(dialog.open){if(e.target.tagName==='SELECT')return;
    if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();let d=e.key==='ArrowLeft'?-1:1;if(e.shiftKey)jump(d);else seekTo(+seek.value+d)}
    if(e.code==='Space'){e.preventDefault();toggleFilm()}return;
  }
  if(e.target===search){if(e.key==='Escape')search.blur();return}
  if(e.key==='/'){e.preventDefault();search.focus();search.select()}
  if(e.code==='Space'&&!e.target.closest('button,a,select,input')){e.preventDefault();$('toggle').click()}
});
document.addEventListener('visibilitychange',()=>{if(dialog.open)syncFilm();syncPlayback()});
window.addEventListener('pageshow',e=>{if(e.persisted)syncPlayback()});
async function load(manual=false){
  const seq=++loadSeq;grid.setAttribute('aria-busy','true');
  try{let data;
    if(embedded){data=JSON.parse(embedded.textContent);$('refresh').hidden=true}
    else {const res=await fetch('/api/gallery');if(!res.ok)throw Error();data=await res.json()}
    if(seq!==loadSeq)return;
    const hasNative=data.items.some(w=>w.native);
    $('nativeOnly').hidden=!hasNative;$('nativeHelp').hidden=!hasNative;
    if(!hasNative)onlyNative=false;
    catalog=data.catalog;$('catalog').hidden=!catalog;failed=false;
    items=data.items.map((w,i)=>({...w,num:i+1,index:compact([w.id,w.zh,w.en,w.boss,...w.aliases,...w.tags,...w.labels,'#'+String(i+1).padStart(3,'0')].join(' / '))}));
    makeFilters();render();if(manual)notify('已刷新，共 '+items.length+' 件作品');
    else{const selected=filtered.find(w=>w.id===fromUrl.get('work'));if(selected){
      const mode=fromUrl.get('source');
      if(selected.native&&sourceModes.includes(mode))preferredSource=mode;
      show(selected);
    }}
  }catch{failed=true;if(items.length)notify('刷新失败，已保留当前作品');else render()}
  finally{grid.setAttribute('aria-busy','false')}
}
$('refresh').onclick=()=>load(true);load();
