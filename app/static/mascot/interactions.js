// Pointer tracking is presentation-only; never alters requests, identity, or chat state.
export function makeMascotInteractive(host, mascot, {sleep=false}={}) {
    const life=new AbortController(), options={signal:life.signal};
    let timer, reaction, sleeping=sleep, locked=false;
    function rest(){if(sleeping && !locked && ['idle','curious','joy'].includes(mascot.state))mascot.setState('sleep');}
    function wake(){if(mascot.state==='sleep')mascot.setState('idle');if(sleeping){clearTimeout(timer);timer=setTimeout(rest,5000);}}
    function aim(event){
        if(locked||mascot.motion.matches||document.hidden||!host.isConnected)return;
        wake(); if(!['idle','curious'].includes(mascot.state))return;
        const r=mascot.root.getBoundingClientRect();
        const dx=event.clientX-(r.left+r.width/2),dy=event.clientY-(r.top+r.height/2);
        mascot.setGaze(Math.max(-6,Math.min(6,dx/45)),Math.max(-5,Math.min(5,dy/45)));
    }
    document.addEventListener('pointermove',aim,{...options,passive:true});
    host.addEventListener('pointerenter',()=>{wake();if(!locked&&mascot.state==='idle')mascot.setState('curious');},options);
    host.addEventListener('pointerleave',()=>{if(!locked&&mascot.state==='curious')mascot.setState('idle');mascot.setGaze();},options);
    host.addEventListener('focusin',wake,options);
    host.addEventListener('click',()=>{if(locked||!['idle','curious','sleep'].includes(mascot.state))return;mascot.setState('joy');clearTimeout(reaction);reaction=setTimeout(()=>{if(mascot.state==='joy')mascot.setState('idle');if(sleeping){clearTimeout(timer);timer=setTimeout(rest,5000);}},1000);},options);
    return {wake, unlock(){locked=false;wake();}, lock(){locked=true;clearTimeout(timer);clearTimeout(reaction);}, celebrate(){mascot.setState('done');}, cancelCelebration(){if(mascot.state==='done')mascot.setState('idle');},dispose(){life.abort();clearTimeout(timer);clearTimeout(reaction);}};
}
