import test from 'node:test';
import assert from 'node:assert/strict';

// A deterministic DOM + media/fetch harness. No permission prompts or real network.
class NodeStub extends EventTarget {
    constructor(tag='') { super(); this.tag=tag; this.children=[]; this.attrs={}; this.dataset={}; this.classList={toggle(){}};this.value='';this.hidden=false;this.disabled=false;this.textContent=''; }
    setAttribute(k,v){this.attrs[k]=String(v);}
    append(...children){this.children.push(...children);}
    replaceChildren(...children){this.children=children;}
    click(){if(!this.disabled)this.dispatchEvent(new Event('click'));}
    focus(){} setPointerCapture(){} setSelectionRange(){}
}
const doc=new NodeStub('document');doc.documentElement=new NodeStub('html');doc.createElement=t=>new NodeStub(t);doc.createElementNS=(_,t)=>new NodeStub(t);doc.createTextNode=t=>String(t);doc.hidden=false;
globalThis.Node=NodeStub;globalThis.document=doc;globalThis.window={};globalThis.matchMedia=()=>({matches:false,addEventListener(){}});globalThis.confirm=()=>true;
let streamCount=0, stopCount=0, resolvePermission;
const newStream=()=>({getTracks:()=>[{stop(){stopCount++;}}]});
Object.defineProperty(globalThis,'navigator',{configurable:true,value:{mediaDevices:{getUserMedia:()=>{streamCount++;return resolvePermission ? new Promise(r=>{const callback=resolvePermission;resolvePermission=()=>r(newStream());callback();}) : Promise.resolve(newStream());}}}});
class Recorder extends EventTarget {
    static isTypeSupported(){return true;}
    constructor(){super();this.state='inactive';this.mimeType='audio/webm';}
    start(){this.state='recording';}
    stop(){this.state='inactive';const chunk=new Event('dataavailable');chunk.data=new Blob(['synthetic audio'],{type:'audio/webm'});this.dispatchEvent(chunk);queueMicrotask(()=>this.dispatchEvent(new Event('stop')));}
}
globalThis.MediaRecorder=window.MediaRecorder=Recorder;
let requests=[];
globalThis.fetch=async (url, opts)=>{requests.push({url,opts});return new Response(JSON.stringify(url.includes('attachments')?{text:'Синтетический голос'}:{messages:[{text:'Готово'}]}),{status:200,headers:{'Content-Type':'application/json'}});};
const {chatComposer}=await import('../../app/static/chat-composer.js');
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
function pointer(node,type,id=1){const event=new Event(type,{cancelable:true});Object.defineProperties(event,{pointerType:{value:'touch'},pointerId:{value:id},isPrimary:{value:true}});node.dispatchEvent(event);}
function build(){const drafts=new Map();const c=chatComposer({id:'synthetic',kind:'diagnostic'},{sent:async()=>{},preview(){},clearPreview(){},health:{ai_configured:true},chatDrafts:drafts});const mic=c.tools.children.find(n=>n.attrs?.['aria-label']==='Голосовой ввод');return {c,mic,drafts};}

test('mobile hold, release, transcribe and send once; icons have accessible names',async()=>{
    requests=[];const {c,mic}=build();
    assert.equal(c.tools.children.filter(n=>n.tag==='button'&&!n.hidden).length,2);
    assert.equal(c.send.hidden,true);
    pointer(mic,'pointerdown');pointer(mic,'pointerup'); // consent, no recording
    c.voiceOptions.children[0].checked=true;c.voiceOptions.children[0].dispatchEvent(new Event('change'));
    assert.equal(streamCount,0);
    pointer(mic,'pointerdown',2);await sleep(290);assert.equal(requests.length,0);
    pointer(mic,'pointerup',2);mic.click();await sleep(30);
    assert.equal(requests.length,2);assert.match(requests[0].url,/attachments\/voice$/);assert.match(requests[1].url,/messages\?intake=true$/);
    assert.equal(JSON.parse(requests[1].opts.body).text,'Синтетический голос');assert.equal(c.textarea.value,'');assert.equal(c.send.hidden,true);c.dispose();
});
test('pointer cancellation stops capture and does not send',async()=>{
    requests=[];const {c,mic}=build();pointer(mic,'pointerdown');pointer(mic,'pointerup');pointer(mic,'pointerdown',2);await sleep(20);pointer(mic,'pointercancel',2);await sleep(10);assert.equal(requests.length,0);assert.equal(c.textarea.value,'');c.dispose();
});
test('release before permission resolves does not start or upload audio',async()=>{
    requests=[];const {c,mic}=build();pointer(mic,'pointerdown');pointer(mic,'pointerup');resolvePermission=()=>{};pointer(mic,'pointerdown',2);pointer(mic,'pointerup',2);const prior=stopCount;resolvePermission();resolvePermission=null;await sleep(10);assert.ok(stopCount>prior);assert.equal(requests.length,0);c.dispose();
});
test('typing swaps mic for send; desktop voice remains review-first',async()=>{
    requests=[];const {c,mic}=build();c.textarea.value='Текст';c.textarea.dispatchEvent(new Event('input'));assert.equal(mic.hidden,true);assert.equal(c.send.hidden,false);c.textarea.value='';c.textarea.dispatchEvent(new Event('input'));assert.equal(mic.hidden,false);mic.click();await sleep(290);mic.click();await sleep(30);assert.equal(requests.length,1);assert.equal(c.textarea.value,'Синтетический голос');assert.equal(c.send.hidden,false);c.dispose();
});

test('mobile review is default: release shows editable transcript, only explicit send submits',async()=>{
    requests=[];const {c,mic}=build();pointer(mic,'pointerdown');pointer(mic,'pointerup');
    pointer(mic,'pointerdown',2);await sleep(290);pointer(mic,'pointerup',2);await sleep(30);
    assert.equal(requests.length,1);assert.equal(c.textarea.value,'Синтетический голос');assert.equal(c.textarea.readOnly,false);
    c.textarea.value='Исправленный текст';c.textarea.dispatchEvent(new Event('input'));c.send.click();await sleep(30);
    assert.equal(requests.length,2);assert.equal(JSON.parse(requests[1].opts.body).text,'Исправленный текст');c.dispose();
});
test('insecure LAN explains HTTPS and does not request microphone',async()=>{
    requests=[];const {c,mic}=build();const prior=streamCount;window.isSecureContext=false;
    mic.click();assert.match(c.status.textContent,/HTTPS/);assert.equal(streamCount,prior);assert.equal(requests.length,0);
    delete window.isSecureContext;c.dispose();
});
test('temporary transcription failure preserves recording for retry without re-recording',async()=>{
    requests=[];const original=globalThis.fetch;let fail=true;
    globalThis.fetch=async (url,opts)=>{if(fail){fail=false;requests.push({url,opts});return new Response(JSON.stringify({detail:'Временно недоступно',retryable:true}),{status:503});}return original(url,opts);};
    try {const {c,mic}=build();mic.click();await sleep(290);mic.click();await sleep(30);
        assert.equal(c.retry.hidden,false);assert.equal(c.textarea.value,'');const prior=streamCount;
        c.retry.click();await sleep(30);assert.equal(c.textarea.value,'Синтетический голос');assert.equal(streamCount,prior);
        assert.equal(requests.length,2);assert.equal(c.retry.hidden,true);c.dispose();
    } finally {globalThis.fetch=original;}
});
