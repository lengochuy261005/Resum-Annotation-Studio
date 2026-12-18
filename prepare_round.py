"""Prepare a reviewed dataset round without training or replacing any current model.
CSV columns: document_id,template_group,split (train/dev/test).
Each document must be assigned manually; maintain this CSV across rounds.
"""
from __future__ import annotations
import argparse,csv,hashlib,json,re,zipfile
from pathlib import Path

def sha256_file(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()

def prepare(zip_path,split_csv,out,layout="layout"):
    if out.exists():raise ValueError("Output already exists; use a new round folder.")
    assignments={}
    groups={}
    for r in csv.DictReader(split_csv.open(encoding="utf-8-sig",newline="")):
        d,g,s=r["document_id"].strip(),r["template_group"].strip(),r["split"].strip()
        if not re.fullmatch(r"[a-f0-9]{32}",d) or not g or s not in ("train","dev","test") or d in assignments:raise ValueError("Invalid split row: "+str(r))
        if g in groups and groups[g]!=s:raise ValueError("Template leakage: "+g)
        groups[g]=s;assignments[d]=(g,s)
    with zipfile.ZipFile(zip_path) as z:
        projects=json.loads(z.read("review/projects.json"));tasks=json.loads(z.read("ner/tasks.json"))
        by_id={d["id"]:d for d in projects}
        if set(by_id)-set(assignments):raise ValueError("Missing reviewed CV assignments: "+str(sorted(set(by_id)-set(assignments))))
        hashes={};splits={k:[] for k in ("train","dev","test")}
        for d in projects:
            if not all(p.get("reviewed") and all(r.get("verified") for r in p["regions"]) for p in d["pages"]):raise ValueError("Unreviewed doc: "+d["id"])
            g,s=assignments[d["id"]]
            h=d.get("sha256")
            if h and h in hashes and hashes[h]!=s:raise ValueError("Duplicate source across splits")
            if h:hashes[h]=s
        for t in tasks:
            d=t["data"]["cv"];g,s=assignments[d]
            # Repo's train.py uses template_group for internal dev grouping.
            t["data"]["template_group"]=g;t["data"]["family_id"]=g;splits[s].append(t)
        if not splits["train"] or not splits["dev"]:raise ValueError("Require train and dev NER CVs.")
        if len({t["data"]["template_group"] for t in splits["train"]})<2:raise ValueError("Need >=2 training template groups for Resum internal dev split.")
        classes=z.read(layout+"/classes.txt").decode().splitlines()
        out.mkdir(parents=True)
        for s,tt in splits.items():
            (out/f"ner_{s}.json").write_text(json.dumps(tt,ensure_ascii=False,indent=2),encoding="utf8")
            for k in ["images","labels"]:(out/"yolo"/k/s).mkdir(parents=True)
        for d in projects:
            s=assignments[d["id"]][1]
            for p in d["pages"]:
                stem=f"{d['id']}_p{p['index']+1:03d}"
                for k,ext in [("images","png"),("labels","txt")]:
                    name=f"{stem}.{ext}"
                    (out/"yolo"/k/s/name).write_bytes(z.read(f"{layout}/{k}/{name}"))
        data_path=out/"yolo"/"data.yaml"
        data_path.write_text("path: "+json.dumps(str((out/"yolo").resolve()))+"\ntrain: images/train\nval: images/dev\nnames: "+json.dumps(classes)+"\n",encoding="utf8")
        (out/"round.json").write_text(json.dumps({"source_zip_sha256":sha256_file(zip_path),"layout":layout,"documents":[{"id":d["id"],"revision":d["revision"],"template_group":assignments[d["id"]][0],"split":assignments[d["id"]][1]} for d in projects],"ner_counts":{k:len(v) for k,v in splits.items()}},indent=2),encoding="utf8")
        print("Prepared:",out,"; no training or checkpoint overwrite. Keep ner_test.json locked.")
if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--zip",type=Path,required=True);a.add_argument("--split",type=Path,required=True);a.add_argument("--out",type=Path,required=True);a.add_argument("--layout",choices=["layout","layout_fine"],default="layout")
    x=a.parse_args();prepare(x.zip,x.split,x.out,x.layout)
