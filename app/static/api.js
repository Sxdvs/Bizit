async function api(path,method='GET',data){let r=await fetch('/api'+path,{method,headers:{'Content-Type':'application/json','X-BizIT-Request':'1'},body:data===undefined?undefined:JSON.stringify(data)});if(r.status===204)return;let j=await r.json();if(!r.ok)throw Error((typeof j.detail==='string'?j.detail:JSON.stringify(j.detail))+(r.headers.get('X-Request-ID')?' · ID: '+r.headers.get('X-Request-ID'):''));return j}

function waitForRetry(seconds, signal) {
    return new Promise((resolve, reject) => {
        if (signal.aborted) { reject(signal.reason); return; }
        const abort = () => {
            clearTimeout(timer);
            reject(signal.reason);
        };
        const timer = setTimeout(() => {
            signal.removeEventListener('abort', abort);
            resolve();
        }, seconds * 1000);
        signal.addEventListener('abort', abort, {once:true});
    });
}

export { api, waitForRetry };
