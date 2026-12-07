const https=require("https");
const T=process.env.GITHUB_TOKEN;
function req(method,path,body){return new Promise(r=>{
 const data=body?JSON.stringify(body):null;
 const q=https.request({host:"api.github.com",path,method,headers:{
   "authorization":"Bearer "+T,"user-agent":"p","accept":"application/vnd.github+json",
   ...(data?{"content-type":"application/json","content-length":Buffer.byteLength(data)}:{})}},x=>{
   let d="";x.on("data",c=>d+=c);x.on("end",()=>r({s:x.statusCode,d}));});
 q.on("error",e=>r({s:0,d:e.code}));if(data)q.write(data);q.end();});}
(async()=>{
 const blob=await req("POST","/repos/LXQ-ENG/-/git/blobs",{content:"hello",encoding:"utf-8"});
 console.log("blob:",blob.s,blob.d.slice(0,100));
 const sha=JSON.parse(blob.d).sha;
 const tree=await req("POST","/repos/LXQ-ENG/-/git/trees",{tree:[{path:"t.txt",mode:"100644",type:"blob",sha}]});
 console.log("tree:",tree.s,tree.d.slice(0,200));
})();
