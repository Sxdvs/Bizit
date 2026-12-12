"""Synthetic inputs and explicit confirmation for pre-existing regression tests."""
import json
from pathlib import Path


def invoice_fixture():
    return json.loads((Path(__file__).resolve().parents[1]/'data'/'stage2_invoice_demo.json').read_text(encoding='utf-8'))


def regression_fields():
    example = invoice_fixture()
    fields = {key:example[key] for key in ('baseline','decision_process','data','constraints','metrics',
              'hypotheses','recommendation_id','recommendation_reason')}
    # The older deal/matching tests do not need any real company reference.
    for h in fields['hypotheses']:
        h['source_refs'] = []
    return fields


ACK = {'hypothesis_id':'H1','acknowledged':True}


def confirm_project(client, project, hypothesis_id='H1'):
    return client.post(f"/api/projects/{project['id']}/confirm?version={project['version']}",
                       headers={'X-BizIT-Request':'1'}, json={**ACK,'hypothesis_id':hypothesis_id})
