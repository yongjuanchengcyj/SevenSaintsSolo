// Offline metadata only. No image downloads or online lookups.
import raw from '@gi-tcg/assets-manager/data/CHS/entities' with {type:'json'}
import chars from '@gi-tcg/assets-manager/data/CHS/characters' with {type:'json'}
import names from '@gi-tcg/assets-manager/data/CHS/names' with {type:'json'}
import deck from '@gi-tcg/assets-manager/data/deck' with {type:'json'}
import { CURRENT_VERSION } from '@gi-tcg/core'
import getData from '@gi-tcg/data'

export const version = CURRENT_VERSION
export const data = getData()
export const title = id => names[id] || String(id)
const kinds = { MODIFY:'装备', ASSIST:'支援', EVENT:'事件', SUMMON:'召唤物',
  STATE:'状态', ONSTAGE:'出战状态', ATTACHMENT:'附属物' }
const clean = x => x.replace(/^GCG_(CARD_|TAG_|COST_DICE_|COST_)/,'')
const costs = { VOID:'任意', SAME:'同色', ENERGY:'能量', CRYO:'冰', HYDRO:'水', PYRO:'火',
  ELECTRO:'雷', ANEMO:'风', GEO:'岩', DENDRO:'草', LEGEND:'秘传' }
const cost = x => (x.playCost ?? []).map(c => (costs[clean(c.type)] || clean(c.type))+c.count).join(' ')
const tags = x => (x.tags ?? []).map(clean)
export const catalog = {version, rows:[
  ...chars.map(c => ({ id:c.id, name:c.name, type:'角色', deck:!!deck.characters[c.id],
    tags:tags(c), cost:'生命'+c.hp+' 能量'+c.maxEnergy, since:c.sinceVersion,
    text:c.skills.map(s=>s.name+'  '+cost(s)+'  '+s.description).join('\n') })),
  ...raw.map(c => ({ id:c.id, name:c.name, type:kinds[clean(c.type)] || clean(c.type),
    deck:!!deck.actionCards[c.id], tags:tags(c), cost:cost(c), since:c.sinceVersion,
    text:c.description ?? '', owner:c.relatedCharacterId || undefined,
    requires:c.relatedCharacterTags?.map(clean), playable:data.entities.has(c.id) }))
]}
export const byId = new Map(catalog.rows.map(r=>[r.id,r]))
export const actions = Object.keys(deck.actionCards).map(Number)
export const characters = Object.keys(deck.characters).map(Number)
export const elements = id => ['','CRYO','HYDRO','PYRO','ELECTRO','ANEMO','GEO','DENDRO']
  .findIndex(el => byId.get(id)?.tags.includes('ELEMENT_'+el))
for (const id of actions) {
  if (!byId.get(id)?.deck || !data.entities.has(id)) throw Error('缺少行动牌 '+id)
}
for (const id of characters) {
  if (!byId.get(id)?.deck || !data.characters.has(id)) throw Error('缺少角色 '+id)
}

export function validate(team) {
  const {characters:cs, cards, lead=0} = team
  if (!Array.isArray(cs) || cs.length!==3 || new Set(cs).size!==3 ||
      !cs.every(id=>characters.includes(id))) throw Error('需要三名不同的可组队角色')
  if (![0,1,2].includes(lead)) throw Error('首发位置应为 0、1 或 2')
  if (!Array.isArray(cards) || cards.length!==30) throw Error('必须有 30 张行动牌')
  const counts = new Map()
  for (const id of cards) {
    if (!actions.includes(id)) throw Error('不可入组 '+id)
    const c = byId.get(id)
    counts.set(id,(counts.get(id) ?? 0)+1)
    if (counts.get(id)>(c.tags.includes('LEGEND')?1:2)) throw Error('超过同名牌上限 '+c.name)
    if (c.owner && !cs.includes(c.owner)) throw Error('需要 '+title(c.owner)+' 才能带 '+c.name)
    for (const tag of new Set(c.requires)) {
      if (cs.filter(i=>byId.get(i).tags.includes(tag)).length<c.requires.filter(t=>t===tag).length)
        throw Error('未满足组队条件 '+c.name)
    }
  }
  return {characters:cs, cards, lead}
}

// All four lists share the same neutral cards to isolate differences in lineups.
const common = [321003,321005,321006,322001,322002,332001,332002,332004,332005,
  332006,332008,332013,333001,333003,333006]
const make = (characters,lead) => validate({characters,lead,cards:[...common,...common]})
export const presets = {
  '新手融化':make([1301,1103,1501],1),
  '初期超导':make([1103,1401,1501],1),
  '水冰续航':make([1103,1201,1501],1),
  '雷草激化':make([1407,1403,1701],0)
}
