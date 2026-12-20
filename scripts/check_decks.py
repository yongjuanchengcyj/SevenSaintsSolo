"""Exercise all recommendation scopes against the installed catalog, using no account data."""
import json
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from planner import Planner, MODES, WEIGHTS
from deck_import import check_import


def check():
    data=json.loads((ROOT/'lab/catalog.json').read_text(encoding='utf8'))
    p=Planner(data)
    assert (len(p.all_heroes),len(p.actions))==(148,489)
    decks=[]
    for mode in MODES:
        names,why,d=p.generate(mode)
        assert len(set(names))==3 and len(d['cards'])==30 and why
        if mode!='全卡库': assert set(d['cards'])<=WEIGHTS.keys()
        decks.append(d)
    fixed=('甘雨','莫娜','香菱')
    names,_,d=p.generate(slots=fixed,lead=2)
    assert names==fixed and d['lead']==2
    decks.append(d)
    names,_,d=p.generate(slots=('','可莉',''),banned={333006})
    assert names[1]=='可莉' and 333006 not in d['cards']
    decks.append(d)
    limited={'甘雨':1,'莫娜':1,'香菱':1,**{str(i):2 for i in data['presets']['新手融化']['cards']}}
    names,_,d=p.generate(owned=limited)
    assert set(names)==set(fixed)
    assert sorted(d['cards'])==sorted(data['presets']['新手融化']['cards'])
    decks.append(d)
    limited['333006']=1
    for invalid in [dict(owned=limited),dict(slots=('可莉','可莉','')),dict(owned={})]:
        try: p.generate(**invalid)
        except ValueError: pass
        else: raise AssertionError('invalid team accepted')
    import collection_scan as cs
    import tempfile
    from collections import Counter
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        stock=cs.read_stock(folder,p.rows.values())
        assert stock=={} and sum(cs.availability(stock,p.rows.values(),True).values())==0
        (folder/'deck-stock.json').write_text(json.dumps({'333006':2,'322001':1}),encoding='utf8')
        stock=cs.read_stock(folder,p.rows.values())
        assert '333006' not in stock and stock['322001']==[1,'旧版限制']
        seen={}
        cs.merge_seen(seen,[('333006',2),('甘雨',1),('333006',2)])
        assert seen=={'333006':2,'甘雨':1}
        cs.merge_seen(seen,[('333006',1)])
        cs.combine(stock,seen)
        assert stock['333006'][1]=='待核对'
        stock['322001']=[0,'手动']
        cs.combine(stock,{'322001':2,'333006':1})
        cs.combine(stock,{'333006':2},'牌组')
        cs.save_stock(folder,stock)
        assert cs.read_stock(folder,p.rows.values())==stock
        limited=cs.availability(stock,p.rows.values(),True)
        assert limited['322001']==0 and limited['333006']==2 and limited['甘雨']==1
        assert not limited['刻晴']
    lightning=p.generate(slots=('雷电将军','刻晴','柯莱'))[2]
    assert 331401 in lightning['cards'] and 331402 in lightning['cards']
    assert set(lightning['cards'])-set(WEIGHTS)
    pyro=p.generate(slots=('迪卢克','凯亚','砂糖'))[2]
    assert 331401 not in pyro['cards'] and 331402 not in pyro['cards']
    assert 312028 in lightning['cards'] and 312028 not in pyro['cards']
    assert sum((Counter(lightning['cards'])&Counter(pyro['cards'])).values())<24
    decks.extend([lightning,pyro])

    command="""import {validate} from './db.mjs'
import {staticEncode,staticDecode} from '@gi-tcg/assets-manager'
import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'
const all=JSON.parse(readFileSync(0,'utf8'))
for(const d of all) {
  const {characters,cards}=validate(d)
  assert.deepEqual(staticDecode(staticEncode(d)),{characters,cards})
}"""
    subprocess.run(['node','--input-type=module','-e',command],cwd=ROOT/'lab',
                   input=json.dumps(decks).encode(),check=True)
    check_import()
    print('PASS lineup, collection limits, legal decks, import guards and share code round trips')

if __name__=='__main__': check()
