// Use the upstream share format locally. Do not contact a game account or server.
import { staticEncode, staticDecode } from '@gi-tcg/assets-manager'
import { readFileSync } from 'node:fs'

const input=JSON.parse(readFileSync(0,'utf8').replace(/^\uFEFF/,''))
try {
  const deck=typeof input==='string' ? staticDecode(input.trim()) : input
  const {characters,cards}=deck
  if(characters.length!==3 || cards.length!==30 || ![...characters,...cards].every(x=>Number.isInteger(x)&&x>0))
    throw Error('incomplete deck')
  const code=staticEncode({characters,cards})
  const back=staticDecode(code)
  for(const key of ['characters','cards']) {
    if(JSON.stringify(deck[key])!==JSON.stringify(back[key])) throw Error('round trip')
  }
  console.log(JSON.stringify({characters,cards,code}))
} catch {
  console.error('分享码无效，或本版卡库没有对应的牌')
  process.exitCode=1
}
