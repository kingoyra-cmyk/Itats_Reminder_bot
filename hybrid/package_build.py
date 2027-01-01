"""Stage two independent deployments using explicit allowlists, never local secrets."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import json,shutil,tempfile
root=Path(__file__).resolve().parent.parent

def build(dest):
    web=dest/"web"
    wa=dest/"wa"
    for d in (web,wa):
        d.mkdir(parents=True,exist_ok=True)
    for name in ("hybrid_backend.py","smart_reminder.py","classroom_device.py","telegram_view.py","admin_panel.py","admin_panel.html","whatsapp.py","task_notice.py","itats_service.py",
                 "alpha/AI_Reminder.py","alpha/v2/__init__.py","alpha/v2/core.py","alpha/v2/priority.py"):
        (web/name).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(root/name,web/name)
    panel=web/"admin_panel.html"
    panel.write_text(panel.read_text(encoding="utf-8").replace('<button id="exit">',
        '<button id="telegramSetup">Hubungkan Telegram</button><p role="status" id="telegramStatus"></p><button id="exit">')
        .replace("</script>", """ 
document.getElementById('telegramSetup').onclick=async function(){
    this.disabled=true
    try {
        const result=await api('/api/telegram/setup',{})
        if(result) document.getElementById('telegramStatus').textContent=result.message
    } finally {this.disabled=false}
}
</script>""",1),encoding="utf-8")
    (web/"app.py").write_text("from hybrid_backend import make_app\napp=make_app()\n")
    (web/"requirements.txt").write_text((root/"requirements.txt").read_text()+"\nFlask>=3.1,<4\ncryptography>=46,<52\n")
    (web/"vercel.json").write_text(json.dumps({
        "framework":"flask",
        "functions":{"app.py":{"maxDuration":300,"includeFiles":"admin_panel.html"}},
        "schedules":{name:dict(spec,path="/hooks/monitor")
                     for name,spec in json.loads((root/"vercel.json").read_text())["schedules"].items()}
    },indent=2))
    for name in ("bridge.mjs","package-lock.json","package.json"):
        shutil.copyfile(root/"alpha"/name,wa/name)
    shutil.copyfile(root/"hybrid/relay.mjs",wa/"relay.mjs")
    pkg=json.loads((wa/"package.json").read_text())
    pkg.update(main="relay.mjs",scripts={"start":"node relay.mjs","check":"node bridge.mjs --check"})
    (wa/"package.json").write_text(json.dumps(pkg,indent=2))
    main=dest/"main"
    for name in ("api/telegram.py","api/monitor.py","api/bridge.py","telegram_menu.py","main_link.py","cloud_bot.py","bot_multi.py",
                 "database.py","itats_service.py","whatsapp.py","task_notice.py","alpha/v2/__init__.py","alpha/v2/priority.py","index.html","requirements.txt"):
        (main/name).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(root/name,main/name)
    config=json.loads((root/"vercel.json").read_text())
    config["redirects"]=[{"source":"/admin","destination":"https://itats-reminder-v2.vercel.app/","permanent":False}]
    (main/"vercel.json").write_text(json.dumps(config))
    return web,wa,main

if __name__=="__main__":
    with tempfile.TemporaryDirectory() as temp:
        for d in build(Path(temp)):
            with ZipFile(root/"hybrid"/(d.name+".zip"),"w",ZIP_DEFLATED) as z:
                for f in d.rglob("*"):
                    if f.is_file(): z.write(f,f.relative_to(d).as_posix())
