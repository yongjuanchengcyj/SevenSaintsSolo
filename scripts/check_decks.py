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
