const one=s=>document.querySelector(s)
document.querySelectorAll('time').forEach(t=>t.textContent=new Date(+t.dataset.ts*1000).toLocaleString('ru-RU',{dateStyle:'medium',timeStyle:'short'}))
document.querySelectorAll('[data-page]').forEach(a=>{let u=new URL(location.href);u.searchParams.set('p',a.dataset.page);a.href=u})
one('#back')?.addEventListener('click',()=>history.back())
one('#mobile')?.addEventListener('click',()=>one('article').classList.toggle('phone'))
for(const f of document.forms){
 const dt=f.querySelector('[type=datetime-local]')
 if(dt){
 const update=()=>{
 dt.disabled=f.querySelector('[value=now]')?.checked||false
 dt.closest('label').hidden=dt.disabled
 const d=new Date(dt.value)
 dt.setCustomValidity(!dt.disabled && (isNaN(+d)||d<=new Date()||new Date(+d-d.getTimezoneOffset()*60000).toISOString().slice(0,16)!==dt.value)?'Выберите существующее время в будущем':'')
 if(!isNaN(+d))f.elements.when.value=d.toISOString()
 }
 f.querySelector('.zone').textContent=Intl.DateTimeFormat().resolvedOptions().timeZone
 f.addEventListener('input',update);update()
 f.addEventListener('submit',ev=>{update();if(!f.reportValidity())ev.preventDefault()})
 }
 if(/\/(delete|drop|cancel|launch)$/.test(f.action))f.onsubmit=()=>confirm('Подтвердить действие?')
}
const ed=one('#editor'),src=one('#source')
if(ed){
 ed.onpaste=ev=>{ev.preventDefault();document.execCommand('insertText',false,ev.clipboardData.getData('text/plain'))}
 ed.ondrop=ev=>ev.preventDefault()
 for(const [title,cmd,arg] of [['Абзац','formatBlock','p'],['Заголовок','formatBlock','h2'],['Ж','bold'],['К','italic'],['Ч','underline'],['Ссылка','createLink'],['1.','insertOrderedList'],['•','insertUnorderedList'],['Влево','justifyLeft'],['Центр','justifyCenter'],['Вправо','justifyRight'],['↶','undo'],['↷','redo'],['HTML','source']]){
 let b=document.createElement('button');b.type='button';b.textContent=title
 b.onclick=()=>{
 if(cmd==='source'){
 if(!src.hidden){alert('Сохраните HTML для безопасного просмотра');return}
 src.value=ed.innerHTML;src.hidden=false;ed.hidden=true;return
 }
 ed.focus();let value=arg
 if(cmd==='createLink'){value=prompt('URL https://');if(!/^https?:\/\//i.test(value))return}
 document.execCommand(cmd,false,value)
 }
 one('#tools').append(b)
 }
 src.form.onsubmit=()=>{if(src.hidden)src.value=ed.innerHTML}
}
