import { readFileSync, writeFileSync } from 'node:fs'
import { catalog, presets, actions, characters, version } from './db.mjs'
import { series } from './sim.mjs'

const [cmd, file, output]=process.argv.slice(2)
const save=(f,x)=>writeFileSync(f,JSON.stringify(x),{flag:'wx'})
try {
  if (cmd==='catalog') {
    save(file,{...catalog,presets})
    console.log(version,characters.length,actions.length,catalog.rows.length)
  } else if (cmd==='run') {
    const options=JSON.parse(readFileSync(file,'utf8').replace(/^\uFEFF/,''))
    const report=await series(options,(r,i)=>{
      console.log(JSON.stringify({game:i+1,seed:r.seed,first:r.first,winner:r.winner,rounds:r.rounds,stats:r.stats}))
    })
    save(output,report)
  } else {
    console.log('node cli.mjs catalog catalog.json | node cli.mjs run config.json report.json')
    process.exitCode=2
  }
} catch(e) {
  console.error(e.stack??e)
  process.exitCode=1
}
