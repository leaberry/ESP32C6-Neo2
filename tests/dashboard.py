"""Run the embedded page in a scratch Chrome profile with synthetic records."""
import base64
import json
import io
import re
from zipfile import ZipFile
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SITE = dict(site="Class", network="NeoLab", prompt="A Blue, B Green", poll=42,
            practices=[{"id": 1, "revision": 1, "title": "The Red Door", "author": "NeoLab",
                        "published": True, "file": "Story", "pass": 50, "questions": [
                            dict(prompt="What color?", choices=["Red", "Blue", "Green", "White"], correct=0)]}],
            devices=[dict(slot=1, age=10, vote=0, name="Blue NEO")], used=32768, capacity=3964928, filesystem="LittleFS", reserve=32768,
            build="nl2-abcdef", build_id="abcd1234", flash_mb=4, ota_size=0,
            slot="factory", slot_bytes=2097152, app_bytes=1004832,
            wifi_mode="home", wifi=dict(ssid="<network>", ip="192.0.2.1", mac="test", rssi=-53,
                                        low=-61, high=-52, average=-58, drops=2, channel=1),
            last=2, files=[dict(id=1, title="Journal", text="First\rSecond", published=True)],
            students=[dict(id=1, login="test1", enabled=True, goal=90, level=1)])
ROWS = [dict(id=1, type="inbox", text="A\rB\x81", slot=1),
        dict(id=2, type="math", login="test1", student=1, correct=4, level=1,
             work="P", ms=5000, goal=90, flags="1_1_1_1", times="1000_1000_1000_2000")]

FIXTURE = r"""
const changes=[],downloads=[],calls=[]
let failPiece=false
let failDiagnostics=false
const diagnosticText='NeoLab diagnostics\n1.020  NEO 1 /sendfile SDTP 200\n'
const longText="abc{}\\ \r".repeat(12800)
window.fetch=async(url,opts)=>{
 calls.push(url)
 if(opts.headers['X-NeoLab']!=='1')throw Error('Missing request header')
 if(url==='/diagnostics')return {ok:!failDiagnostics,text:async()=>failDiagnostics?'Unavailable':diagnosticText}
 if(url==='/document?id=3&rev=77')return {ok:true,text:async()=>longText}
 if(url==='/wifi'&&!opts.body)return {ok:true,json:async()=>({
  hostname:'NeoLab-test',networks:['Wi-Fi & Co','"><img src=x>'],default_admin:initial.default_admin,saved:true,error:''
 })}
 if(opts.body){
  const change=JSON.parse(opts.body)
  if(change.op==='file-part'&&failPiece)return {ok:false,text:async()=>'Test storage failure'}
  changes.push(change)
  if(change.op==='clock')return new Promise(()=>{})
  if(change.op==='admin')initial.default_admin=false
  if(change.op==='practice'){
   initial.practices=initial.practices.filter(q=>q.id!==change.id)
   initial.practices.push({...change,revision:change.revision+1})
  }
  if(change.op==='delete-practice')initial.practices=initial.practices.filter(q=>q.id!==change.id)
  if(change.op==='delete-batch'){
   for(const id of change.ids){
    if(results[id-1].type!=='inbox')throw Error('Non-inbox delete')
    results[id-1]={id,type:'deleted'}
    initial.removed++
   }
  }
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
 equal($('level').options.length,8)
 $('level').value='8'
 document.querySelector('button[type="submit"]').click()
 await tick()
 equal(changes[2],{op:'student',id:1,login:'test1',pin:'',level:8,enabled:true})
 initial.students.push({id:3,login:'test3',level:2,enabled:true})
 await reload()
 choose('student',0)
 $('f-login').value='test2'
 $('f-pin').value='1234'
 $('level').value='3'
 document.querySelector('button[type="submit"]').click()
 await tick()
 equal(changes[3],{op:'student',id:2,login:'test2',pin:'1234',level:3,enabled:true,create:true})
 choose('tab',3)
 await tick()
 choose('detail',2)
 equal($('modal').innerText.includes('4 of 4'),true)
 choose('close')
 for(const n of [4,5]){choose('tab',n);await tick();equal($('main').querySelector('h1').textContent,labels[n])}
 equal(document.querySelector('[data-go=update]'),null)
 for(const word of ['-53 dBm','192.0.2.1','<network>','nl2-abcdef','USB updates only','LittleFS','32.0 KiB reserved for writes','3.78 MiB'])equal($('main').innerText.includes(word),true)
 equal($('main').innerText.includes('Image · 981.3 KiB of 2.00 MiB'),true)
 equal($('main').innerText.includes('Room for OTA growth'),false)
 choose('device',1)
 equal($('f-name').value,'Blue NEO')
 choose('close')
 initial.flash_mb=8
 initial.ota_size=2097152
 initial.slot='ota_0'
 await reload()
 equal($('main').innerText.includes('Room for OTA growth · 1.04 MiB (52%)'),true)
 choose('update')
 equal($('image').accept,'.bin')
 choose('close')
 await $('export').onclick()
 const exported={...initial}
 delete exported.wifi
 equal(JSON.parse(await downloads[2].text()),{version:1,site:exported,history:results})
 choose('tab',1)
 await tick()
 choose('delete-inbox',1)
 choose('close')
 equal(changes.length,4)
 choose('delete-inbox',1)
 document.querySelector('button[type="submit"]').click()
 await tick()
 equal(changes.at(-1).op,'delete-inbox')
 equal(document.querySelector('[data-go=read]'),null)
 for(let i=3;i<=12;i++)results.push({id:i,type:'inbox',slot:1,text:'Line\r'+i,time:1735689600})
 initial.last=12
 await reload()
 choose('zip',0)
 const zip=btoa(String.fromCharCode(...new Uint8Array(await downloads.at(-1).arrayBuffer())))
 choose('empty',0)
 choose('close')
 equal(results[2].type,'inbox')
 choose('empty',0)
 results.push({id:13,type:'inbox',slot:1,text:'New arrival'})
 initial.last=13
 document.querySelector('button[type="submit"]').click()
 await tick()
 equal(results.filter(r=>r.type==='inbox').map(r=>r.id),[13])
 equal(results[1].type,'math')
 equal(changes.filter(c=>c.op==='delete-batch').length,2)
 choose('tab',4)
 await tick()
 choose('practice',0)
 $('f-title').value='Night & Day'
 $('f-author').value='Test'
 $('source').value='Journal'
 $('f-pass').value='75'
 const fill=(i,key)=>{
  const row=$('questions').children[i]
  row.querySelector('.prompt').value='Question '+(i+1)+'?'
  row.querySelectorAll('.answer').forEach((el,j)=>el.value='Choice '+j)
  row.querySelectorAll('[type=radio]')[key].click()
 }
 fill(0,3)
 $('addQuestion').click()
 fill(1,2)
 $('addQuestion').click()
 $('questions').lastChild.querySelector('button').click()
 equal($('needed').textContent,'2 of 2 to pass')
 const first=$('questions').querySelector('.answer')
 first.value='Choice 1'
 document.querySelector('button[type="submit"]').click()
 equal($('error').textContent.includes('different choices'),true)
 first.value='Choice 0'
 document.querySelector('button[type="submit"]').click()
 await tick()
 const quiz=changes.at(-1)
 equal([quiz.op,quiz.id,quiz.revision,quiz.published,quiz.title,quiz.file,quiz.pass],
       ['practice',2,0,true,'Night & Day','Journal',75])
 equal(quiz.questions.map(q=>q.correct),[3,2])
 equal($('main').innerText.includes('Night & Day'),true)
 choose('practice',2)
 equal($('f-author').value,'Test')
 equal($('questions').children.length,2)
 equal($('questions').firstChild.querySelector(':checked').value,'3')
 $('modal').querySelector('[name=enabled]').click()
 document.querySelector('button[type="submit"]').click()
 await tick()
 equal(changes.at(-1).revision,1)
 equal(changes.at(-1).published,false)
 choose('delete-practice',2)
 choose('close')
 equal(initial.practices.length,2)
 choose('delete-practice',2)
 document.querySelector('button[type="submit"]').click()
 await tick()
 equal(initial.practices.map(q=>q.id),[1])
 equal(results[1].type,'math')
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
 initial.files.push({id:3,title:'Large',preview:longText.slice(0,180),length:102400,revision:77,published:true})
 await reload()
 choose('file',3)
 await tick()
 const area=$('text')
 equal(area.value,longText.replaceAll('\r','\n'))
 equal($('word-count').textContent,'12,800 words')
 equal($('size-help').className,'warn')
 const submit=$('modal').querySelector('[type=submit]')
 area.value+='!'
 area.oninput()
 equal(submit.disabled,true)
 $('locate').click()
 equal([area.selectionStart,area.selectionEnd],[102400,102401])
 area.value='bad\u2019'
 area.oninput()
 $('locate').click()
 equal([area.selectionStart,area.selectionEnd],[3,4])
 area.value='A'+longText.slice(1)
 area.oninput()
 failPiece=true
 submit.click()
 await tick()
 equal($('error').textContent,'Test storage failure')
 equal(area.value.length,102400)
 failPiece=false
 submit.click()
 await tick()
 equal(changes.at(-1).revision,77)
 const parts=changes.filter(c=>c.op==='file-part')
 equal(parts.map(p=>p.text).join(''),area.value)
 equal(parts.every((p,i)=>p.offset===1800*i&&p.token===changes.at(-1).token),true)
 choose('file',3)
 await tick()
 $('f-title').value='Renamed'
 $('modal').querySelector('[type=submit]').click()
 await tick()
 equal(changes.at(-1),{op:'file',id:3,title:'Renamed',enabled:true,revision:77,reuse:true})
 await $('export').onclick()
 equal(JSON.parse(await downloads.at(-1).text()).site.files.at(-1).text,longText)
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
 const before=downloads.length
 failDiagnostics=true
 choose('diagnostics')
 await tick()
 equal($('notice').textContent.includes('Could not download diagnostics'),true)
 equal(downloads.length,before)
 failDiagnostics=false
 choose('diagnostics')
 await tick()
 equal(downloads.length,before+1)
 equal(await downloads.at(-1).text(),diagnosticText)
 equal(downloads.at(-1).type,'text/plain;charset=utf-8')
 choose('admin')
 $('f-current').value='new test secret'
 $('f-password').value=$('f-confirm').value='second test secret'
 document.querySelector('button[type="submit"]').click()
 await tick()
 equal(document.querySelector('a').textContent,'Sign in again')
 equal(document.body.innerHTML.includes('second test secret'),false)
 document.body.textContent='DASHBOARD_OK '+zip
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
                            f"--user-data-dir={folder}/profile", "--virtual-time-budget=120000",
                            "--dump-dom", path.as_uri()], capture_output=True, timeout=45, check=True)
        match = re.search(rb"<body>DASHBOARD_OK ([^<]+)</body>", p.stdout)
        if not match:
            html = p.stdout.decode(errors="replace").split("<body>")[-1]
            raise RuntimeError(html.split('<main id="main">')[-1][:300])
        with ZipFile(io.BytesIO(base64.b64decode(match[1]))) as archive:
            assert len(archive.namelist()) == 10 and archive.testzip() is None
            for i in range(3, 13):
                assert archive.read(f"Blue-NEO_2025-01-01T00-00-00Z_{i}.txt") == f"Line\n{i}".encode()
    print("Reading practices, dashboard forms, password changes, Wi-Fi setup, downloads and site export passed")


if __name__ == "__main__":
    run(sys.argv[1])
