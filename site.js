var ZM=(function(){
var TG="https://t.me/Zmaxglobal";
var NAV=[["home","index.html","🏠","صفحه اصلی"],["chart","chart.html","📈","چارت آنلاین"],["gold","gold.html","🥇","سیگنال طلا"],["us30","us30.html","🏛️","سیگنال داوجونز"],["nas100","nas100.html","💻","سیگنال نزدک"],["brent","brent.html","🛢️","سیگنال نفت برنت"]];
var INST={
 gold:{name:"طلا",en:"XAU/USD",tv:"OANDA:XAUUSD",sig:"signal.json",log:"liq_log.csv",asig:"a2_gold_signal.json",alog:"a2_gold_log.csv"},
 us30:{name:"داوجونز",en:"US30",tv:"TVC:DJI",sig:"",log:"",asig:"a2_us30_signal.json",alog:"a2_us30_log.csv"},
 nas100:{name:"نزدک",en:"NAS100",tv:"NASDAQ:NDX",sig:"",log:"",asig:"a2_nas100_signal.json",alog:"a2_nas100_log.csv"},
 brent:{name:"نفت برنت",en:"BRENT",tv:"OANDA:BCOUSD",sig:"",log:"",asig:"",alog:"",gann:true,gs:"gann_status.json",tr:"gann_trades.csv"}
};
var GANN_LIVE_FROM="2026-12-26T00:00:00+00:00";   /* only trades from this moment on are counted on the site (earlier ones were shadow-mode tests) */
var PLANE='<svg viewBox="0 0 24 24" width="22" height="22" fill="#fff"><path d="M9.78,18.65L10.06,14.42L17.74,7.5C18.08,7.19 17.67,7.04 17.22,7.31L7.74,13.3L3.64,12C2.76,11.75 2.75,11.14 3.84,10.7L19.81,4.54C20.54,4.21 21.24,4.72 20.96,5.84L18.24,18.65C18.05,19.56 17.5,19.78 16.74,19.36L12.6,16.3L10.61,18.23C10.38,18.46 10.19,18.65 9.78,18.65Z"/></svg>';
var lastBot=null;

function el(i){return document.getElementById(i)}
function num(x){return (x===null||x===undefined||isNaN(x))?"-":Number(x).toFixed(2)}
function fn(n){return Number(n).toLocaleString("fa-IR")}
function fa(t){return new Date(t).toLocaleString("fa-IR",{timeZone:"Asia/Tehran",hour12:false})}
function parseCSV(t){
  var L=t.trim().split("\n"); if(L.length<2)return [];
  var H=L[0].split(","),out=[];
  for(var i=1;i<L.length;i++){var c=L[i].split(","),o={};for(var j=0;j<H.length;j++)o[H[j]]=c[j];out.push(o)}
  return out;
}
function getJSON(u){return fetch(u+"?t="+Date.now()).then(function(r){if(!r.ok)throw 0;return r.json()})}
function getCSV(u){return fetch(u+"?t="+Date.now()).then(function(r){if(!r.ok)throw 0;return r.text()}).then(parseCSV)}
/* setup A rows have the same columns as the liquidity log, so one weekly chart can show both */
function normA(rows){
  return rows.filter(function(r){return r.created_utc}).map(function(r){
    return {created_utc:r.created_utc,side:r.side,status:r.status,tp_hit:r.tp_hit,entry_time_utc:r.entry_time_utc,close_time_utc:r.close_time_utc,order:r.order,sl:r.sl,tp1:r.tp1,src:"A"};
  });
}
function normGann(rows){
  var by={},ord=[];
  rows.forEach(function(r){
    var k=r.trade; if(!k)return;
    if(!by[k]){by[k]={created_utc:r.time_utc,side:r.side,status:"",tp_hit:0,entry_time_utc:"",src:"G",state:""};ord.push(k)}
    var t=by[k], h=parseInt(r.tp_hit||"0",10);
    if(r.event==="ENTRY")t.entry_time_utc=r.time_utc;
    if(h>t.tp_hit)t.tp_hit=h;
    t.state=r.state;
  });
  var from=Date.parse(GANN_LIVE_FROM);
  return ord.map(function(k){
    var t=by[k], st=t.state;
    t.status=st==="STOP_LOSS"?"SL":(st==="CANCELLED"||st==="INVALIDATED")?"CANCELLED":(st==="ACTIVE"||st==="WAITING_FOR_ENTRY"||/^TP[123]_HIT$/.test(st))?"OPEN":"CLOSED";
    return t;
  }).filter(function(t){return Date.parse(t.created_utc)>=from});
}
function getAll(I){
  function g(f){return f?getCSV(f).catch(function(){return []}):Promise.resolve([])}
  if(I.gann)return g(I.tr).then(function(r){return {liq:normGann(r),a:[],label:"استراتژی گن (دو بادبزن)"}});
  return Promise.all([g(I.log),g(I.alog)]).then(function(x){return {liq:x[0],a:normA(x[1])}});
}
function lastOf(rows){var best=null,bt=-1;rows.forEach(function(r){var t=Date.parse(r.created_utc);if(!isNaN(t)&&t>=bt){bt=t;best=r}});return best}
function lastLabel(r){if(r.src==="G")return (r.side==="SELL"?"فروش":"خرید")+" (گن)";if(r.src==="A")return (r.side==="SELL"?"فروش":"خرید")+" (الگوی A)";return r.side==="SELL"?"Sell Limit":"Buy Limit"}

function tv(box,name,cfg){
  var w=document.createElement("div"); w.className="tradingview-widget-container"; w.style.cssText="height:100%;width:100%";
  var inner=document.createElement("div"); inner.className="tradingview-widget-container__widget"; inner.style.cssText="height:100%;width:100%";
  w.appendChild(inner);
  var s=document.createElement("script"); s.type="text/javascript"; s.async=true;
  s.src="https://s3.tradingview.com/external-embedding/embed-widget-"+name+".js"; s.innerHTML=JSON.stringify(cfg);
  w.appendChild(s); box.appendChild(w);
}
function quote(id,symbol){tv(el(id),"single-quote",{"symbol":symbol,"width":"100%","colorTheme":"dark","isTransparent":true,"locale":"fa"})}
function bigChart(id,symbol){tv(el(id),"advanced-chart",{"autosize":true,"symbol":symbol,"interval":"5","timezone":"Asia/Tehran","theme":"dark","backgroundColor":"#111a2e","style":"1","locale":"fa","allow_symbol_change":false,"hide_side_toolbar":false,"enable_publishing":false,"withdateranges":true,"details":false,"hide_top_toolbar":false,"support_host":"https://www.tradingview.com"})}

/* ---------- weekly statistics (weeks start on Saturday, Tehran time) ---------- */
function weekKey(iso){
  var d=new Date(new Date(iso).getTime()+12600000), back=(d.getUTCDay()+1)%7;
  return Date.UTC(d.getUTCFullYear(),d.getUTCMonth(),d.getUTCDate()-back);
}
function lab(k){return new Date(k).toLocaleDateString("fa-IR",{timeZone:"UTC",month:"numeric",day:"numeric"})}
function aggregate(rows,W){
  W=W||8; var WK=604800000, cur=weekKey(new Date().toISOString()), data=[], idx={};
  for(var i=W-1;i>=0;i--){idx[cur-i*WK]=data.length;data.push({k:cur-i*WK,tp:0,sl:0,ot:0})}
  rows.forEach(function(r){
    var k=weekKey(r.created_utc); if(!(k in idx))return; var d=data[idx[k]];
    if(r.entry_time_utc&&parseInt(r.tp_hit||"0",10)>=1)d.tp++; else if(r.status==="SL")d.sl++; else d.ot++;
  });
  return data;
}
function weeklySVG(rows,W){
  var data=aggregate(rows,W), n=data.length, max=1, h="";
  data.forEach(function(d){max=Math.max(max,d.tp+d.sl+d.ot)});
  var X0=30,X1=312,Y0=16,Y1=150,bw=(X1-X0)/n;
  [0,0.5,1].forEach(function(f){var y=Y1-(Y1-Y0)*f;
    h+='<line x1="'+X0+'" x2="'+X1+'" y1="'+y+'" y2="'+y+'" stroke="#24314f"/><text x="'+(X0-4)+'" y="'+(y+3)+'" font-size="9" fill="#8f9bb3" text-anchor="end">'+fn(Math.round(max*f))+'</text>'});
  data.forEach(function(d,i){
    var x=X0+i*bw+bw*0.2,w=bw*0.6,y=Y1;
    [[d.tp,"#2fbf71"],[d.sl,"#f0545c"],[d.ot,"#56627d"]].forEach(function(p){
      if(!p[0])return; var hh=(Y1-Y0)*p[0]/max; y-=hh;
      h+='<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+hh+'" rx="3" fill="'+p[1]+'"/>'});
    var tot=d.tp+d.sl+d.ot;
    if(tot)h+='<text x="'+(x+w/2)+'" y="'+(y-3)+'" font-size="9" fill="#e8ecf5" text-anchor="middle">'+fn(tot)+'</text>';
    h+='<text x="'+(x+w/2)+'" y="'+(Y1+13)+'" font-size="8.5" fill="#8f9bb3" text-anchor="middle">'+lab(d.k)+'</text>';
  });
  return '<svg viewBox="0 0 320 168" width="100%" role="img" aria-label="آمار هفتگی">'+h+'</svg>';
}
function summary(rows){
  var filled=rows.filter(function(r){return r.entry_time_utc}).length;
  function reach(k){return rows.filter(function(r){return r.entry_time_utc&&parseInt(r.tp_hit||"0",10)>=k}).length}
  return {n:rows.length,filled:filled,tp1:reach(1),tp2:reach(2),tp3:reach(3),tp4:reach(4),
    sl:rows.filter(function(r){return r.status==="SL"}).length,canc:rows.filter(function(r){return r.status==="CANCELLED"}).length};
}
function goldPrice(){
  function setPrice(p,status,cls,src){
    el("liveP").textContent=Number(p).toFixed(2); el("liveS").textContent=status; el("liveS").className=cls;
    el("liveT").textContent="آخرین به‌روزرسانی: "+fa(new Date()); el("liveSrc").textContent="منبع قیمت: "+src;
  }
  function live(){
    fetch("https://api.gold-api.com/price/XAU").then(function(r){return r.json()}).then(function(d){
      var p=Number(d.price); if(!(p>0))throw 0;
      setPrice(p,"● متصل · قیمت به‌روز","ok","Gold-API.com (قیمت اسپات طلا، دلار آمریکا)");
    }).catch(function(){
      if(lastBot&&lastBot.price){setPrice(lastBot.price,"● اتصال مستقیم برقرار نشد · قیمت آخرین کندل ۵ دقیقه‌ای","bad","Twelve Data (از طریق ربات، با چند دقیقه تأخیر)")}
      else{el("liveS").textContent="خطا در دریافت قیمت (اگر بدون فیلترشکن هستید، با فیلترشکن امتحان کنید)";el("liveS").className="bad"}
    });
  }
  live(); setInterval(live,10000);
}


var KEYS=["gold","us30","nas100","brent"];
var LEGEND='<div class="lg"><span><i class="g"></i>رسیده به TP1 یا بیشتر</span><span><i class="r"></i>SL</span><span><i class="x"></i>سایر</span></div>';
var SHORT={home:"خانه",chart:"چارت",gold:"طلا",us30:"داوجونز",nas100:"نزدک",brent:"برنت"};
function ico(p){return '<svg viewBox="0 0 24 24" aria-hidden="true">'+p+'</svg>'}
var ICONS={
 chart:ico('<path d="M4 4v16h16M8 14l3-4 3 3 5-6"/>'),
 home:ico('<path d="M4 11l8-7 8 7v9h-5v-6H9v6H4z"/>'),
 gold:ico('<path d="M8 6h8l2 6H6zM3 14h7l2 5H1zM14 14h7l2 5H12z"/>'),
 us30:ico('<path d="M3 9l9-5 9 5M5 11v7M10 11v7M14 11v7M19 11v7M3 20h18"/>'),
 nas100:ico('<path d="M5 5h14v10H5zM2 19h20"/>'),
 brent:ico('<path d="M12 3s7 8 7 12a7 7 0 01-14 0c0-4 7-12 7-12z"/>')
};
var RISK='<b>هشدار ریسک:</b> سیگنال‌ها آزمایشی هستند، توصیه‌ی مالی نیستند و معامله در این بازارها ریسک از دست رفتن سرمایه دارد. عملکرد گذشته تضمینی برای آینده نیست.';

/* بازارها: جمعه ۲۱:۰۰ تا یکشنبه ۲۲:۰۰ به وقت UTC تعطیل در نظر گرفته می‌شوند (تعطیلی‌های رسمی حساب نشده) */
function weekend(now){
  var d=now||new Date(), w=d.getUTCDay(), h=d.getUTCHours();
  return w===6||(w===5&&h>=21)||(w===0&&h<22);
}

/* ---------- data ---------- */
function rowsOf(k){
  return getAll(INST[k]).then(function(x){
    return x.liq.concat(x.a).map(function(r){var o={};for(var p in r)o[p]=r[p];o.mkt=k;return o});
  });
}
function signalsOf(k){
  var I=INST[k];
  function g(f){return f?getJSON(f).catch(function(){return null}):Promise.resolve(null)}
  return Promise.all([g(I.sig),g(I.asig),g(I.gs)]).then(function(x){
    var d=x[0],a=x[1],gn=x[2],list=[],src=gn||d||a;
    if(gn){
      list=(gn.open_trades||[]).map(function(t){return {side:t.side,kind:"gann",order:t.entry,sl:t.sl_now,tps:t.tps,tp_hit:t.tp_hit,status:t.state==="WAITING_FOR_ENTRY"?"PENDING":"ACTIVE"}});
    }else{
      list=((d&&d.signals)||[]).concat((a&&a.signals)||[]);
    }
    list=list.map(function(s){var o={};for(var p in s)o[p]=s[p];o.mkt=k;return o});
    return {key:k,d:d,list:list,src:src,gann:gn,closed:weekend()||!!(src&&src.market_open===false)};
  });
}

/* ---------- performance: whole position closed at TP1, no spread ---------- */
function resultR(r){
  if(!r.entry_time_utc)return null;
  if(parseInt(r.tp_hit||"0",10)>=1){
    var risk=Math.abs(r.order-r.sl), gain=Math.abs(r.tp1-r.order);
    return risk>0&&gain>0?gain/risk:null;
  }
  return r.status==="SL"?-1:null;
}
function perf(rows){
  var list=rows.map(function(r){return {r:resultR(r),t:Date.parse(r.close_time_utc||r.created_utc)}})
    .filter(function(x){return x.r!==null}).sort(function(a,b){return a.t-b.t});
  var net=0,peak=0,dd=0,w=0;
  list.forEach(function(x){net+=x.r;if(x.r>0)w++;peak=Math.max(peak,net);dd=Math.max(dd,peak-net)});
  return {signals:rows.length,n:list.length,win:list.length?100*w/list.length:null,net:net,dd:dd};
}
function r1(x){return Number(x).toLocaleString("fa-IR",{maximumFractionDigits:1})}
function perfHTML(rows){
  var p=perf(rows);
  if(rows.some(function(r){return r.src==="G"}))rows=rows.filter(function(r){return r.src!=="G"}),p=perf(rows);
  function box(label,val,cls){return '<div>'+label+'<b class="'+(cls||"")+'">'+val+'</b></div>'}
  return '<div class="st">'
    +box("کل سیگنال‌ها",fn(p.signals))
    +box("معاملات دارای نتیجه",fn(p.n))
    +box("درصد برد",p.win===null?"-":r1(p.win)+"٪")
    +box("خالص",p.n?'<bdi dir="ltr">'+(p.net>0?"+":"")+r1(p.net)+' R</bdi>':"-",p.net>0?"b":p.net<0?"s":"")
    +box("بیشترین افت",p.n?'<bdi dir="ltr">'+r1(p.dd)+' R</bdi>':"-")
    +'</div><p class="n">R یعنی مقدار ریسک هر معامله (فاصله‌ی ورود تا حد ضرر). فرض محاسبه: کل حجم در TP1 بسته می‌شود؛ اسپرد و کارمزد حساب نشده. سیگنال‌های لغوشده، باز و منقضیِ بدون هدف در درصد برد و خالص نیستند.'
    +(p.n&&p.n<100?' <b>تعداد معاملات هنوز برای قضاوت کافی نیست.</b>':'')+'</p>';
}

/* ---------- signal cards ---------- */
function badge(s,closed){
  if(closed)return ["mute","بازار تعطیل"];
  if(s.tp_hit>0)return ["hit","هدف "+fn(s.tp_hit)+" خورد"];
  return s.status==="ACTIVE"?["live","فعال"]:["wait","در انتظار"];
}
function sym(k){return k==="us30"?"FOREXCOM:DJI":k==="nas100"?"FOREXCOM:NSXUSD":INST[k].tv}
function card(s,closed){
  var sell=s.side==="SELL", mk=s.kind==="market"||s.kind==="gann", b=badge(s,closed);
  var type=mk?(sell?"فروش":"خرید")+" · "+(s.kind==="gann"?"گن":"الگوی A"):(sell?"Sell Limit":"Buy Limit");
  var h='<article class="sg '+(sell?"sell":"buy")+'"><header><div><b>'+INST[s.mkt].name+'</b><span class="side">'+type+'</span></div><span class="bd '+b[0]+'">'+b[1]+'</span></header>';
  h+='<div class="row"><span>'+(mk?"ورود":"قیمت اردر")+'</span><b>'+num(s.order)+'</b></div><div class="row"><span>حد ضرر</span><b class="s">'+num(s.sl)+'</b></div>';
  (s.tps||[]).forEach(function(t,k){h+='<div class="row"><span>TP'+(k+1)+(k<s.tp_hit?" ✓":"")+'</span><b class="b">'+num(t)+'</b></div>'});
  if(s.created)h+='<div class="n">'+fa(s.created)+'</div>';
  return h+'</article>';
}
function cards(res){
  var h=res.map(function(x){return x.list.map(function(s){return card(s,x.closed)}).join("")}).join("");
  if(h)return '<div class="grid">'+h+'</div>';
  var all=res.every(function(x){return x.closed});
  return '<div class="c empty">'+(all?"بازار تعطیل است؛ با باز شدن بازار، ربات دوباره بررسی می‌کند.":"الان سیگنال فعالی نیست. ربات بازار را زیر نظر دارد.")+'</div>';
}

/* ---------- history ---------- */
function outcome(r){
  var k=parseInt(r.tp_hit||"0",10);
  if(r.entry_time_utc&&k>0)return ["b","TP"+k];
  if(r.status==="SL")return ["s","SL"];
  if(r.status==="CANCELLED")return ["","لغو"];
  if(r.status==="EXPIRED")return ["","منقضی"];
  return ["","باز"];
}
function historyHTML(rows){
  if(!rows.length)return '<p class="n">هنوز سیگنالی ثبت نشده است.</p>';
  var list=rows.slice().sort(function(a,b){return Date.parse(b.created_utc)-Date.parse(a.created_utc)}).slice(0,20);
  return '<table><thead><tr><th>زمان</th><th>بازار</th><th>جهت</th><th>نتیجه</th></tr></thead><tbody>'
    +list.map(function(r){var o=outcome(r), d=new Date(r.created_utc).toLocaleString("fa-IR",{timeZone:"Asia/Tehran",month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit",hour12:false});
      return '<tr><td>'+d+'</td><td>'+INST[r.mkt].name+'</td><td>'+(r.side==="SELL"?"فروش":"خرید")+'</td><td class="'+o[0]+'">'+o[1]+'</td></tr>'}).join("")
    +'</tbody></table>';
}

/* ---------- shell ---------- */
function shell(active){
  var nav=NAV.map(function(n){return '<a href="'+n[1]+'" class="'+(n[0]===active?"on":"")+'"'+(n[0]===active?' aria-current="page"':'')+'>'+ICONS[n[0]]+'<span>'+SHORT[n[0]]+'</span></a>'}).join("");
  var top=NAV.map(function(n){return '<a href="'+n[1]+'" class="'+(n[0]===active?"on":"")+'">'+SHORT[n[0]]+'</a>'}).join("");
  el("root").innerHTML='<header class="hd"><a class="logo" href="index.html"><i></i>زیمکس <span dir="ltr">ZMAX</span></a><nav class="top">'+top+'</nav><a class="btn sm" href="'+TG+'" target="_blank" rel="noopener">کانال تلگرام</a></header>'
   +'<main id="app"></main><footer class="ft"><div class="cols"><div><b>بازارها</b>'+KEYS.map(function(k){return '<a href="'+k+'.html">'+INST[k].name+'</a>'}).join("")+'</div><div><b>ابزارها</b><a href="chart.html">چارت آنلاین</a><a href="'+TG+'" target="_blank" rel="noopener">تلگرام</a></div></div><div class="risk">'+RISK+'</div></footer><nav class="tabs">'+nav+'</nav>';
}

/* ---------- home ---------- */
function acc(t,b){return '<details class="c"><summary>'+t+'</summary>'+b+'</details>'}
function home(){
  var faq=[["آیا سود تضمین شده است؟","خیر. هیچ سیگنالی سود را تضمین نمی‌کند و ضرر هم بخشی از نتایج است."],
    ["سیگنال‌ها چطور ساخته می‌شوند؟","الگوی A بر پایه‌ی پولبک به میانگین متحرک ۵ دقیقه‌ای است، اردرهای نقدینگی طلا پیش از رسیدن قیمت منتشر می‌شوند و برنت با استراتژی گن بررسی می‌شود."],
    ["سیگنال‌ها را کجا ببینم؟","در صفحه‌ی هر بازار و در کانال تلگرام."],
    ["مدیر کانال کیست؟","علیرضا نیازی"]];
  var feats=[["سیگنال با جزئیات کامل","قیمت ورود، حد ضرر، هدف‌ها و وضعیت لحظه‌ای هر سیگنال روی یک کارت.","gold.html","دیدن سیگنال طلا"],
    ["چارت با ابزار رسم","چارت TradingView برای هر چهار بازار، با تایم‌فریم‌های مختلف و اندیکاتور.","chart.html","باز کردن چارت"],
    ["نتایج ثبت‌شده","آمار هفتگی و تاریخچه‌ی سیگنال‌ها، چه سود چه ضرر.","#perf-sec","دیدن عملکرد"]];
  el("app").innerHTML=
   '<section class="hero"><h1>چارت آنلاین و سیگنال <em>طلا، داوجونز، نزدک و برنت</em></h1><p>قیمت زنده، ابزار رسم و سیگنال با ورود، حد ضرر و هدف؛ همه در یک صفحه.</p><div class="cta"><a class="btn" href="chart.html">باز کردن چارت آنلاین</a><a class="btn ghost" href="#live">نمونه‌ی زنده</a></div></section>'
  +'<div class="frame" id="live"><div class="bar"><i></i><i></i><i></i><span dir="ltr">XAU/USD</span></div><div id="prev"></div></div>'
  +'<div class="stats"><div><b>۴</b>بازار</div><div><b>۵ دقیقه</b>تایم‌فریم الگوی A</div><div><b>تا ۴</b>هدف برای هر سیگنال</div></div>'
  +'<h2>قیمت بازارها</h2><div class="c mkt" id="mkt"></div>'
  +'<h2>شروع در سه قدم</h2><ol class="steps"><li><b>عضو کانال شو</b>هشدار سیگنال‌ها در تلگرام می‌رسد.</li><li><b>بازار را انتخاب کن</b>طلا، داوجونز، نزدک یا برنت.</li><li><b>ریسک را مدیریت کن</b>حد ضرر را همیشه ثبت کن.</li></ol>'
  +feats.map(function(f){return '<div class="c feat"><h3>'+f[0]+'</h3><p>'+f[1]+'</p><a href="'+f[2]+'">'+f[3]+' ←</a></div>'}).join("")
  +'<h2 id="perf-sec">عملکرد</h2><div class="c" id="perf"></div><div class="c"><h3>آمار هفتگی</h3><div id="week"></div></div>'
  +'<h2>سؤالات متداول</h2>'+faq.map(function(q){return '<details class="c"><summary>'+q[0]+'</summary><p>'+q[1]+'</p></details>'}).join("");
  tv(el("prev"),"advanced-chart",{"autosize":true,"symbol":"OANDA:XAUUSD","interval":"240","timezone":"Asia/Tehran","theme":"dark","style":"1","locale":"fa","hide_side_toolbar":true,"allow_symbol_change":false});
  tv(el("mkt"),"market-quotes",{"width":"100%","height":"100%","colorTheme":"dark","isTransparent":true,"locale":"fa","showSymbolLogo":true,
    "symbolsGroups":[{"name":"بازارها","symbols":KEYS.map(function(k){return {"name":sym(k),"displayName":INST[k].name}})}]});
  Promise.all(KEYS.map(rowsOf)).then(function(x){
    var r=[].concat.apply([],x);
    el("perf").innerHTML=perfHTML(r);
    el("week").innerHTML=r.length?'<div class="wk">'+weeklySVG(r)+'</div>'+LEGEND:'<p class="n">هنوز سیگنالی ثبت نشده است.</p>';
  });
}

/* ---------- full chart page ---------- */
function chartPage(){
  el("app").innerHTML='<div class="chips" id="chips">'+KEYS.map(function(k){return '<button type="button" data-k="'+k+'">'+SHORT[k]+'</button>'}).join("")+'</div><div class="full" id="full"></div>';
  function show(k){
    el("full").innerHTML=""; bigChart("full",sym(k));
    [].forEach.call(el("chips").children,function(c){c.className=c.getAttribute("data-k")===k?"on":""});
  }
  el("chips").onclick=function(e){var b=e.target.closest("button"); if(b)show(b.getAttribute("data-k"))};
  show("gold");
}

/* ---------- instrument page ---------- */
function instPage(key){
  var I=INST[key];
  el("app").innerHTML=
   '<h1 class="pt">'+I.name+' <span dir="ltr">'+I.en+'</span></h1>'
  +'<div class="w" id="err" style="display:none">آخرین اجرای ربات خطا داشت؛ اطلاعات ممکن است قدیمی باشد.</div>'
  +'<div class="w" id="closed" style="display:none">بازار بسته است یا داده‌ی تازه‌ای نرسیده؛ تا شروع دوباره‌ی بازار سیگنال جدیدی نمی‌آید.</div>'
  +(key==="gold"
    ?'<div class="c"><div class="n">قیمت لحظه‌ای اونس طلا</div><div class="price" id="liveP">...</div><div id="liveS" class="n">در حال دریافت...</div><div class="n" id="liveT"></div><div class="n" id="liveSrc"></div></div>'
    :'<div class="c quote" id="q-'+key+'"></div>')
  +'<h2>سیگنال‌های فعال</h2><div id="sigs"><p class="n">در حال بارگذاری...</p></div><p class="n" id="lv"></p>'
  +'<div class="c chart" id="chart"></div><p class="n">رسم‌های روی چارت با بستن صفحه ذخیره نمی‌شوند.</p>'
  +'<h2>عملکرد</h2><div class="c" id="perf"></div><div class="c"><h3>آمار هفتگی</h3><div id="week"></div></div>'
  +'<h2>تاریخچه (۲۰ سیگنال آخر)</h2><div class="c" id="hist"></div><p class="n" id="up"></p>';
  bigChart("chart",I.tv);
  if(key==="gold")goldPrice(); else quote("q-"+key,I.tv);
  function load(){
    signalsOf(key).then(function(x){
      if(x.d)lastBot=x.d;
      el("closed").style.display=x.closed?"block":"none";
      el("sigs").innerHTML=x.src?cards([x]):'<div class="c empty">سیگنال‌دهی این بخش به‌زودی فعال می‌شود.</div>';
      var lv=(x.d&&x.d.levels)||{};
      el("lv").textContent=x.closed?"":x.gann?(x.gann.anchors_status==="VALID"?"ربات سطوح و خطوط بادبزن‌ها را زیر نظر دارد.":"لنگرهای فعلی باطل شده‌اند؛ تا ثبت لنگر جدید سیگنالی صادر نمی‌شود."):(lv.high!=null||lv.low!=null)?"نقدینگی‌های زیر نظر: سقف "+num(lv.high)+" | کف "+num(lv.low):"";
      var t=x.src&&(x.src.last_candle_utc||x.src.generated_at);
      el("up").textContent=t?"آخرین به‌روزرسانی داده‌ی ربات: "+fa(t):"";
    });
    rowsOf(key).then(function(rows){
      el("perf").innerHTML=perfHTML(rows);
      el("week").innerHTML=rows.length?'<div class="wk">'+weeklySVG(rows)+'</div>'+LEGEND:'<p class="n">هنوز سیگنالی ثبت نشده است.</p>';
      el("hist").innerHTML=historyHTML(rows);
    });
    if(key==="gold")fetch("error.json?t="+Date.now()).then(function(r){el("err").style.display=r.ok?"block":"none"}).catch(function(){});
  }
  load(); setInterval(load,60000);
}

function page(key){
  document.title=(INST[key]?"زیمکس ZMAX | "+INST[key].name:"زیمکس ZMAX");
  shell(key); document.body.className="pg-"+key; if(key==="home")home(); else if(key==="chart")chartPage(); else instPage(key);
}
return {page:page,weekKey:weekKey,aggregate:aggregate,weeklySVG:weeklySVG,parseCSV:parseCSV,perf:perf,resultR:resultR,weekend:weekend,INST:INST,NAV:NAV};
})();
