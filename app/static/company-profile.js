import { tabUrl } from './tab-session.js';
import {api} from './api.js?v=54';
import {el,btn} from './ui.js?v=40';
const fields=[['company','Название',160],['inn','ИНН',12],['website_url','Сайт',2048],['description','О компании',500],['region','Код региона',2],['legal_name','Юридическое название',300],['ogrn','ОГРН / ОГРНИП',15],['kpp','КПП',9],['address','Юридический адрес',300],['okved','ОКВЭД',20],['status','Статус по реестру',30]];
export function companyPanel(initial,onSaved){
    let data=initial.details||{}, sources=initial.sources||{}, revision=null, logo=null;
    const inputs={}, labels={}, status=el('p',{class:'company-status',role:'status'}), preview=el('div',{class:'company-preview'});
    const field=([key,label,max])=>{
        const node=el(key==='description'?'textarea':'input',{maxlength:String(max),...(key==='inn'?{inputmode:'numeric',autocomplete:'off',placeholder:'10 или 12 цифр'}:key==='region'?{inputmode:'numeric',placeholder:'Например, 23'}:key==='website_url'?{type:'text',placeholder:'https://company.ru'}:{} )});
        inputs[key]=node; labels[key]=el('small',{class:'company-source'}); node.value=data[key]||'';
        return el('label',{class:'company-field'+(['company','description','legal_name','address'].includes(key)?' wide':'')},el('span',{},label),node,labels[key]);
    };
    const basic=el('div',{class:'company-fields'},...fields.slice(0,4).map(field));
    const extra=el('details',{class:'company-extra'},el('summary',{},'Реквизиты и сведения из реестра'),el('div',{class:'company-fields'},...fields.slice(4).map(field)));
    const refresh=()=>{for(const [key] of fields){inputs[key].value=data[key]||'';labels[key].textContent=sources[key]||'';}};
    const collect=()=>Object.fromEntries(fields.map(([key])=>[key,inputs[key].value.trim()]).filter(([,v])=>v));
    const normalize=()=>{let url=inputs.website_url.value.trim();if(url&&!/^[a-z][a-z0-9+.-]*:/i.test(url))inputs.website_url.value='https://'+url;};
    async function action(fn){find.disabled=save.disabled=true;try{await fn();}catch(e){status.textContent=e.message;}finally{find.disabled=save.disabled=false;}}
    const lookup=()=>action(async()=>{
        normalize();status.textContent='Получаем сведения…';revision=null;logo=null;preview.replaceChildren();
        const r=await api('/me/company/preview','POST',{inn:inputs.inn.value.trim(),website_url:inputs.website_url.value.trim(),region:inputs.region.value.trim()});
        revision=r.revision;const proposals=[];
        for(const [key,label] of fields){const value=r.details[key];if(!value)continue;const cb=el('input',{type:'checkbox'});cb.checked=!inputs[key].value||inputs[key].value===value;
            proposals.push({key,value,cb,source:r.sources[key]});
        }
        if(r.logo_url){logo=el('input',{type:'checkbox'});logo.checked=true;}
        const apply=btn('Перенести выбранное в форму',()=>{for(const p of proposals){if(p.cb.checked){inputs[p.key].value=p.value;labels[p.key].textContent=p.source;}}status.textContent='Проверьте значения и сохраните профиль.';});
        preview.replaceChildren(el('h3',{},'Найденные сведения'),...r.warnings.map(x=>el('p',{class:'company-warning'},x)),...proposals.map(p=>el('label',{class:'company-proposal'},p.cb,el('span',{},el('strong',{},fields.find(f=>f[0]===p.key)[1]+': '+p.value),el('small',{},p.source)))),logo?el('label',{class:'company-proposal'},logo,el('img',{src:tabUrl(r.logo_url),alt:'Логотип сайта',width:'44',height:'44'}),'Использовать логотип'):null,apply);
        status.textContent='Сведения не подтверждают владение компанией.';
    });
    const find=btn('Найти сведения',lookup,'company-secondary');
    const save=btn('Сохранить',()=>action(async()=>{normalize();const r=await api('/me/company','PUT',{details:collect(),revision,use_logo:Boolean(logo?.checked)});data=r.details;sources=r.sources;revision=null;logo=null;preview.replaceChildren();refresh();onSaved(r.user);status.textContent='Сведения сохранены.';}),'company-primary');
    refresh();
    return el('section',{class:'panel company-panel'},el('div',{class:'company-panel-heading'},el('div',{},el('h2',{},'Организация'),el('p',{},'Укажите ИНН или сайт, чтобы заполнить карточку.'))),basic,el('div',{class:'company-actions'},find,save),extra,preview,status,el('small',{class:'company-disclaimer'},initial.dadata_configured?'По ИНН и сайту. Проверьте найденные сведения.':'По сайту и региональному каталогу. Расширенный поиск по ИНН требует DaData.'));
}
