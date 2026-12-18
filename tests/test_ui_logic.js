'use strict';
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const code=fs.readFileSync(path.join(__dirname,'../static/app.js'),'utf8');
const els={};const document={getElementById(id){return els[id]??={addEventListener(){},textContent:'',className:''}}};
const ctx=vm.createContext({document,structuredClone,console,assert});
vm.runInContext(code.slice(0,code.indexOf("$('selectMode').onclick=")),ctx);
vm.runInContext(`
cfg={label_schema:{sections:['EXPERIENCE','OTHER'],items:['EXPERIENCE_ITEM'],entities:['ORG','SKILL']}};
doc={label_schema:cfg.label_schema,pages:[{regions:[
{id:'p',label:'EXPERIENCE',bbox:[0,0,100,100],text:'',entities:[]},
{id:'b',parent_id:'p',label:'EXPERIENCE_ITEM',bbox:[1,30,90,80],text:'Figma',entities:[]},
{id:'r',label:'OTHER',bbox:[100,100,200,200],text:'',entities:[]},
{id:'a',parent_id:'p',label:'EXPERIENCE_ITEM',bbox:[0,0,90,30],text:'Python',entities:[]}
]}]};
assert.strictEqual(tree().map(x=>x.id).join(','),'p,b,a,r');
assert.strictEqual(orderOf(page().regions[3]),'1.2');
checkRelations(page());
page().regions[3].bbox=[0,0,120,30]; assert.throws(()=>checkRelations(page()));
let ent=[{type:'SKILL',start:0,end:6,text:'Python'},{type:'SKILL',start:7,end:13,text:'Docker'}];
let out=remap('Python Docker','Python new Docker',ent);
assert.strictEqual(out.length,2);assert.strictEqual(out[1].start,11);
out=remap('Python Docker','Pyth0n Docker',ent);assert.strictEqual(out.length,1);assert.strictEqual(out[0].text,'Docker');
out=remap('😀 Python','😀 new Python',[{start:2,end:8,text:'Python',type:'SKILL'}]);assert.strictEqual(out[0].start,6);
console.log('JS hierarchy and span remap passed');
`,ctx);
