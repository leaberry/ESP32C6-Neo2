"""Run the embedded page in a scratch Chrome profile with synthetic records."""
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SITE = dict(site="Class", network="NeoLab", prompt="A Blue, B Green", poll=42,
            devices=[dict(slot=1, age=10, vote=0)], used=100, capacity=1000,
            last=2, files=[dict(id=1, title="Journal", text="First\rSecond", published=True)],
            students=[dict(id=1, login="test1", enabled=True, goal=90, level=1)])
ROWS = [dict(id=1, type="inbox", text="A\rB\x81", slot=1),
        dict(id=2, type="math", login="test1", student=1, correct=4, level=1,
             work="P", ms=5000, goal=90, flags="1_1_1_1", times="1000_1000_1000_2000")]

FIXTURE = r"""
const changes=[],downloads=[],calls=[]
window.fetch=async(url,opts)=>{
 calls.push(url)
 if(opts.headers['X-NeoLab']!=='1')throw Error('Missing request header')
 if(url==='/wifi'&&!opts.body)return {ok:true,json:async()=>({
  hostname:'NeoLab-test',networks:['Wi-Fi & Co','"><img src=x>'],default_admin:initial.default_admin,saved:true,error:''
 })}
 if(opts.body){
  const change=JSON.parse(opts.body)
  changes.push(change)
  if(change.op==='clock')return new Promise(()=>{})
  if(change.op==='admin')initial.default_admin=false
  if(change.op==='delete-inbox'){
   results[0]={id:1,type:'deleted'}
   initial.removed=1
  }
  if(change.op==='delete-file')initial.files=initial.files.filter(f=>f.id!==change.id)
 }
 return {ok:true,json:async()=>url==='/history'?results:initial}
}
URL.createObjectURL=blob=>{downloads.push(blob);return '#'}
HTMLAnchorElement.prototype.click=()=>{}
"""

CHECK = r"""
const choose=(name,id='')=>document.querySelector('[data-go="'+name+'"][data-id="'+id+'"]').click()
const tick=()=>new Promise(resolve=>setTimeout(resolve,25))
const equal=(a,b)=>{if(JSON.stringify(a)!==JSON.stringify(b))throw Error('Unexpected '+JSON.stringify(a))}
async function exercise(){
 await tick()
 equal(calls,['/change'])
 equal($('main').querySelector('h1').textContent,'Writing shelf')
 choose('file',1)
 $('text').value='One\nTwo'
 document.querySelector('button[type="submit"]').click()
 await tick()
 equal(changes[1],{op:'file',id:1,title:'Journal',text:'One\nTwo',enabled:true})
 choose('tab',1)
 await tick()
 choose('read',1)
 choose('raw',1)
 choose('download',1)
 choose('close')
 equal([...new Uint8Array(await downloads[0].arrayBuffer())],[65,13,66,129])
 equal(await downloads[1].text(),'A\nB\x81')
 choose('tab',2)
 await tick()
 choose('student',1)
 $('level').value='2'
 $('f-goal').value='75'
 document.querySelector('button[type="submit"]').click()
 await tick()
 equal(changes[2],{op:'student',id:1,login:'test1',pin:'',level:2,goal:75,enabled:true})
 choose('tab',3)
 await tick()
 choose('detail',2)
 equal($('modal').innerText.includes('4 of 4'),true)
 choose('close')
 for(const n of [4,5]){choose('tab',n);await tick();equal($('main').querySelector('h1').textContent,labels[n])}
 await $('export').onclick()
 equal(JSON.parse(await downloads[2].text()),{version:1,site:initial,history:results})
 choose('tab',1)
 await tick()
 choose('delete-inbox',1)
 choose('close')
 equal(changes.length,3)
 choose('delete-inbox',1)
 document.querySelector('button[type="submit"]').click()
 await tick()
 equal(changes.at(-1).op,'delete-inbox')
 equal(document.querySelector('[data-go=read]'),null)
 initial.files.push({id:2,title:'Keep',text:'Second',published:true})
 choose('tab',0)
 await tick()
 choose('delete-file',1)
 choose('close')
 equal(initial.files.length,2)
 choose('delete-file',1)
 document.querySelector('button[type="submit"]').click()
 await tick()
 equal(changes.at(-1).op,'delete-file')
 equal(initial.files.map(f=>f.id),[2])
 choose('file',0)
 $('f-title').value='New'
 $('text').value='Body'
 document.querySelector('button[type="submit"]').click()
 await tick()
 equal(changes.at(-1).id,1)
 equal(changes.at(-1).create,true)
 equal(document.querySelector('[data-go=wifi]'),null)
 initial.wifi_mode='setup'
 initial.default_admin=true
 await reload()
 choose('admin',0)
 equal($('f-current').type,'password')
 equal($('modal').innerText.includes('0000'),true)
 $('f-current').value='0000'
 $('f-password').value='new test secret'
 $('f-confirm').value='mismatch'
 document.querySelector('button[type="submit"]').click()
 equal($('error').textContent,'The new passwords do not match.')
 equal(initial.default_admin,true)
 $('f-confirm').value=$('f-password').value
 document.querySelector('button[type="submit"]').click()
 await tick()
 equal(changes.at(-1),{op:'admin',current:'0000',password:'new test secret',confirm:'new test secret'})
 equal(document.querySelector('[data-go=admin]'),null)
 choose('wifi',0)
 await tick()
 equal($('modal').innerText.includes('0000'),false)
 equal($('nearby').options[0].value,'Wi-Fi & Co')
 equal($('modal').querySelector('img'),null)
 equal($('f-password').type,'password')
 $('wifi-name').value='Test network'
 $('f-password').value='synthetic'
 document.querySelector('button[type="submit"]').click()
 await tick()
 equal(calls.at(-1),'/wifi')
 equal(changes.at(-1),{ssid:'Test network',password:'synthetic'})
 equal($('modal').querySelector('h2').textContent,'Joining Wi-Fi…')
 choose('close')
 initial.wifi_mode='home'
 choose('tab',5)
 await tick()
 choose('admin')
 $('f-current').value='new test secret'
 $('f-password').value=$('f-confirm').value='second test secret'
 document.querySelector('button[type="submit"]').click()
 await tick()
 equal(document.querySelector('a').textContent,'Sign in again')
 equal(document.body.innerHTML.includes('second test secret'),false)
 document.body.textContent='DASHBOARD_OK'
}
exercise().catch(e=>document.body.textContent='FAILED '+e.message)
"""


def run(browser):
    page = (ROOT / "appliance/main/index.html").read_text(encoding="utf-8")
    marker = '<script id="initial" type="text/plain">'
    seed = base64.b64encode(json.dumps(SITE).encode()).decode()
    page = page.replace(marker, marker + seed, 1)
    fixture = f"const initial={json.dumps(SITE)},results={json.dumps(ROWS)}\n" + FIXTURE
    page = page.replace("<script>", "<script>" + fixture, 1)
    page = page.replace("</script></body>", CHECK + "</script></body>", 1)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        path = Path(folder) / "test.html"
        path.write_text(page, encoding="utf-8")
        p = subprocess.run([browser, "--headless", "--disable-gpu", "--disable-extensions",
                            "--no-first-run", "--disable-background-networking",
                            f"--user-data-dir={folder}/profile", "--virtual-time-budget=10000",
                            "--dump-dom", path.as_uri()], capture_output=True, timeout=45, check=True)
        if b"<body>DASHBOARD_OK</body>" not in p.stdout:
            html = p.stdout.decode(errors="replace").split("<body>")[-1]
            raise RuntimeError(html.split('<main id="main">')[-1][:300])
    print("Dashboard forms, password changes, Wi-Fi setup, tabs, downloads and site export passed")


if __name__ == "__main__":
    run(sys.argv[1])
