import os,sys,tempfile,unittest,io,json,zipfile
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import shutil
import fitz
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
_tmp=tempfile.TemporaryDirectory()
os.environ["RESUM_STUDIO_DATA"]=_tmp.name
import server
from fastapi.testclient import TestClient
client=TestClient(server.app,base_url="http://127.0.0.1")
def pdf_bytes():
    d=fitz.open(); p=d.new_page(width=300,height=400);p.insert_text((25,40),"Python, Docker");b=d.tobytes();d.close();return b
class StudioTest(unittest.TestCase):
    def test_pdf_ocr_review_export(self):
        d=client.post("/api/upload",files={"file":("demo.pdf",pdf_bytes(),"application/pdf")}).json()
        p=d["pages"][0]; self.assertEqual((p["width"],p["height"]),(600,800))
        r=client.post(f"/api/docs/{d['id']}/ocr",json={"page":0,"bbox":[1,1,400,150],"engine":"auto"});self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()["text"],"Python, Docker")
        p["regions"]=[{"id":"r1","label":"SKILLS","bbox":[1,1,400,150],"text":"Python, Docker","entities":[{"start":0,"end":6,"type":"SKILL","text":"Python"},{"start":8,"end":14,"type":"SKILL","text":"Docker"}],"verified":True,"ocr_history":[r.json()]}];p["reviewed"]=True
        saved=client.put(f"/api/docs/{d['id']}",json=d);self.assertEqual(saved.status_code,200,saved.text)
        ex=client.get(f"/api/export?doc_id={d['id']}");self.assertEqual(ex.status_code,200,ex.text if ex.status_code!=200 else "")
        with zipfile.ZipFile(io.BytesIO(ex.content)) as z:
            tasks=json.loads(z.read("ner/tasks.json"));self.assertEqual(tasks[0]["data"]["text"],"Python, Docker")
            self.assertEqual(tasks[0]["annotations"][0]["result"][1]["value"]["text"],"Python")
            labels=[x for x in z.namelist() if x.startswith("layout/labels/")];self.assertEqual(len(labels),1);self.assertTrue(z.read(labels[0]).decode().startswith("5 "))
    def test_image_and_unreviewed(self):
        im=Image.new("RGB",(600,300),"white");buf=io.BytesIO();im.save(buf,format="PNG")
        d=client.post("/api/upload",files={"file":("image.png",buf.getvalue(),"image/png")}).json()
        self.assertEqual(d["pages"][0]["width"],600)
        self.assertEqual(client.get(f"/api/export?doc_id={d['id']}").status_code,400)
        p=d["pages"][0];p["regions"]=[{"id":"x","label":"SKILLS","bbox":[0,0,10,10],"text":"Python","entities":[{"start":0,"end":6,"type":"SKILL","text":"WRONG"}],"verified":True}]
        self.assertEqual(client.put(f"/api/docs/{d['id']}",json=d).status_code,400)
    @unittest.skipUnless(shutil.which("tesseract"),"Tesseract not installed")
    def test_tesseract_image(self):
        im=Image.new("RGB",(800,220),"white")
        try: font=ImageFont.truetype("DejaVuSans.ttf",50)
        except OSError: font=ImageFont.load_default(size=50)
        ImageDraw.Draw(im).text((40,50),"Python Docker",fill="black",font=font)
        buf=io.BytesIO();im.save(buf,format="PNG")
        d=client.post("/api/upload",files={"file":("ocr.png",buf.getvalue(),"image/png")}).json()
        res=client.post(f"/api/docs/{d['id']}/ocr",json={"page":0,"bbox":[0,0,800,220],"engine":"ocr","lang":"eng"})
        self.assertEqual(res.status_code,200,res.text)
        self.assertIn("Python",res.json()["text"])
    def test_host(self):
        self.assertEqual(client.get("/api/docs",headers={"host":"evil.site"}).status_code,403)
if __name__=="__main__": unittest.main()
