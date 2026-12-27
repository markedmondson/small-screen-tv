"""Run inside the unpacked project. Requires personal gh login and Python 3.11+."""
import json, os, subprocess, sys, time
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)
os.environ["GH_HOST"]="github.com"
name="small-screen-tv"
files=["LICENSE","README.md","channels.json","index.html","build.py","test_build.py","regional.py","regional.json","test_regional.py",
       ".github/workflows/refresh.yml",".gitignore","deploy.py"]

def gh(*args, body=None):
    result=subprocess.run(["gh",*args],input=None if body is None else json.dumps(body),
                          stdout=subprocess.PIPE,text=True,check=True)
    return result.stdout.strip()

def api(path, method="GET",body=None):
    flags=[] if body is None else ["--input","-"]
    return json.loads(gh("api",path,"-X",method,*flags,body=body) or "null")

def wait_for(f):
    for _ in range(30):
        try:
            result=f()
            if result:
                return result
        except subprocess.CalledProcessError:
            pass
        time.sleep(4)
    sys.exit("GitHub is still preparing the fork or workflow. Check the repository before retrying with --resume.")

def publish():
    me=api("user")
    if me["login"]!="markedmondson" or me["type"]!="User":
        sys.exit("Select the personal markedmondson account with gh auth switch first.")
    dest=me["login"]+"/"+name
    repo="repos/"+dest
    content=[dict(path=f,mode="100644",type="blob",content=Path(f).read_text(encoding="utf8")) for f in files]
    subprocess.run([sys.executable,"-m","unittest"],check=True)
    subprocess.run([sys.executable,"build.py"],check=True)
    if sys.argv[1:]==["--publish"]:
        created=api("repos/iptv-org/iptv/forks","POST",dict(name=name,default_branch_only=True))
        if created["full_name"]!=dest:
            sys.exit("Unexpected fork. No files written.")
    elif sys.argv[1:]!=["--resume"]:
        sys.exit("Pass --publish to create a public fork. Use --resume only after an interrupted deployment.")
    info=wait_for(lambda:api(repo))
    if info.get("parent",{}).get("full_name")!="iptv-org/iptv" or info["private"] or info["default_branch"]!="master" or info["full_name"]!=dest:
        sys.exit("Unexpected GitHub target.")
    head=wait_for(lambda:api(repo+"/git/ref/heads/master"))["object"]["sha"]
    old=api(repo+"/git/commits/"+head)
    tree=api(repo+"/git/trees","POST",dict(tree=content))["sha"]
    if old["tree"]["sha"]!=tree:
        diff=api("repos/iptv-org/iptv/compare/"+head+"...master")
        if diff["status"] not in ("identical","ahead") or diff["merge_base_commit"]["sha"]!=head:
            sys.exit("Custom changes detected. Stopping to protect existing work.")
        commit=api(repo+"/git/commits","POST",dict(tree=tree,parents=[head],message="Build curated playlists and compact guide"))
        api(repo+"/git/refs/heads/master","PATCH",dict(sha=commit["sha"],force=False))
    if not api(repo)["has_pages"]:
        api(repo+"/pages","POST",dict(build_type="workflow"))
    pages=wait_for(lambda:api(repo+"/pages"))
    if pages["build_type"]!="workflow":
        sys.exit("Set Pages source to GitHub Actions, then --resume.")
    api(repo+"/actions/permissions","PUT",{"enabled":True,"allowed_actions":"selected"})
    api(repo+"/actions/permissions/selected-actions","PUT",{"github_owned_allowed":True,"verified_allowed":False,"patterns_allowed":[]})
    path=repo+"/actions/workflows/refresh.yml"
    wait_for(lambda:api(path))
    api(path+"/enable","PUT")
    api(path+"/dispatches","POST",dict(ref="master"))
    run=wait_for(lambda: next((r["id"] for r in api(path+"/runs?event=workflow_dispatch")["workflow_runs"]
                               if r["head_sha"]==api(repo+"/git/ref/heads/master")["object"]["sha"]),None))
    subprocess.run(["gh","run","watch",str(run),"--exit-status","--repo",dest],check=True)
    import build,tempfile
    base=pages["html_url"].rstrip("/")+"/"
    if not base.startswith("https://"):
        sys.exit("Check Pages HTTPS configuration.")
    with tempfile.TemporaryDirectory() as t:
        for f in Path("site").iterdir():
            (Path(t)/f.name).write_bytes(wait_for(lambda:download(base+f.name)))
        build.validate(Path(t),[r for r in json.loads(Path("channels.json").read_text()) if r.get("enabled",True)])
    print("https://github.com/"+dest)
    for f in sorted(Path("site").iterdir()):
        print(base+f.name)

def download(url):
    import build
    try:
        return build.fetch(url)
    except OSError:
        return None

if __name__=="__main__":
    publish()
