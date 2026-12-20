"""Offline checks. No desktop capture or real mouse input."""
import policy as p
import live18 as m
from dataclasses import replace
from pathlib import Path
import numpy as np
import cv2

def check(assets,local=False):
    ok=[]
    def test(name,condition):
        if not condition: raise AssertionError(name)
        ok.append(name)
    V=m.Vision(assets)
    rows=m.lab.load_catalog()['rows']
    if rows:
        import planner
        plan=planner.Planner(m.lab.load_catalog())
        test('配队全卡库',len(plan.all_heroes)==148 and len(plan.actions)==489)
        for mode in planner.MODES:
            names,why,deck=plan.generate(mode)
            test('配队 '+mode,len(set(names))==3 and len(deck['cards'])==30)
            if mode!='全卡库':
                test('实战规则覆盖 '+mode,all(m.lab.normalized(plan.rows[i]['name']) in p.CARDS for i in deck['cards']))
        test('分享码回读',len(planner.share(m.lab.ROOT,deck)['code'])>30)
        m.deck_import.check_import()
        test('牌组页面保护',True)
        import collection_scan as cs
        import sys
        scanroot=m.lab.ROOT
        if (scanroot/'faces.json').exists():
            ix=cs.Index(scanroot,list(plan.rows.values()))
            test('卡面特征索引',sum(len(v[0]) for v in ix.groups.values())==637)
            probe=np.full((1080,1920,3),34,np.uint8)
            probe[82:86,966:1048]=[160,200,220]
            test('行动牌页',not cs.is_hero(probe))
            class Editor:
                def ocr(self,frame,text_score):
                    return [([(x,1020)]*4,label,'0.96') for x,label in ((1720,'保存'),(135,'筛选'))],0
                def read_text(self,frame,box,line):
                    return [('0/3' if box[0]<1600 else '0/30','0.98')]
            test('兼容文本置信度与局部计数',cs.blank(probe,Editor()) is False)
            for n,x in enumerate((211,398)):
                cv2.rectangle(probe,(x-83,583),(x+83,834),(160,211,240),3)
                cv2.rectangle(probe,(x-15,836),(x+15,862),(145,192,220),-1)
                cv2.putText(probe,str(n+1),(x-6,855),cv2.FONT_HERSHEY_SIMPLEX,.57,(28,30,46),2,cv2.LINE_AA)
                test('底部数量'+str(n+1),cs.quantity(probe,x,V)==n+1)
            test('边框定位',cs.centers(probe)==[211,398])
            test('拒绝空白卡面',ix.identify(probe[582:836,127:295],False)[0] is None)
            test('未确认不计入收藏',not any(cs.availability({},plan.rows.values(),True).values()))
            taken={}
            cs.merge_seen(taken,[('333006',2),('333006',2)])
            test('重复卡不相加',taken=={'333006':2})
            cs.merge_seen(taken,[('333006',1)])
            test('数量冲突复核',taken['333006'] is None)
    if rows:
        test('离线行动牌数据',len(list(m.lab.lookup(rows,'可入组行动牌','')))==489)
        test('离线衍生卡搜索',any(r['id']==114031 for r in m.lab.lookup(rows,'全部','雷楔')))
        sample=next(r['name'] for r in m.lab.lookup(rows,'可入组行动牌','') if r['name'] not in p.CARDS)
        class OCR:
            def read_text(self,frame,*args,**kwargs): return [frame]
        test('识别扩展卡名',m.Vision.card_name(OCR(),(sample,.95))==sample)
        test('拒绝低置信度',m.Vision.card_name(OCR(),(sample,.66)) is None)
        test('兼容原版牌名',m.Vision.card_name(OCR(),('交给我吧！',.8))=='交给我吧')
    M=m.Member
    def board(first,*others,dice=None,target=None,hp=9,active=0):
        return m.Board(active,(first,)+ (others or (M(8,True),M(7,True))),
                       {'omni':5} if dice is None else dice,hp,target)
    def move(b,ctx=None,hand=()):
        return m.choose(b,ctx or p.Context(),hand)
    def enemy(element,frozen=False):
        return m.Enemy(960,True,(),frozen,element)
    ice=M(7,True,True,True)
    dead=M(0,False)
    well=M(9,True)
    hurt=M(2,True)
    for i in range(3):
        b=board(ice,ice,ice,active=i)
        test('全冻结'+str(i),move(b).kind=='end' and not m.skills(b,p.Context(),i,b.dice))
    b=board(ice,dead,well,dice={'geo':1})
    r=move(b,p.Context(switched=True))
    test('同回合已切换后被冻结',r.kind=='switch' and r.index==2)
    test('无骰',move(replace(b,dice={})).kind=='end')
    test('减费零骰',move(replace(b,dice={}),p.Context(discount=True)).kind=='switch')
    test('切换失败防重复',move(b,p.Context(attempted={('switch',0)})).kind=='end')
    test('唯一存活',move(board(ice,dead,dead)).kind=='end')
    hand=[p.Card(name,(i,10)) for i,name in enumerate(p.CARDS)]
    test('冻结不调和或打天赋',move(board(ice,dead,dead),hand=hand).kind=='end')
    test('可用零费速切',move(b,hand=hand).card.name=='交给我吧')
    test('紧急撤退',move(board(hurt,well,ice)).index==1 and move(board(hurt,well,ice)).kind=='switch')
    test('不换入残血',move(board(hurt,hurt,dead)).kind!='switch')
    test('不换入冻结',move(board(hurt,ice,dead)).kind!='switch')
    test('不凭未知血量切换',move(board(hurt,M(None,True),dead)).kind!='switch')
    test('低血量可击倒',move(board(hurt,hp=2)).lethal)
    test('无骰不切',move(board(hurt,dice={})).kind=='end')
    c=p.Context()
    c.withdrawn={1}
    test('同轮不回切',move(board(hurt,well,dead),c).kind!='switch')
    wet=replace(well,auras=('hydro',))
    cold=replace(well,auras=('cryo',))
    for cur,el in [(wet,'cryo'),(cold,'hydro')]:
        r=move(replace(board(cur,well,cur),enemies=(enemy(el),)))
        test('规避冻结'+el,r.kind=='switch' and r.index==1)
    test('冰附着不等于冻结',move(board(cold,dead,dead)).kind=='skill')
    test('优先无附着后台',move(replace(board(hurt,wet,well),enemies=(enemy('cryo'),))).index==2)
    test('超载斩杀',move(board(well,active=1,target='pyro',hp=5)).lethal)
    test('超导不高估穿透',not move(board(well,active=1,target='cryo',hp=5)).lethal)
    for el in ['cryo','hydro','dendro']:
        test('雷反应'+el,move(board(well,active=1,target=el,hp=4)).lethal)
    test('激化',move(board(well,active=2,target='electro',hp=4)).lethal)
    test('草不与冰反应',not move(board(well,active=2,target='cryo',hp=4)).lethal)
    test('敌方碎冰',move(replace(board(well,hp=4),enemies=(enemy('hydro',True),))).lethal)
    test('禁用已失败技能',move(board(well,hp=2),p.Context(attempted={('skill',3)})).index!=3)
    a=np.zeros((1080,1920,3),np.uint8)
    tile=V.images['frozen-live']
    a[799:830,735:766]=tile
    test('出战冻结图标',V.ice(a,750,814) and not V.ice(a,960,814))
    a[837:868,945:976]=tile
    test('后台冻结图标',V.ice(a,960,852) and not V.ice(a,960,814))
    a[799:830,735:766]=cv2.cvtColor(cv2.cvtColor(tile,cv2.COLOR_BGR2GRAY),cv2.COLOR_GRAY2BGR)
    test('排除灰色相似纹理',not V.ice(a,750,814))
    class Game:
        def delay(self,t): pass
    class Fake:
        def members(self,f):return None,f
        def enemies(self,f):return ()
    d=m.Duel(Game(),Fake(),lambda s:None)
    picks=[]
    d.select_member=lambda i:picks.append(i) or True
    test('强制选人跳过冻结',d.replace_member((dead,ice,hurt)) and picks[-1]==2)
    test('只剩冻结也可被迫选人',d.replace_member((dead,dead,ice)) and picks[-1]==2)
    check_cards(test,board,move,dead,hurt,well,ice)
    check_lineups(test,board,move,dead,well,Game)
    if local:
        import os
        if not os.getenv('SOLO_REPLAY_DIR'):
            raise ValueError('Set SOLO_REPLAY_DIR to the private fixture directory')
        logs=Path(os.environ['SOLO_REPLAY_DIR'])
        def frame(session,name):
            return cv2.imdecode(np.fromfile(logs/session/(name+'.jpg'),np.uint8),1)
        def jean(name):return frame('jean',name)
        frozen=jean('64-settle')
        slot,party=V.members(frozen)
        test('原始结算帧冻结',slot==2 and party[2].frozen and party[2].hp==4)
        b=V.board(jean('57-board'))
        test('水附着及后台凯亚',b.party[2].auras==('hydro',) and
             not b.party[2].frozen and move(b).kind=='switch')
        b=V.board(jean('70-board'))
        test('实拍双方歌声之环和雷草双召唤',[(s.kind,s.uses) for s in b.own]==[('eye',1),('cat',1)]
             and [(s.kind,s.uses) for s in b.opposing]==[('ring',1)])
        test('实拍蒲公英领域',V.board(jean('115-board')).opposing[0].kind=='field')
        test('换轮解冻',not b.party[2].frozen and not b.party[2].auras)
        test('前台水后台草',b.target_auras==('hydro',) and
             [e.auras for e in b.enemies if not e.active]==[('dendro',),('dendro',)])
        b=V.board(jean('115-board'))
        test('前后台冰',all(a.auras==('cryo',) and not a.frozen for a in b.party[:2]))
        b=V.board(frame('fire','02-board'))
        test('火附着',b.party[0].auras==('pyro',))
        b=V.board(frame('electro','46-board'))
        test('雷附着',b.target_auras==('electro',))
        # Composite only the frozen card into an actionable frame, never click.
        action=jean('70-board')
        action[570:845,1060:1280]=frozen[570:845,1060:1280]
        b=V.board(action)
        test('模拟行动帧',b and b.active==2 and b.party[2].frozen and move(b).kind=='switch')
        class Replay(Game):
            def __init__(self):self.clicks=[]
            def click(self,point):self.clicks.append(point)
            def capture(self):return action
        game=Replay()
        d=m.Duel(game,V,lambda s:None)
        d.phase_change=lambda *a:'enemy'
        d.scan_hand=lambda: []
        test('模拟执行切换',d.next_action(b) and game.clicks[0] in [(750,759),(960,759)]
             and len(game.clicks)==3 and d.context.switched)
        def kae(n):
            return cv2.imdecode(np.fromfile(next((logs/'kaeya').glob(n+'-*.jpg')),np.uint8),1)
        cards=V.visible_cards(kae('64'))
        test('凯亚局手牌含凯瑟琳',any(c.name=='凯瑟琳' for c in cards))
        test('实拍蒙德土豆饼手牌',any(c.name=='蒙德土豆饼' for c in
            V.visible_cards(frame('settlement','60-hand-open'))))
        panel=frame('settlement','66-card-play')
        test('实拍选中刻晴及三骰',V.food_panel(panel)[1]==[1] and V.selected_payment_dice(panel)==3)
        panel=kae('11')
        test('实拍无角色目标及单骰',V.food_panel(panel)[1]==[] and V.selected_payment_dice(panel)==1)
        # Reconstruct the logged hand and refreshed state. Frame 63 alone
        # predates the water icon seen when the live decision was made.
        old=V.board(kae('63'))
        refreshed=replace(old,party=old.party[:2]+(replace(old.party[2],auras=('hydro',)),),
                          enemies=old.enemies[:1],opponent_hp=None)
        r=move(refreshed,p.Context(round=3),cards)
        test('凯亚局按日志还原水附着后先打凯瑟琳',r.kind=='card' and r.card.name=='凯瑟琳')
        test('实拍冻结四骰优先保留三骰进攻',move(V.board(kae('72')),p.Context(round=3),
            [c for c in cards if c.name=='凯瑟琳']).kind=='switch')
        b=V.board(kae('54'))
        test('莫娜上场预防冻结',b.target.element=='hydro' and move(b,p.Context(switched=True)).kind=='switch')
        slot,team=V.members(kae('57'))
        test('凯亚局柯莱冻结',slot==2 and team[2].frozen and team[2].hp==6)
        b=V.board(kae('72'))
        test('实拍虚影耗尽减伤仍在场',b.opposing[0].kind=='mirror' and b.opposing[0].uses==0)
        test('实拍虚影减伤仍有效',m.t.shield(V.board(frame('settlement','101-board')).opposing)==1)
        test('雷电将军冻结后换人',b.active==0 and b.party[0].frozen and move(b).kind=='switch')
        for n in ('75','76','77','78'):
            b=V.board(kae(n))
            test('后台冻结恢复 '+n,b and b.active==1 and b.party[0].frozen
                 and [t.hp for t in b.party]==[3,2,5] and b.party[1].auras==('cryo',)
                 and b.party[2].auras==('hydro',) and sum(b.dice.values())==3)
        action=kae('78')
        game=Replay()
        d=m.Duel(game,V,lambda s:None)
        d.phase_change=lambda *a:'enemy'
        d.hand=[]
        d.context.switched=True
        test('卡点继续行动',d.next_action(b) and game.clicks[0]==(1170,759))
        d.context.attempted.add(('tune',0))
        d.observe(kae('21'),V.phase(kae('21')))
        d.next_action=lambda board: ('tune',0) not in d.context.attempted
        test('跨行动清理失败标记',d.observe(kae('23'),V.phase(kae('23'))))
        # Reproduce focus loss at live12 reroll line 340 using saved frames.
        first=frame('roll','05-roll')
        selected=frame('roll','06-reroll-selected')
        action=frame('settlement','02-board')
        from types import SimpleNamespace
        from windows_game import RunStopped
        class Paused(Game):
            def __init__(self):
                self.frames=iter([first,selected,action,action,action])
                self.last_client=SimpleNamespace(hwnd=7)
                self.clicks=[]
                self.moves=0
            def current_client(self):return self.last_client
            def capture(self):return next(self.frames)
            def click(self,pt):self.clicks.append(pt)
            def move(self,pt):
                self.moves+=1
                raise m.GameUnavailable('失去焦点')
        class Done(Exception):pass
        game=Paused()
        notes=[]
        d=m.Duel(game,V,notes.append)
        d.had_turn=True
        def finish(b):
            if b.active==0 and sum(b.dice.values())==8: raise Done()
            raise AssertionError('牌面未更新')
        d.next_action=finish
        try:d.run()
        except Done:pass
        test('重投移开鼠标失焦后继续',game.moves==1 and len(game.clicks)==8 and d.rolls==1)
        test('恢复不重复计轮',d.context.round==2 and not d._resume_roll)
        test('恢复有暂停提示',any('已暂停' in t for t in notes) and any('已回到前台' in t for t in notes))
        game=Paused()
        game.frames=iter([action])
        game.move=lambda pt:None
        d=m.Duel(game,V,notes.append)
        d._resume_roll=True
        d._roll_pending=True
        d._roll_labels=[die.label for die in V.phase(first).dice]
        test('已选七骰只确认一次',d.observe(selected,V.phase(selected)) and len(game.clicks)==1)
        game.delay=lambda t: (_ for _ in ()).throw(RunStopped())
        stopped=False
        try:d._resume('测试',7)
        except RunStopped:stopped=True
        test('暂停时F8仍可终止',stopped)
        end=frame('settlement','150-end')
        test('凯亚结算首帧胜利',V.phase(end).phase=='end' and V.settlement(end)=='胜利')
        check_sessions(test,end,V)
    return ok

def check_lineups(test,board,move,dead,well,Game):
    from types import SimpleNamespace
    t=m.t
    eye=t.Summon('eye',3)
    cat=t.Summon('cat',2)
    shield=t.Summon('mirror',1)
    empty=t.Summon('mirror',0)
    ring=t.Summon('ring',2)
    test('耗尽虚影仍有水伤',t.damage((empty,),('pyro',))==3 and not t.shield((empty,)))
    test('未知次数防止误报击倒',t.shield((t.Summon('mirror',None),))==1)
    test('未知卡不捏造伤害',t.damage((t.Summon('unknown',2),),())==0)
    test('次数不是本轮触发次数',t.damage((eye,),())==1)
    test('按顺序结算雷草激化',t.damage((eye,cat),())==4)
    test('草冰共存只消耗一次附着',t.hit('pyro',('cryo','dendro'))==(2,('dendro',)))
    test('歌声之环治疗并考虑自挂水',t.forecast((eye,),(ring,),())==(2,1))
    b=board(m.Member(4,True),well,dead,dice={'geo':1})
    test('无危险不浪费骰子',move(b).kind=='end')
    test('防回合末召唤击倒',move(replace(b,opposing=(eye,cat))).kind=='switch')
    test('召唤致死时主动回血',move(replace(b,opposing=(eye,cat),dice={'omni':2}),
         hand=[p.Card('蒙德土豆饼',(99,900))]).kind=='card')
    b=board(well,well,dead,active=1,hp=3)
    test('虚影扣减防假斩杀',move(b).lethal and not move(replace(b,opposing=(shield,))).lethal)
    test('零次虚影不再抵扣',move(replace(b,opposing=(empty,))).lethal)
    test('召唤伤害不计作即时击倒',not move(replace(b,opponent_hp=4,own=(eye,))).lethal)
    b=board(replace(well,burst=True),dead,dead,hp=4)
    test('眼在场增幅爆发',move(replace(b,own=(eye,))).lethal and not move(b).lethal)
    test('不重复召唤雷眼',move(replace(board(well,dead,dead),own=(eye,))).index==3)
    c=p.Context()
    c.summoned={'oz':2}
    test('奥兹标记为估计',m.estimated_summons(b,c).own[0].slot<0)
    c.round=3
    test('奥兹到期',not m.estimated_summons(b,c).own)
    try:
        try:m.configure(('凯亚','凯亚','砂糖'),1)
        except ValueError:test('拒绝重复角色',True)
        else:raise AssertionError('重复角色')
        for key,(names,lead) in t.PRESETS.items():
            m.configure(names,lead)
            test(key+'阵容同步',m.vision.BURST_ENERGY==tuple(t.HEROES[n].energy for n in names)
                 and m.duel.NAMES==names and m.duel.PARTY_ELEMENTS==p.PARTY_ELEMENTS)
            d=m.Duel(Game(),object(),lambda s:None)
            picks=[]
            d.select_member=lambda i:picks.append(i) or True
            test(key+'首发',d.observe(None,SimpleNamespace(phase='pick')) and picks==[lead]
                 and d.last_active==lead)
        m.configure(*t.PRESETS['新手融化'])
        test('新手凯亚首投留冰',m.reroll_elements(1,[well]*3,['cryo','omni','geo'])=={'geo'})
        test('凯亚爆发需要四冰',not any(s.index==1 for s in m.skills(
             board(well,replace(well,burst=True),well),p.Context(),1,{'cryo':3})))
        test('迪卢克融化击倒',move(board(well,dead,dead,hp=5,target='cryo')).lethal)
        r=move(board(well,well,dead,active=1,target='cryo',dice={'pyro':3,'cryo':3}))
        test('已挂冰考虑切迪卢克融化',r.kind=='switch' and r.index==0)
        c=p.Context()
        c.blades=3
        r=move(board(well,well,dead,active=1,dice={'geo':1},hp=2),c)
        test('寒冰之棱切换击倒',r.kind=='switch' and r.index==0)
        test('寒冰之棱先消耗虚影减伤',m.after_switch(replace(b,opposing=(shield,)),c).opponent_hp==3)
        test('迪卢克满能量爆发',move(board(replace(well,burst=True),dead,dead,hp=8)).lethal)
        test('砂糖普攻不可当成二点物理',not move(board(dead,dead,well,active=2,
             hp=2,dice={'anemo':1,'geo':2})).lethal)
        test('砂糖扩散不算直接加伤',not move(board(dead,dead,well,active=2,hp=4,target='pyro')).lethal)
        m.configure(('砂糖','迪卢克','凯亚'),2)
        test('交换位置后按角色判断火伤',move(board(dead,well,dead,active=1,hp=5,target='cryo')).lethal)
        test('凯亚第三位首投保留冰',m.reroll_elements(2,[well]*3,['cryo','omni','geo'])=={'geo'})
        m.configure(('莫娜','班尼特','芭芭拉'),0)
        test('芭芭拉不会把治疗当伤害',not any(s.lethal for s in m.skills(
             board(well,well,replace(well,burst=True),hp=5),p.Context(),2,{'omni':4})))
    finally:
        m.configure(t.DEFAULT,0)

def check_cards(test,board,move,dead,hurt,well,ice):
    from types import SimpleNamespace
    cake,lotus,quick,free,kath,guoba,mint,church,inn=[
        p.Card(n,(660+j*100,900)) for j,n in enumerate(('蒙德土豆饼','莲花酥','交给我吧',
        '换班时间','凯瑟琳','绝云锅巴','兽肉薄荷卷','西风大教堂','望舒客栈'))]
    def solo(n):
        return board(dead,hurt,dead,active=1,dice={'omni':n})
    for n in (1,2,3,4):
        r=move(solo(n),hand=[cake])
        test(f'仅剩刻晴2血{n}骰吃饼',r.kind=='card' and r.card==cake and r.index==1)
    test('有斩杀先击倒',move(replace(solo(4),opponent_hp=2),hand=[cake]).lethal)
    test('最后一骰保留撤退',move(board(hurt,well,dead,dice={'geo':1}),hand=[cake]).kind=='switch')
    test('治疗不妨碍撤退',move(board(hurt,well,dead,dice={'geo':2}),hand=[cake]).card==cake)
    test('后台残血定向治疗',move(board(well,hurt,dead),hand=[cake]).index==1)
    test('满血不消耗料理',move(board(well,well,dead),hand=[cake]).card is None)
    test('无替补减伤',move(solo(1),hand=[lotus]).card==lotus)
    c=p.Context()
    c.food={(1,1):'food_heal'}
    test('同轮饱腹跳过',move(solo(1),c,[cake,lotus]).kind=='end')
    c.round=2
    test('下轮可再次治疗',move(solo(1),c,[cake]).card==cake)
    test('冻结零骰先减费',move(board(ice,well,dead,dice={}),hand=[free]).card==free)
    test('零骰仅速切仍需费用',move(board(ice,well,dead,dice={}),hand=[quick]).kind=='end')
    test('没有替补不浪费速切',move(solo(1),hand=[quick,kath,free]).kind=='end')
    frozen=board(ice,well,dead,dice={'omni':5})
    test('冻结速切优先于吃饼',move(frozen,hand=[cake,quick]).card==quick)
    test('紧急换人考虑凯瑟琳',move(frozen,p.Context(round=4),[kath]).card==kath)
    test('避免支援挤掉三费技能',move(replace(frozen,dice={'omni':4}),hand=[kath]).kind=='switch')
    test('不重复部署凯瑟琳',move(frozen,p.Context(katheryne=True),[kath]).kind=='switch')
    test('满支援不打凯瑟琳',move(frozen,p.Context(supports=4),[kath]).kind=='switch')
    test('速切生效后再减费',move(frozen,p.Context(fast=True),[quick,free]).card==free)
    test('两种效果生效后执行换人',move(frozen,p.Context(fast=True,discount=True),[quick,free]).kind=='switch')
    b=board(well,well,dead,target='pyro',dice={'omni':4},hp=5)
    test('当前可普攻仍考虑速切超载',move(b,hand=[quick]).card==quick)
    test('减费带来额外技能',move(replace(b,dice={'omni':3}),hand=[free]).card==free)
    test('第四轮有余骰仍可部署',move(board(well,well,dead),p.Context(round=4),[kath]).card==kath)
    test('教堂有余骰可使用',move(board(m.Member(5,True),dead,dead),hand=[church]).card==church)
    test('后台受伤部署客栈',move(board(well,hurt,well),hand=[inn]).card==inn)
    normal=board(well,dead,dead,dice={'electro':2,'anemo':3})
    test('普攻前使用锅巴',move(normal,hand=[guoba]).card==guoba)
    test('连续普攻可用薄荷卷',move(normal,hand=[mint]).card==mint)
    c=p.Context()
    c.food={(1,0):'normal_discount'}
    test('薄荷卷生效后两骰普攻',move(replace(normal,dice={'electro':2}),c).index==3)
    need=board(dead,well,dead,active=1,dice={'electro':2,'geo':1})
    test('不调和最后的治疗和速切',move(need,hand=[cake,quick,free]).kind=='skill')
    disposable=p.Card('快快缝补术',(330,900))
    r=move(need,hand=[cake,disposable])
    test('保留治疗改调和闲牌',r.kind=='tune' and r.card==disposable)

    class FakeGame:
        def __init__(self): self.clicks=[]
        def capture(self): return None
        def delay(self,t): pass
        def drag(self,start,end): self.target=end
        def move(self,pt): pass
        def click(self,pt): self.clicks.append(pt)
    class Panel:
        target=[1]
        cost=1
        hp=4
        def phase(self,*args,**kw): return SimpleNamespace(phase='action')
        def food_panel(self,f): return SimpleNamespace(point=(980,960)),self.target
        def selected_payment_dice(self,f): return self.cost
        def board(self,f): return board(dead,m.Member(self.hp,True),dead,active=1,dice={})
    def attempt(target,cost,hp):
        v=Panel()
        v.target,v.cost,v.hp=target,cost,hp
        d=m.Duel(FakeGame(),v,lambda s:None)
        d.select_card=lambda c:True
        move(solo(1),d.context,[cake])
        return d.use_card(solo(1),cake),d
    used,d=attempt([1],1,4)
    test('正确角色付款并确认回血',used and d.game.clicks==[(980,960)] and
         d.game.target==(960,715) and m.food_status(d.context,1)=='food_heal')
    for target,cost in [([0],1),([1,2],1),([1],2),([],1)]:
        used,d=attempt(target,cost,4)
        test(f'错误目标或费用拒绝确认 {target} {cost}',not used and (980,960) not in d.game.clicks)
    used,d=attempt([1],1,2)
    test('血量未提高不记成功不重试',not used and not m.food_status(d.context,1)
         and move(solo(1),d.context,[cake]).kind=='end')
    for n,card in ((0,free),(4,quick)):
        state=replace(frozen,dice={'omni':n})
        panel=Panel()
        panel.board=lambda f:state
        d=m.Duel(FakeGame(),panel,lambda s:None)
        d.scan_hand=lambda:[card]
        d.use_card=lambda b,c:c==card
        test(f'冻结{n}骰读手牌并执行换人准备',d.next_action(state) and d.cards_played==1)


def check_sessions(test,end,vision):
    """Exercise the actual Tk buttons, worker and CSV writer using isolated data."""
    import csv, logging, tempfile
    import solo_app as app
    from types import SimpleNamespace
    from datetime import datetime
    from windows_game import RunStopped
    original={key:getattr(app,key) for key in
              ('WindowsGame','Vision','Duel','DATA','LOGGER','datetime','save_result')}
    games=[]
    class Replay:
        def __init__(self,stop):
            self.last_client=SimpleNamespace(hwnd=9)
            self.captures=0
            self.closed=False
            self.index=len(games)
            games.append(self)
        def capture(self):
            self.captures+=1
            if self.index==3: raise RunStopped()
            if self.captures>1: raise m.GameUnavailable('已切出')
            return end
        def delay(self,t):
            raise AssertionError('明确胜负后不应继续等待')
        def close(self): self.closed=True
    class Match(m.Duel):
        def run(self):
            n=self.game.index
            self.report(f'样本 {n}')
            if n!=2:
                self.had_turn=True
                self.rolls=n+1
                self.opened=self.picked=n==0
            return super().run()
    class Clock(datetime):
        @classmethod
        def now(cls): return cls(2000,1,1,0,0,0)
    def read(path): return path.read_text(encoding='utf-8-sig')
    def rows(path): return list(csv.reader(read(path).splitlines()))
    with tempfile.TemporaryDirectory() as tmp:
        root=app.tk.Tk()
        root.withdraw()
        try:
            app.DATA=base=Path(tmp)
            app.LOGGER=logging.Logger('session-test',logging.INFO)
            app.datetime=Clock
            app.WindowsGame=Replay
            app.Duel=Match
            app.Vision=lambda path:vision
            ui=app.App(root)
            win=m.lab.open_lab(app,root)
            win.withdraw()
            root.update_idletasks()
            test('离线窗口',win.winfo_exists() and ui.lab_button.winfo_exists())
            win.destroy()
            ui.slots[1].set('雷电将军')
            ui.start_button.invoke()
            test('界面拒绝重复选择',ui.worker is None and not games)
            ui.preset.set('新手融化')
            ui.preset.event_generate('<<ComboboxSelected>>')
            test('界面一键新手队',tuple(w.get() for w in ui.slots)==m.t.PRESETS['新手融化'][0]
                 and ui.leader.current()==1)
            def play(screens=False):
                ui.save_frames.set(screens)
                ui.start_button.invoke()
                ui.worker.join(30)
                if ui.worker.is_alive(): raise AssertionError('工作线程未退出')
                ui.refresh()
                return ui.log.get('1.0','end')
            a=play(True)
            test('记录首发和阵容','首发 凯亚' in a and '迪卢克' in a and ui.team_file.is_file())
            ui.preset.set('雷草激化')
            ui.preset.event_generate('<<ComboboxSelected>>')
            ui.messages.put('延迟的旧消息')
            b=play()
            test('同一窗口清空旧日志和排队消息','样本 0' in a and '样本 1' in b
                 and '样本 0' not in b and '旧消息' not in b)
            first,second=sorted(base.glob('对局-*'))
            test('同秒启动独立建目录',first!=second and second.name.endswith('-001'))
            test('按局开关截图',len(list(first.glob('*-end.jpg')))==1 and not list(second.glob('*.jpg')))
            f,g=[read(x/'本局日志.log') for x in (first,second)]
            test('两局磁盘日志隔离','样本 0' in f and '样本 1' not in f and '样本 1' in g and '样本 0' not in g)
            total=base/'对局统计.csv'
            data=rows(total)
            test('两局总表和单局表一致',len(data)==3 and data[1]==rows(first/total.name)[1]
                 and data[2]==rows(second/total.name)[1])
            test('起手与接管分开统计',data[1][2:5]==['起手','胜利','1'] and data[1][-1]=='是'
                 and data[2][2:5]==['接管','胜利','2'] and data[2][-1]=='否')
            test('结算后失焦不再请求截图',all(g.captures==1 for g in games))
            test('停留在结算页不重复计入','未重复计入' in play() and rows(total)==data)
            test('停止不写入胜负','已停止' in play() and rows(total)==data)
            def locked(path,r):
                if path==total: raise PermissionError('模拟总表被占用')
                original['save_result'](path,r)
            app.save_result=locked
            test('总表占用仍能保存单局结果','统计未写入' in play()
                 and rows(sorted(base.glob('对局-*'))[-1]/total.name)[1][3]=='胜利')
            test('每次释放截图与日志句柄',len(games)==5 and all(g.closed for g in games)
                 and not app.LOGGER.handlers and ui.worker is None)
        finally:
            root.destroy()
            for key,value in original.items(): setattr(app,key,value)
