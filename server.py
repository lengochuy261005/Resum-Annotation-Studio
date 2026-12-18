"""Local-only paired layout and NER annotation. No cloud services."""
from __future__ import annotations
import argparse, csv, io, json, os, re, shutil, subprocess, tempfile, uuid, zipfile, threading, hashlib, copy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import fitz
from PIL import Image, ImageOps
import textread, model_bridge
from fastapi import FastAPI, File, UploadFile, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
WORK = Path(os.environ.get("RESUM_STUDIO_DATA", ROOT / "workspace")).resolve()
WORK.mkdir(parents=True, exist_ok=True)
LABELS = ["NAME","CONTACT","SUMMARY","EDUCATION","EXPERIENCE","SKILLS","ACHIEVEMENT","OTHER","JOB_TITLE"]
RAW_LABELS = ["NAME","CONTACT","SUMMARY","EDUCATION","EXPERIENCE","SKILLS","CERTIFICATION","PROJECT","ACHIEVEMENT","LANGUAGE","REFERENCE","OTHER","JOB_TITLE"]
MERGE = {"CERTIFICATION":"EDUCATION","LANGUAGE":"EDUCATION","PROJECT":"EXPERIENCE","REFERENCE":"OTHER","UNASSIGNED":"OTHER"}
ENTITIES = ["PERSON","EMAIL","PHONE","ADDRESS","URL","SCHOOL","DEGREE","MAJOR","GPA","SKILL","JOB_TITLE","ORG","DATE","CERT","ISSUER"]
ITEMS = ["EXPERIENCE_ITEM","EDUCATION_ITEM","PROJECT_ITEM","CERTIFICATION_ITEM","ACHIEVEMENT_ITEM","LANGUAGE_ITEM","OTHER_ITEM"]
def default_schema():
    return {"sections":RAW_LABELS.copy(),"items":ITEMS.copy(),"entities":ENTITIES.copy(),"legacy_map":{x:MERGE.get(x,x) for x in RAW_LABELS}}
def schema_of(doc): return doc.get("label_schema",default_schema())
def check_schema(sc):
    if not isinstance(sc,dict): bad("Schema phải là object")
    for k in ("sections","items","entities"):
        a=sc.get(k)
        if not isinstance(a,list) or not 1<=len(a)<=150 or any(not isinstance(x,str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,49}",x) for x in a) or len(set(a))!=len(a): bad("Danh sách nhãn lỗi: "+k)
    if set(sc["sections"]) & set(sc["items"]) or "UNASSIGNED" in sc["sections"]+sc["items"]: bad("Nhãn section/item phải khác nhau, UNASSIGNED dành riêng")
    m=sc.get("legacy_map")
    if not isinstance(m,dict) or set(m)!=set(sc["sections"]) or any(v not in LABELS for v in m.values()): bad("Mỗi section phải ánh xạ chính xác tới một nhãn YOLO 9 lớp")
    return sc
def children_of(p,r): return [x for x in p["regions"] if x.get("parent_id")==r["id"]]
def contains(a,b): return all((a[i]<=b[i]+0.02 if i<2 else a[i]>=b[i]-0.02) for i in range(4))
def ordered(p):
    for r in p["regions"]:
        if not r.get("parent_id"):
            yield r
            yield from children_of(p,r)

MAX_FILE = 40 * 1024 * 1024
MAX_PAGES = 40
Image.MAX_IMAGE_PIXELS = 35_000_000
LOCK = threading.RLock()
app = FastAPI(title="Resum Annotation Studio", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=ROOT/"static"), name="static")

def stamp(): return datetime.now(timezone.utc).isoformat()
def bad(message): raise HTTPException(400, message)
def folder(doc_id):
    if not re.fullmatch(r"[a-f0-9]{32}",doc_id): raise HTTPException(404,"Tài liệu không tồn tại")
    d=WORK/doc_id
    if not (d/"project.json").is_file(): raise HTTPException(404,"Tài liệu không tồn tại")
    return d
def read(doc_id): d=json.loads((folder(doc_id)/"project.json").read_text("utf-8")); d.setdefault("label_schema",default_schema()); return d
def atomic(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False,indent=2),encoding="utf-8")
    tmp.replace(path)
def page_for(doc,index):
    if not isinstance(index,int) or index<0 or index>=len(doc["pages"]): bad("Trang không hợp lệ")
    return doc["pages"][index]
def box_valid(b,w,h):
    if not isinstance(b,list) or len(b)!=4 or any(type(x) not in (int,float) or not float("-inf")<x<float("inf") for x in b): bad("bbox cần 4 số hữu hạn")
    x0,y0,x1,y1=b
    if not (0<=x0<x1<=w and 0<=y0<y1<=h): bad("bbox nằm ngoài trang hoặc không có diện tích")
    return [round(float(x),3) for x in b]
def validate(doc, require_review=False):
    ids=set(); sc=check_schema(schema_of(doc))
    for p in doc["pages"]:
        local={r.get("id"):r for r in p["regions"] if isinstance(r,dict) and isinstance(r.get("id"),str)}
        if require_review and not p.get("reviewed"): bad(f"Trang {p['index']+1} chưa xác nhận đầy đủ")
        for r in p["regions"]:
            if not isinstance(r,dict): bad("Region không hợp lệ")
            rid=r.get("id")
            if not isinstance(rid,str) or not rid or rid in ids: bad("ID vùng trống hoặc trùng")
            ids.add(rid)
            parent_id=r.get("parent_id"); parent=local.get(parent_id) if isinstance(parent_id,str) else None
            if parent_id:
                if not parent or parent is r or parent.get("parent_id") or parent.get("label") not in sc["sections"] or r.get("label") not in sc["items"]: bad("Quan hệ cha-con không hợp lệ")
            elif r.get("label") not in sc["sections"]+["UNASSIGNED"]: bad("Layout section không hợp lệ")
            b=box_valid(r.get("bbox"),p["width"],p["height"])
            if b[0]>=b[2] or b[1]>=b[3]: bad("Box quá nhỏ")
            if parent and not contains(box_valid(parent.get("bbox"),p["width"],p["height"]),b): bad("Box con nằm ngoài box cha: "+rid)
            text=r.get("text")
            if not isinstance(text,str): bad("Text phải là chuỗi")
            ents=r.get("entities")
            if not isinstance(ents,list): bad("entities phải là danh sách")
            if children_of(p,r) and (text.strip() or ents): bad("Box cha chỉ chứa tham chiếu; gán text/NER ở các box con: "+rid)
            prev=0
            if any(not isinstance(e,dict) or type(e.get("start")) is not int for e in ents): bad("Entity không hợp lệ")
            for e in sorted(ents,key=lambda e:e["start"]):
                s,t=e.get("start"),e.get("end")
                if type(s)!=int or type(t)!=int or not (0<=s<t<=len(text)) or s<prev or e.get("type") not in sc["entities"]: bad(f"Entity span lỗi hoặc chồng lấn: {rid}")
                if e.get("text")!=text[s:t]: bad(f"Entity text lệch offset: {rid}")
                prev=t
            if require_review and not r.get("verified"): bad(f"Vùng {rid} chưa xác minh")
    return doc

@app.middleware("http")
async def local_only(req:Request, call_next):
    host=req.headers.get("host","").split(":")[0].lower()
    if host not in ("localhost","127.0.0.1"): return JSONResponse({"detail":"Chỉ dùng trên localhost"},403)
    origin=req.headers.get("origin")
    if origin and origin not in (f"http://{req.headers.get('host')}", f"https://{req.headers.get('host')}"): return JSONResponse({"detail":"Origin không hợp lệ"},403)
    response=await call_next(req)
    response.headers["Cache-Control"]="no-store"
    response.headers["X-Content-Type-Options"]="nosniff"
    return response

@app.get("/")
def index(): return FileResponse(ROOT/"static"/"index.html")
@app.get("/api/config")
def config():
    st=textread.ocr_status()
    return {"labels":RAW_LABELS+["UNASSIGNED"],"layout_classes":LABELS,"entity_types":ENTITIES,"label_schema":default_schema(),"ocr_languages":st["languages"],"ocr_available":st["available"],"ocr":st,"models":model_bridge.status()}

DOC_CACHE={}
def list_docs():
    out=[]; seen=set()
    with LOCK:
        for f in WORK.glob("*/project.json"):
            try:
                stat=f.stat();key=(stat.st_mtime_ns,stat.st_size);seen.add(f)
                cached=DOC_CACHE.get(f)
                if cached and cached[0]==key:meta=cached[1]
                else:
                    d=json.loads(f.read_text("utf-8"))
                    n=len(d["pages"]);done=sum(bool(p.get("reviewed")) for p in d["pages"]);regions=sum(len(p.get("regions",[])) for p in d["pages"])
                    status="reviewed" if n and done==n else "in_progress" if regions or done else "not_started"
                    meta={"id":d["id"],"name":d["name"],"pages":n,"reviewed":done,"regions":regions,"status":status,"revision":d.get("revision",0),"updated":d["updated"]}
                    DOC_CACHE[f]=(key,meta)
                out.append(meta)
            except (OSError,ValueError,KeyError):continue
        for f in set(DOC_CACHE)-seen:DOC_CACHE.pop(f,None)
    def natural(d):return ([int(x) if x.isdigit() else x.casefold() for x in re.split(r"(\d+)",d["name"])],d["id"])
    return sorted(out,key=natural)

@app.get("/api/docs")
def docs(q:str="",status:str="all",offset:int=0,limit:int=50):
    if status not in ("all","not_started","in_progress","reviewed","pending") or offset<0 or not 1<=limit<=200:bad("Bộ lọc hoặc phân trang sai")
    all_docs=list_docs()
    counts={k:sum(d["status"]==k for d in all_docs) for k in ("not_started","in_progress","reviewed")}
    rows=[d for d in all_docs if q.casefold() in d["name"].casefold() and (status=="all" or status==d["status"] or (status=="pending" and d["status"]!="reviewed"))]
    return {"items":rows[offset:offset+limit],"total":len(rows),"workspace_total":len(all_docs),"offset":offset,"limit":limit,"counts":counts}

@app.get("/api/next-pending")
def next_pending(after:str="",q:str=""):
    rows=[d for d in list_docs() if q.casefold() in d["name"].casefold()]
    idx=next((i for i,d in enumerate(rows) if d["id"]==after),-1)
    rotated=rows[idx+1:]+rows[:idx+1]
    return {"item":next((d for d in rotated if d["status"]!="reviewed" and d["id"]!=after),None)}

@app.get("/api/training-ready")
def training_ready():
    # Derived from current persisted state, not stale append-only pseudo labels.
    rows=[d for d in list_docs() if d["status"]=="reviewed"]
    return {"count":len(rows),"documents":[{"id":d["id"],"name":d["name"],"revision":d["revision"]} for d in rows],"instruction":"Export reviewed ZIP; freeze grouped train/dev/test before retrain; do not overwrite live checkpoint."}

@app.post("/api/upload")
async def upload(file:UploadFile=File(...)):
    ext=Path(file.filename or "").suffix.lower()
    if ext not in (".pdf",".png",".jpg",".jpeg",".webp",".bmp",".tif",".tiff"): bad("Chỉ hỗ trợ PDF và ảnh PNG/JPG/WebP/BMP/TIFF")
    data=await file.read(MAX_FILE+1)
    if not data or len(data)>MAX_FILE: bad("Tệp trống hoặc vượt 40 MB")
    doc_id=uuid.uuid4().hex; d=WORK/doc_id; d.mkdir()
    try:
        src=d/("source"+ext); src.write_bytes(data); pages=[]
        if ext==".pdf":
            with fitz.open(src) as pdf:
                if pdf.needs_pass: bad("PDF có mật khẩu")
                if not 1<=len(pdf)<=MAX_PAGES: bad("PDF phải có 1–40 trang")
                for i,p in enumerate(pdf):
                    # Render at 144 dpi, cap long edge to 3000 px.
                    zoom=min(2.0,3000/max(p.rect.width,p.rect.height))
                    pix=p.get_pixmap(matrix=fitz.Matrix(zoom,zoom),alpha=False)
                    pix.save(d/f"page_{i:03d}.png")
                    pages.append({"index":i,"width":pix.width,"height":pix.height,"zoom":zoom,"has_text_layer":bool(p.get_text().strip()),"regions":[],"reviewed":False})
        else:
            with Image.open(src) as img:
                count=getattr(img,"n_frames",1)
                if count>MAX_PAGES: bad("Ảnh nhiều trang vượt 40 trang")
                for i in range(count):
                    img.seek(i)
                    im=ImageOps.exif_transpose(img).convert("RGB")
                    im.save(d/f"page_{i:03d}.png")
                    pages.append({"index":i,"width":im.width,"height":im.height,"has_text_layer":False,"regions":[],"reviewed":False})
        doc={"id":doc_id,"name":Path(file.filename or "document").name,"kind":"pdf" if ext==".pdf" else "image","original":src.name,"sha256":hashlib.sha256(data).hexdigest(),"created":stamp(),"updated":stamp(),"revision":0,"schema":"resum-studio-v3","label_schema":default_schema(),"pages":pages}
        atomic(d/"project.json",doc); return doc
    except HTTPException: shutil.rmtree(d,ignore_errors=True); raise
    except Exception as e: shutil.rmtree(d,ignore_errors=True); bad(f"Không đọc được tài liệu: {e}")
@app.get("/api/docs/{doc_id}")
def get_doc(doc_id:str): return read(doc_id)
@app.get("/api/docs/{doc_id}/page/{idx}")
def page_image(doc_id:str,idx:int):
    doc=read(doc_id); page_for(doc,idx)
    return FileResponse(folder(doc_id)/f"page_{idx:03d}.png",media_type="image/png")
@app.put("/api/docs/{doc_id}")
def save_doc(doc_id:str, body:dict):
    with LOCK:
        old=read(doc_id)
        if body.get("revision")!=old["revision"]: raise HTTPException(409,"Phiên bản đã thay đổi. Hãy tải lại.")
        incoming=body.get("pages")
        if not isinstance(incoming,list) or len(incoming)!=len(old["pages"]): bad("Số trang không đúng")
        for p,edit in zip(old["pages"],incoming):
            if p["index"]!=edit.get("index") or not isinstance(edit.get("regions"),list): bad("Trang hoặc regions không hợp lệ")
            p["regions"]=edit["regions"]; p["reviewed"]=bool(edit.get("reviewed"))
        old["label_schema"]=check_schema(body.get("label_schema",schema_of(old)))
        old["schema"]="resum-studio-v3"
        validate(old)
        d=folder(doc_id); previous=read(doc_id)
        atomic(d/"history"/f"revision_{previous['revision']:06d}.json",previous)
        old["revision"]+=1; old["updated"]=stamp(); atomic(d/"project.json",old)
        return old

def read_region(doc,idx,b,engine="auto",lang="vie+eng",join_wraps=True):
    p=page_for(doc,idx); b=box_valid(b,p["width"],p["height"])
    if engine not in ("auto","ocr","pdf"):bad("Engine không hợp lệ")
    if not isinstance(lang,str) or not re.fullmatch(r"[a-zA-Z0-9_+]+",lang):bad("Ngôn ngữ OCR không hợp lệ")
    if engine!="ocr" and doc["kind"]=="pdf":
        with fitz.open(folder(doc["id"])/doc["original"]) as pdf:
            ls=textread.pdf_lines(pdf[idx],b,p["zoom"])
        data=textread.normalize_lines(ls,join_wraps)
        if data["text"] or engine=="pdf":return dict(data,engine="pdf_text",bbox=b,at=stamp())
    elif engine=="pdf":
        bad("Ảnh không có PDF text layer. Chọn Auto hoặc Tesseract.")
    try:
        with Image.open(folder(doc["id"])/f"page_{idx:03d}.png") as image:
            ls=textread.image_lines(image,b,lang)
        data=textread.normalize_lines(ls,join_wraps)
    except (RuntimeError,OSError,subprocess.SubprocessError) as e:bad(str(e))
    return dict(data,engine="tesseract",lang=lang,bbox=b,at=stamp())

def pdf_crop_text(doc,idx,b):
    if doc["kind"]!="pdf":return ""
    return read_region(doc,idx,b,"pdf")["text"]

@app.post("/api/docs/{doc_id}/ocr")
def ocr(doc_id:str,body:dict):
    return read_region(read(doc_id),body.get("page"),body.get("bbox"),body.get("engine","auto"),body.get("lang","vie+eng"),bool(body.get("join_wraps",True)))

@app.post("/api/docs/{doc_id}/snap")
def snap(doc_id:str,body:dict):
    doc=read(doc_id);idx=body.get("page");p=page_for(doc,idx)
    b=box_valid(body.get("bbox"),p["width"],p["height"])
    out=read_region(doc,idx,b,body.get("engine","auto"),body.get("lang","vie+eng"),bool(body.get("join_wraps",True)))
    if not out["tight_bbox"]:bad("Không phát hiện chữ trong box. Giữ nguyên box.")
    tight=out["tight_bbox"];pad=3
    # Do not expand past original box (prevents accidentally swallowing neighbor text).
    proposed=[max(b[0],tight[0]-pad),max(b[1],tight[1]-pad),min(b[2],tight[2]+pad),min(b[3],tight[3]+pad)]
    return {"bbox":box_valid(proposed,p["width"],p["height"]),"ocr":out}

@app.post("/api/docs/{doc_id}/suggest")
def suggest(doc_id:str,body:dict):
    doc=read(doc_id);idx=body.get("page");p=page_for(doc,idx);mode=body.get("mode","layout_ner")
    sc=check_schema(body.get("label_schema",schema_of(doc)));doc["label_schema"]=sc
    st=model_bridge.status()
    if mode not in ("layout_ner","ner"):bad("Mode gợi ý sai")
    if not st["ner_available"] or (mode=="layout_ner" and not st["yolo_available"]):raise HTTPException(503,st["message"])
    lang=body.get("lang","vie+eng");engine=body.get("engine","auto");join=bool(body.get("join_wraps",True))
    warnings=[]
    try:
        if mode=="layout_ner":
            detections=model_bridge.layout(folder(doc_id)/f"page_{idx:03d}.png",p["width"],p["height"])
            if not detections:bad("YOLO không phát hiện box nào. Không thay dữ liệu đang có.")
            regs=[]
            for d in detections:
                label=d["label"]
                if label not in sc["sections"]:
                    warnings.append("Không có nhãn "+label+" trong schema; cần gán thủ công.");continue
                b=box_valid(d["bbox"],p["width"],p["height"])
                out=read_region(doc,idx,b,engine,lang,join)
                regs.append(dict(d,id="r_"+uuid.uuid4().hex[:12],bbox=b,text=out["text"],entities=[],ocr_history=[out],verified=False))
            if not regs:bad("Không có box hợp lệ theo schema.")
        else:
            regs=copy.deepcopy(body.get("regions",p["regions"]))
            if not isinstance(regs,list):bad("regions sai")
        p["regions"]=regs;p["reviewed"]=False;validate(doc)
        added=0
        for r in ordered(p):
            if children_of(p,r):continue
            if mode=="ner" and r.get("verified"):continue
            root=next((x for x in regs if x["id"]==r.get("parent_id")),r)
            section=sc["legacy_map"].get(root["label"],"OTHER")
            predicted=model_bridge.ner(r["text"],section)
            for ent in predicted:
                if ent["type"] not in sc["entities"]:
                    warnings.append("NER checkpoint đề xuất nhãn ngoài schema: "+ent["type"]);continue
                if any(ent["start"]<e["end"] and ent["end"]>e["start"] for e in r["entities"]):continue
                r["entities"].append(ent);added+=1
            r["entities"].sort(key=lambda e:e["start"]);r["verified"]=False
        validate(doc)
        return {"regions":regs,"added":added,"warnings":sorted(set(warnings)),"mode":mode}
    except HTTPException:raise
    except Exception as e:raise HTTPException(503,"Inference local không chạy được: "+str(e))

@app.post("/api/docs/{doc_id}/import-preview")
def import_preview(doc_id:str, body:dict):
    doc=read(doc_id); data=body.get("data")
    if not isinstance(data,dict) or not isinstance(data.get("pages"),list) or len(data["pages"])!=len(doc["pages"]): bad("JSON thiếu pages hoặc số trang khác")
    source_hash=data.get("sha256")
    if source_hash and source_hash!=hashlib.sha256((folder(doc_id)/doc["original"]).read_bytes()).hexdigest(): bad("SHA256 khác tài liệu gốc")
    sc=check_schema(data.get("label_schema",body.get("label_schema",schema_of(doc))))
    for i,(p,src) in enumerate(zip(doc["pages"],data["pages"])):
        if not isinstance(src,dict): bad("Trang JSON lỗi")
        if src.get("page_index",src.get("index",i))!=i: bad("Thứ tự trang JSON lỗi")
        try:
            sw,sh=float(src["width"]),float(src["height"]); sx,sy=p["width"]/sw,p["height"]/sh
            if min(sw,sh)<=0 or abs(sx/sy-1)>.015: raise ValueError()
            if src.get("unit")=="pt":
                if not p.get("zoom"):bad("JSON tọa độ PDF point cần PDF gốc")
                sx=sy=p["zoom"]
        except (KeyError,ValueError,TypeError,ZeroDivisionError): bad("Kích thước trang JSON khác tài liệu")
        if isinstance(src.get("regions"),list):
            if not isinstance(src.get("items",[]),list): bad("items phải là danh sách")
            incoming=src["regions"]+src.get("items",[])
        elif isinstance(data.get("regions"),list):
            incoming=[r for r in data["regions"] if r.get("page")==src.get("index",i)]
        else: bad("Không tìm thấy regions")
        if any(not isinstance(r,dict) for r in incoming): bad("Region JSON lỗi")
        if any(r.get("parent_id") is not None and not isinstance(r.get("parent_id"),str) for r in incoming): bad("parent_id phải là chuỗi hoặc null")
        root_ids={r.get("parent_id") for r in incoming if r.get("parent_id")}
        converted=[]
        for r in incoming:
            label=r.get("label","OTHER"); parent=r.get("parent_id"); label_set=sc["items"] if parent else sc["sections"]+["UNASSIGNED"]
            if label not in label_set:
                bad("Nhãn JSON chưa có trong schema: "+str(label))
            original_box=box_valid(r.get("bbox"),sw,sh)
            bbox=[min(p["height"] if j%2 else p["width"],x*(sy if j%2 else sx)) for j,x in enumerate(original_box)]
            reg=copy.deepcopy(r)
            # Offsets and order from input are derived values, stale after correction.
            for key in ("start_in_document","end_in_document","start_in_parent","end_in_parent","reading_order","item_ids","training_label"): reg.pop(key,None)
            reg.update(id=r.get("id") or "r_"+uuid.uuid4().hex[:12],label=label,bbox=bbox,text=r.get("text",""),entities=r.get("entities",[]),verified=False)
            if "text_raw" in r: reg.setdefault("ocr_history",[{"engine":"import_raw","at":stamp(),"text":r["text_raw"]}])
            if not isinstance(reg["id"],str): bad("ID JSON không hợp lệ")
            if reg["id"] in root_ids:
                if reg["text"] or reg["entities"]: reg["reference_text"]=reg["text"];reg["reference_entities"]=reg["entities"]
                reg["text"]="";reg["entities"]=[]
            converted.append(reg)
        p["regions"]=converted;p["reviewed"]=False
    doc["label_schema"]=sc; validate(doc)
    return {"pages":doc["pages"],"label_schema":sc}

def export_docs(doclist):
    for doc in doclist: validate(doc,True)
    archive=tempfile.SpooledTemporaryFile(max_size=32*1024*1024,mode="w+b"); tasks=[]; all_review=[]; ordering=[]; item_tasks=[]
    fine=list(RAW_LABELS); item_classes=list(ITEMS); ents=list(ENTITIES)
    for d in doclist:
        sc=schema_of(d)
        for dest,src in [(fine,sc["sections"]),(item_classes,sc["items"]),(ents,sc["entities"])]:
            dest.extend(x for x in src if x not in dest)
    mappings={d["id"]:schema_of(d)["legacy_map"] for d in doclist}
    with zipfile.ZipFile(archive,"w",zipfile.ZIP_DEFLATED) as z:
        for path,classes in [("layout",LABELS),("layout_fine",fine),("layout_items",item_classes)]:
            z.writestr(path+"/classes.txt","\n".join(classes)+"\n")
        z.writestr("layout/class_mapping.json",json.dumps({"classes":LABELS,"merge":MERGE,"per_document":mappings},indent=2))
        z.writestr("ner/classes.json",json.dumps(ents,ensure_ascii=False,indent=2))
        z.writestr("schema/labels.json",json.dumps({"default":default_schema(),"legacy_classes":LABELS,"per_document":{d["id"]:schema_of(d) for d in doclist}},ensure_ascii=False,indent=2))
        for doc in doclist:
            doc_id=doc["id"]; result=[]; text=""; sections=[]; item_spans=[]
            for p in doc["pages"]:
                stem=f"{doc_id}_p{p['index']+1:03d}"; w,h=p["width"],p["height"]; rows=[]; fine_rows=[]; item_rows=[]; nodes=[]
                for kind in ["layout","layout_fine"]+ (["layout_items"] if any(r.get("parent_id") for r in p["regions"]) else []):
                    z.write(folder(doc_id)/f"page_{p['index']:03d}.png",f"{kind}/images/{stem}.png")
                roots=[r for r in p["regions"] if not r.get("parent_id")]
                for r in ordered(p):
                    parent=next((x for x in roots if x["id"]==r.get("parent_id")),None)
                    a,b,c,d=r["bbox"]; coord=f"{(a+c)/(2*w):.8f} {(b+d)/(2*h):.8f} {(c-a)/w:.8f} {(d-b)/h:.8f}"
                    nodes.append({"id":r["id"],"label":r["label"],"parent_id":r.get("parent_id"),"bbox":r["bbox"],"reading_order":(children_of(p,parent) if parent else roots).index(r)+1})
                    if parent: item_rows.append(f"{item_classes.index(r['label'])} {coord}")
                    elif r["label"]!="UNASSIGNED":
                        rows.append(f"{LABELS.index(mappings[doc_id][r['label']])} {coord}"); fine_rows.append(f"{fine.index(r['label'])} {coord}")
                    if children_of(p,r): continue
                    t=r["text"]
                    if not t.strip(): continue
                    section=parent["label"] if parent else r["label"]; label=mappings[doc_id].get(section,"OTHER")
                    if text: text+="\n\n"
                    start=len(text); text+=t; end=len(text); sections.append([start,end,label])
                    item_spans.append({"start":start,"end":end,"section":section,"region_id":r["id"],"parent_id":r.get("parent_id"),"item_id":r["id"] if parent else None})
                    result.append({"from_name":"section","to_name":"text","type":"labels","value":{"start":start,"end":end,"text":t,"labels":[label]}})
                    for ent in r["entities"]:
                        aa=start+ent["start"]; bb=start+ent["end"]
                        result.append({"from_name":"label","to_name":"text","type":"labels","value":{"start":aa,"end":bb,"text":text[aa:bb],"labels":[ent["type"]]}})
                    item_tasks.append({"document_id":doc_id,"page":p["index"],"region_id":r["id"],"parent_id":r.get("parent_id"),"section":section,"text":t,"entities":r["entities"]})
                # Root/child order is explicit; edge pairs are sibling-only.
                edges=[]
                for group in [roots]+[children_of(p,r) for r in roots]:
                    edges.extend([[a["id"],b["id"]] for a,b in zip(group,group[1:])])
                ordering.append({"document_id":doc_id,"page":p["index"],"width":w,"height":h,"nodes":nodes,"next_edges":edges})
                for path,rr in [("layout",rows),("layout_fine",fine_rows),("layout_items",item_rows)]:
                    # Missing item annotations aren't negatives: omit those pages from item dataset.
                    if path=="layout_items" and not rr:
                        continue
                    z.writestr(f"{path}/labels/{stem}.txt","\n".join(rr)+("\n" if rr else ""))
            if text: tasks.append({"data":{"cv":doc_id,"file":doc["name"],"text":text,"sections":sections,"item_spans":item_spans,"family_id":doc_id},"annotations":[{"result":result}]})
            all_review.append(doc)
        z.writestr("ner/tasks.json",json.dumps(tasks,ensure_ascii=False,indent=2))
        z.writestr("ner/segments.json",json.dumps(item_tasks,ensure_ascii=False,indent=2))
        z.writestr("reading_order/pages.json",json.dumps(ordering,ensure_ascii=False,indent=2))
        z.writestr("review/projects.json",json.dumps(all_review,ensure_ascii=False,indent=2))
        template=io.StringIO();writer=csv.writer(template);writer.writerow(["document_id","name","template_group","split"])
        for d in all_review:writer.writerow([d["id"],d["name"],"",""])
        z.writestr("split_template.csv",template.getvalue().encode("utf-8-sig"))
        z.writestr("manifest.json",json.dumps({"schema":"resum-studio-v3","exported":stamp(),"documents":[{"id":d["id"],"revision":d["revision"],"pages":len(d["pages"])} for d in doclist],"ner_tasks":len(tasks),"split":"unsplit; group by CV/family/template before training","warning":"layout_items contains only annotated item regions; filter pages for completeness before item training"},indent=2))
    archive.seek(0); return archive

@app.get("/api/export")
def export(doc_id:str|None=None):
    with LOCK:
        doclist=[read(doc_id)] if doc_id else [read(d["id"]) for d in list_docs() if d["status"]=="reviewed"]
        if not doclist: bad("Không có tài liệu đã xác minh")
        buf=export_docs(doclist)
    def chunks():
        try:
            while data:=buf.read(1024*1024):yield data
        finally:buf.close()
    return StreamingResponse(chunks(), media_type="application/zip",headers={"Content-Disposition":"attachment; filename=resum-dataset.zip"})

if __name__=="__main__":
    import uvicorn
    parser=argparse.ArgumentParser(); parser.add_argument("--port",type=int,default=8765); args=parser.parse_args()
    uvicorn.run(app,host="127.0.0.1",port=args.port)
