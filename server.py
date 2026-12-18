"""Local-only paired layout and NER annotation. No cloud services."""
from __future__ import annotations
import argparse, io, json, os, re, shutil, subprocess, tempfile, uuid, zipfile, threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import fitz
from PIL import Image, ImageOps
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
def read(doc_id): return json.loads((folder(doc_id)/"project.json").read_text("utf-8"))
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
    ids=set()
    for p in doc["pages"]:
        if require_review and not p.get("reviewed"): bad(f"Trang {p['index']+1} chưa xác nhận đầy đủ")
        for r in p["regions"]:
            if not isinstance(r,dict): bad("Region không hợp lệ")
            rid=r.get("id")
            if not isinstance(rid,str) or not rid or rid in ids: bad("ID vùng trống hoặc trùng")
            ids.add(rid)
            if r.get("label") not in RAW_LABELS+["UNASSIGNED"]: bad("Layout label không hợp lệ")
            b=box_valid(r.get("bbox"),p["width"],p["height"])
            if b[0]>=b[2] or b[1]>=b[3]: bad("Box quá nhỏ")
            text=r.get("text")
            if not isinstance(text,str): bad("Text phải là chuỗi")
            ents=r.get("entities")
            if not isinstance(ents,list): bad("entities phải là danh sách")
            prev=0
            for e in sorted(ents,key=lambda e:e.get("start",-1)):
                s,t=e.get("start"),e.get("end")
                if type(s)!=int or type(t)!=int or not (0<=s<t<=len(text)) or s<prev or e.get("type") not in ENTITIES: bad(f"Entity span lỗi hoặc chồng lấn: {rid}")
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
    exe=os.environ.get("TESSERACT_CMD") or shutil.which("tesseract")
    langs=[]
    if exe:
        try: langs=subprocess.run([exe,"--list-langs"],capture_output=True,text=True,timeout=10,check=True).stdout.splitlines()[1:]
        except Exception: pass
    return {"labels":RAW_LABELS+["UNASSIGNED"],"layout_classes":LABELS,"entity_types":ENTITIES,"ocr_languages":langs,"ocr_available":bool(langs)}
@app.get("/api/docs")
def docs():
    out=[]
    for f in WORK.glob("*/project.json"):
        try:
            d=json.loads(f.read_text("utf-8")); out.append({"id":d["id"],"name":d["name"],"pages":len(d["pages"]),"reviewed":sum(bool(p.get("reviewed")) for p in d["pages"]),"updated":d["updated"]})
        except (OSError,ValueError,KeyError): continue
    return sorted(out,key=lambda d:d["updated"],reverse=True)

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
        doc={"id":doc_id,"name":Path(file.filename or "document").name,"kind":"pdf" if ext==".pdf" else "image","original":src.name,"created":stamp(),"updated":stamp(),"revision":0,"schema":"resum-studio-v1","pages":pages}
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
        validate(old)
        d=folder(doc_id); previous=read(doc_id)
        atomic(d/"history"/f"revision_{previous['revision']:06d}.json",previous)
        old["revision"]+=1; old["updated"]=stamp(); atomic(d/"project.json",old)
        return old

def pdf_crop_text(doc,idx,b):
    if doc["kind"]!="pdf": return ""
    pinfo=page_for(doc,idx); zoom=pinfo["zoom"]
    with fitz.open(folder(doc["id"])/doc["original"]) as pdf:
        page=pdf[idx]
        # PDF words in unrotated coordinate space. Map through page rotation before comparing.
        groups={}
        for word in page.get_text("words"):
            rect=fitz.Rect(word[:4])*page.rotation_matrix
            x=(rect.x0+rect.x1)/2*zoom; y=(rect.y0+rect.y1)/2*zoom
            if b[0]<=x<=b[2] and b[1]<=y<=b[3]:
                groups.setdefault((word[5],word[6]),[]).append(word)
        return "\n".join(" ".join(w[4] for w in sorted(ws,key=lambda w:w[7])) for ws in groups.values()).strip()

@app.post("/api/docs/{doc_id}/ocr")
def ocr(doc_id:str,body:dict):
    doc=read(doc_id); idx=body.get("page"); p=page_for(doc,idx)
    b=box_valid(body.get("bbox"),p["width"],p["height"]); engine=body.get("engine","auto")
    if engine not in ("auto","ocr","pdf"): bad("Engine không hợp lệ")
    if engine!="ocr":
        text=pdf_crop_text(doc,idx,b)
        if text or engine=="pdf": return {"text":text,"engine":"pdf_text","bbox":b,"at":stamp()}
    exe=os.environ.get("TESSERACT_CMD") or shutil.which("tesseract")
    if not exe: bad("Chưa cài Tesseract. Xem README hoặc nhập text thủ công.")
    lang=body.get("lang","vie+eng")
    if not isinstance(lang,str) or not re.fullmatch(r"[a-zA-Z0-9_+]+",lang): bad("Ngôn ngữ OCR không hợp lệ")
    with Image.open(folder(doc_id)/f"page_{idx:03d}.png") as img:
        crop=img.crop(tuple(round(x) for x in b)); buf=io.BytesIO(); crop.save(buf,format="PNG")
    try:
        proc=subprocess.run([exe,"stdin","stdout","-l",lang,"--psm","6"],input=buf.getvalue(),capture_output=True,timeout=120,check=True)
    except subprocess.CalledProcessError as e: bad("OCR lỗi hoặc thiếu language pack: "+e.stderr.decode("utf-8",errors="replace")[-500:])
    except (OSError,subprocess.TimeoutExpired) as e: bad(f"OCR không chạy được: {e}")
    return {"text":proc.stdout.decode("utf-8",errors="replace").strip(),"engine":"tesseract","lang":lang,"bbox":b,"at":stamp()}

def export_docs(doclist):
    for doc in doclist: validate(doc,True)
    archive=io.BytesIO(); tasks=[]; all_review=[]
    with zipfile.ZipFile(archive,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("layout/classes.txt","\n".join(LABELS)+"\n")
        z.writestr("layout/class_mapping.json",json.dumps({"classes":LABELS,"merge":MERGE},indent=2))
        for doc in doclist:
            doc_id=doc["id"]; result=[]; text=""; sections=[]
            for p in doc["pages"]:
                stem=f"{doc_id}_p{p['index']+1:03d}"; w,h=p["width"],p["height"]; rows=[]
                z.write(folder(doc_id)/f"page_{p['index']:03d}.png",f"layout/images/{stem}.png")
                for r in p["regions"]:
                    label=MERGE.get(r["label"],r["label"])
                    # UNASSIGNED is OCR content outside a detected box, not a positive YOLO label.
                    if r["label"]!="UNASSIGNED":
                        a,b,c,d=r["bbox"]; rows.append(f"{LABELS.index(label)} {(a+c)/(2*w):.8f} {(b+d)/(2*h):.8f} {(c-a)/w:.8f} {(d-b)/h:.8f}")
                    t=r["text"]
                    if not t.strip(): continue
                    if text: text+="\n\n"
                    start=len(text); text+=t; end=len(text); sections.append([start,end,label])
                    result.append({"from_name":"section","to_name":"text","type":"labels","value":{"start":start,"end":end,"text":t,"labels":[label]}})
                    for ent in r["entities"]:
                        a=start+ent["start"]; b=start+ent["end"]
                        result.append({"from_name":"label","to_name":"text","type":"labels","value":{"start":a,"end":b,"text":text[a:b],"labels":[ent["type"]]}})
                z.writestr(f"layout/labels/{stem}.txt","\n".join(rows)+("\n" if rows else ""))
            if text: tasks.append({"data":{"cv":doc_id,"file":doc["name"],"text":text,"sections":sections,"family_id":doc_id},"annotations":[{"result":result}]})
            all_review.append(doc)
        z.writestr("ner/tasks.json",json.dumps(tasks,ensure_ascii=False,indent=2))
        z.writestr("review/projects.json",json.dumps(all_review,ensure_ascii=False,indent=2))
        z.writestr("manifest.json",json.dumps({"schema":"resum-studio-v1","exported":stamp(),"documents":[{"id":d["id"],"revision":d["revision"],"pages":len(d["pages"])} for d in doclist],"ner_tasks":len(tasks),"split":"unsplit; group by CV/family/template before training"},indent=2))
    archive.seek(0); return archive

@app.get("/api/export")
def export(doc_id:str|None=None):
    with LOCK:
        doclist=[read(doc_id)] if doc_id else [read(d["id"]) for d in docs() if d["pages"]==d["reviewed"]]
        if not doclist: bad("Không có tài liệu đã xác minh")
        buf=export_docs(doclist)
    return StreamingResponse(buf, media_type="application/zip",headers={"Content-Disposition":"attachment; filename=resum-dataset.zip"})

if __name__=="__main__":
    import uvicorn
    parser=argparse.ArgumentParser(); parser.add_argument("--port",type=int,default=8765); args=parser.parse_args()
    uvicorn.run(app,host="127.0.0.1",port=args.port)
