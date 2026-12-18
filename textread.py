"""Local OCR + geometrical reading order; no external CV traffic."""
from __future__ import annotations
import csv, io, os, re, shutil, subprocess, unicodedata
from pathlib import Path
from statistics import median
from PIL import Image

ROOT=Path(__file__).resolve().parent

def tesseract_command():
    explicit=os.getenv("TESSERACT_CMD")
    candidates=[explicit] if explicit else [shutil.which("tesseract"),
        str(Path(os.getenv("ProgramFiles",r"C:\Program Files"))/"Tesseract-OCR"/"tesseract.exe"),
        str(Path(os.getenv("ProgramFiles(x86)",r"C:\Program Files (x86)"))/"Tesseract-OCR"/"tesseract.exe"),
        str(Path(os.getenv("LOCALAPPDATA",""))/"Programs"/"Tesseract-OCR"/"tesseract.exe")]
    for c in candidates:
        if c and (Path(c).is_file() or shutil.which(c)): return c
    return None

def tess_args():
    cmd=tesseract_command()
    if not cmd:return []
    explicit=os.getenv("RESUM_TESSDATA_DIR")
    local=ROOT/"tessdata"
    data=Path(explicit) if explicit else local if (local/"vie.traineddata").is_file() and (local/"eng.traineddata").is_file() else Path(os.environ["TESSDATA_PREFIX"]) if os.getenv("TESSDATA_PREFIX") else None
    return [cmd]+(["--tessdata-dir",str(data)] if data else [])

def ocr_status():
    args=tess_args()
    if not args:return {"available":False,"languages":[],"executable":None,"error":"Không tìm thấy Tesseract. Chạy setup-ocr.ps1 trên Windows."}
    try:
        p=subprocess.run(args+["--list-langs"],capture_output=True,text=True,timeout=10,check=True)
        langs=[x.strip() for x in p.stdout.splitlines() if re.fullmatch(r"[a-zA-Z0-9_]+",x.strip()) and x.strip()!="osd"]
        return {"available":bool(langs),"languages":langs,"executable":args[0],"error":None if langs else "Thiếu language pack."}
    except (OSError,subprocess.SubprocessError) as e:
        return {"available":False,"languages":[],"executable":args[0],"error":str(e)}

def clean(s):
    return unicodedata.normalize("NFC",re.sub(r"[\u200b\u200c\u200d\ufeff\u2060\u00ad]","",s)).strip()

def union(boxes):
    return [min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes)]

def group_rows(lines):
    """Combine same-row line fragments by y overlap/centers, then x. Preserve block fragments."""
    rows=[]
    for ln in sorted(lines,key=lambda l:((l["bbox"][1]+l["bbox"][3])/2,l["bbox"][0])):
        a=ln["bbox"]; center=(a[1]+a[3])/2; height=max(a[3]-a[1],1)
        match=None
        for row in reversed(rows[-3:]):
            centers=[(l["bbox"][1]+l["bbox"][3])/2 for l in row]
            hh=median(max(l["bbox"][3]-l["bbox"][1],1) for l in row)
            if abs(center-median(centers))<=max(2,min(height,hh)*.42):
                match=row;break
        if match is None:rows.append([ln])
        else:match.append(ln)
    out=[]
    for row in rows:
        row.sort(key=lambda l:l["bbox"][0])
        out.append({"text":" ".join(clean(l["text"]) for l in row if clean(l["text"])),
                    "bbox":union([l["bbox"] for l in row]),"fragments":len(row),
                    "source_groups":[l.get("group") for l in row]})
    return sorted(out,key=lambda l:(l["bbox"][1],l["bbox"][0]))

def normalize_lines(lines,join_wraps=True):
    rows=group_rows(lines); raw="\n".join(l["text"] for l in lines)
    if not rows:return {"text":"","text_raw":raw,"lines":[],"tight_bbox":None}
    text=[]
    # Only join plausible continuation of same source block/paragraph, with similar left indent
    # and small vertical gap. Date/heading/bullet boundaries remain intact.
    previous=None
    for row in rows:
        s=row["text"]; b=row["bbox"]
        if not s:continue
        merge=False
        if previous and join_wraps and row["fragments"]==previous["fragments"]==1:
            prev=previous["bbox"]; ps=previous["text"]; h=max(1,min(b[3]-b[1],prev[3]-prev[1]))
            group=row["source_groups"][0]; pg=previous["source_groups"][0]
            starts_lower=s[0].islower()
            same_group=group is not None and group==pg
            no_break=not re.search(r"[.!?;:]$",ps) and not re.match(r"^(?:[-•▪●]|\d+[.)]|\d{4}\b)",s)
            # same block + continuation starts lowercase, and previous row reasonably long
            merge=bool(same_group and starts_lower and no_break and len(ps)>=28 and abs(b[0]-prev[0])<=h*1.5 and -.1*h<=b[1]-prev[3]<=h*1.1)
        if merge and text:text[-1]+=" "+s
        else:text.append(s)
        previous=row
    return {"text":"\n".join(text),"text_raw":raw,"lines":rows,"tight_bbox":union([l["bbox"] for l in rows])}

def pdf_lines(page,b,zoom):
    groups={}
    for word in page.get_text("words"):
        rect=__import__("fitz").Rect(word[:4])*page.rotation_matrix
        x=(rect.x0+rect.x1)/2*zoom;y=(rect.y0+rect.y1)/2*zoom
        if b[0]<=x<=b[2] and b[1]<=y<=b[3]:
            box=[rect.x0*zoom,rect.y0*zoom,rect.x1*zoom,rect.y1*zoom]
            groups.setdefault((word[5],word[6]),[]).append((box,word[4]))
    return [{"text":" ".join(x[1] for x in sorted(ws,key=lambda w:w[0][0])),
             "bbox":union([w[0] for w in ws]),"group":str(key[0])} for key,ws in groups.items()]

def image_lines(image,b,lang):
    args=tess_args()
    if not args:raise RuntimeError("Chưa cài Tesseract: chạy setup-ocr.ps1.")
    status=ocr_status()
    missing=set(lang.split("+"))-set(status["languages"])
    if missing:raise RuntimeError("Thiếu language pack: "+", ".join(sorted(missing))+". Chạy setup-ocr.ps1 hoặc chọn ngôn ngữ đã cài.")
    x0,y0,x1,y1=map(round,b)
    crop=image.crop((x0,y0,x1,y1)); buf=io.BytesIO();crop.save(buf,format="PNG")
    try:
        proc=subprocess.run(args+["stdin","stdout","-l",lang,"--psm","6","tsv"],input=buf.getvalue(),capture_output=True,timeout=120,check=True)
    except subprocess.CalledProcessError as e:raise RuntimeError("OCR lỗi: "+e.stderr.decode("utf8",errors="replace")[-500:]) from e
    groups={}
    for row in csv.DictReader(io.StringIO(proc.stdout.decode("utf8",errors="replace")),delimiter="\t"):
        if row.get("level")!="5" or not (row.get("text") or "").strip():continue
        try:
            x,y,w,h=[int(row[k]) for k in ("left","top","width","height")]
            if w<=0 or h<=0:continue
            key=(row["block_num"],row["par_num"],row["line_num"])
            groups.setdefault(key,[]).append(([x+x0,y+y0,x+x0+w,y+y0+h],row["text"]))
        except (KeyError,ValueError):continue
    return [{"text":" ".join(w[1] for w in sorted(ws,key=lambda w:w[0][0])),
             "bbox":union([w[0] for w in ws]),"group":"/".join(key[:2])} for key,ws in groups.items()]
