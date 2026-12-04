"""Bare legacy URL citations must obey the same declared-slot contract as full artifacts."""
from copy import deepcopy
import json
import pytest
from token_thesis.web import extract_page
from test_service import research, MINT

URL='https://example.org/article'


@pytest.mark.parametrize('full_text',[False,True])
@pytest.mark.parametrize('damage',['undeclared','duplicate'])
def test_legacy_and_full_url_citations_reject_corrupt_slots(tmp_path,monkeypatch,full_text,damage):
    page={'url':URL,**extract_page('<p>Source evidence.</p>',URL)}
    if not full_text:
        page.pop('full_text');page.pop('sections')
    monkeypatch.setattr('token_thesis.service.fetch_page',lambda url: deepcopy(page))
    r=research(tmp_path);a=r.analyze(MINT,project_urls=[URL])
    assert r.save_thesis(a['id'],'An attributed observation.',[URL])
    p=tmp_path/'snapshots'/(a['id']+'.json')
    data=json.loads(p.read_text())
    if damage=='undeclared':data['documents'][0]['requested_url']='https://example.org/never-selected'
    else:data['documents'].append(deepcopy(data['documents'][0]))
    p.write_text(json.dumps(data))
    before=r.store.list()
    with pytest.raises(ValueError):
        r.save_thesis(a['id'],'A claim must not cite a corrupted source slot.',[URL])
    assert r.store.list()==before
