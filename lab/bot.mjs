import { elements, byId, title } from './db.mjs'

const active = p => p.character.find(c=>c.id===p.activeCharacterId)
const suited = p => p.dice.filter(d=>d===8 || d===elements(active(p).definitionId)).length
const worth = (id,me,foe) => {
  switch(id) {
    case 333006: return active(me).health<=5 ? 10 : 5
    case 332013: return foe.summon.length ? 6 : 0
    case 332001: return suited(me)<3 ? 6 : 1
    case 332004: return me.handCard.length<5 ? 5 : 1
    case 332006: case 332002: return 4
    default: return 2
  }
}
const cardLost = (me,v) => me.handCard.find(c=>c.id===v.removedCardId)?.definitionId

// Only the player's own notification and legal choices from its RPC are visible here.
export function pick(state, who, actions, mode, memory) {
  const me=state.player[who], foe=state.player[1-who], hero=active(me)
  const legal=actions.filter(a=>a.validity===0)
  const skills=legal.filter(a=>a.action.$case==='useSkill')
  const low=hero.health<=Math.min(6,3+foe.summon.length)
  const remaining=me.dice.length
  const score = a => {
    const {$case:k,value:v}=a.action
    if(k==='declareEnd') return 0
    if(mode==='基础' && k!=='useSkill') return -1
    let result=0
    for (const {mutation:m} of a.preview) {
      const x=m?.value
      if(m?.$case==='damage') {
        const ally=me.character.some(c=>c.id===x.targetId)
        result+=(ally?-1:1)*((x.oldHealth-x.newHealth)*(ally&&low?4:2.4)+(x.causeDefeated?12:0))
      }
      if(m?.$case==='createEntity' && x.where===3) result+=x.who===who ? 7 : -7
      if(m?.$case==='removeEntity' && x.where===3) result+=x.who===who ? -4 : 5
    }
    if(k==='useSkill') {
      const elemental=a.requiredCost.some(c=>c.type>0 && c.type<8 && c.count>=2)
      return 3+result+(elemental?1.3:0)-(a.autoSelectedDice.length-3)*0.25
    }
    if(k==='switchActive') {
      const next=me.character.find(c=>c.id===v.characterId)
      const goodDice=me.dice.filter(d=>[8,elements(next.definitionId)].includes(d)).length
      if(memory.switched) return -1
      if(low && next.health>hero.health+2 && !foe.declaredEnd) return 9+result
      if(!skills.length && remaining>=3+a.autoSelectedDice.length && goodDice>=2) return 4+result
      return -1
    }
    if(k==='elementalTuning') {
      if(remaining<3 || suited(me)>=3 || memory.tunes>=3) return -1
      const id=cardLost(me,v)
      if(!id) return -1
      return (skills.length?10:9)-worth(id,me,foe)
    }
    if(k!=='playCard' || v.willBeEffectless) return -1
    const id=v.cardDefinitionId, card=byId.get(id)
    const cost=a.autoSelectedDice.length
    const spare=remaining-cost>=3 || !skills.length
    const target=me.character.find(c=>v.targetIds.includes(c.id))
    const strong=spare ? 1 : -6
    if(id===333006) return result>0 ? result+strong : -1
    if(id===333003) return low && target===hero && !foe.declaredEnd ? 11 : -1
    if(id===333001) return target===hero && skills.length && suited(me)<3 ? 8 : -1
    if(id===332013) return foe.summon.length ? result+strong : -1
    if(id===332001) return remaining>=3 && suited(me)<3 ? 9 : -1
    if(id===332004) return me.handCard.length<=6 ? 5+strong : -1
    if([332002,332006].includes(id)) return !memory.switched && low && !memory.played.has(id) ? 12 : -1
    if(id===332008) return hero.energy+1===hero.maxEnergy && remaining>=5 ? 5 : -1
    if(id===332005) return 10
    if(card?.type==='支援') {
      if(me.support.length>=4 || me.support.some(c=>c.definitionId===id)) return -1
      return (state.roundNumber<=3?4:1)+strong
    }
    return result + strong - cost*0.3 + (card?.type==='装备'?3:0)
  }
  const choice=legal.map(a=>({a,score:score(a)})).sort((a,b)=>b.score-a.score)[0]
  if(!choice) throw Error('无合法操作')
  const {a}=choice, {$case:k,value:v}=a.action
  if(k==='switchActive') memory.switched=true
  if(k==='elementalTuning') memory.tunes++
  if(k==='playCard') memory.played.add(v.cardDefinitionId)
  const id=v.skillDefinitionId ?? v.cardDefinitionId ?? v.characterDefinitionId ?? (k==='elementalTuning'?cardLost(me,v):undefined)
  return {reply:{chosenActionIndex:actions.indexOf(a),usedDice:a.autoSelectedDice},
    event:{kind:k, id, name:id?title(id):'', targets:v.targetIds, paid:a.autoSelectedDice}}
}

export function bot(team,mode,who,record) {
  let memory={}
  return (s,method,q)=>{
    const me=s.player[who]
    if(memory.round!==s.roundNumber) memory={round:s.roundNumber,played:new Set(),switched:false,tunes:0}
    const hero=active(me)
    switch(method) {
      case 'switchHands': {
        const seen=new Set()
        const removed=me.handCard.filter(c=>{
          const dup=seen.has(c.definitionId)
          seen.add(c.definitionId)
          return dup || [332005,332013].includes(c.definitionId)
        })
        return {removedHandIds:removed.map(c=>c.id)}
      }
      case 'chooseActive': {
        const candidates=me.character.filter(c=>q.candidateIds.includes(c.id))
        const first=me.character[team.lead]
        const c=(!hero && candidates.includes(first)) ? first : candidates.sort((a,b)=>b.health-a.health)[0]
        return {activeCharacterId:c.id}
      }
      case 'rerollDice': return {diceToReroll:me.dice.filter(d=>![8,elements(hero.definitionId)].includes(d))}
      case 'selectCard': return {selectedDefinitionId:q.candidateDefinitionIds[0]}
      case 'selectOption': return {selectedIndex:0}
      case 'action': {
        const {reply,event}=pick(s,who,q.action,mode,memory)
        record(event)
        return reply
      }
      default: throw Error('未知指令 '+method)
    }
  }
}
