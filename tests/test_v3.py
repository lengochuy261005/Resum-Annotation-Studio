import io,json,unittest,zipfile
from unittest.mock import patch
import fitz
from PIL import Image,ImageDraw
from test_studio import client,pdf_bytes
import server,textread

class V3Test(unittest.TestCase):
    def upload(self,name="review_test.pdf",data=None):
        return client.post("/api/upload",files={"file":(name,pdf_bytes() if data is None else data,"application/octet-stream")}).json()
    def test_geometric_order_and_cleanup(self):
        lines=[{"text":"2023","bbox":[200,19,250,30],"group":"b"},{"text":"Company","bbox":[10,18,90,30],"group":"a"},{"text":"Role","bbox":[10,40,70,52],"group":"c"},{"text":"Đà\u200b Nẵng","bbox":[200,39,250,51],"group":"d"}]
        data=textread.normalize_lines(lines)
        self.assertEqual(data["text"],"Company 2023\nRole Đà Nẵng")
        self.assertTrue(data["text_raw"].startswith("2023"))
        self.assertEqual(data["tight_bbox"],[10,18,250,52])
        wrap=[{"text":"Thiết kế các sản phẩm may mặc rất dài","bbox":[20,0,210,12],"group":"x"},{"text":"theo từng mùa","bbox":[20,14,100,26],"group":"x"}]
        self.assertEqual(textread.normalize_lines(wrap)["text"],"Thiết kế các sản phẩm may mặc rất dài theo từng mùa")
        self.assertIn("\n",textread.normalize_lines(wrap,False)["text"])
    def test_pdf_order_and_snap(self):
        d=fitz.open();p=d.new_page(width=300,height=400)
        p.insert_text((180,40),"2024");p.insert_text((20,40),"ABC");p.insert_text((20,70),"Developer")
        cv=self.upload(data=d.tobytes());path=f"/api/docs/{cv['id']}"
        payload={"page":0,"bbox":[0,0,600,220],"engine":"pdf"}
        res=client.post(path+"/ocr",json=payload);self.assertEqual(res.status_code,200,res.text);self.assertEqual(res.json()["text"],"ABC 2024\nDeveloper")
        snap=client.post(path+"/snap",json=payload);self.assertEqual(snap.status_code,200,snap.text);self.assertLess(snap.json()["bbox"][2],600)
        self.assertEqual(client.get(path).json()["pages"][0]["regions"],[])
    def test_models_absent_and_suggestions(self):
        d=self.upload();path=f"/api/docs/{d['id']}"
        with patch("server.model_bridge.status",return_value={"yolo_available":False,"ner_available":False,"message":"missing"}):
            self.assertEqual(client.post(path+"/suggest",json={"page":0}).status_code,503)
        with patch("server.model_bridge.status",return_value={"yolo_available":True,"ner_available":True}),patch("server.model_bridge.layout",return_value=[{"label":"SKILLS","bbox":[0,0,500,200],"score":.8}]),patch("server.model_bridge.ner",return_value=[{"start":0,"end":6,"type":"SKILL","text":"Python","source":"resum_ner"}]):
            res=client.post(path+"/suggest",json={"page":0,"engine":"pdf"})
            self.assertEqual(res.status_code,200,res.text)
            self.assertEqual(res.json()["added"],1);self.assertFalse(res.json()["regions"][0]["verified"])
        self.assertEqual(client.get(path).json()["pages"][0]["regions"],[])
    def test_filter_pagination_training_ready(self):
        docs=[self.upload(f"V3-filter-{i}.pdf") for i in (1,2,10)]
        res=client.get("/api/docs",params={"q":"V3-filter-","limit":2,"status":"not_started"}).json()
        self.assertEqual(res["total"],3);self.assertEqual([d["name"] for d in res["items"]],["V3-filter-1.pdf","V3-filter-2.pdf"])
        self.assertEqual(client.get("/api/next-pending",params={"q":"V3-filter-","after":docs[0]["id"]}).json()["item"]["id"],docs[1]["id"])
        d=docs[0];d["pages"][0]["reviewed"]=True;self.assertEqual(client.put(f"/api/docs/{d['id']}",json=d).status_code,200)
        res=client.get("/api/docs",params={"q":"V3-filter-","status":"reviewed"}).json();self.assertEqual(res["total"],1)
        self.assertIn(d["id"],[x["id"] for x in client.get("/api/training-ready").json()["documents"]])
