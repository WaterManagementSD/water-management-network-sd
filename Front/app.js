'use strict';
const $ = id => document.getElementById(id);
const paths = {
  network:'M4 10V4h6v6z M14 20v-6h6v6z M4 20v-6h6v6z M14 10V4h6v6z',
  check:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M8 12l3 3 5-6',
  drop:'M12 2C10 6 5 10 5 15a7 7 0 0 0 14 0c0-5-5-9-7-13Z M9 15q0 2 2 3',
  alert:'M10.3 4a2 2 0 0 1 3.4 0l8 14a2 2 0 0 1-1.7 3H4a2 2 0 0 1-1.7-3Z M12 9v5m0 3v.1',
  sync:'M20 5v6h-6 M4 19v-6h6 M20 11a8 8 0 0 0-15-3 M4 13a8 8 0 0 0 15 3',
  search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6',
  close:'M6 6l12 12M6 18L18 6', next:'M9 6l6 6-6 6',
  sun:'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0 M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2 M20 4l-2 2M6 18l-2 2',
  cloud:'M6 18a4 4 0 0 1-.2-8A6 6 0 0 1 17.6 9a4.5 4.5 0 1 1 .4 9Z',
  rain:'M6 15a4 4 0 0 1 0-8A6 6 0 0 1 17 7a4 4 0 0 1 1 8M9 15l-2 5m7-5-2 5m5-2-1 3'
};
function icon(key){
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  const p=document.createElementNS(svg.namespaceURI,'path');
  p.setAttribute('d',paths[key]);
  for(const [k,v] of Object.entries({viewBox:'0 0 24 24',width:18,height:18,fill:'none',stroke:'currentColor','stroke-width':1.8,'stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':true})) svg.setAttribute(k,v);
  svg.append(p);
  return svg;
}
document.querySelectorAll('[data-icon]').forEach(x=>x.append(icon(x.dataset.icon)));
const statuses={
  AVAILABLE:['Disponible','green'],WATERING:['En riego','blue'],LEAK:['Fuga','red'],
  OUT_OF_SERVICE:['Fuera de servicio','amber'],DISCONNECTED:['Desconectada','gray'],
  IDLE:['Sin riego','gray'],CONNECTED:['Conectado','green']
};
const climate={Clear:'Despejado',Clouds:'Nublado',Rain:'Lluvia',Drizzle:'Llovizna',Thunderstorm:'Tormenta',Snow:'Nieve',Mist:'Bruma',Fog:'Niebla',Haze:'Calima'};
const state={stations:null,operators:null,events:null,systemErrors:[]};
const errors={},last={},historyLog=[];
let view='stations',selected=null,timer,busy=false,sending=false;
const fmt=new Intl.NumberFormat('es-ES',{maximumFractionDigits:2});
const measure=(n,u)=>n==null?'—':fmt.format(n)+' '+u;
const yes=v=>v==null?'Sin datos':v?'Sí':'No';
const time=()=>new Date().toLocaleTimeString('es-ES',{hour12:false});
const label=s=>statuses[s]?.[0]||s||'Sin datos';
const issue=w=>['LEAK','OUT_OF_SERVICE','DISCONNECTED'].includes(w.status)||w.weather?.alert;
const condition=w=>climate[w?.condition]||w?.condition||'Sin datos';
function node(tag,text,cls){
  const n=document.createElement(tag);
  if(text!=null)n.textContent=text;
  if(cls)n.className=cls;
  return n;
}
function clock(){
  $('clock').textContent=time();
  $('date').textContent=new Date().toLocaleDateString('es-ES',{dateStyle:'full'});
}
clock();setInterval(clock,1000);
function eventLog(message){
  historyLog.unshift({time:new Date().toLocaleString('es-ES'),stamp:Date.now(),message:'Front · '+message});
  historyLog.length=Math.min(150,historyLog.length);
}
function changes(before,after){
  const old=new Map(before.map(w=>[w.id,w]));
  for(const w of after){
    const prev=old.get(w.id);
    if(prev&&prev.status!==w.status)eventLog(w.id+' · '+label(w.status));
    old.delete(w.id);
  }
  for(const id of old.keys())eventLog(id+' · Ha dejado de aparecer en la lista');
}
function badge(status){
  return node('span',view==='operators'&&status==='DISCONNECTED'?'Desconectado':label(status),'badge '+(statuses[status]?.[1]||'gray'));
}
function table(rows){
  const stations=view==='stations';
  const columns=stations?['Estación','Estado','Caudal','Volumen','Operario','Clima','Órdenes','']:['Operario','Actividad','Estación'];
  const grid=node('table');
  const head=grid.createTHead().insertRow();
  columns.forEach(c=>head.append(node('th',c)));
  const body=grid.createTBody();
  for(const w of rows){
    const tr=body.insertRow();
    function cell(...items){
      const td=tr.insertCell();
      td.dataset.label=columns[td.cellIndex];
      td.append(...items);
      return td;
    }
    if(!stations){
      cell(node('b',w.id));cell(badge(w.status));cell(w.ws_id||'—');
      continue;
    }
    tr.dataset.id=w.id;
    cell(node('b',w.id),node('small',w.location));
    cell(badge(w.status));
    cell(measure(w.flow,'L/min'));cell(measure(w.accumulated_volume,'L'));cell(w.operator||'—');
    const met=w.weather;
    if(!met)cell('Sin datos');
    else{
      const k=met.condition==='Clear'?'sun':['Drizzle','Thunderstorm','Rain'].includes(met.condition)?'rain':'cloud';
      const weather=node('div',null,'weather '+k);
      weather.append(icon(k),measure(met.temp_c,'°C'));
      const city=met.city&&met.city!==w.location?met.city+' · ':'';
      cell(weather,node('small',city+(met.alert?'Alerta · ':'')+condition(met),met.alert?'danger':''));
    }
    const controls=node('div',null,'controls');
    for(const [key,title] of Object.entries(actions)){
      const btn=node('button',title,key);
      btn.dataset.cmd=key;
      btn.setAttribute('aria-label',title+' · '+w.id);
      const reason=blocked(w,key);
      btn.disabled=!!reason;
      btn.title=reason||title+' · '+w.id;
      btn.onclick=()=>order(w,key);
      controls.append(btn);
    }
    cell(controls).className='orders';
    const button=node('button','Detalles');
    button.setAttribute('aria-label','Detalles de '+w.id);
    button.append(icon('next'));cell(button);
    tr.onclick=e=>{if(!e.target.closest('.orders'))openStation(w.id);};
  }
  return grid;
}
function render(){
  const query=$('query').value.trim().toLowerCase();
  const status=$('filter').value;
  const data=view==='log'?[...(state.events||[]),...historyLog].sort((a,b)=>b.stamp-a.stamp):state[view];
  const rows=(data||[]).filter(w=>{
    const values=view==='log'?[w.message,w.time]:[w.id,w.name,w.location,w.weather?.city,w.operator,w.ws_id];
    return values.join(' ').toLowerCase().includes(query)&&(!status||(status==='issues'?issue(w):w.status===status));
  });
  let content;
  if(!rows.length)content=node('div',!data?(errors[view]?'Datos no disponibles':'Consultando la central…'):query||status?'Sin coincidencias':view==='log'?(state.events?'Sin eventos registrados.':'Consultando eventos…'):view==='stations'?'No hay estaciones registradas en la lista.':'Todavía no hay operarios.','empty');
  else if(view==='log'){
    content=node('div');
    for(const entry of rows){
      const item=node('div',null,'event');
      item.append(node('time',entry.time),node('span',entry.message));content.append(item);
    }
  }else content=table(rows);
  const cmd=document.activeElement?.dataset.cmd;
  const focus=document.activeElement?.closest('tr')?.dataset.id;
  $('content').replaceChildren(content);
  if(focus)Array.from(content.querySelectorAll('tr[data-id]')).find(el=>el.dataset.id===focus)?.querySelector(cmd?'[data-cmd="'+cmd+'"]':'td:last-child button')?.focus({preventScroll:true});
  $('count').textContent=rows.length+' de '+(data?.length||0)+' '+({stations:'estaciones',operators:'operarios',log:'eventos'})[view];
  updateTime();
}
function updateTime(){
  const key=view==='log'?'events':view;
  $('updated').textContent=last[key]?'Última lectura · '+last[key]:'';
}
function switchView(key){
  view=key;
  document.querySelectorAll('nav button').forEach(b=>{
    if(b.dataset.view===view)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');
  });
  $('title').textContent={stations:'Estaciones de riego',operators:'Operarios de campo',log:'Actividad de Central y del Front'}[view];
  $('query').value='';
  $('query').placeholder={stations:'Buscar estación o ciudad',operators:'Buscar operario o estación',log:'Buscar evento'}[view];
  const keys=view==='stations'?['AVAILABLE','WATERING','OUT_OF_SERVICE','LEAK','DISCONNECTED','issues']:['WATERING','IDLE','CONNECTED','DISCONNECTED'];
  $('filter').hidden=view==='log';
  $('filter').replaceChildren(new Option('Todos los estados',''),...keys.map(k=>new Option(k==='issues'?'Con incidencias':view==='operators'&&k==='DISCONNECTED'?'Desconectado':label(k),k)));
  render();
}
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>switchView(b.dataset.view));
$('query').oninput=render;
$('filter').onchange=render;
function openStation(id){
  selected=id;
  $('name').textContent=id;
  details();$('detail').showModal();
}
function details(){
  const w=state.stations?.find(x=>x.id===selected);

  if(!w){$('info').textContent='Estación no disponible';return;}
  const met=w.weather;
  const dl=node('dl');
  const fields=[
    ['Localización',w.location],['Estado',label(w.status)],['Registrada',yes(w.registered)],['Activa',yes(w.active)],
    ['Token',w.token?'••••'+String(w.token).slice(-4)+' · '+(w.token_status||'Sin datos'):w.token_status||'Sin datos'],
    ['Caducidad',w.token_expiration],['Operario',w.operator],['Caudal',measure(w.flow,'L/min')],
    ['Volumen',measure(w.accumulated_volume,'L')],['Ciudad consultada',met?.city],
    ['Clima',met?measure(met.temp_c,'°C')+' · '+condition(met):'Sin datos'],['Alerta meteorológica',yes(met?.alert)]
  ];
  for(const [key,value] of fields){
    const row=node('div');row.append(node('dt',key),node('dd',value||'—'));dl.append(row);
  }
  const items=[dl];

  const revoke=node('button',w.active?'Revocar / Restaurar clave':'Sin clave simétrica activa','danger-btn');
  revoke.type='button';
  revoke.disabled=!w.active||!!errors.stations;
  revoke.onclick=async()=>{
    if(!confirm('¿Revocar la clave simétrica de '+w.id+'? La estación pasará a Fuera de servicio y deberá reautenticarse desde el Monitor.'))return;
    revoke.disabled=true;
    revoke.textContent='Revocando clave…';
    try{
      const response=await fetch('/api/action',{
        method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({ws_id:w.id,action:'REVOKE_KEY'}),
        signal:AbortSignal.timeout(8000)
      });
      const result=await response.json();
      eventLog(w.id+' · '+(result.msg||(response.ok?'Clave revocada.':'No se pudo revocar la clave.')));
      alert(result.msg||(response.ok?'Clave revocada correctamente.':'No se pudo revocar la clave.'));
      if(response.ok){refresh();return;}
    }catch{
      alert('No se pudo contactar con la central.');
    }
    revoke.disabled=!w.active;
    revoke.textContent=w.active?'Revocar / Restaurar clave':'Sin clave simétrica activa';
  };
  items.push(revoke);

  if(w.status==='DISCONNECTED'){
    const del=node('button','Eliminar estación','danger-btn');
    del.type='button';
    del.onclick=async()=>{
      if(!confirm('¿Eliminar la estación '+w.id+' de la base de datos?'))return;
      del.disabled=true;
      del.textContent='Eliminando…';
      try{
        const response=await fetch('/api/action',{
          method:'POST',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify({ws_id:w.id,action:'DELETE'}),
          signal:AbortSignal.timeout(8000)
        });
        const result=await response.json();
        eventLog(w.id+' · '+(result.msg||(response.ok?'Estación eliminada.':'No se pudo eliminar.')));
        if(response.ok){$('detail').close();refresh();return;}
        alert(result.msg||'No se pudo eliminar la estación.');
      }catch{
        alert('No se pudo contactar con la central.');
      }
      del.disabled=false;
      del.textContent='Eliminar estación';
    };
    items.push(del);
  }
  $('info').replaceChildren(...items);
}
const actions={START:'Regar',STOP:'Bloquear',ACTIVATE:'Activar',SET_FLOW:'Caudal'};
let action,submitted;
function blocked(w,key){
  if(!w)return 'La estación ya no está disponible.';
  if(errors.stations)return 'Sin conexión con la central.';
  if(w.weather?.alert&&['ACTIVATE','START'].includes(key))return 'Alerta meteorológica activa.';
  if(key==='START'&&w.status!=='AVAILABLE')return 'La estación debe estar disponible.';
  if(key==='ACTIVATE'&&w.status!=='OUT_OF_SERVICE')return 'Solo se puede activar una estación fuera de servicio.';
  if(key==='ACTIVATE'&&!w.active)return 'Clave simétrica revocada. Reautentica desde el Monitor.';
  if(key==='STOP'&&!['AVAILABLE','LEAK','WATERING'].includes(w.status))return 'No se puede bloquear en este estado.';
  if(key==='SET_FLOW'&&w.status!=='WATERING')return 'El caudal se ajusta durante el riego.';
  return '';
}
function order(w,key){
  selected=w.id;action=key;submitted=false;
  const flow=key==='SET_FLOW';
  $('orderTitle').textContent=flow?'Ajustar caudal':actions[key]+' estación';
  $('target').textContent=w.id+' · '+w.location;
  $('amount').hidden=!flow&&key!=='START';
  $('unit').textContent=flow?'Caudal (L/min)':'Duración (segundos)';
  $('value').step=flow?'0.5':'1';
  $('value').value=flow&&w.flow>0?w.flow:10;
  $('presets').hidden=!flow;
  $('result').textContent='';
  $('send').textContent=flow?'Aplicar caudal':'Confirmar · '+actions[key];
  updateOrder();
  $('order').showModal();
}
function updateOrder(){
  const reason=blocked(state.stations?.find(w=>w.id===selected),action);
  $('reason').hidden=!reason||submitted;
  $('reason').textContent=reason;
  $('send').disabled=sending||!!reason;
  $('send').hidden=submitted;
  $('cancel').disabled=sending;
  $('value').disabled=sending||submitted||$('amount').hidden;
  for(const btn of document.querySelectorAll('#presets button'))btn.disabled=sending||submitted;
}
document.querySelectorAll('#presets button').forEach(btn=>btn.onclick=()=>{$('value').value=btn.textContent;});
$('close').onclick=()=>$('detail').close();
$('cancel').onclick=()=>$('order').close();
$('order').oncancel=e=>{if(sending)e.preventDefault();};
$('commands').onsubmit=async e=>{
  e.preventDefault();
  updateOrder();
  if($('send').disabled||submitted)return;
  const payload={ws_id:selected,action};
  if(action==='START')payload.duration=$('value').valueAsNumber;
  if(action==='SET_FLOW')payload.flow=$('value').valueAsNumber;
  sending=true;updateOrder();$('result').textContent='Enviando…';
  try{
    const response=await fetch('/api/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal:AbortSignal.timeout(8000)});
    const result=await response.json();
    $('result').textContent=result.msg||(response.ok?'Orden recibida.':'Orden rechazada.');
  }catch{$('result').textContent='No se pudo confirmar la orden. Comprueba el estado antes de repetirla.';}
  eventLog(selected+' · '+$('result').textContent);
  sending=false;submitted=true;updateOrder();refresh();
};
function centralEvents(rows){
  const events=new Map();
  for(const row of rows){
    if(!row||!(Number.isInteger(row.id)||typeof row.id==='string')||
       !['timestamp','actor','event_type','description'].every(k=>typeof row[k]==='string'))
      throw Error('Evento inválido');
    const stamp=Date.parse(row.timestamp.replace(' ','T'));
    if(!Number.isFinite(stamp))throw Error('Fecha de evento inválida');
    const who = row.ip ? `${row.actor} (${row.ip})` : row.actor;
    events.set(String(row.id),{
      id:String(row.id),stamp,time:row.timestamp,
      message:[who,row.event_type,row.description].join(' · ')
    });
  }
  return [...events.values()];
}
async function read(key){
  const title={stations:'Estaciones',operators:'Operarios',events:'Actividad'}[key];
  try{
    const response=await fetch('/api/'+key,{cache:'no-store',signal:AbortSignal.timeout(7500)});
    if(!response.ok)throw Error('HTTP '+response.status);
    const data=await response.json();
    if(!Array.isArray(data))throw Error('Respuesta inválida');
    const rows=key==='events'?centralEvents(data):data;
    if(!rows.every(w=>w&&typeof w.id==='string'))throw Error('Respuesta inválida');
    const changed=JSON.stringify(rows)!==JSON.stringify(state[key]);
    if(errors[key])eventLog(title+' · Conexión recuperada');
    delete errors[key];
    last[key]=time();
    if(changed){
      if(key==='stations'){changes(state[key]||[],rows);}
      state[key]=rows;
    }
    return changed;
  }catch(error){
    const msg=title+' · Consulta fallida ('+error.message+'). '+(last[key]?'Últimos datos de las '+last[key]+'.':'');
    if(!errors[key])eventLog(msg);
    errors[key]=msg;
    return false;
  }
}
async function readSystemErrors(){
  try{
    const response=await fetch('/api/errors',{cache:'no-store',signal:AbortSignal.timeout(7500)});
    if(!response.ok)return;
    const data=await response.json();
    if(Array.isArray(data)){
      state.systemErrors=data.map(e=>typeof e==='string'?e:e.message).filter(Boolean);
    }
  }catch{}
}
async function refresh(){
  if(busy)return;
  busy=$('refresh').disabled=true;clearTimeout(timer);
  try{
    const previous=JSON.stringify(errors);
    const prevSys=JSON.stringify(state.systemErrors);
    const result=await Promise.all(['stations','operators','events'].map(read));
    await readSystemErrors();
    const failed=Object.values(errors);
    const allWarnings=[...failed,...(state.systemErrors||[])];
    $('warning').hidden=!allWarnings.length;
    $('warning').textContent=allWarnings.join(' · ');
    $('sync').textContent=failed.length===3?'Sin conexión':failed.length?'Datos parciales':'En línea';
    $('sync').className=failed.length?'':'live';
    if(result.some(Boolean)||view==='log'||previous!==JSON.stringify(errors)||prevSys!==JSON.stringify(state.systemErrors))render();else updateTime();
    if($('detail').open)details();
    if($('order').open)updateOrder();
  }finally{
    busy=$('refresh').disabled=false;
    timer=setTimeout(refresh,2000);
  }
}
$('refresh').onclick=refresh;
switchView('stations');refresh();