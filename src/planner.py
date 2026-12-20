"""Collection-aware lineup search and action-card recommendations."""
from collections import Counter
from itertools import combinations
import json
import subprocess
import tactics as t

# Only cards with an existing client policy are automatic picks.
# Priorities keep a mix of dice fixing, healing, movement, draw and protection.
WEIGHTS={
    332001:100,332004:99,333006:98,332002:96,332006:95,333003:93,
    322002:92,332013:90,321003:89,322001:88,321005:85,332005:84,
    333001:83,322008:82,321006:81,322012:78,322011:77,332012:74,
    332003:73,323001:72,322005:70,321001:69,333008:66,332009:64,
    331401:103,214071:90,214031:89,332008:87,332007:80}
SLOT_BOUND={214031,214071,332007,332008,331401}
STARTERS={'迪卢克','凯亚','砂糖','菲谢尔'}
MODES=('全卡库','新手优先','综合推荐','雷草激化','按主界面阵容')
ELEMENTS={'electro':'雷','dendro':'草','hydro':'水','anemo':'风','pyro':'火','cryo':'冰'}
REACTIONS={frozenset(k):v for k,v in [
    (('electro','dendro'),('激化',11)),(('cryo','electro'),('超导',10)),
    (('pyro','cryo'),('融化',9)),(('pyro','hydro'),('蒸发',9)),
    (('hydro','electro'),('感电',8)),(('hydro','cryo'),('冻结',7)),
    (('electro','pyro'),('超载',6)),(('dendro','hydro'),('绽放',6)),
    (('dendro','pyro'),('燃烧',6))]}

def analyze(names):
    els=[t.HEROES[n].element for n in names]
    effects={}
    for a,b in combinations(els,2):
        if 'anemo' in (a,b) and 'dendro' not in (a,b) and a!=b:
            effects['扩散']=4
        if pair:=REACTIONS.get(frozenset((a,b))):
            effects[pair[0]]=pair[1]
    summons=sum(bool(t.HEROES[n].summon) for n in names)
    score=sum(effects.values())+2*summons
    if set(names)==set(t.DEFAULT): score+=24
    if {'凯亚','菲谢尔'}<=set(names): score+=5
    return score,'、'.join(effects) or '同元素配合'

def options(mode,slots,lead,owned,current):
    locked={name for name in slots if name}
    if len(slots)!=3 or len(locked)!=sum(bool(n) for n in slots):
        raise ValueError('固定的角色不能重复')
    pool=[n for n in t.HEROES if owned is None or owned.get(n,0)]
    if not locked.issubset(pool): raise ValueError('固定角色不在已选收藏中')
    if len(pool)<3: raise ValueError('至少勾选 3 名已拥有的角色')
    result=[]
    for team in combinations(pool,3):
        if not locked.issubset(team): continue
        if mode=='雷草激化' and set(team)!=set(t.DEFAULT): continue
        if mode=='按主界面阵容' and set(team)!=set(current[0]): continue
        names=team
        first=next((n for n in ('雷电将军','菲谢尔','莫娜','凯亚','芭芭拉') if n in names),names[0])
        for preset,index in t.PRESETS.values():
            if set(team)==set(preset):
                names,first=preset,preset[index]
                break
        if mode=='按主界面阵容':
            names,idx=t.lineup(*current)
            first=names[idx]
        rest=iter(n for n in names if n not in locked)
        names=tuple(n or next(rest) for n in slots)
        idx=names.index(first) if lead is None else lead
        t.lineup(names,idx)
        score,why=analyze(names)
        if mode=='新手优先': score+=50*len(set(names)&STARTERS)
        result.append((score,names,idx,why))
    if not result: raise ValueError('阵容、固定位置与收藏冲突，请调整筛选条件')
    return sorted(result,key=lambda x:-x[0])

class Planner:
    def __init__(self,data):
        self.rows={r['id']:r for r in data['rows'] if r['deck']}
        self.all_heroes={r['name']:i for i,r in self.rows.items() if r['type']=='角色'}
        self.actions=[i for i,r in self.rows.items() if r['type']!='角色']
        self.heroes={r['name']:i for i,r in self.rows.items() if r['type']=='角色' and r['name'] in t.HEROES}
        if set(self.heroes)!=set(t.HEROES) or not WEIGHTS.keys()<=self.rows.keys():
            raise ValueError('实战角色或行动牌与卡库版本不一致')

    def full(self,slots,lead,owned,banned):
        # Keep the best candidate for each elemental combination, then score their decks.
        pool=[n for n in self.all_heroes if owned is None or owned.get(n,0)]
        fixed=[n for n in slots if n]
        if len(set(fixed))!=len(fixed): raise ValueError('固定角色不能重复')
        if len(pool)<3 or not set(fixed)<=set(pool): raise ValueError('当前收藏不满足固定角色或人数条件')
        meta={n:self.rows[self.all_heroes[n]] for n in pool}
        element={n:next(k[8:].lower() for k in v['tags'] if k.startswith('ELEMENT_')) for n,v in meta.items()}
        ability={n:3*('召唤' in v['text'])+2*('治疗' in v['text'])+2*('穿透' in v['text'])
                 +4*('快速行动' in v['text'])+2*('充能' in v['text'])+2*(n in self.heroes) for n,v in meta.items()}
        # Beam search keeps a variety of elemental pairs without enumerating half a million triples.
        def rank(team):
            els=[element[n] for n in team]
            effects={}
            for a,b in combinations(els,2):
                if pair:=REACTIONS.get(frozenset((a,b))): effects[pair[0]]=pair[1]
                if 'anemo' in (a,b) and set((a,b))&{'electro','hydro','pyro','cryo'}: effects['扩散']=4
                if 'geo' in (a,b) and set((a,b))&{'electro','hydro','pyro','cryo'}: effects['结晶']=4
            value=sum(ability[n] for n in team)+sum(effects.values())+4*(len(set(els))<len(els))
            # Prioritize lineups for which we have a tested live policy if otherwise close.
            if all(n in self.heroes for n in team): value+=5
            return value,'、'.join(effects) or '元素配合'
        beams=[tuple(fixed)]
        for _ in range(3-len(fixed)):
            groups={}
            for team in beams:
                for n in pool:
                    if n in team: continue
                    candidate=team+(n,)
                    key=tuple(sorted(element[x] for x in candidate))
                    group=groups.setdefault(key,{})
                    group[frozenset(candidate)]=(rank(candidate)[0],candidate)
            beams=[x for g in groups.values() for _,x in sorted(g.values(),reverse=True)[:3]]
        picks=sorted(beams,key=lambda team:-rank(team)[0])
        best=None
        maximum=0
        for team in picks:
            first=max(team,key=lambda n:(n in ('雷电将军','菲谢尔','莫娜'),ability[n]))
            names=next((ns for ns,_ in t.PRESETS.values() if set(ns)==set(team)),team)
            rest=iter(n for n in names if n not in fixed)
            names=tuple(n or next(rest) for n in slots)
            ids=[self.all_heroes[n] for n in names]
            tags=Counter(k for n in names for k in meta[n]['tags'])
            summon=any('召唤' in meta[n]['text'] for n in names)
            items=[]
            for i in self.actions:
                r=self.rows[i]
                if i in banned or (r.get('owner') and r['owner'] not in ids): continue
                if r.get('requires') and (Counter(r['requires'])-tags): continue
                if i==332012 and not summon: continue
                kind=r['tags']
                if 'WEAPON' in kind and not any(tags[k] for k in kind if k.startswith('WEAPON_')): continue
                count=min(1 if 'LEGEND' in kind else 2, 2 if owned is None else owned.get(str(i),0))
                if not count: continue
                w=WEIGHTS.get(i,48)
                if i not in WEIGHTS:
                    text=r['text']
                    w+=8*('治疗' in text)+9*('抓' in text)+6*('元素骰' in text)+4*('切换' in text)
                    if r['cost']=='': w+=5
                    if 'WEAPON' in kind or 'ARTIFACT' in kind: w+=7
                if r.get('owner'): w=90 if i in WEIGHTS else 76
                if 'RESONANCE' in kind: w=104 if '交织' in r['name'] else 90
                if i==332012: w=85
                if i not in WEIGHTS and all(n in self.heroes for n in names): w-=12
                if i in SLOT_BOUND and names!=t.DEFAULT: w-=30
                for j in range(count):
                    items.append((w-j*(14 if r['type']!='事件' or r.get('owner') else 4),i))
            maximum=max(maximum,len(items))
            if len(items)<30: continue
            items.sort(reverse=True)
            chosen=[]
            deferred=[]
            supports=0
            legend=False
            for w,i in items:
                r=self.rows[i]
                if 'LEGEND' in r['tags']:
                    if legend: continue
                    legend=True
                if r['type']=='支援':
                    supports+=1
                    if supports>9:
                        deferred.append((w,i))
                        continue
                chosen.append((w,i))
                if len(chosen)==30: break
            chosen=(chosen+deferred)[:30]
            if len(chosen)<30: continue
            score,why=rank(team)
            score+=sum(w for w,i in chosen)/50
            if best is None or score>best[0]:
                best=(score,names,why,dict(characters=ids,cards=sorted(i for w,i in chosen),
                    lead=names.index(first) if lead is None else lead))
        if best is None: raise ValueError(f'候选阵容可用牌不足，最多 {maximum} 张。请增加收藏或放宽角色限制。')
        return best[1:]

    def eligible(self,names,card):
        if card in SLOT_BOUND and names!=t.DEFAULT: return False
        r=self.rows[card]
        if r.get('owner') and r['owner'] not in [self.heroes[n] for n in names]: return False
        for tag,count in Counter(r.get('requires') or []).items():
            if sum(tag in self.rows[self.heroes[n]]['tags'] for n in names)<count: return False
        return True

    def generate(self,mode=MODES[0],slots=('','',''),lead=None,owned=None,
                 current=(t.DEFAULT,0),banned=()):
        if mode not in MODES or len(slots)!=3 or lead not in (None,0,1,2): raise ValueError('无效的配队设置')
        if mode=='全卡库': return self.full(slots,lead,owned,banned)
        best=None
        maximum=0
        for score,names,idx,why in options(mode,slots,lead,owned,current):
            summons=sum(bool(t.HEROES[n].summon) for n in names)
            bonus={332012:16 if summons>=2 else (5 if summons else -60),
                   322012:12 if '凯亚' in names else 0,322011:8 if '迪卢克' in names else 0,
                   321006:-12 if '芭芭拉' in names else 2,332009:16 if '雷电将军' in names else 0}
            candidates=[]
            for card,weight in WEIGHTS.items():
                if card in banned or not self.eligible(names,card): continue
                if card==332012 and not summons: continue
                available=2 if owned is None else owned.get(str(card),0)
                for copy in range(min(2,available)):
                    penalty=12 if card in (322002,321003,322001,332012,214031,214071,332013) else 3
                    candidates.append((weight+bonus.get(card,0)-copy*penalty,card))
            maximum=max(maximum,len(candidates))
            if len(candidates)<30: continue
            chosen=sorted(candidates,reverse=True)[:30]
            value=score+sum(w for w,c in chosen)/100
            if best is None or value>best[0]:
                deck=dict(characters=[self.heroes[n] for n in names],lead=idx,cards=sorted(c for w,c in chosen))
                best=(value,names,why,deck)
        if not best:
            raise ValueError(f'可配的实战行动牌最多 {maximum}/30，还差 {30-maximum} 张。请核对收藏或恢复排除的牌。')
        return best[1:]

    def summary(self,names,why,deck):
        counts=Counter(deck['cards'])
        yield '  ·  '.join(names)+'    首发 '+names[deck['lead']]+'    '+why
        for kind in ('装备','支援','事件'):
            group=[(self.rows[i]['name'],n) for i,n in counts.items() if self.rows[i]['type']==kind]
            if group:
                yield kind+f'（{sum(n for k,n in group)}）  '+'、'.join(f'{k} ×{n}' for k,n in group)

def share(root,deck):
    p=subprocess.run([str(root/'node.exe'),str(root/'share.mjs')],input=json.dumps(deck).encode(),
        capture_output=True,timeout=10,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if p.returncode: raise ValueError('未能转换分享码，请检查卡库版本与牌组内容')
    result=json.loads(p.stdout)
    if isinstance(deck,dict) and any(deck[k]!=result[k] for k in ('characters','cards')):
        raise ValueError('分享码与牌组不一致')
    return result

def deck_page(app,book,page,inventory,data,client,apply,dispatch,root):
    tk,ttk=app.tk,app.ttk
    planner=Planner(data)
    state={}
    file=app.DATA/'deck-stock.json'
    try:
        saved=json.loads(file.read_text(encoding='utf8'))
        if not isinstance(saved,dict): saved={}
    except (ValueError,OSError): saved={}
    stock={}
    records={}
    for i,r in planner.rows.items():
        hero=r['type']=='角色'
        key=r['name'] if hero else str(i)
        maximum=1 if hero or 'LEGEND' in r['tags'] else 2
        records[str(i)]=(r,key,maximum)
        amount=saved.get(key,maximum)
        stock[key]=amount if type(amount)==int and 0<=amount<=maximum else maximum

    def bar(parent):
        frame=ttk.Frame(parent)
        frame.pack(fill='x',pady=4)
        return frame
    def place(w):
        w.pack(side='left',padx=(0,6))
        return w
    def btn(row,text,fn):
        return place(ttk.Button(row,text=text,command=fn))
    def label(row,text):
        return place(ttk.Label(row,text=text))
    def combo(row,items,w):
        c=place(ttk.Combobox(row,values=items,width=w,state='readonly'))
        c.current(0)
        return c
    def table(parent,columns,height):
        area=ttk.Frame(parent)
        area.pack(fill='both',expand=True,pady=3)
        v=ttk.Treeview(area,columns=[c[0] for c in columns],show='headings',height=height,selectmode='browse')
        for name,width in columns:
            v.heading(name,text=name)
            v.column(name,width=width,minwidth=35)
        s=ttk.Scrollbar(area,command=v.yview)
        v.configure(yscrollcommand=s.set)
        s.pack(side='right',fill='y')
        v.pack(fill='both',expand=True)
        return v
    top=bar(page)
    label(top,'范围')
    mode=combo(top,MODES,13)
    label(top,'固定站位')
    slots=[combo(top,['自动',*planner.all_heroes],11) for _ in range(3)]
    lead=combo(top,['自动首发','左侧首发','中间首发','右侧首发'],10)
    row=bar(page)
    heading=label(row,'')
    heading.configure(font=('Microsoft YaHei UI',11,'bold'))
    caption=ttk.Label(page,wraplength=805)
    caption.pack(anchor='w')
    cards=table(page,[('类型',65),('行动牌',165),('张数',48),('费用',85),('用途与效果',390)],9)
    code=tk.StringVar(master=page)
    row=bar(page)
    label(row,'牌组分享码')
    field=place(ttk.Entry(row,width=70,state='readonly',textvariable=code))
    field.pack_configure(fill='x',expand=True)
    def msg(text): status.configure(text=text)
    def copy():
        if not code.get(): return
        page.clipboard_clear()
        page.clipboard_append(code.get())
        msg('已复制，可在游戏的牌组编辑页导入。分享码不包含首发顺序。')
    btn(row,'复制分享码',copy)
    row=bar(page)
    def clear(*args):
        state.clear()
        code.set('')
        cards.delete(*cards.get_children())
        heading.configure(text='设置已变更，请重新配队')
        caption.configure(text='')
        for b in actions: b.configure(state='disabled')
    def build():
        clear()
        try:
            current=client[0]() if client else (t.DEFAULT,0)
            names,why,deck=planner.generate(mode.get(),tuple('' if w.current()==0 else w.get() for w in slots),
                lead.current()-1 if lead.current()>0 else None,stock,current)
            share_code=share(root,deck)['code']
            stats=Counter(deck['cards'])
            unsupported=0
            for i,n in stats.items():
                r=planner.rows[i]
                manual=i not in WEIGHTS or (i in SLOT_BOUND and names!=t.DEFAULT)
                if manual: unsupported+=n
                cards.insert('','end',iid=str(i),values=(r['type'],r['name'],n,r['cost'] or '0',
                    ('[手动] ' if manual else '')+r['text'].split('\n')[0]))
            code.set(share_code)
            state.update(deck=deck,names=names,why=why)
            live=all(n in t.HEROES for n in names)
            heading.configure(text='   /   '.join(names)+'      首发 '+names[deck['lead']]+'     '+why+'     30 / 30')
            note=('其中 '+str(unsupported)+' 张需手动使用。' if unsupported else '行动牌均有实战规则。') if live else '含实战助手未支持的角色，可在游戏中手动对局或离线试打。'
            caption.configure(text=note+'   默认视作全拥有，缺牌可到「我的卡牌」修改数量，或选牌点「缺一张」。')
            for b in actions: b.configure(state='normal')
            if not live or not client: sync.configure(state='disabled')
            if not dispatch: send.configure(state='disabled')
            msg('在原神打开新的空白牌组后再导入。可双击行动牌查看详细说明。')
        except Exception as exc:
            heading.configure(text='暂时无法生成完整牌组')
            msg(str(exc))
    def detail(event):
        if cards.selection():
            r=planner.rows[int(cards.selection()[0])]
            msg(r['name']+'    '+r['text'].replace('\n',' '))
    def show_missing():
        if not cards.selection(): return msg('先选中一张缺少的行动牌。')
        i=cards.selection()[0]
        stock[i]=max(0,state['deck']['cards'].count(int(i))-1)
        save()
        build()
    def sync_live():
        try:
            client[1](state['names'],state['deck']['lead'])
            msg('已同步主界面的角色和首发。要在原神中使用这套牌，请继续导入。')
        except (ValueError,OSError) as exc: msg(str(exc))
    def send_game():
        try:
            dispatch(page.winfo_toplevel(),code.get(),msg)
        except Exception as exc: msg(str(exc))
    btn(row,'一键配队',build)
    missing=btn(row,'缺一张',show_missing)
    btn(row,'我的卡牌',lambda:book.select(inventory))
    a=btn(row,'试打 A 方',lambda:apply(0,state['deck']))
    b=btn(row,'试打 B 方',lambda:apply(1,state['deck']))
    sync=btn(row,'同步助手阵容',sync_live)
    send=btn(row,'导入原神',send_game)
    actions=(missing,a,b,sync,send)
    status=ttk.Label(page,text='',wraplength=800,justify='left')
    status.pack(anchor='w',pady=5)
    cards.bind('<Double-1>',detail)
    for widget in [mode,*slots,lead]:
        widget.bind('<<ComboboxSelected>>',clear)

    line=bar(inventory)
    label(line,'搜索')
    query=place(ttk.Entry(line,width=22))
    group=combo(line,['全部','角色','事件','支援','装备','已限制'],9)
    info=label(line,'')
    listing=table(inventory,[('类型',80),('牌名',255),('可用数量',85),('编号',95),('入组上限',85)],12)
    def refresh(event=None):
        listing.delete(*listing.get_children())
        q=query.get().strip()
        g=group.get()
        for i,(r,key,maximum) in records.items():
            if g=='已限制' and stock[key]==maximum: continue
            if g not in ('已限制','全部',r['type']): continue
            if q and q not in r['name'] and q not in i: continue
            listing.insert('','end',iid=i,values=(r['type'],r['name'],stock[key],i,maximum))
        info.configure(text=f'{len(listing.get_children())} 项   仅在本机保存，未读取游戏账号')
    def save():
        file.parent.mkdir(exist_ok=True,parents=True)
        tmp=file.with_suffix('.tmp')
        tmp.write_text(json.dumps(stock,ensure_ascii=False),encoding='utf8')
        tmp.replace(file)
        clear()
        refresh()
    def adjust(value):
        if not listing.selection(): return
        i=listing.selection()[0]
        r,key,maximum=records[i]
        stock[key]=min(maximum,value)
        save()
        if listing.exists(i):
            listing.selection_set(i)
            listing.see(i)
    def reset(value):
        for _,key,maximum in records.values(): stock[key]=min(value,maximum)
        save()
    row=bar(inventory)
    for count in (0,1,2): btn(row,f'设为 {count} 张',lambda n=count:adjust(n))
    btn(row,'全部按满额',lambda:reset(2))
    btn(row,'全部设为 0',lambda:reset(0))
    def generate():
        book.select(page)
        build()
    btn(row,'返回并配队',generate)
    ttk.Label(inventory,text='默认按满额推荐，可逐张修改。角色只能选 0 或 1。修改后自动保存，所有模式均遵循此处的上限。').pack(anchor='w')
    query.bind('<KeyRelease>',refresh)
    group.bind('<<ComboboxSelected>>',refresh)
    refresh()
    clear()
    return build
