// The phone asks the Mac for news. When the Mac does not answer, it says so, and never shows an old "closed".
const keep=(k,v)=>{try{if(v===undefined)return localStorage.getItem(k);localStorage.setItem(k,v)}catch{}};
let lang=keep("lang")||"zh",good=0,words={},shown="",asking=false;quiet=keep("quiet")=="1";
const fit=()=>document.documentElement.style.setProperty("--fit",innerWidth<760?innerWidth/392:1);addEventListener("resize",fit);fit();
const ask=async(what,ms=9000)=>{const c=new AbortController(),t=setTimeout(()=>c.abort(),ms);try{const r=await fetch(what,{signal:c.signal,cache:"no-store"});if(!r.ok)throw 0;return what.startsWith("photo")?await r.blob():await r.json()}finally{clearTimeout(t)}};
const extra=()=>({other:false,note:"",good:false,busy:false,turning:false,lid:false,lidsay:"",login:false,sound:!quiet,langs:[lang,lang],settings:{alert_after_minutes:3,night_from:"",night_to:"",bedtime:""}});
const LOST={zh:["连不到家里的 Mac","现在不知道大门有没有关。请看 Telegram，或检查手机的 Tailscale。"],en:["Cannot reach the Mac","The gate is not known right now. Look in Telegram, or check Tailscale on this phone."]};
function lost(){render({kind:"offline",head:LOST[lang][0],detail:LOST[lang][1],taken:"",openings:[],spans:[],hour:0,...extra()});$("#photo img").hidden=true;$("#photo em").hidden=false;shown=""}
async function news(){if(asking||document.hidden)return;asking=true;try{
 if(!words[lang]){words[lang]=await ask("words?lang="+lang);const open=!$("#set").hidden;setup(words[lang],lang=="zh");page(open)}
 const s=await ask("state?lang="+lang);good=Date.now();render({...s,...extra()});
 if(s.taken&&s.taken!=shown){const b=await ask("photo.jpg",15000),old=$("#photo img").src;photo(URL.createObjectURL(b));if(old.startsWith("blob:"))URL.revokeObjectURL(old);shown=s.taken}
}catch{if(Date.now()-good>15000)lost()}finally{asking=false}}
const doing={gear:0,language:v=>{lang=v.lang;keep("lang",lang);news()},sound:v=>keep("quiet",v.on?"0":"1")};
send=(what,more)=>doing[what]?.(more);
function fresh(){$("#wait")?.remove();render({kind:"starting",head:"…",detail:"",taken:"",openings:[],spans:[],hour:0,...extra()});$("#photo img").hidden=true;$("#photo em").hidden=false;shown="";good=Date.now()-9000}
fresh();news();setInterval(news,3000);
document.addEventListener("visibilitychange",()=>{if(!document.hidden){if(Date.now()-good>15000)fresh();news()}});
