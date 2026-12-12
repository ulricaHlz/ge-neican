import json, subprocess, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class RegionalPeriodTests(unittest.TestCase):
 def test_sections_group_related_items_without_duplicating_war_events(self):
  html=(ROOT/'index.html').read_text(encoding='utf8')
  source=html.split('<script>',1)[1].split('const el=',1)[0]
  rows=[dict(event_id='a',title='欧盟追加对俄制裁',region='欧洲',category='政治',theaters=['俄乌']),
        dict(event_id='b',title='法国调整俄罗斯签证',region='欧洲',category='政治',theaters=['俄乌']),
        dict(event_id='c',title='日本贸易规则',region='亚洲',category='经济'),
        dict(event_id='d',title='沙特联军称拦截胡塞导弹',region='亚洲'),
        dict(event_id='e',title='澳大利亚经济',region='大洋洲',category='经济')]
  program=source+'\nconst rows='+json.dumps(rows,ensure_ascii=False)+';console.log(JSON.stringify(rows.map(n=>[periodRegion(n),periodTheme(n,periodRegion(n))])));'
  result=subprocess.run(['node','-e',program],capture_output=True,text=True,encoding='utf8',check=True)
  values=json.loads(result.stdout)
  self.assertEqual(values[:2],[['俄乌战区','对俄制裁与人员往来']]*2)
  self.assertEqual([r[0] for r in values],['俄乌战区','俄乌战区','亚洲','胡塞沙特战区','大洋洲'])
 def test_periods_use_compact_layout_but_latest_and_annual_keep_existing_layout(self):
  html=(ROOT/'index.html').read_text(encoding='utf8')
  self.assertIn("activePeriod==='week'||activePeriod==='month'",html)
  self.assertIn('createPeriodLayout(s,items)',html)
  self.assertIn("slots.get(group[0].event_id||group[0].title).append(wrap)",html)
  self.assertIn("root.prepend(toc)",html)
  self.assertIn("rows.slice(0,3)",html)

 def test_real_render_puts_every_event_once_inside_collapsible_evidence(self):
  html=(ROOT/'index.html').read_text(encoding='utf8')
  source=html.split('<script>',1)[1].split('</script>',1)[0]
  stub="""class E{constructor(tag){this.tag=tag;this.children=[];this.style={};this.textContent='';}append(...v){this.children.push(...v)}prepend(...v){this.children.unshift(...v)}replaceChildren(...v){this.children=v}setAttribute(k,v){this[k]=v}querySelectorAll(){return []}}
const elements=new Map();const document={getElementById:id=>{if(!elements.has(id))elements.set(id,new E(id));return elements.get(id)},createElement:t=>new E(t),createTextNode:t=>Object.assign(new E('text'),{textContent:t}),body:{classList:{contains:()=>false,add:()=>{},toggle:()=>{}}}};const localStorage={getItem:()=>null,setItem:()=>{}};const fetch=()=>new Promise(()=>{});elements.set('category',Object.assign(new E('select'),{value:'全部'}));
"""
  rows=[dict(event_id='e'+str(i),title='News '+str(i),region=region,category='政治',time='2026-12-12',facts=['Verified body'],sources=[]) for i,region in enumerate(['亚洲','欧洲','美洲','非洲','大洋洲'])]
  program=stub+source+"\nactivePeriod='week';render("+json.dumps(rows)+",'range');function walk(n){return [n,...n.children.flatMap(walk)]};const nodes=walk(elements.get('news'));console.log(JSON.stringify({regions:nodes.filter(n=>n.tag==='h2').map(n=>n.textContent),articles:nodes.filter(n=>n.tag==='article').length,details:nodes.filter(n=>n.tag==='details').length}));"
  result=subprocess.run(['node','-e',program],capture_output=True,text=True,encoding='utf8',check=True)
  found=json.loads(result.stdout)
  self.assertEqual(found['regions'],['亚洲','欧洲','美洲','非洲','大洋洲','俄乌战区','美以伊战区','胡塞沙特战区'])
  self.assertEqual(found['articles'],5)
  self.assertEqual(found['details'],5)
