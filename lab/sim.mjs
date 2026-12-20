import { Game, createRpcResponse } from '@gi-tcg/core'
import { data, validate, version, presets, title } from './db.mjs'
import { bot } from './bot.mjs'

export function setup(config={}) {
  const {seed=101, count=2, teams=['新手融化','雷草激化'], modes=['策略','策略']}=config
  if(!Number.isInteger(count)|| count<1 || count>1000) throw Error('局数须为 1 到 1000')
  if(!Number.isInteger(seed)|| seed<1 || seed>2147480000) throw Error('起始种子超出范围')
  if(!Array.isArray(teams)||teams.length!==2 || !Array.isArray(modes)||modes.length!==2 ||
     !modes.every(m=>['策略','基础'].includes(m))) throw Error('请选择双方卡组和策略')
  const decks=teams.map(t=>validate(typeof t==='string' ? presets[t]??{} : t))
  return {version, seed, count, teams:decks, modes,
    labels:decks.map(t=>t.characters.map(title).join('、'))}
}

// The engine uses Math.random for the opening shuffle even with randomSeed.
// Shuffle copies here. Keep each team's starting order when swapping seats.
function prepare(deck, seed, side) {
  const cards=[...deck.cards]
  let state=(seed + 1013904223 * (side+1)) >>> 0
  for(let i=cards.length-1;i>0;i--) {
    state=(Math.imul(1664525,state)+1013904223) >>> 0
    const j=Math.floor((i+1)*state/4294967296)
    ;[cards[i],cards[j]]=[cards[j],cards[i]]
  }
  return {...deck,cards,noShuffle:true}
}

export async function match(config,index=0) {
  // With both seats flipped the same seed tests both sides of the opening draw.
  const order=index%2 ? [1,0] : [0,1]
  const seed=config.seed+Math.floor(index/2)
  const decks=order.map(i=>prepare(config.teams[i],seed,i))
  const game=new Game(Game.createInitialState({data, decks, randomSeed:seed}),{errorLevel:'strict'})
  const steps=[], events=[], stats=[0,1].map(()=>({skills:0,cards:0,tunes:0,switches:0,unused:0,played:{},tuned:{}}))
  let failure
  game.onIoError=e=>{failure??=e}
  for(const who of [0,1]) {
    const side=order[who], st=stats[side]
    let state
    let event
    const decide=bot(decks[who],config.modes[side],who,entry=>{
      event=entry
      const {kind,name}=event
      if(kind==='useSkill') st.skills++
      if(kind==='switchActive') st.switches++
      if(kind==='playCard'){st.cards++; st.played[name]=(st.played[name]??0)+1}
      if(kind==='elementalTuning'){st.tunes++; st.tuned[name]=(st.tuned[name]??0)+1}
      if(kind==='declareEnd') st.unused+=state.player[who].dice.length
    })
    game.players[who].io={
      notify(n) {
        if(n.state) state=n.state
        if(who!==0) return
        for(const {mutation:m} of n.mutation) {
          if(m?.$case==='damage') {
            const d=m.value
            events.push({at:steps.length,round:state.roundNumber,target:title(d.targetDefinitionId),
              from:d.oldHealth,to:d.newHealth,reaction:d.reactionType,defeat:d.causeDefeated})
          }
        }
      },
      async rpc({request:{$case:method,value:q}}) {
        try {
          if(steps.length>=900) throw Error('单局指令超过上限')
          const me=state.player[who]
          event=undefined
          const reply=decide(state,method,q)
          const step={round:state.roundNumber,side,method,reply,dice:[...me.dice],
            hp:order.map(i=>state.player[i].character.map(c=>c.health)),
            summons:order.map(i=>state.player[i].summon.map(c=>title(c.definitionId))),
            hand:me.handCard.map(c=>title(c.definitionId)), ...event}
          if(reply.activeCharacterId!=null)
            step.name=title(me.character.find(c=>c.id===reply.activeCharacterId).definitionId)
          steps.push(step)
          return createRpcResponse(method,reply)
        } catch(e) { failure??=e; throw e }
      }
    }
  }
  const winner=await game.start()
  if(failure) throw failure
  if(game.state.phase!=='gameEnd') throw Error('对局未正常结束')
  return {seed,first:order[0],winner:winner==null?null:order[winner],rounds:game.state.roundNumber,
    stats,steps,events}
}

export async function series(options,emit=()=>{}) {
  const config=setup(options)
  const wins=[0,0], matches=[]
  for(let i=0;i<config.count;i++) {
    const result=await match(config,i)
    if(result.winner!=null) wins[result.winner]++
    matches.push(result)
    emit(result,i)
  }
  return {config,wins,draws:config.count-wins[0]-wins[1],matches}
}
