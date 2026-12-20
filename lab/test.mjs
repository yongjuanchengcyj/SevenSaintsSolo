import assert from 'node:assert/strict'
import { actions, characters, catalog, byId, data, presets, validate, version } from './db.mjs'
import { series, setup, match } from './sim.mjs'
import { pick } from './bot.mjs'

assert.equal(version,'v7.2.0')
assert.equal(characters.length,148)
assert.equal(actions.length,489)
assert.equal(catalog.rows.length,1537)
assert.equal(byId.size,catalog.rows.length)
for(const id of actions) {
  const card=byId.get(id)
  assert.ok(card.name && data.entities.get(id).skills.length>0)
  // Build a legal example for each catalog action, including talents and resonances.
  const cs=card.owner ? [card.owner] : []
  for(const tag of card.requires??[]) {
    cs.push(characters.find(i=>!cs.includes(i) && byId.get(i).tags.includes(tag)))
  }
  const base=presets.新手融化
  const cards=base.cards.includes(id) ? base.cards : base.cards.with(0,id)
  validate({characters:[...new Set([...cs,...base.characters])].slice(0,3),cards})
  assert.equal(card.type==='角色',false)
}
assert.equal(byId.get(114031).name,'雷楔')
assert.equal(byId.get(114031).deck,false)
const a=presets.新手融化
assert.throws(()=>validate({...a,characters:[1301,1301,1501]}))
assert.throws(()=>validate({...a,cards:a.cards.slice(1)}))
for(const id of [114031,211011,331401,a.cards[1],123456789]) {
  assert.throws(()=>validate({...a,cards:a.cards.with(0,id)}))
}
assert.ok(validate({...presets.雷草激化,cards:a.cards.with(0,331401)}))
assert.throws(()=>validate({...a,cards:a.cards.with(0,330001).with(1,330001)}))
assert.throws(()=>setup({seed:-1}))
assert.throws(()=>setup({count:0}))
assert.throws(()=>setup({modes:['策略','错误']}))
const c={health:3,id:1,definitionId:1103}
const side={activeCharacterId:1,character:[c],summon:[],dice:[1]}
const actionsForTest=[{validity:0,action:{$case:'declareEnd',value:{}},preview:[],autoSelectedDice:[]},
  {validity:0,action:{$case:'playCard',value:{cardDefinitionId:333006,targetIds:[1]}},
    autoSelectedDice:[1],preview:[{mutation:{$case:'damage',value:{targetId:1,oldHealth:3,newHealth:5}}}]}]
const choose=()=>pick({player:[side,side]},0,actionsForTest,'策略',{played:new Set()}).reply.chosenActionIndex
assert.equal(choose(),1)
actionsForTest[1].validity=3
assert.equal(choose(),0)
const run=await series({count:2,seed:101})
assert.deepEqual(run.matches.map(x=>x.first),[0,1])
assert.equal(run.draws+run.wins[0]+run.wins[1],2)
assert.deepEqual(await match(run.config),run.matches[0])
for(const side of [0,1]) {
  const hands=run.matches.map(g=>g.steps.find(s=>s.side===side && s.method==='switchHands').hand)
  assert.deepEqual(...hands)
}
const custom={characters:[1101,1203,1302],lead:0,
  cards:a.cards.with(0,211011).with(1,311101).with(2,312004).with(3,330001)}
const extra=await match(setup({teams:[custom,'水冰续航'],seed:250}))
assert.ok(extra.steps.some(s=>s.method==='chooseActive' && s.side===0 && s.name==='甘雨'))
assert.ok(extra.steps.find(s=>s.method==='switchHands' && s.side===0).hand.includes('旧时庭园'))
const more=await series({teams:['水冰续航','初期超导'],seed:209,modes:['策略','基础'],count:1})
for(const g of [...run.matches,...more.matches]){
  assert.ok(g.steps.some(s=>s.kind==='useSkill') && g.events.some(e=>e.defeat))
  assert.ok(g.stats.some(s=>s.cards>0))
  assert.ok(g.steps.some(s=>s.summons.some(z=>z.length)))
  assert.ok(g.rounds>0)
}
console.log('PASS',version,characters.length,'characters',actions.length,'action cards, deck checks, paired matches, exact seeded replay and both policies')
