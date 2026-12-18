import io,json,zipfile,copy,unittest
from test_studio import client,pdf_bytes
class HierarchyTest(unittest.TestCase):
    def setup_doc(self):
        return client.post("/api/upload",files={"file":("demo.pdf",pdf_bytes(),"application/pdf")}).json()
    def test_import_hierarchy_and_export(self):
        d=self.setup_doc()
        t="Python Docker"
        ent={"type":"SKILL","start":0,"end":6,"text":"Python"}
        raw={"pages":[{"page_index":0,"width":300,"height":400,"unit":"pt","regions":[{"id":"exp","label":"EXPERIENCE","bbox":[5,5,200,150],"text":t,"entities":[ent]}],"items":[{"id":"exp1","parent_id":"exp","label":"EXPERIENCE_ITEM","bbox":[10,10,190,100],"text":t,"entities":[ent]}]}]}
        uri=f"/api/docs/{d['id']}"
        resp=client.post(uri+"/import-preview",json={"data":raw});self.assertEqual(resp.status_code,200,resp.text)
        d.update(resp.json());p=d["pages"][0]; self.assertEqual(p["regions"][0]["text"],"");self.assertEqual(p["regions"][0]["reference_text"],t);self.assertEqual(p["regions"][1]["bbox"],[20,20,380,200])
        for r in p["regions"]:r["verified"]=True
        p["reviewed"]=True
        s=client.put(uri,json=d);self.assertEqual(s.status_code,200,s.text)
        ex=client.get(f"/api/export?doc_id={d['id']}");self.assertEqual(ex.status_code,200)
        with zipfile.ZipFile(io.BytesIO(ex.content)) as z:
            task=json.loads(z.read("ner/tasks.json"))[0]
            self.assertEqual(task["data"]["text"],t)
            self.assertEqual(len(task["data"]["item_spans"]),1)
            self.assertEqual(task["data"]["item_spans"][0]["item_id"],"exp1")
            graph=json.loads(z.read("reading_order/pages.json"))[0]
            self.assertEqual(graph["nodes"][1]["parent_id"],"exp")
            for prefix in ("layout/labels/","layout_fine/labels/","layout_items/labels/"):
                path=next(x for x in z.namelist() if x.startswith(prefix));self.assertEqual(len(z.read(path).splitlines()),1)
    def test_invalid_parent_and_offsets_and_hash(self):
        d=self.setup_doc();p=d["pages"][0]
        parent={"id":"p","label":"EXPERIENCE","bbox":[0,0,200,200],"text":"","entities":[]}
        child={"id":"c","label":"EXPERIENCE_ITEM","parent_id":"p","bbox":[1,1,100,100],"text":"abc","entities":[]}
        p["regions"]=[parent,child]
        uri=f"/api/docs/{d['id']}"
        for changes in ({"parent_id":"bad"},{"bbox":[1,1,300,100]},{"parent_id":"c"},{"entities":[{"type":"ORG","start":0,"end":3,"text":"bad"}]}):
            x=copy.deepcopy(d);x["pages"][0]["regions"][1].update(changes)
            self.assertEqual(client.put(uri,json=x).status_code,400)
        x=copy.deepcopy(d);x["pages"][0]["regions"][0]["text"]="Duplicate"
        self.assertEqual(client.put(uri,json=x).status_code,400)
        self.assertEqual(client.post(uri+"/import-preview",json={"data":{"sha256":"bad","pages":[{"width":300,"height":400,"regions":[]}]}}).status_code,400)
    def test_custom_schema(self):
        d=self.setup_doc();sc=d["label_schema"];sc["sections"].append("PORTFOLIO");sc["legacy_map"]["PORTFOLIO"]="OTHER";sc["entities"].append("TOOL")
        d["pages"][0]["regions"]=[{"id":"r","label":"PORTFOLIO","bbox":[0,0,150,150],"text":"Figma","entities":[{"type":"TOOL","start":0,"end":5,"text":"Figma"}],"verified":True}]
        d["pages"][0]["reviewed"]=True
        uri=f"/api/docs/{d['id']}"
        res=client.put(uri,json=d);self.assertEqual(res.status_code,200,res.text)
        self.assertEqual(client.get(uri).json()["label_schema"],sc)
        ex=client.get(f"/api/export?doc_id={d['id']}")
        with zipfile.ZipFile(io.BytesIO(ex.content)) as z:
            self.assertIn("PORTFOLIO",z.read("layout_fine/classes.txt").decode())
            self.assertIn("TOOL",json.loads(z.read("ner/classes.json")))
        d=res.json();d["label_schema"]["entities"].remove("TOOL")
        self.assertEqual(client.put(uri,json=d).status_code,400)
