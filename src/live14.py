"""live14 — visual state + NPC policy for the original live12 client."""
from dataclasses import dataclass, replace
from pathlib import Path
import cv2
import numpy as np
import duel
import policy as p
import vision
import time
import logging
from queue import Empty
from windows_game import GameUnavailable

@dataclass(frozen=True)
class Member(p.Member):
    auras: tuple = ()

@dataclass(frozen=True)
class Enemy:
    x: int
    active: bool
    auras: tuple
    frozen: bool
    element: str = ""

@dataclass
class Board(p.Board):
    enemies: tuple = ()

    @property
    def target(self):
        return next((e for e in self.enemies if e.active), None)

    @property
    def target_auras(self):
        return self.target.auras if self.target else ((self.opponent_aura,) if self.opponent_aura else ())

# Coordinates refer to the 1920 x 1080 normalized capture, not desktop pixels.
SCALES = ((1.,1.),(.91,.91),(1.07,1.05))
ELEMENTS = ('cryo','pyro','hydro','electro','dendro')
FACES = {'kaeya':'cryo','barbara':'hydro','agent':'pyro','bennett':'pyro','mona':'hydro','mona2':'hydro'}

class Vision(vision.Vision):
    def food_panel(self,frame):
        button=self.locate(frame,'play-card',(757,866,1165,1049),.76,
                           scales=vision.CONTROL_SCALES)
        targets=[i for i,x in enumerate(vision.SLOTS)
                 if self.locate(frame,'pay-selected',(x-55,653,x+55,807),.90)]
        return button,targets

    def __init__(self, assets):
        super().__init__(assets)
        for path in (Path(__file__).parent / 'assets').glob('*.png'):
            if path.stem not in self.images:
                self.images[path.stem] = cv2.imdecode(np.fromfile(path,np.uint8),1)
        for key in ['aura-'+e for e in ELEMENTS]+['frozen-live']+['face-'+e for e in FACES]:
            if self.images.get(key) is None:
                raise ValueError('缺少模板 '+key)

    def auras(self, frame, x, y):
        # A small icon may be offset horizontally when cryo and dendro coexist.
        found = []
        for el in ELEMENTS:
            hit = self.locate(frame,'aura-'+el,(x-54,y-22,x+54,y+22),.58,scales=SCALES)
            if not hit: continue
            u,w = hit.point
            b,g,r = frame[w-11:w+11,u-11:u+11].mean((0,1))
            color = {'cryo':min(b,g)-r>28 and abs(b-g)<29,
                     'hydro':b-r>45 and b-g>15,
                     'pyro':r-b>38 and r-g>28,
                     'electro':min(b,r)-g>15 and b-g>35,
                     'dendro':g-b>32 and g-r>8}
            if color[el]:
                found.append((hit.score,el,u))
        if not found: return ()
        found.sort(reverse=True)
        if (len(found)==2 and {h[1] for h in found}=={'cryo','dendro'}
                and abs(found[0][2]-found[1][2])>25):
            return tuple(h[1] for h in sorted(found,key=lambda h:h[2]))
        return (found[0][1],)

    def ice(self, frame, x, y):
        # The red snowflake is inside the bottom status row, below the old ROI.
        area=(x-85,y-21,x+83,y+21)
        for key,cutoff in [('frozen-live',.71),('角色状态_冻结',.76)]:
            hit=self.locate(frame,key,area,cutoff,scales=SCALES+((.88,.89),))
            if hit:
                u,w=hit.point
                b,g,r=frame[w-7:w+7,u-7:u+7].mean((0,1))
                if r>145 and r-max(b,g)>45 and abs(b-g)<32:
                    return True
        return False

    def members(self, frame, read_hp=True):
        active, raw = super().members(frame,read_hp)
        if not read_hp:
            # At reroll the previous round's freeze has expired.
            return active,tuple(replace(m,frozen=False) for m in raw)
        # A frozen reserve has the same blue glow as the active. When its
        # pointer disappears, independently verify exactly one raised card.
        back_ice={i for i,x in enumerate(vision.SLOTS)
                  if raw[i].alive and self.ice(frame,x,852)}
        if back_ice and (active is None or active in back_ice):
            front_slots=[]
            for i,x in enumerate(vision.SLOTS):
                if not raw[i].alive or i in back_ice: continue
                h=self.locate(frame,'party-tip-live',(x-100,566,x-50,600),.5,
                              scales=vision.PARTY_SCALES)
                if h and abs(h.point[0]-x+75)<=5 and abs(h.point[1]-583)<=4:
                    if self.health(frame,x-74,609):
                        front_slots.append(i)
            active=front_slots[0] if len(front_slots)==1 else None
        party=[]
        for i,(x,m) in enumerate(zip(vision.SLOTS,raw)):
            if not m.alive:
                party.append(Member(0,False))
                continue
            hp=m.hp
            ice_front = active in (i,None) and self.ice(frame,x,814)
            if ice_front and (active is None or hp is None):
                # Ice glow can mask the HP pointer. Require digit confirmation.
                value=self.health(frame,x-74,609)
                if value:
                    active,hp=i,value
            front=i==active
            frozen=ice_front or (not front and i in back_ice)
            if not front and i in back_ice:
                hp=self.health(frame,x-74,647) or hp
            elif front and hp is None and back_ice:
                hp=self.health(frame,x-74,609)
            party.append(Member(hp,True,m.burst,frozen,self.auras(frame,x,563 if front else 601)))
        return active,tuple(party)

    def opponent_aura(self,frame,x,y):
        self._enemy_x=x+73
        a=self.auras(frame,x+73,y-25)
        return a[0] if a else None

    def opponent(self,frame):
        self._enemy_x=None
        hp,aura=super().opponent(frame)
        if self._enemy_x is not None:
            return hp,aura
        # During Mona's animation the 10/11 can be missed. A unique raised
        # HP pointer plus a matching portrait confirms position independently.
        candidates=[]
        for x in (678,782,887,991,1096):
            tip=self.locate(frame,'enemy-tip',(x-24,223,x+24,258),.46,
                            scales=vision.PARTY_SCALES)
            if not tip or abs(tip.point[0]-x)>6 or abs(tip.point[1]-243)>5: continue
            area=(x+27,253,x+119,338)
            if any(self.locate(frame,'face-'+key,area,.76) for key in FACES):
                candidates.append(x)
        if len(candidates)!=1: return hp,aura
        x=candidates[0]
        return self.health(frame,x,266),self.opponent_aura(frame,x,243)

    def enemies(self,frame,active_x=None):
        # Two-character NPC fights use centers halfway between the usual slots.
        slots=(647,751,855,960,1065,1169,1273,1378)
        active=min(slots,key=lambda v:abs(v-active_x)) if active_x is not None else None
        result=[]
        for x in slots:
            if active is not None and (abs(active-x)+50)//104%2: continue
            tip=self.locate(frame,'enemy-tip',(x-99,186,x-46,261),.43,scales=vision.PARTY_SCALES)
            if x!=active and (not tip or abs(tip.point[0]-x+73)>8 or abs(tip.point[1]-206)>6):
                continue
            top=243 if x==active else 205
            area=(x-46,top+10,x+46,top+95)
            element=next((el for name,el in FACES.items()
                          if self.locate(frame,'face-'+name,area,.73)), '')
            auras=self.auras(frame,x,top-25)
            frozen=self.ice(frame,x,top+229)
            if x==active or element or auras or frozen:
                result.append(Enemy(x,x==active,auras,frozen,element))
        return tuple(result)

    def board(self,frame):
        self._enemy_x=None
        b=super().board(frame)
        if b is None: return None
        opponents=self.enemies(frame,self._enemy_x)
        target=next((e for e in opponents if e.active),None)
        aura=target.auras[0] if target and target.auras else b.opponent_aura
        return Board(b.active,b.party,b.dice,b.opponent_hp,aura,opponents)


# Leave payment, tuning, skill costs and card prerequisites to live12.
_base_skills = p.skills
_base_choose = p.choose
_base_tune = p.tuning_choice
FOODS={'food_heal','food_defend','food_attack','normal_discount'}
SWITCH_CARDS={'fast','discount','katheryne'}

def food_status(ctx,i):
    return getattr(ctx,'food',{}).get((ctx.round,i))

def protected_tune(board,context,hand,baseline):
    # Never sacrifice the last copy of a rescue card to improve a skill.
    protect={'food_heal','food_defend','fast','discount'}
    if not context.katheryne and context.supports<4: protect.add('katheryne')
    if any(m.alive and m.hp is not None and m.hp<=5 for m in board.party):
        protect.update(('heal','heal_backline'))
    candidates=[]
    held=set()
    for c in hand:
        kind=p.CARDS[c.name].kind
        if kind in protect and kind not in held:
            held.add(kind)
        elif ('card',c.point) not in context.attempted:
            candidates.append(c)
    return _base_tune(board,context,candidates,baseline)

def reaction(element,auras):
    table={'electro':{'pyro':2,'cryo':1,'hydro':1,'dendro':1},
           'dendro':{'pyro':1,'electro':1,'hydro':1}}
    return next((table[element][a] for a in auras if a in table[element]),0)

def skills(board,context,active,dice,blocked=()):
    if not board.party[active].alive or board.party[active].hp==0 or board.party[active].frozen:
        return []
    # Base scores already include +1 for simple reactions. Remove that component
    # first, then calculate direct damage once without counting splash as lethal.
    plain=replace(board,opponent_hp=None,opponent_aura=None)
    options=[]
    available=_base_skills(plain,context,active,dice,blocked)
    food=food_status(context,active)
    if food=='normal_discount' and not any(x.index==3 for x in available):
        if 3 not in blocked and p.spend(dice,p.PARTY_ELEMENTS[active],1,1) is not None:
            available.append(p.Choice('skill',1.4,3))
    for act in available:
        index=act.index
        dmg={3:2,2:(0,3,3)[active],1:(3,4,2)[active]}[index]
        extra=0
        if index==3:
            # Keqing's infusion cannot be inferred from the normal attack button.
            if active!=1 and board.target and board.target.frozen: extra=2
            if food=='food_attack': extra+=1
        elif dmg:
            extra=reaction(p.PARTY_ELEMENTS[active],board.target_auras)
        dmg+=extra+int(index==1 and context.round<=context.raiden_summon_until)
        lethal=0<(board.opponent_hp or 0)<=dmg
        options.append(replace(act,score=act.score+extra+3*lethal,lethal=lethal))
    return options

def exposure(member, enemies):
    """Risk budget in HP equivalents. Active threats outweigh bench threats."""
    risk=0.
    for a in member.auras:
        risk=max(risk,1.0 if a in ('cryo','hydro','pyro') else .7)
        for e in enemies:
            pair={a,e.element}
            if e.frozen or len(pair)<2: continue
            if pair=={'cryo','hydro'}:
                risk=max(risk,3.5 if e.active else 1.7)
            elif 'pyro' in pair and pair & {'hydro','cryo','electro'}:
                risk=max(risk,2.0 if e.active else 1.0)
    return risk

def reserve(member,enemies):
    return (member.hp if member.hp is not None else 3)-exposure(member,enemies)

def viable(member):
    return member.alive and member.hp!=0 and not member.frozen

def select(board,ctx,hand):
    """Return the chosen action and the reason for the actual refreshed frame."""
    a=board.active
    me=board.party[a]
    dice=board.dice
    if not me.alive or me.hp==0:
        return p.Choice('end',0),'出战位已倒下'
    blocked={i for kind,i in ctx.attempted if kind=='skill'}
    now=skills(board,ctx,a,dice,blocked)
    finishing=[move for move in now if move.lethal]
    if finishing:
        return max(finishing,key=lambda move:move.score),'预计本次技能可击倒'
    total=sum(dice.values())
    ready={}
    for card in hand:
        if card.name not in p.CARDS or ('card',card.point) in ctx.attempted: continue
        effect=p.CARDS[card.name]
        if effect.support and ctx.supports>=4: continue
        if effect.cost>total: continue
        if effect.matching and not any(p.spend(dice,k,effect.cost,0) is not None
                                        for k in p.ELEMENTS if k!='omni'): continue
        ready.setdefault(effect.kind,card)
    def play(kind,reason,target=0):
        card=ready[kind]
        return p.Choice('card',8,index=target,card=card),card.name+'，'+reason
    discount=not ctx.discount and 'discount' in ready
    quick=not ctx.fast and 'fast' in ready
    kath=not (ctx.fast or ctx.katheryne or quick) and 'katheryne' in ready
    fee=int(not (ctx.discount or discount))
    after=p.spend(dice,p.PARTY_ELEMENTS[a],0,fee)
    budget=reserve(me,board.enemies)
    danger=exposure(me,board.enemies)
    safe=[]
    if after is not None and ('switch',0) not in ctx.attempted:
        for i,m in enumerate(board.party):
            if i==a or not viable(m) or ('switch',i) in ctx.attempted: continue
            follow=skills(board,ctx,i,after)
            potential=max((v.score for v in follow),default=0)
            safety=reserve(m,board.enemies)
            if not me.frozen and (m.hp is None or safety<=2 or
                    i in getattr(ctx,'withdrawn',set())):
                continue
            safe.append((i,safety,potential,any(v.lethal for v in follow)))
    desperate=me.hp is not None and budget<=3
    # An identified water/ice attacker can disable even a healthy character.
    threatened=danger>=3 or (danger>=1.6 and (not now or budget<=4))
    candidates=[s for s in safe if me.frozen or (
        (desperate or threatened) and s[1]>=budget+(0 if danger>=3 else 1.5) and
        (not ctx.switched or budget<=2 or danger>=3) and
        (not threatened or desperate or exposure(board.party[s[0]],board.enemies)<danger))]
    def switch(i,why,emergency):
        reason=why+'，准备切换至'+p.NAMES[i]
        if quick and total: return play('fast',reason)
        if discount: return play('discount',reason)
        if kath and total>fee:
            paid=p.spend(after,p.PARTY_ELEMENTS[i],0,1)
            before=max((s.score for s in skills(board,ctx,i,after)),default=0)
            later=max((s.score for s in skills(board,ctx,i,paid)),default=0)
            if later>=before and (later or (emergency and total-fee>=2)):
                return play('katheryne',reason)
        return p.Choice('switch',9,i),why

    # An immediate heal may save the active without forfeiting a switch.
    # Never spend the only escape die on a frozen character.
    can_eat=lambda i: not food_status(ctx,i) and (ctx.round,i) not in getattr(ctx,'food_failed',set())
    if not me.frozen and can_eat(a) and me.hp and me.hp<=7:
        remain=p.spend(dice,p.PARTY_ELEMENTS[a],0,1)
        preserves=remain is not None and (not now or bool(skills(board,ctx,a,remain,blocked)))
        escape=not candidates or total>fee
        if 'food_heal' in ready and escape and (budget<=3 or (me.hp<=5 and preserves)
                                                or (not now and total<=2)):
            return play('food_heal',f'治疗{p.NAMES[a]}，当前{me.hp}血',a)
        if 'food_defend' in ready and not candidates and (budget<=3 or (budget<=5 and preserves)):
            return play('food_defend','保护出战角色'+p.NAMES[a],a)
    if candidates:
        def rank(item):
            i,hp,value,kill=item
            return (hp>3, hp*.54+min(value,5)*.68+int(kill)+.3*board.party[i].burst)
        i=max(candidates,key=rank)[0]
        why='冻结' if me.frozen else ('低血量或反应致死风险' if desperate else '规避元素反应')
        return switch(i,why,True)
    if me.frozen:
        return p.Choice('end',0),'冻结且无法安全换人'
    usable=[c for c in hand if c.name in p.CARDS and
            p.CARDS[c.name].kind not in SWITCH_CARDS and
            not (p.CARDS[c.name].kind=='crane' and not viable(board.party[(a+1)%3]))]
    local=replace(ctx,switched=True)
    local.food=getattr(ctx,'food',{})
    best=_base_choose(board,local,usable)
    if not ctx.switched:
        score_to_beat=best.score+.35
        preferred=None
        for i,safety,value,kill in safe:
            rapid=ctx.fast or quick
            if not rapid and kath and total>fee:
                paid=p.spend(after,p.PARTY_ELEMENTS[i],0,1)
                rapid=value>0 and any(s.score>=value for s in skills(board,ctx,i,paid))
            if (i in getattr(ctx,'withdrawn',set()) or
                    exposure(board.party[i],board.enemies)>=3 or
                    (safety<=3 and not (kill and rapid))): continue
            cost=.2 if rapid else 1.8
            score=value-cost-max(0,5-safety)*.55
            if value and score>score_to_beat:
                preferred,score_to_beat=i,score
        if preferred is not None:
            return switch(preferred,'换人后可用技能收益更高',False)
    injured=[i for i,m in enumerate(board.party) if i!=a and m.alive and m.hp and m.hp<=4]
    if 'food_heal' in ready and (total%3 or not now) and best.kind!='tune':
        after_food=p.spend(dice,p.PARTY_ELEMENTS[a],0,1)
        if not now or max((s.score for s in skills(board,ctx,a,after_food,blocked)),default=0)>=max(s.score for s in now):
            for i in sorted(injured,key=lambda j:board.party[j].hp):
                if can_eat(i):
                    return play('food_heal','治疗后台'+p.NAMES[i],i)
    if best.kind=='skill' and best.index==3 and can_eat(a) and me.hp and me.hp>4:
        if 'food_attack' in ready:
            return play('food_attack','强化下一次普通攻击',a)
        if 'normal_discount' in ready and total>=5 and total%3==2:
            paid=p.spend(dice,p.PARTY_ELEMENTS[a],0,1)
            if p.spend(paid,p.PARTY_ELEMENTS[a],2,2) is not None:
                return play('normal_discount','预计可连续普攻',a)
    # Spare dice can fund ongoing support, even after the third round.
    if best.kind in ('skill','end') and total:
        if best.kind=='end' and 'heal' in ready and me.hp and me.hp<=7:
            return play('heal','回合末治疗出战角色')
        if best.kind=='end' and 'heal_backline' in ready and injured:
            return play('heal_backline','回合末治疗后台角色')
        if kath and any(i!=a and m.alive for i,m in enumerate(board.party)) and total%3:
            paid=p.spend(dice,p.PARTY_ELEMENTS[a],0,1)
            if best.kind=='end' or any(s.score>=best.score for s in skills(board,ctx,a,paid,blocked)):
                return play('katheryne','保留当前技能费用，准备后续速切')
    return best,('无合适行动，保留治疗和换人牌' if best.kind=='end' else '')

def label(auras):
    return ''.join(duel.ELEMENT_NAMES[e] for e in auras) or '无'

def choose(board,ctx,hand):
    move,why=select(board,ctx,[c for c in hand if c.name in p.CARDS])
    ctx.selected=move
    ctx.decision_board=board
    report=getattr(ctx,'report',None)
    if report:
        ally='、'.join(p.NAMES[i]+('倒下' if not m.alive else
                       str(m.hp or '?')+'血/'+label(m.auras)+('冻结' if m.frozen else ''))
                       for i,m in enumerate(board.party))
        enemy='、'.join(str(e.x)+('*' if e.active else '')+label(e.auras)+
                        ('冻结' if e.frozen else '') for e in board.enemies)
        if not why and move.card:
            why=('调和 ' if move.kind=='tune' else '使用 ')+move.card.name
        if not why and move.kind=='skill':
            why='选择'+duel.SKILL_NAMES[move.index]+f'，技能评分 {move.score:.2f}'
        notes=[]
        kinds={p.CARDS[c.name].kind for c in hand if c.name in p.CARDS}
        if move.kind=='switch' and 'katheryne' in kinds:
            if ctx.fast: notes.append('已有速切')
            elif ctx.katheryne: notes.append('已部署凯瑟琳')
            elif ctx.supports>=4: notes.append('支援位已满')
            else: notes.append('跳过凯瑟琳，优先保证换人和后续技能费用或避开失败操作')
        if 'food_heal' in kinds and (not move.card or p.CARDS[move.card.name].kind!='food_heal'):
            if food_status(ctx,board.active): notes.append('出战角色本轮已用料理')
            elif (ctx.round,board.active) in getattr(ctx,'food_failed',set()):
                notes.append('本轮料理未核实，不重复尝试')
            elif move.kind=='switch' and sum(board.dice.values())==1 and not ctx.discount:
                notes.append('保留最后一骰换人')
        if notes: why+='，'+'，'.join(notes)
        report('己方 '+ally+'，敌方附着 '+(enemy or '未确认')+
               ('，'+why if why else '')+(' → '+p.NAMES[move.index] if move.kind=='switch' else ''))
    return move

class Duel(duel.Duel):
    def use_card(self,board,card):
        effect=p.CARDS[card.name]
        if effect.kind not in FOODS:
            used=super().use_card(board,card)
            if used and effect.kind in SWITCH_CARDS:
                self.context.attempted.discard(('card',card.point))
            return used
        ctx=self.context
        choice=getattr(ctx,'selected',None)
        if not choice or choice.card!=card or choice.kind!='card': return False
        board=ctx.decision_board
        i=choice.index
        who=board.party[i]
        if not who.alive or not who.hp or food_status(ctx,i): return False
        # A failed or interrupted attempt cannot start an endless retry loop.
        key=(ctx.round,i)
        ctx.food_failed=getattr(ctx,'food_failed',set())
        if key in ctx.food_failed: return False
        ctx.food_failed.add(key)
        before=self.select_card(card)
        if before is None: return False
        point=(vision.SLOTS[i],715 if i==board.active else 754)
        self.game.drag(card.point,point)
        self.game.delay(1.05)
        preview=self.game.capture()
        button,targets=self.vision.food_panel(preview)
        self.snapshot(preview,'food-preview')
        if button and not targets:
            self.game.click(point)
            self.game.delay(.55)
            preview=self.game.capture()
            button,targets=self.vision.food_panel(preview)
            self.snapshot(preview,'food-target')
        if not button or targets!=[i] or self.vision.selected_payment_dice(preview)!=effect.cost:
            self.report(f'{card.name} 未能核实目标 {p.NAMES[i]} 或费用，跳过本次料理')
            if button: self.game.click((1867,46))
            self.hand=None
            return False
        self.game.click(button.point)
        self.game.delay(1.25)
        self.game.move(duel.NEUTRAL)
        self.hand=None
        for _ in range(4):
            frame=self.game.capture()
            phase=self.vision.phase(frame,check_roll=False).phase
            if phase=='action':
                after=self.vision.board(frame)
                if (after and after.active==board.active and
                    sum(after.dice.values())==sum(board.dice.values())-effect.cost):
                    hp=after.party[i].hp
                    if effect.kind=='food_heal':
                        confirmed=hp is not None and hp>who.hp
                    elif effect.cost:
                        confirmed=True
                    else:
                        count=self.vision.collapsed_count(frame)
                        confirmed=count is not None and count==ctx.hand_size-1
                    if confirmed:
                        ctx.food=getattr(ctx,'food',{})
                        ctx.food[key]=effect.kind
                        ctx.hand_size=max(0,ctx.hand_size-1)
                        self.snapshot(frame,'food-confirmed')
                        self.report(f'已使用手牌 {card.name} → {p.NAMES[i]}，血量 {who.hp} → {hp or "?"}')
                        return True
            elif phase in ('enemy','settle','forced','end'): break
            self.game.delay(.4)
        self.snapshot(frame,'food-unconfirmed')
        self.report('未确认料理生效，本回合不对该角色重复尝试')
        return False

    def _resume(self,problem,hwnd):
        # Abort the interrupted call stack, including any drag, before waiting.
        # Never repeat a click using coordinates captured before a focus loss.
        self.report('已暂停，'+str(problem)+'。切回原神后自动重读，按 F8 可停止')
        self.previous_partial=self.hand=self.last_board=None
        self.board_misses=self.collapse_attempts=0
        self.context.attempted.clear()
        self.last_seen_phase=''
        until=time.monotonic()+600
        while time.monotonic()<until:
            self.game.delay(.45)
            try:
                client=self.game.current_client()
                if hwnd is not None and client.hwnd!=hwnd:
                    raise RuntimeError('原神窗口已更换，请重新开始接管')
                self.game.delay(.75)
                if self.game.current_client()!=client: continue
                self.game.capture()
                if self.game.last_client!=client: continue
            except GameUnavailable:
                continue
            self.report('原神已回到前台，窗口稳定，重新识别当前阶段')
            return
        raise RuntimeError('暂停超过 10 分钟，已停止自动操作')

    def reroll(self,before,screen):
        self._roll_labels=tuple(d.label for d in screen.dice)
        if not getattr(self,'_resume_roll',False):
            self._roll_pending=not self.resubmitted
        try:
            return super().reroll(before,screen)
        except GameUnavailable:
            # live12 increments round and updates support effects before calling
            # reroll. Reconcile the dice without running that setup twice.
            self._resume_roll=True
            raise

    def run(self):
        deadline=time.monotonic()+95
        hwnd=None
        while time.monotonic()<deadline:
            try:
                frame=self.game.capture()
                if hwnd is None: hwnd=self.game.last_client.hwnd
                if self.game.last_client.hwnd!=hwnd:
                    raise RuntimeError('原神窗口已更换，请重新开始接管')
                screen=self.read_phase(frame)
                phase=screen.phase
                if phase!=self.last_seen_phase:
                    self.last_seen_phase=phase
                    self.snapshot(frame,phase)
                if phase=='end' or (phase=='wait' and self.had_turn and
                                    time.monotonic()-self.last_settlement_check>6):
                    self.last_settlement_check=time.monotonic()
                    outcome=self.vision.settlement(frame)
                    if phase=='end' and outcome not in ('胜利','失败'):
                        try:
                            self.game.delay(.7)
                            later=self.game.capture()
                            confirmed=self.vision.settlement(later)
                            if confirmed:
                                outcome=confirmed
                                frame=later
                                self.snapshot(frame,'end-check')
                        except GameUnavailable:
                            self.report('结算时失去前台，保留已截取的结算帧')
                    if outcome or phase=='end':
                        if not (self.had_turn or self.opened or self.picked or self.rolls):
                            self.report('启动时已在结算页，未重复计入统计。进入下一局初始手牌后再点开始')
                            return None
                        if phase!='end':
                            self.snapshot(frame,'end')
                        r=self.result(outcome or '胜负待核对')
                        mode='从起手开始' if r.from_opening else '中途接管'
                        self.report(f'对局结算 {r.outcome}，{mode}，观察到 {r.rolls} 次投骰，出牌 {r.cards} 次，调和 {r.tunes} 次，技能 {r.skills} 次')
                        return r
                if self.observe(frame,screen):
                    deadline=time.monotonic()+95
                self.game.delay(.36)
            except GameUnavailable as problem:
                self._resume(problem,hwnd)
                deadline=time.monotonic()+95
        self.snapshot(frame,'timeout')
        raise RuntimeError('超过 95 秒未确认新的进展，最后阶段 '+self.last_seen_phase)

    def observe(self,frame,screen):
        if getattr(self,'_resume_roll',False):
            if screen.phase=='roll':
                if sorted(d.label for d in screen.dice)!=sorted(self._roll_labels):
                    raise RuntimeError('暂停前后骰面已改变，请核实当前回合')
                self.report('重读重投金边，只补选差异骰子')
                self.reroll(frame,screen)
                self._resume_roll=False
                self.rolls+=int(self._roll_pending)
                return True
            if screen.phase in ('action','enemy','forced','settle'):
                self._resume_roll=False
                self.rolls+=int(self._roll_pending)
                self.report('已进入下一阶段，不再重复重投')
            else:
                return False
        # A new turn can have identical dice and positions after the opponent
        # attacked. Old failed attempts must not lock the new turn.
        if screen.phase=='enemy':
            self._enemy_seen=True
        elif screen.phase=='action' and getattr(self,'_enemy_seen',False):
            self._enemy_seen=False
            self.last_board=None
            self.hand=None
            self.context.attempted.clear()
        return super().observe(frame,screen)

    def next_action(self,board):
        ctx=self.context
        ctx.report=self.report
        if getattr(ctx,'guard_round',None)!=ctx.round:
            ctx.guard_round=ctx.round
            ctx.withdrawn=set()
        # With dice, live12 already scans once and rechecks the board. Check
        # zero-cost discounts too, even when the old scanner skips zero dice.
        me=board.party[board.active]
        if (not sum(board.dice.values()) and self.hand is None and ctx.hand_size
            and not ctx.discount and ('switch',0) not in ctx.attempted
            and (me.frozen or reserve(me,board.enemies)<=4 or exposure(me,board.enemies)>=3)
            and any(j!=board.active and viable(m) for j,m in enumerate(board.party))):
            self.hand=self.scan_hand()
        was_switched=ctx.switched
        previous_skills=self.skills_used
        result=super().next_action(board)
        if result and self.skills_used>previous_skills:
            action=getattr(ctx,'selected',None)
            if (action and action.kind=='skill' and action.index==3 and
                food_status(ctx,board.active)=='food_attack'):
                ctx.food[(ctx.round,board.active)]='fed'
            # Dice and position settle before the hourglass changes sides.
            # Re-enter the main phase detector after the animation window.
            self.game.delay(2.4)
        if result and ctx.switched and (not was_switched or ('switch',0) in ctx.attempted):
            ctx.withdrawn.add(board.active)
            self.hand=None
        return result

    def replace_member(self,frame):
        _,party=self.vision.members(frame)
        enemies=self.vision.enemies(frame)
        slots=[i for i,m in enumerate(party) if m.alive and m.hp!=0 and
               not (self.had_turn and i==self.last_active and m.hp is None)]
        ready=[i for i in slots if not party[i].frozen]
        # A forced pick must still be made if every survivor is frozen.
        slots=ready or slots
        if not slots or self.replacement_attempts>=4: return False
        slots.sort(key=lambda i:(party[i].hp is not None,reserve(party[i],enemies),
                                 party[i].burst),reverse=True)
        slot=slots[self.replacement_attempts%len(slots)]
        self.replacement_attempts+=1
        if not self.select_member(slot):
            self.report('选人未生效，重读存活与冻结状态')
            return False
        self.report('倒下后已选择'+p.NAMES[slot]+'，下次行动重新核实出战位')
        self.context.defeat_round=self.context.round
        self.context.attempted.clear()
        self.hand=self.last_board=None
        self.game.delay(1.1)
        return True

def install():
    p.skills=skills
    p.tuning_choice=protected_tune
    p.choose=duel.choose=choose
    duel.Duel=Duel
    vision.Vision=Vision


def session_dir(root, now):
    stem=now.strftime('对局-%Y%m%d-%H%M%S')
    for index in range(10000):
        folder=root/(stem if not index else f'{stem}-{index:03d}')
        try:
            folder.mkdir(parents=True)
            return folder
        except FileExistsError:
            continue
    raise FileExistsError('无法分配新的对局目录')


def install_app(app):
    base_start=app.App.start
    base_work=app.App.work

    def start(self,mode):
        if self.worker and self.worker.is_alive():
            return
        if mode=='duel':
            # The old worker can finish between two Tk refresh callbacks.
            while True:
                try: self.messages.get_nowait()
                except Empty: break
            self.log.configure(state='normal')
            self.log.delete('1.0','end')
            self.log.configure(state='disabled')
        return base_start(self,mode)

    def work(self,mode,save_frames):
        if mode!='duel':
            return base_work(self,mode,save_frames)
        handler=game=None
        try:
            folder=session_dir(app.DATA,app.datetime.now())
            handler=logging.FileHandler(folder/'本局日志.log',mode='x',encoding='utf-8')
            handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
            app.LOGGER.addHandler(handler)
            self.report(f'{app.VERSION} 记录目录 {folder.name}，截图'+('开启' if save_frames else '关闭'))
            self.report('等待原神进入前台，按 F8 可停止。')
            game=app.WindowsGame(self.stop)
            result=app.Duel(game,app.Vision(app.ASSETS),self.report,folder if save_frames else None).run()
            if result is None:
                return
            for path in (folder/'对局统计.csv',app.DATA/'对局统计.csv'):
                try:
                    app.save_result(path,result)
                except OSError:
                    app.LOGGER.exception('无法写入 %s',path)
                    self.report(f'统计未写入 {path}，请核对本局日志。')
        except app.RunStopped:
            self.report('已停止')
        except Exception as error:
            app.LOGGER.exception('运行中断')
            self.report(f'运行中断，{error}')
        finally:
            try:
                if game is not None: game.close()
            finally:
                if handler is not None:
                    app.LOGGER.removeHandler(handler)
                    handler.close()

    app.App.start=start
    app.App.work=work
