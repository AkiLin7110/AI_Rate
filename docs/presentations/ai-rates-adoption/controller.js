/* === PRESENTATION CONTROLLER: fixed stage, keyboard, touch and wheel === */
class SlidePresentation {
  constructor() {
    this.slides=[...document.querySelectorAll('.slide')];
    this.currentSlide=0; this.stage=document.getElementById('deckStage');
    this.setupStageScale(); this.setupKeyboardNav(); this.setupTouchNav();
    document.getElementById('prev').onclick=()=>this.showSlide(this.currentSlide-1);
    document.getElementById('next').onclick=()=>this.showSlide(this.currentSlide+1);
    document.getElementById('tocOpen').onclick=()=>document.getElementById('toc').showModal();
    document.getElementById('tocClose').onclick=()=>document.getElementById('toc').close();
    document.querySelectorAll('[data-goto]').forEach(button=>button.onclick=()=>{this.showSlide(Number(button.dataset.goto)-1);document.getElementById('toc').close();});
    document.getElementById('notesOpen').onclick=()=>this.openNotes();
    document.getElementById('fullscreen').onclick=()=>this.fullscreen();
    let lastWheel=0;
    addEventListener('wheel',event=>{
      if(editor.isActive||document.getElementById('toc').open||Math.abs(event.deltaY)<20)return;
      event.preventDefault();if(Date.now()-lastWheel<650)return;lastWheel=Date.now();
      this.showSlide(this.currentSlide+Math.sign(event.deltaY));
    },{passive:false});
    addEventListener('hashchange',()=>this.showSlide(this.fromHash(),false));
    this.showSlide(this.fromHash(),false);
  }
  fromHash(){const n=Number(location.hash.slice(1));return Number.isInteger(n)&&n>0?n-1:0;}
  setupStageScale(){const fit=()=>{const scale=Math.min(innerWidth/1920,innerHeight/1080);this.stage.style.transform=`translate(${(innerWidth-1920*scale)/2}px,${(innerHeight-1080*scale)/2}px) scale(${scale})`;};addEventListener('resize',fit);fit();}
  showSlide(index,update=true){
    this.currentSlide=Math.max(0,Math.min(index,this.slides.length-1));
    this.slides.forEach((slide,i)=>{const active=i===this.currentSlide;slide.classList.toggle('active',active);slide.classList.toggle('visible',active);slide.setAttribute('aria-hidden',String(!active));});
    document.getElementById('counter').textContent=this.currentSlide<14?`${this.currentSlide+1}/14 主報告`:`${this.currentSlide-13}/25 BACKUP`;
    document.title=`${this.currentSlide+1} · AI_Rates 交易室推廣提案`;
    if(update)history.replaceState(null,'',`#${this.currentSlide+1}`);
  }
  setupKeyboardNav(){addEventListener('keydown',event=>{
    const textTarget=event.target.closest?.('[contenteditable=true],input,textarea,select');
    if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='s'){event.preventDefault();editor.save();return;}
    if(textTarget)return;
    if(document.getElementById('toc').open)return;
    if(['ArrowRight','ArrowDown',' ','PageDown'].includes(event.key)){event.preventDefault();this.showSlide(this.currentSlide+1);}
    if(['ArrowLeft','ArrowUp','PageUp'].includes(event.key)){event.preventDefault();this.showSlide(this.currentSlide-1);}
    if(event.key==='Home'){event.preventDefault();this.showSlide(0);}
    if(event.key==='End'){event.preventDefault();this.showSlide(this.slides.length-1);}
    if(event.key.toLowerCase()==='b')this.showSlide(14);
    if(event.key.toLowerCase()==='g')document.getElementById('toc').showModal();
    if(event.key.toLowerCase()==='p')this.openNotes();
    if(event.key.toLowerCase()==='f')this.fullscreen();
    if(event.key.toLowerCase()==='e')editor.toggleEditMode();
  });}
  setupTouchNav(){let start=null;addEventListener('touchstart',event=>{if(editor.isActive||document.getElementById('toc').open)return;start={x:event.changedTouches[0].clientX,y:event.changedTouches[0].clientY};},{passive:true});addEventListener('touchend',event=>{if(!start)return;const x=event.changedTouches[0].clientX-start.x,y=event.changedTouches[0].clientY-start.y;if(Math.abs(x)>45&&Math.abs(x)>Math.abs(y))this.showSlide(this.currentSlide+(x<0?1:-1));start=null;},{passive:true});}
  openNotes(){window.open(`speaker-notes.html#s${this.currentSlide+1}`,'rates-speaker-notes');}
  fullscreen(){if(document.fullscreenElement)document.exitFullscreen?.().catch(()=>{});else document.documentElement.requestFullscreen?.().catch(()=>{});}
}
/* === INLINE EDITOR: local autosave, explicit standalone HTML download === */
class InlineEditor {
  constructor(){
    this.isActive=false;this.key='ai-rates-adoption-2026-12-11-v1';
    this.elements=[...document.querySelectorAll('[data-edit]')];
    let saved={};try{saved=JSON.parse(localStorage.getItem(this.key)||'{}');}catch{}
    this.elements.forEach(element=>{if(typeof saved[element.dataset.edit]==='string')element.innerHTML=saved[element.dataset.edit];element.addEventListener('input',()=>this.persist());});
    document.getElementById('editToggle').onclick=()=>this.toggleEditMode();
    document.getElementById('saveEdit').onclick=()=>this.save();
    const hotzone=document.querySelector('.edit-hotzone'),toggle=document.getElementById('editToggle');let timeout;
    const show=()=>{clearTimeout(timeout);toggle.classList.add('show');};
    const hide=()=>{timeout=setTimeout(()=>{if(!this.isActive)toggle.classList.remove('show');},400);};
    hotzone.addEventListener('mouseenter',show);toggle.addEventListener('mouseenter',show);
    hotzone.addEventListener('mouseleave',hide);toggle.addEventListener('mouseleave',hide);
    hotzone.onclick=()=>this.toggleEditMode();
  }
  toggleEditMode(){this.isActive=!this.isActive;document.body.classList.toggle('editing',this.isActive);document.getElementById('editToggle').classList.toggle('active',this.isActive);document.getElementById('editToggle').textContent=this.isActive?'完成編輯 E':'編輯文字 E';this.elements.forEach(element=>{element.contentEditable=String(this.isActive);});}
  persist(){try{localStorage.setItem(this.key,JSON.stringify(Object.fromEntries(this.elements.map(element=>[element.dataset.edit,element.innerHTML]))));}catch{}}
  save(){
    this.persist();const copy=document.documentElement.cloneNode(true);
    copy.querySelectorAll('[contenteditable]').forEach(element=>element.removeAttribute('contenteditable'));
    copy.querySelector('body').classList.remove('editing');copy.querySelector('#editToggle').classList.remove('active','show');copy.querySelector('#editToggle').textContent='編輯文字 E';
    const blob=new Blob(['<!doctype html>\n'+copy.outerHTML],{type:'text/html;charset=utf-8'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='AI_Rates_交易室推廣簡報.html';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
  }
}
const editor=new InlineEditor();
const deck=new SlidePresentation();
window.deck=deck;
