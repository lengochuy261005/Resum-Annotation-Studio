"""Optional, local-only adapter for KLTN Resum YOLO + ner.predict.CACHE.
Trust only checkpoints from your own repository. Never auto-download weights.
"""
from __future__ import annotations
import os, sys, threading, importlib.util
from pathlib import Path
LOCK=threading.RLock()
_MODEL=None
_MODEL_KEY=None

def paths():
    repo=Path(os.environ.get("RESUM_REPO","")).expanduser().resolve() if os.getenv("RESUM_REPO") else None
    if not repo:return None,None,None
    # Explicit override, otherwise repo config defaults. Prefer fine-tuned checkpoint if present.
    y=Path(os.environ.get("RESUM_YOLO_WEIGHTS") or os.environ.get("YOLO_WEIGHTS") or (repo/"models/finetune.pt" if (repo/"models/finetune.pt").is_file() else repo/"models/v5/yolo11s_coco.pt")).expanduser()
    n=Path(os.environ.get("RESUM_NER_WEIGHTS") or repo/"models/ner.pt").expanduser()
    return repo,y.resolve(),n.resolve()

def status():
    repo,y,n=paths()
    valid=bool(repo and (repo/"ner/predict.py").is_file() and (repo/"cvparse/postprocess.py").is_file())
    def installed(name):return importlib.util.find_spec(name) is not None
    y_ok=bool(valid and y.is_file() and installed("ultralytics"))
    n_ok=bool(valid and n.is_file() and installed("torch") and installed("transformers"))
    return {"repo":str(repo) if repo else None,"yolo_weights":str(y) if y else None,"ner_weights":str(n) if n else None,
            "yolo_available":y_ok,"ner_available":n_ok,"available":y_ok and n_ok,
            "message": "Checkpoint phát hiện; cần chạy inference để xác minh." if y_ok and n_ok else "Chạy start-models.bat trong môi trường Python của Resum và kiểm tra checkpoint/dependencies."}

def configure():
    repo,y,n=paths()
    if not repo:raise RuntimeError("Thiếu RESUM_REPO")
    if str(repo) not in sys.path:sys.path.insert(0,str(repo))
    # Inference may need tokenizer/config already cached; do not send CV or fetch assets in this mode.
    os.environ["HF_HUB_OFFLINE"]="1";os.environ["TRANSFORMERS_OFFLINE"]="1"
    return repo,y,n

def layout(image_path,w,h,conf=.25):
    global _MODEL,_MODEL_KEY
    st=status()
    if not st["yolo_available"]:raise RuntimeError("YOLO chưa sẵn sàng: "+st["message"])
    repo,y,n=configure()
    from ultralytics import YOLO
    from cvparse.postprocess import reading_order
    with LOCK:
        key=(str(y),y.stat().st_mtime_ns)
        if _MODEL_KEY!=key:_MODEL=YOLO(str(y));_MODEL_KEY=key
        result=_MODEL.predict(str(image_path),conf=conf,iou=.5,imgsz=1024,device=os.getenv("RESUM_DEVICE","cpu"),agnostic_nms=True,verbose=False)[0]
        out=[]
        if result.boxes is None:return out
        for box,c,s in zip(result.boxes.xyxy.cpu().tolist(),result.boxes.cls.cpu().tolist(),result.boxes.conf.cpu().tolist()):
            b=[max(0,min(float(w if i%2==0 else h),float(v))) for i,v in enumerate(box)]
            if b[2]<=b[0] or b[3]<=b[1]:continue
            label=str(result.names[int(c)]).upper()
            out.append({"label":label,"bbox":b,"score":float(s),"source":"resum_yolo","model":y.name})
        order=reading_order([r["bbox"] for r in out],w,h,strategy="x_first") if out else []
        return [out[i] for i in order]

def ner(text,section):
    if not text.strip():return []
    st=status()
    if not st["ner_available"]:raise RuntimeError("PhoBERT-CRF chưa sẵn sàng: "+st["message"])
    repo,y,n=configure()
    from ner.predict import CACHE
    with LOCK:
        # Torch device accepts cpu / cuda:0 (YOLO also accepts these).
        dev=os.getenv("RESUM_DEVICE","cpu");dev="cuda:"+dev if dev.isdigit() else dev
        pred=CACHE.get(n,device=dev)
        spans=pred.predict(text,[(0,len(text),section)])
        return [{"start":a,"end":b,"type":t,"text":text[a:b],"source":"resum_ner","model":n.name}
                for a,b,t in spans if isinstance(a,int) and isinstance(b,int) and 0<=a<b<=len(text)]
