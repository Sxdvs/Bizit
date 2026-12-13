import {artwork, states} from './artwork.js?v=36';
let serial=0;
export const mascotStates=states;
export const canonicalState = state => state==='done' ? 'success' : state==='pdf' ? 'file' : states.includes(state) ? state : 'idle';
export class BizAI {
    constructor(host, {state='idle', theme=null}={}) {
        this.root=document.createElement('span');
        this.root.className='bizai'; this.root.setAttribute('aria-hidden','true');
        this.host=host; this.prefix='bizai-'+(++serial)+'-';
        this.motion=matchMedia('(prefers-reduced-motion: reduce)');
        this.themeOverride=theme; this.theme=theme || this.currentTheme();
        this.state=state; this.paint(); host.append(this.root);
        this.observer=new MutationObserver(()=>{if(!this.themeOverride) this.applyTheme(this.currentTheme());});
        this.observer.observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
    }
    currentTheme(){return document.documentElement.dataset.theme==='dark'?'dark':'light';}
    paint(){
        this.root.dataset.state=this.state;
        this.root.innerHTML=artwork[this.theme][canonicalState(this.state)];
        const svg=this.root.querySelector('svg');
        const ids=new Map();
        for(const node of svg.querySelectorAll('[id]')) {const old=node.id;node.id=this.prefix+old;ids.set(old,node.id);}
        for(const node of svg.querySelectorAll('*')) for(const attr of [...node.attributes]) if(attr.value.includes('url(#')) attr.value=attr.value.replace(/url\(#([^)]*)\)/g,(m,id)=>ids.has(id)?`url(#${ids.get(id)})`:m);
        const eyes=svg.querySelector('.eyes');
        if(eyes){const g=document.createElementNS(svg.namespaceURI,'g');eyes.before(g);g.append(eyes);this.gaze=g;}
        else this.gaze=null;
        this.eyes=eyes;this.mouth=svg.querySelector('.mouth');
    }
    applyTheme(theme){if(theme!==this.theme){this.theme=theme;this.paint();}}
    setTheme(theme){this.themeOverride=theme;this.applyTheme(theme);}
    setState(state){if(this.dead||this.state===state)return;this.state=state;this.paint();}
    setGaze(x=0,y=0){if(!this.motion.matches && this.gaze) this.gaze.setAttribute('transform',`translate(${x} ${y})`);}
    blink(){if(this.eyes&&!this.motion.matches)this.eyes.animate([{transform:'scaleY(1)'},{transform:'scaleY(.08)'},{transform:'scaleY(1)'}],{duration:270});}
    setMouthLevel(level){if(this.state!=='speaking'||!this.mouth||this.motion.matches)return;this.mouth.style.animation='none';this.mouth.style.transform=`scaleY(${.35+.85*Math.max(0,Math.min(1,Number(level)||0))})`;}
    destroy(){this.dead=true;this.observer.disconnect();this.root.remove();}
}
