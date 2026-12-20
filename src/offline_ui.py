"""Local catalog and batch tools. The lab process has no game or mouse interface."""
from datetime import datetime
from pathlib import Path
import json
import os
import re
import subprocess
import sys
from planner import deck_page

ROOT = Path(sys.executable).resolve().parent/'offline'
CACHE = None
TYPES = ('支援','事件','装备')

def normalized(name):
    return re.sub(r'[\s!！·]', '', name).replace(':','：')

def load_catalog():
    global CACHE
    if CACHE is None:
        try:
            data=json.loads((ROOT/'catalog.json').read_text(encoding='utf8'))
            if not isinstance(data.get('rows'),list): raise ValueError()
            data['titles']={normalized(r['name']):r['name'] for r in data['rows'] if r['type'] in TYPES}
            CACHE=data
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            CACHE={'rows':[],'titles':{},'version':'未安装'}
    return CACHE

def lookup(rows,category,query):
    q=normalized(query).lower()
    for r in rows:
        if category=='可入组行动牌':
            if not (r['type'] in TYPES and r['deck']): continue
        elif category!='全部' and category!=r['type']: continue
        if not q or q in normalized(str(r['id'])+r['name']+r['text']+' '.join(r['tags'])).lower():
            yield r

def describe(report):
    c=report['config']
    yield f"{c['version']}   A {c['labels'][0]}   B {c['labels'][1]}"
    yield f"共 {c['count']} 局    A 胜 {report['wins'][0]}    B 胜 {report['wins'][1]}    平局 {report['draws']}"
    for side in (0,1):
        stats=[m['stats'][side] for m in report['matches']]
        summary='    '.join(label+str(sum(s[k] for s in stats)) for k,label in
            [('cards','出牌 '),('skills','技能 '),('switches','主动换人 '),('tunes','调和 '),('unused','结束时余骰 ')])
        yield 'AB'[side]+'  '+c['modes'][side]+'    '+summary
        for k,label in [('played','打出'),('tuned','调和')]:
            total={}
            for s in stats:
                for name,n in s[k].items(): total[name]=total.get(name,0)+n
            yield '    '+label+'    '+('、'.join(f'{name}×{n}' for name,n in sorted(total.items(),key=lambda a:-a[1])) or '无')
    yield ''
    for i,m in enumerate(report['matches'],1):
        yield result_line(m,i)

def result_line(m,i):
    winner='平局' if m['winner'] is None else 'AB'[m['winner']]+' 胜'
    return f"第 {i} 局    种子 {m['seed']}    {'AB'[m['first']]} 先手    {m['rounds']} 回合    {winner}"

def detail(m):
    labels={'useSkill':'技能','playCard':'出牌','elementalTuning':'调和','switchActive':'切换',
            'declareEnd':'结束回合','switchHands':'起手换牌','chooseActive':'出战',
            'rerollDice':'重投','selectCard':'选牌','selectOption':'选择'}
    changes={}
    for d in m['events']:
        changes.setdefault(d['at'],[]).append(f"{d['target']} {d['from']}→{d['to']}")
    for i,s in enumerate(m['steps'],1):
        k=s.get('kind',s['method'])
        yield f"回合 {s['round']}    {'AB'[s['side']]}    {labels.get(k,k)}  {s.get('name','')}    骰子 {len(s['dice'])}    血量 {s['hp'][0]} / {s['hp'][1]}"
        if k in ('playCard','elementalTuning','switchHands'):
            yield '    手牌    '+'、'.join(s['hand'])
        if k=='declareEnd':
            yield '    召唤物    '+' / '.join('、'.join(x) or '无' for x in s['summons'])
        if i in changes: yield '    '+'    '.join(changes[i])

def open_lab(app,root,client=None,dispatch=None,auto=False):
    tk,ttk=app.tk,app.ttk
    data=load_catalog()
    win=tk.Toplevel(root)
    win.title('七圣召唤 · 离线测试与卡库    '+data['version'])
    win.geometry('940x655')
    win.minsize(850,575)
    book=ttk.Notebook(win)
    book.pack(fill='both',expand=True,padx=12,pady=12)
    if not data['rows']:
        ttk.Label(win,text='卡库缺失，请保留程序旁的 offline 文件夹。').pack()
        return win
    def tab(name):
        page=ttk.Frame(book,padding=10)
        book.add(page,text=name)
        return page
    def bar(parent):
        f=ttk.Frame(parent)
        f.pack(fill='x',pady=4)
        return f
    def place(w):
        w.pack(side='left',padx=(0,8))
        return w
    def combo(parent,values,width,index=0):
        w=place(ttk.Combobox(parent,values=values,state='readonly',width=width))
        w.current(index)
        return w
    def button(parent,text,fn):
        return place(ttk.Button(parent,text=text,command=fn))
    def view(parent,height):
        box=ttk.Frame(parent)
        box.pack(fill='both',expand=True,pady=4)
        t=tk.Text(box,height=height,wrap='word',spacing2=3,padx=9,pady=6)
        sb=ttk.Scrollbar(box,command=t.yview)
        sb.pack(side='right',fill='y')
        t.configure(yscrollcommand=sb.set)
        t.pack(fill='both',expand=True)
        return t
    def show(t,lines):
        t.configure(state='normal')
        t.delete('1.0','end')
        t.insert('end','\n'.join(lines))
        t.configure(state='disabled')
    sim=tab('离线对战')
    cards=tab('查卡与技能')
    editor=tab('自定义牌组')
    decktab=tab('自动配队')
    inventory=tab('我的卡牌')
    top=bar(cards)
    category=combo(top,['可入组行动牌','全部','角色',*TYPES,'召唤物','状态','出战状态','附属物'],14)
    place(ttk.Label(top,text='名称、编号、效果'))
    search=place(ttk.Entry(top,width=26))
    hits=place(ttk.Label(top))
    holder=bar(cards)
    table=ttk.Treeview(holder,columns=('id','type','name','cost','in'),show='headings',height=10,selectmode='browse')
    for k,name,w in zip(table['columns'],('编号','类型','名称','费用 / 属性','可入组'),(90,90,260,170,75)):
        table.heading(k,text=name)
        table.column(k,width=w)
    scroll=ttk.Scrollbar(holder,command=table.yview)
    scroll.pack(side='right',fill='y')
    table.configure(yscrollcommand=scroll.set)
    table.pack(fill='x')
    desc=view(cards,7)
    records={str(r['id']):r for r in data['rows']}
    def select(event=None):
        if not table.selection(): return
        r=records[table.selection()[0]]
        owner=records.get(str(r.get('owner')),{}).get('name','')
        req=owner or '、'.join(r.get('requires') or [])
        show(desc,[r['name']+'    '+(r.get('since') or '')+'    '+r['cost'],
                   r['text'],('入组条件    '+req if req else ''),'    '.join(r['tags'])])
    def refresh(event=None):
        table.delete(*table.get_children())
        for r in lookup(data['rows'],category.get(),search.get()):
            table.insert('','end',iid=str(r['id']),values=(r['id'],r['type'],r['name'],r['cost'],'是' if r['deck'] else '否'))
        rows=table.get_children()
        hits.configure(text=f'{len(rows)} 项')
        if rows: table.selection_set(rows[0])
        else: show(desc,['无匹配结果，可选择「全部」查找衍生牌。'])
    category.bind('<<ComboboxSelected>>',refresh)
    search.bind('<KeyRelease>',refresh)
    table.bind('<<TreeviewSelect>>',select)
    refresh()

    presets=data['presets']
    ttk.Label(editor,text='用编号填写 3 名角色和 30 张行动牌。lead 从左到右为 0、1、2。在离线对战页选择「自定义」后生效。').pack(anchor='w')
    editors=[]
    teams=[]
    modes=[]
    for i,default in enumerate(('新手融化','雷草激化')):
        row=bar(sim)
        place(ttk.Label(row,text='AB'[i]+' 方'))
        teams.append(combo(row,list(presets)+['自定义'],13,list(presets).index(default)))
        modes.append(combo(row,['策略','基础'],7))
        place(ttk.Label(row,text='策略会评估手牌、换人和技能。基础仅选技能，无法攻击就结束。' if i==0 else '每两局用相同种子互换先手。结果只衡量离线策略。'))
        row=bar(editor)
        place(ttk.Label(row,text='AB'[i]+' 方'))
        template=combo(row,list(presets),14,list(presets).index(default))
        edit=view(editor,6)
        editors.append(edit)
        def fill(e=edit,t=template):
            e.delete('1.0','end')
            e.insert('end',json.dumps(presets[t.get()],ensure_ascii=False))
        button(row,'载入预设',fill)
        fill()
    def use_deck(i,deck):
        editors[i].delete('1.0','end')
        editors[i].insert('end',json.dumps(deck))
        teams[i].set('自定义')
        book.select(sim)
    generate=deck_page(app,book,decktab,inventory,data,client,use_deck,dispatch,ROOT)
    if auto:
        book.select(decktab)
        generate()
    row=bar(sim)
    def number(label,value):
        place(ttk.Label(row,text=label))
        w=place(ttk.Entry(row,width=9))
        w.insert(0,value)
        return w
    count=number('局数','2')
    seed=number('起始种子','101')
    results=app.DATA/'离线测试'
    current={}
    def folder():
        results.mkdir(parents=True,exist_ok=True)
        os.startfile(results)
    def display(event=None):
        report=current.get('report')
        if report:
            idx=pages.current()
            show(output,describe(report) if idx<=0 else detail(report['matches'][idx-1]))
    def load(file):
        report=json.loads(file.read_text(encoding='utf8'))
        current['report']=report
        pages.configure(values=['汇总']+[f'第 {i+1} 局' for i in range(len(report['matches']))])
        pages.current(0)
        display()
    def previous():
        try:
            path=win.tk.call('tk_getOpenFile','-initialdir',str(results),'-title','选择 report.json')
            if path: load(Path(str(path)))
        except Exception as exc: show(output,['读取报告失败',str(exc)])
    def stop():
        p=current.get('process')
        if p and p.poll() is None:
            current['stopped']=True
            p.terminate()
    def finished():
        start.configure(state='normal')
        cancel.configure(state='disabled')
        history.configure(state='normal')
        pages.configure(state='readonly')
    def poll():
        p=current['process']
        folder=current['folder']
        try:
            if p.poll() is None:
                if (folder/'progress.txt').is_file():
                    parts=(folder/'progress.txt').read_text(encoding='utf8',errors='replace').splitlines()
                    show(output,['模拟中，首次加载规则需要几秒。']+[result_line(json.loads(line),i+1)
                        for i,line in enumerate(parts) if line.startswith('{') and line.endswith('}')])
                    output.see('end')
                win.after(400,poll)
                return
            finished()
            if current.get('stopped'): show(output,['已停止，未将中断局计作胜负。'])
            elif p.returncode:
                show(output,['运行失败，请检查牌组和输入值。',(folder/'progress.txt').read_text(encoding='utf8',errors='replace')[-1500:]])
            else: load(folder/'report.json')
        except Exception as exc:
            stop()
            finished()
            show(output,['读取结果失败',str(exc)])
    def run():
        try:
            opts={'count':int(count.get()),'seed':int(seed.get()),'modes':[w.get() for w in modes],
                  'teams':[w.get() if w.get()!='自定义' else json.loads(editors[i].get('1.0','end')) for i,w in enumerate(teams)]}
            if not 1<=opts['count']<=1000 or not 1<=opts['seed']<=2147480000:
                raise ValueError('局数应为 1 到 1000，种子应为 1 到 2147480000')
            dest=results/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
            dest.mkdir(parents=True)
            (dest/'config.json').write_text(json.dumps(opts,ensure_ascii=False),encoding='utf8')
            with (dest/'progress.txt').open('wb') as f:
                p=subprocess.Popen([str(ROOT/'node.exe'),str(ROOT/'offline.mjs'),'run','config.json','report.json'],
                    cwd=dest,stdin=subprocess.DEVNULL,stdout=f,stderr=f,creationflags=subprocess.CREATE_NO_WINDOW)
            current.clear()
            current.update(process=p,folder=dest)
            for w in (start,pages,history): w.configure(state='disabled')
            cancel.configure(state='normal')
            poll()
        except Exception as exc: show(output,['无法启动离线测试',str(exc)])
    start=button(row,'开始模拟',run)
    cancel=button(row,'停止模拟',stop)
    history=button(row,'读取报告',previous)
    button(row,'结果目录',folder)
    row=bar(sim)
    place(ttk.Label(row,text='查看'))
    pages=combo(row,['汇总'],12)
    pages.bind('<<ComboboxSelected>>',display)
    output=view(sim,14)
    finished()
    show(output,['无需启动游戏。首次建议跑 2 局，结束后选择单局查看每一步。','离线 AI 使用规则引擎的合法动作与预览，不能直接代表实战助手的胜率。'])
    win.bind('<Destroy>',lambda e:stop() if e.widget==win else None)
    return win
