import { tabUrl } from './tab-session.js';
import { api } from './api.js?v=54';
import { btn, wrap } from './ui.js?v=40';

function sandboxButton(label,projectId,version,config) {
    const create = btn(label,wrap(async () => {
        create.disabled = true;
        try {
            const result = await api('/projects/'+projectId+'/sandbox','POST',{
                project_version:version,...(config ? {config} : {})
            });
            location.assign(tabUrl(result.url));
        } finally { create.disabled = false; }
    }));
    return create;
}

export { sandboxButton };
