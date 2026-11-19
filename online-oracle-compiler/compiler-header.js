/* Header disclosure groups retain the existing control event handlers. */
(() => {
  const menus=[...document.querySelectorAll('.compiler-header-menu')];
  function positionPanel(menu) {
    if (!menu.open) return;
    const panel=menu.querySelector('.compiler-header-panel');
    const rect=menu.getBoundingClientRect();
    const left=Math.max(8,Math.min(rect.right-panel.offsetWidth,innerWidth-panel.offsetWidth-8));
    panel.style.left=`${left-rect.left}px`;panel.style.right='auto';
  }
  window.addEventListener('resize',()=>menus.forEach(positionPanel));
  for(const menu of menus){
    const summary=menu.querySelector('summary');
    summary.setAttribute('aria-expanded',String(menu.open));
    menu.addEventListener('toggle',()=>{
      summary.setAttribute('aria-expanded',String(menu.open));
      if(menu.open){menus.forEach(other=>{if(other!==menu)other.open=false;});positionPanel(menu);}
    });
    menu.addEventListener('keydown',event=>{
      if(event.key==='Escape'){event.preventDefault();event.stopPropagation();menu.open=false;summary.focus();}
    });
  }
  document.addEventListener('click',event=>{
    menus.forEach(menu=>{if(!menu.contains(event.target))menu.open=false;});
  });
  document.addEventListener('click',event=>{
    const help=event.target.closest('.compiler-help-menu');
    if(help&&event.target.closest('button'))help.open=false;
  },true);
  document.addEventListener('focusin',event=>{
    menus.forEach(menu=>{if(!menu.contains(event.target))menu.open=false;});
  });
})();
