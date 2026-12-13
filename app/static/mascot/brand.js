import {logoArtwork} from './logo-art.js?v=36';
import {BizAI} from './bizai.js?v=36';
import {makeMascotInteractive} from './interactions.js?v=36';
import {artwork} from './artwork.js?v=36';
let activeFlight=null;
export function makeBrand({interactive=false}={}) {
    const node=document.createElement('div');node.className='brand brand-vector'+(interactive?' brand-entrance':'');
    node.innerHTML=logoArtwork;
    const host=document.createElement(interactive?'button':'span');host.className='brand-mascot';
    if(interactive){host.type='button';host.setAttribute('aria-label','Разбудить БИЗИ');}
    else host.setAttribute('aria-hidden','true');
    node.append(host);
    if(!interactive){
        // Static mark has no observers or event handlers; theme switches are handled by CSS.
        for(const theme of ['light','dark']){
            const art=document.createElement('span');art.className='brand-static-'+theme;
            const image=artwork[theme].joy.replace(/id="([^"]+)"/g, 'id="brand-'+theme+'-$1"').replace(/url\(#([^)]*)\)/g,'url(#brand-'+theme+'-$1)');
            // Different brand instances must not share SVG paint-server IDs.
            const prefix='mark-'+(++brandSerial)+'-';art.innerHTML=image.replace(/brand-(light|dark)-/g,prefix);host.append(art);
        }
        return {node};
    }
    const mascot=new BizAI(host,{state:'sleep'}), motion=makeMascotInteractive(host,mascot,{sleep:true});
    return {node,mascot,motion,dispose(){motion.dispose();mascot.destroy();},prepare(){motion.lock();mascot.setState('joy');const r=mascot.root.getBoundingClientRect();return {left:r.left,top:r.top,width:r.width,height:r.height};},recover(){mascot.setState('error');motion.unlock();}};
}
let brandSerial=0;
export function cancelFlight(){activeFlight?.cleanup();activeFlight=null;}
export function stageMascot(origin){
    cancelFlight();
    if(!origin||!origin.width||!origin.height||matchMedia('(prefers-reduced-motion: reduce)').matches||document.hidden)return;
    const flyer=document.createElement('div');flyer.className='mascot-flight';flyer.setAttribute('aria-hidden','true');
    Object.assign(flyer.style,{left:origin.left+'px',top:origin.top+'px',width:origin.width+'px',height:origin.height+'px'});
    document.body.append(flyer);const mascot=new BizAI(flyer,{state:'joy'});
    let target,anim,closed=false;
    const cleanup=()=>{if(closed)return;closed=true;clearTimeout(timer);anim?.cancel();mascot.destroy();flyer.remove();target?.classList.remove('mascot-arriving');window.removeEventListener('pagehide',cleanup);window.removeEventListener('resize',cleanup);if(activeFlight?.cleanup===cleanup)activeFlight=null;};
    const timer=setTimeout(cleanup,10000);
    activeFlight={origin,cleanup,land(destination){
        if(closed)return;
        target=destination;
        const to=target.getBoundingClientRect();if(!to.width||!to.height){cleanup();return;}
        target.classList.add('mascot-arriving');
        const dx=to.left-origin.left,dy=to.top-origin.top,scale=to.width/origin.width;
        anim=flyer.animate([{transform:'translate(0,0) scale(1)'},{transform:`translate(${dx*.35}px,${dy*.35-55}px) scale(1.12)`,offset:.35},{transform:`translate(${dx}px,${dy}px) scale(${scale})`}],{duration:760,easing:'cubic-bezier(.22,.74,.24,1)',fill:'forwards'});
        anim.onfinish=cleanup;anim.oncancel=cleanup;
    }};
    window.addEventListener('pagehide',cleanup,{once:true});window.addEventListener('resize',cleanup,{once:true});
}
export function landMascot(origin,target){
    if(!origin||!target){cancelFlight();return;}
    if(matchMedia('(prefers-reduced-motion: reduce)').matches||document.hidden){cancelFlight();return;}
    // Keep the same mascot visible while the destination's data loads.
    if(!activeFlight||activeFlight.origin!==origin)stageMascot(origin);
    activeFlight?.land(target);
}
