"""Lineups and a one-end-phase forecast, independent of the Windows client."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Hero:
    element: str
    energy: int
    burst_cost: int
    normal: int
    skill: int
    burst: int
    catalyst: bool = False
    summon: str = ''
    summon_skill: int = 2


HEROES = {
    '雷电将军': Hero('electro', 2, 3, 2, 0, 3, summon='eye'),
    '刻晴': Hero('electro', 3, 4, 2, 3, 4),
    '柯莱': Hero('dendro', 2, 3, 2, 3, 2, summon='cat', summon_skill=1),
    '迪卢克': Hero('pyro', 3, 4, 2, 3, 8),
    '凯亚': Hero('cryo', 2, 4, 2, 3, 1),
    '砂糖': Hero('anemo', 2, 3, 1, 3, 1, True, 'spirit', 1),
    '菲谢尔': Hero('electro', 3, 3, 2, 1, 4, summon='oz'),
    '芭芭拉': Hero('hydro', 3, 3, 1, 1, 0, True, 'ring'),
    '莫娜': Hero('hydro', 3, 3, 1, 1, 4, True, 'mirror'),
    '班尼特': Hero('pyro', 2, 4, 2, 3, 2),
}
DEFAULT = ('雷电将军','刻晴','柯莱')
PRESETS = {
    '新手融化': (('迪卢克','凯亚','砂糖'), 1),
    '初期超导': (('凯亚','菲谢尔','砂糖'), 1),
    '水冰续航': (('凯亚','芭芭拉','砂糖'), 1),
    '雷草激化': (DEFAULT, 0),
}


def lineup(names, lead):
    if len(names)!=3 or len(set(names))!=3 or any(n not in HEROES for n in names):
        raise ValueError('请选择三名不同的角色')
    if type(lead) is not int or lead not in range(3):
        raise ValueError('首发位置无效')
    return tuple(names), lead


@dataclass(frozen=True)
class Summon:
    kind: str
    uses: int | None
    slot: int = 0

    @property
    def label(self):
        count = str(self.uses) if self.uses is not None else '?'
        return LABELS[self.kind]+('减伤' if self.kind=='mirror' else '×')+count


LABELS = {'eye':'雷罚恶曜之眼','cat':'柯里安巴','ring':'歌声之环','field':'蒲公英领域',
          'mirror':'虚影','spirit':'大型风灵','oz':'奥兹','unknown':'未识别'}
HITS = {'eye':('electro',1),'cat':('dendro',2),'field':('anemo',1),
        'mirror':('hydro',1),'spirit':('anemo',2),'oz':('electro',1)}


def has(group,kind):
    return any(s.kind==kind and (s.uses!=0 or kind=='mirror') for s in group)


def shield(group):
    return int(any(s.kind=='mirror' and s.uses!=0 for s in group))


def reaction(element,auras):
    """Extra single-target damage only. Swirl and splash never count as a direct KO."""
    for aura in auras:
        if aura==element: continue
        pair={aura,element}
        if 'pyro' in pair and pair & {'cryo','hydro','electro'}: return 2
        if pair <= {'cryo','hydro','electro'}: return 1
        if 'dendro' in pair and pair & {'pyro','hydro','electro'}: return 1
    return 0


def hit(element,auras):
    """Consume at most one compatible aura and retain coexisting cryo/dendro."""
    for i,aura in enumerate(auras):
        extra=reaction(element,(aura,))
        if extra or (element=='anemo' and aura in ('cryo','hydro','pyro','electro')):
            return extra, auras[:i]+auras[i+1:]
    if element not in ('','anemo') and element not in auras:
        auras=auras+(element,)
    return 0,auras


def damage(group,auras,defence=0):
    total=0
    for s in group:
        if s.kind not in HITS or (s.uses==0 and s.kind!='mirror'): continue
        element,base=HITS[s.kind]
        bonus,auras=hit(element,auras)
        total+=base+bonus
    return max(0,total-defence)


def forecast(attacking,defending,auras):
    """Bracket the two possible end orders. Healing never rescues a prior KO."""
    heal=sum(s.kind in ('ring','field') and s.uses!=0 for s in defending)
    defence=shield(defending)
    first=damage(attacking,auras,defence)
    if has(defending,'ring'):
        _,auras=hit('hydro',auras)
    second=damage(attacking,auras,0)
    return max(first,second),heal
