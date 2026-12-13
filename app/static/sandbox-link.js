import { api } from './api.js';
import { btn, wrap } from './ui.js?v=40';

function sandboxButton(label,projectId,version,config) {
    const create = btn(label,wrap(async () => {
        create.disabled = true;
        try {
            const result = await api('/projects/'+projectId+'/sandbox','POST',{
                project_version:version,...(config ? {config} : {})
            });
            location.assign(result.url);
        } finally { create.disabled = false; }
    }));
    return create;
}

export { sandboxButton };
