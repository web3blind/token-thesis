"""Focused data reads preserve exact facts while ordinary MCP responses stay small."""
import asyncio
from copy import deepcopy
import json
from pathlib import Path
import sys
import pytest
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CallToolResult,TextContent
from pydantic_core import to_json
from token_thesis.server import analysis_section,compact_response,MCP_RESPONSE_CHAR_BUDGET
from token_thesis.store import Store
from token_thesis.web import extract_page
from test_mcp import unpack
from test_service import MINT


def test_large_comparison_link_corpora_and_saved_prose_are_not_repeated(tmp_path):
    links=['https://example.org/'+str(i)+'?q='+'x'*1800 for i in range(100)]
    docs=[{'requested_url':'https://example.org/'+str(i),'url':'https://example.org/'+str(i),
           'text':'source '*3000,'links':links,'sections':[]} for i in range(7)]
    raw={'schema_version':1,'id':'a'*32,'mint':MINT,'documents':docs,'project_urls':[d['requested_url'] for d in docs],
         'metrics':{'price_usd':{'value':'0.5'}},'pools':[{'address':'pool'+str(i),'reserve':'100'} for i in range(20)],
         'history':{'candle_count':30,'candles':[[i,1,2,1,2,4] for i in range(30)]},
         'previous_assessment':{'text':'thesis '*1000,'evidence_refs':['token'],'kind':'agent_interpretation_not_provider_fact'},
         'comparison':{'evidence':{'documents':{d['requested_url']:{'links':{'old':links,'new':list(reversed(links))}} for d in docs},
             'pools':{'pool0':{'old':{'address':'pool0','reserve':'100'},'new':{'address':'pool0','reserve':'101'}}}}}}
    original=deepcopy(raw);view=compact_response(raw,tmp_path)
    wire=CallToolResult(content=[TextContent(type='text',text=to_json(view,indent=2).decode())],structuredContent=view)
    assert len(wire.model_dump_json())<=MCP_RESPONSE_CHAR_BUDGET and 'error' not in view
    assert view['pool_sample_count']==20 and 'pools' not in view
    assert 'text' not in view['previous_assessment']
    assert view['comparison']['evidence']['documents'][docs[0]['url']]['links']['old']['count']==100
    assert view['comparison']['evidence']['pools']['pool0']['field_changes']=={'reserve':{'old':'100','new':'101'}}
    assert compact_response(view,tmp_path)==view
    assert raw==original
    assert analysis_section(raw,'previous_assessment.text',0,8000)['value']==raw['previous_assessment']['text']
    assert analysis_section(raw,'pools',0,50)['value']==raw['pools']
    assert analysis_section(raw,'documents')['value'][0].get('text') is None


def test_focused_pages_use_unicode_offsets_and_preserve_full_values():
    raw={'id':'a'*32,'metadata':{'description':'А😀Б'},'pools':[{'value':i} for i in range(25)]}
    part=analysis_section(raw,'metadata.description',1,1)
    assert part['value']=='😀' and part['total']==3 and part['next_start']==2
    page=analysis_section(raw,'pools',20,20)
    assert len(page['value'])==5 and page['total']==25 and page['next_start'] is None
    assert analysis_section(raw,'pools.3.value')['value']==3


@pytest.mark.parametrize('section,start,limit',[
    ('../.env',0,None),('metadata.missing',0,None),('metadata.description',True,1),
    ('metadata.description',-1,1),('metadata.description',10**80,1),('metadata.description',0,8001),
    ('metadata.description',0,True),('pools',0,51),('pools.-1',0,None)])
def test_focused_path_and_bounds_fail_closed(section,start,limit):
    with pytest.raises(ValueError):
        analysis_section({'id':'a'*32,'metadata':{'description':'text'},'pools':[]},section,start,limit)


def test_real_stdio_recovers_oversize_with_native_sections_and_exact_export(tmp_path):
    store=Store(tmp_path);url='https://example.org/source'
    page={'url':url,**extract_page('<p>'+'evidence '*2500+'</p><p>TAIL</p>',url)}
    ref=store.save_document(page)
    a=store.save({'schema_version':1,'mint':MINT,'network':'solana','metadata':{'description':'😀'*100000},
        'metrics':{'important_fact':42},'history':{'candles':list(range(30))},'pools':[{'address':str(i)} for i in range(25)],
        'documents':[{'requested_url':url,'url':url,'status':'available','full_text_available':True,'document_ref':ref,
                      'content_sha256':page['content_sha256'],'text_length':page['text_length'],'text':page['text']}],
        'project_urls':[url]})
    async def run():
        params=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).with_name('fixture_mcp.py')),str(tmp_path)])
        async with stdio_client(params) as (read,write):
            async with ClientSession(read,write) as s:
                await s.initialize()
                first=unpack(await s.call_tool('get_analysis',{'analysis_id':a['id']}))
                assert first['code']=='response_budget_exceeded'
                for path,start,limit,expected in [('metrics',0,None,{'important_fact':42}),
                    ('metadata.description',3,2,'😀😀'),('history.candles',20,20,list(range(20,30)))]:
                    args={'analysis_id':a['id'],'section':path,'start':start}
                    if limit is not None:args['limit']=limit
                    response=await s.call_tool('get_analysis',args)
                    assert len(response.model_dump_json())<=MCP_RESPONSE_CHAR_BUDGET
                    assert unpack(response)['value']==expected
                docs=unpack(await s.call_tool('get_analysis',{'analysis_id':a['id'],'section':'documents'}))
                assert 'text' not in docs['value'][0]
                refused=unpack(await s.call_tool('get_analysis',{'analysis_id':a['id'],'section':'documents.0.text'}))
                assert 'error' in refused
                tail=unpack(await s.call_tool('read_document',{'analysis_id':a['id'],'url':url,'start':16001,'limit':4000}))
                assert tail['text'] and tail['citation']['start']==16001
    asyncio.run(run())
    assert store.load(a['id'])==a
