"""Recordable observer for ACTUAL CLI calls, not a simulated product UI.
Run under a dedicated Xvfb display; never captures the shared authenticated browser.
"""
import json
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk

ROOT=Path(__file__).resolve().parents[1]
STATE=ROOT/'state'
ASSETS=ROOT/'docs/assets'
MINT='DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263'
q=queue.Queue();events=[]


def command(args):
    p=subprocess.run([str(ROOT/'.venv/bin/token-thesis'),'--env-file',str(ROOT/'.env'),'--state-dir',str(STATE),*args],cwd=ROOT,capture_output=True,text=True,timeout=100)
    if p.returncode:raise RuntimeError('The actual CLI command failed; demo stops instead of inventing output.')
    return json.loads(p.stdout)


def show(title,cmd,lines,step):
    q.put((title,cmd,'\n'.join(lines)))
    events.append({'step':step,'recorded_at':time.time(),'command':cmd,'summary':lines})
    time.sleep(2)
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','x11grab','-draw_mouse','0','-video_size','1280x720','-i',__import__('os').environ['DISPLAY'],'-frames:v','1',str(ASSETS/f'{step}.png')],check=True,capture_output=True,timeout=10)
    time.sleep(5)


def worker():
    try:
        until=time.monotonic()+30
        while not (STATE/'demo.start').exists():
            if time.monotonic()>until:raise RuntimeError('Recorder did not start.')
            time.sleep(.1)
        q.put(('1 / 4 · Resolve the exact Solana token','token-thesis resolve BONK','Running a real CoinGecko query…'))
        d=command(['resolve','BONK']);c=next(x for x in d['candidates'] if x['mint']==MINT)
        show('1 / 4 · Identity before analysis','token-thesis resolve BONK',[f'CoinGecko candidate: {c["name"]} ({c["symbol"]})','Network: Solana',f'Mint: {MINT}','Search is a pool sample, not a complete registry.','A ticker is not an authenticity certificate.'], '01-identity')
        q.put(('2 / 4 · Source-linked analysis','token-thesis analyze <BONK mint>','Fetching market, pool, holder, history and project evidence…'))
        a=command(['analyze',MINT,'--source','https://www.bonkcoin.com','--source','https://www.bonkcoin.com/about','--conditions','[{"metric":"token_reserve_usd","op":">=","value":"1000000"}]'])
        def val(key):
            from token_thesis.report import display
            return display(a['metrics'][key]['value'])
        show('2 / 4 · Different numbers, different meanings','token-thesis analyze '+MINT+' --conditions \'[{"metric":"token_reserve_usd","op":">=","value":"1000000"}]\' (two project source URLs are also supplied)',[
            f'Price: ${val("price_usd")}  |  Provider market cap: ${val("market_cap_usd")}',
            f'Token-side reserves, ALL tracked pools: ${val("token_reserve_usd")}',
            f'TWO-SIDED TVL, FIRST-PAGE SAMPLE: ${val("sampled_pool_tvl_usd")}',
            f'{len(a["pools"])} sampled pools · {a["history"]["candle_count"]} daily candles',
            'Top-10 addresses / total supply: '+val('top10_holders_pct')+'%',
            'Addresses are not proven independent owners or team allocations.',
            'Project pages read: '+str(sum(d['status'] in ('available','partial') for d in a['documents'])),
            'Allocation, unlocks, value capture: not inferred from market numbers.',
            'Observed: '+a['created_at'][:19]+' UTC  |  Snapshot: '+a['id']], '02-evidence')
        text='Observed market liquidity and address concentration do not by themselves establish token necessity, original insider allocation, unlock schedules or holder cash-flow rights. Review those economic assumptions with attributed primary sources; do not convert the numeric condition into a purchase authorization. [token, pools, info]'
        thesis=STATE/'demo-thesis.txt';thesis.write_text(text)
        t=command(['save-thesis',a['id'],str(thesis),'--ref','token','--ref','pools','--ref','info'])
        show('3 / 4 · Save the reasoning, not just the price','token-thesis save-thesis '+a['id']+' demo-thesis.txt --ref token --ref pools --ref info',[
            'Agent interpretation saved as an immutable revision.',
            'Evidence references must identify available saved sources.',
            'Market liquidity ≠ token utility or revenue rights.',
            'Unlocks and insider attribution still require primary evidence.',
            'The original snapshot remains unchanged.',
            'Annotated snapshot: '+t['id']], '03-thesis')
        q.put(('4 / 4 · Recheck the original assumptions','token-thesis recheck <annotated snapshot>','Fetching a new observation of the SAME mint and the SAME user conditions…'))
        b=command(['recheck',t['id']]);comp=b['comparison'];new=b['analysis']
        from token_thesis.report import html_report
        (ASSETS/'sample-recheck.html').write_text(html_report(new))
        (ASSETS/'sample-research.html').write_text(html_report(t))
        counts={status:sum(v['status']==status for v in comp['metrics'].values()) for status in ('changed','unchanged','not_comparable','unavailable')}
        show('4 / 4 · What changed since the saved decision?','token-thesis recheck '+t['id'],[
            'Recheck snapshot: '+new['id'],
            'Metric statuses: '+', '.join(f'{k}={v}' for k,v in counts.items()),
            'Original reasoning retained: '+str(bool(b['previous_assessment'])),
            'Economic reasoning: '+b['assessment_review'],
            'Independent upstream update: '+str(comp['independent_update_confirmed']),
            'Same cached timestamp is NOT a fresh market confirmation.',
            'A changed measurement scope is NOT a market improvement.',
            'Full lineage and comparison survive a process restart.',
            'Read-only · CoinGecko-powered · No purchase authorization.'], '04-recheck')
        (STATE/'demo-events.json').write_text(json.dumps(events,indent=2))
        (STATE/'demo-receipt.json').write_text(json.dumps({'baseline_id':a['id'],'annotated_id':t['id'],'recheck_id':new['id'],'mode':'actual CLI execution, condensed output','sources':a['sources']}))
        q.put(('done','',''))
    except Exception as e:
        (STATE/'demo-error.txt').write_text(type(e).__name__+': '+str(e))
        q.put(('error','','Actual execution failed. No replacement output was generated.'))


if __name__=='__main__':
    STATE.mkdir(exist_ok=True);ASSETS.mkdir(parents=True,exist_ok=True)
    window=tk.Tk();window.geometry('1280x720+0+0');window.overrideredirect(True);window.configure(bg='#101b2c')
    tk.Label(window,text='TOKEN THESIS',font=('DejaVu Sans',27,'bold'),bg='#101b2c',fg='#8fe4bd',anchor='w').pack(fill='x',padx=36,pady=(24,0))
    tk.Label(window,text='Actual CLI execution · condensed real responses · CoinGecko + Solana',font=('DejaVu Sans',14),bg='#101b2c',fg='#b8c8dd',anchor='w').pack(fill='x',padx=36)
    title=tk.Label(window,text='Preparing the recorded run',font=('DejaVu Sans',23,'bold'),bg='#101b2c',fg='white',anchor='w');title.pack(fill='x',padx=36,pady=(24,16))
    cmd=tk.Label(window,text='',font=('DejaVu Sans Mono',13),bg='#21324c',fg='#8fe4bd',anchor='w',wraplength=1190,justify='left');cmd.pack(fill='x',padx=36,ipadx=12,ipady=12)
    body=tk.Label(window,text='The following steps execute the real local program.\nNo synthetic market movement is inserted.',font=('DejaVu Sans Mono',15),bg='#101b2c',fg='#e8eef8',anchor='nw',justify='left',wraplength=1210);body.pack(fill='both',expand=True,padx=36,pady=24)
    tk.Label(window,text='Market and onchain data powered by CoinGecko · Research, not investment advice',font=('DejaVu Sans',12),bg='#101b2c',fg='#b8c8dd').pack(pady=(0,22))
    def drain():
        try:
            while True:
                h,c,text=q.get_nowait()
                if h=='done':window.after(1000,window.destroy);return
                title.configure(text=h);cmd.configure(text='$ '+c);body.configure(text=text)
                if h=='error':window.after(4000,window.destroy);return
        except queue.Empty:pass
        window.after(50,drain)
    window.update();(STATE/'demo.ready').write_text('ready')
    threading.Thread(target=worker,daemon=True).start();drain();window.mainloop()
