var ZM=(function(){
var TG="https://t.me/Zmaxglobal";
var NAV=[["home","index.html","🏠","صفحه اصلی"],["gold","gold.html","🥇","سیگنال طلا"],["us30","us30.html","🏛️","سیگنال داوجونز"],["nas100","nas100.html","💻","سیگنال نزدک"],["brent","brent.html","🛢️","سیگنال نفت برنت"]];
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
    return {created_utc:r.created_utc,side:r.side,status:r.status,tp_hit:r.tp_hit,entry_time_utc:r.entry_time_utc,src:"A"};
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
function statGridA(a){
  function c(s){return a.filter(function(r){return r.status===s}).length}
  function reach(k){return a.filter(function(r){return parseInt(r.tp_hit||"0",10)>=k}).length}
  var items=[["سیگنال",a.length],["TP1",reach(1)],["TP2",reach(2)],["SL",c("SL")],["منقضی",c("EXPIRED")],["باز",c("ACTIVE")]];
  return '<div class="st">'+items.map(function(x){return '<div>'+x[0]+'<b>'+fn(x[1])+'</b></div>'}).join("")+'</div>';
}
function statsHTML(x){
  var h="";
  if(x.liq.length)h+='<div class="n" style="margin:4px 0">'+(x.label||"اردرهای نقدینگی")+'</div>'+statGrid(summary(x.liq));
  if(x.a.length)h+='<div class="n" style="margin:8px 0 4px">الگوی A (پولبک EMA)</div>'+statGridA(x.a);
  return h;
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
function quote(id,symbol){tv(el(id),"single-quote",{"symbol":symbol,"width":"100%","colorTheme":"light","isTransparent":false,"locale":"fa"})}
function bigChart(id,symbol){tv(el(id),"advanced-chart",{"autosize":true,"symbol":symbol,"interval":"5","timezone":"Asia/Tehran","theme":"light","style":"1","locale":"fa","allow_symbol_change":false,"hide_side_toolbar":false,"enable_publishing":false,"withdateranges":true,"details":false,"hide_top_toolbar":false,"support_host":"https://www.tradingview.com"})}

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
    h+='<line x1="'+X0+'" x2="'+X1+'" y1="'+y+'" y2="'+y+'" stroke="#e5e7eb"/><text x="'+(X0-4)+'" y="'+(y+3)+'" font-size="9" fill="#6b7280" text-anchor="end">'+fn(Math.round(max*f))+'</text>'});
  data.forEach(function(d,i){
    var x=X0+i*bw+bw*0.2,w=bw*0.6,y=Y1;
    [[d.tp,"#16a34a"],[d.sl,"#dc2626"],[d.ot,"#9ca3af"]].forEach(function(p){
      if(!p[0])return; var hh=(Y1-Y0)*p[0]/max; y-=hh;
      h+='<rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+hh+'" rx="3" fill="'+p[1]+'"/>'});
    var tot=d.tp+d.sl+d.ot;
    if(tot)h+='<text x="'+(x+w/2)+'" y="'+(y-3)+'" font-size="9" fill="#14213d" text-anchor="middle">'+fn(tot)+'</text>';
    h+='<text x="'+(x+w/2)+'" y="'+(Y1+13)+'" font-size="8.5" fill="#6b7280" text-anchor="middle">'+lab(d.k)+'</text>';
  });
  return '<svg viewBox="0 0 320 168" width="100%" role="img" aria-label="آمار هفتگی">'+h+'</svg>';
}
function summary(rows){
  var filled=rows.filter(function(r){return r.entry_time_utc}).length;
  function reach(k){return rows.filter(function(r){return r.entry_time_utc&&parseInt(r.tp_hit||"0",10)>=k}).length}
  return {n:rows.length,filled:filled,tp1:reach(1),tp2:reach(2),tp3:reach(3),tp4:reach(4),
    sl:rows.filter(function(r){return r.status==="SL"}).length,canc:rows.filter(function(r){return r.status==="CANCELLED"}).length};
}
function statGrid(s){
  var items=[["سیگنال",s.n],["ورود فعال",s.filled],["TP1",s.tp1],["TP2",s.tp2],["TP3",s.tp3],["TP4",s.tp4],["SL",s.sl],["لغو",s.canc]];
  return '<div class="st">'+items.map(function(x){return '<div>'+x[0]+'<b>'+fn(x[1])+'</b></div>'}).join("")+'</div>';
}
var LEGEND='<div class="lg"><span><i style="background:#16a34a"></i>رسیده به TP1 یا بیشتر</span><span><i style="background:#dc2626"></i>SL</span><span><i style="background:#9ca3af"></i>سایر (لغو، در انتظار...)</span></div>';
function fillWeekly(boxId,smId,I){
  getAll(I).then(function(x){
    var rows=x.liq.concat(x.a);
    el(boxId).innerHTML=rows.length?('<div class="wk">'+weeklySVG(rows)+'</div>'+LEGEND):'<div class="n">هنوز سیگنالی ثبت نشده است.</div>';
    el(smId).innerHTML=statsHTML(x);
  });
}

/* ---------- shell: header, hamburger menu, footer ---------- */
function shell(active){
  var nav=NAV.map(function(n){return '<a href="'+n[1]+'" class="'+(n[0]===active?"on":"")+'"><span>'+n[2]+'</span>'+n[3]+'</a>'}).join("");
  el("root").innerHTML='<header class="hd"><button class="hb" id="hb" aria-label="منو"><i></i><i></i><i></i></button><h1>زیمکس <span dir="ltr">ZMAX</span></h1></header>'
   +'<div class="ov" id="ov"></div><nav class="dr" id="dr"><div class="drt">منو</div>'+nav+'</nav><main id="app"></main>'
   +'<footer class="ft"><div class="n">برای عضویت در کانال تلگرام لمس کنید</div><a class="tgb" href="'+TG+'" target="_blank" rel="noopener">'+PLANE+'<span>@Zmaxglobal</span></a></footer>';
  function tog(){document.body.classList.toggle("open")}
  el("hb").onclick=tog; el("ov").onclick=tog;
}

/* ---------- pages ---------- */
function home(){
  el("app").innerHTML=
   '<div class="c"><h2>درباره‌ی زیمکس گلوبال</h2>'
  +'<p class="p">زیمکس گلوبال یک کانال تحلیل و سیگنال‌دهی در بازار فارکس و شاخص‌های جهانی است. فارکس (Forex) بزرگ‌ترین بازار مالی دنیاست؛ ارزها، فلزات گران‌بها مثل طلا و شاخص‌های سهام آمریکا در روزهای کاری تقریباً شبانه‌روز معامله می‌شوند و قیمت آن‌ها هر لحظه تغییر می‌کند.</p>'
  +'<p class="p">در کانال ما در چهار بخش سیگنال ارائه می‌شود: <b>طلا (XAU/USD)</b>، <b>شاخص داوجونز (US30)</b>، <b>شاخص نزدک (NAS100)</b> و <b>نفت برنت (BRENT)</b>.</p>'
  +'<p class="p"><b>الگوی A (پولبک):</b> در هر سه بخش، سیگنال ورود لحظه‌ای بر پایه‌ی پولبک قیمت به میانگین متحرک در تایم‌فریم ۵ دقیقه منتشر می‌شود. همراه هر سیگنال اعلام می‌شود که ورود فعال است. حد ضرر ۶۰ پیپ و دو هدف ۱۲۰ و ۲۴۰ پیپ دارد و رسیدن قیمت به هدف در کانال اطلاع داده می‌شود.</p>'
  +'<p class="p"><b>اردر نقدینگی (بخش طلا):</b> سقف‌ها و کف‌های نقدینگی، یعنی نقطه‌هایی که معامله‌گران زیادی حد ضرر خود را پشت آن‌ها گذاشته‌اند و قیمت معمولاً برای جمع کردن آن به سمتشان می‌رود، شناسایی می‌شوند و سیگنال اردر گذاری <b>قبل از رسیدن قیمت</b> با حد ضرر و چهار هدف در کانال منتشر می‌شود.</p>'
  +'<p class="p"><b>نفت برنت (استراتژی گن):</b> دو بادبزن گن از کف و سقف محدوده‌ی نوسانی رسم می‌شود و سطوح افقی و خطوط زاویه‌ای آن‌ها زیر نظر گرفته می‌شود. وقتی قیمت به یکی از آن‌ها برسد، سیگنال فقط بعد از تأیید ساختار بازار (جمع‌آوری نقدینگی، تغییر ساختار و حرکت قوی) و پولبک منتشر می‌شود؛ با قیمت ورود، حد ضرر و چهار هدف.</p>'
  +'<p class="p">مدیر کانال: <b>علیرضا نیازی</b></p>'
  +'</div>'
  +'<h2 style="font-size:17px;margin:16px 4px 8px;color:var(--navy)">قیمت لحظه‌ای</h2>'
  +['gold','us30','nas100','brent'].map(function(k){return '<div class="n" style="margin:6px 4px 2px">'+INST[k].name+' ('+INST[k].en+')</div><div class="c quote" id="q-'+k+'"></div>'}).join("")
  +'<h2 style="font-size:17px;margin:16px 4px 8px;color:var(--navy)">آمار هفتگی سیگنال‌ها</h2>'
  +['gold','us30','nas100','brent'].map(function(k){return '<div class="c"><h2>'+INST[k].name+'</h2><div id="wk-'+k+'"><div class="n">در حال بارگذاری...</div></div><div id="sm-'+k+'" style="margin-top:8px"></div></div>'}).join("")
  +'<div class="n" style="margin:0 4px">هر ستون یک هفته (از شنبه) است و عددها مستقیم از ثبت سیگنال‌های ربات محاسبه می‌شوند. اردرهای نقدینگی و سیگنال‌های الگوی A هر دو در همین ستون‌ها حساب می‌شوند.</div>';
  ['gold','us30','nas100','brent'].forEach(function(k){
    quote("q-"+k,INST[k].tv); fillWeekly("wk-"+k,"sm-"+k,INST[k]);
  });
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

function showSignals(d){
  var box=el("sigs"), list=d.signals||[];
  if(!list.length){
    box.innerHTML="سیگنال فعالی نیست؛ ربات بازار را زیر نظر دارد و در صورت پیدا شدن شرایط، سیگنال می‌دهد.";
  }else{
    var h="";
    list.forEach(function(s){
      var sell=s.side==="SELL", cls=sell?"s":"b", mk=s.kind==="market"||s.kind==="gann", lab=s.kind==="gann"?"گن":"الگوی A";
      h+='<div class="sg"><div class="t '+cls+'">'+(mk?(sell?"🔴 فروش ("+lab+")":"🟢 خرید ("+lab+")"):(sell?"🔴 Sell Limit":"🟢 Buy Limit"))+'</div>';
      h+='<div class="n">'+(s.status==="ACTIVE"?"ورود فعال شد":s.kind==="gann"?"در انتظار ورود (کندل بعدی)":"در انتظار رسیدن قیمت به اردر")+(s.created?' — '+fa(s.created):'')+'</div>';
      h+='<div class="row"><span>'+(mk?"Entry":"Order")+'</span><b>'+num(s.order)+'</b></div>';
      h+='<div class="row"><span>SL</span><b class="s">'+num(s.sl)+'</b></div>';
      (s.tps||[]).forEach(function(t,k){h+='<div class="row"><span>TP'+(k+1)+(k<s.tp_hit?' ✅':'')+'</span><b class="b">'+num(t)+'</b></div>'});
      if(!mk)h+='<div class="n">نقدینگی '+(sell?"سقف":"کف")+': '+num(s.level)+'</div>';
      h+='</div>';
    });
    box.innerHTML=h;
  }
  var lv=d.levels||{};
  el("lv").textContent=(lv.high!=null||lv.low!=null)?("نقدینگی‌های زیر نظر: سقف "+num(lv.high)+" | کف "+num(lv.low)):"";
}

function instPage(key){
  var I=INST[key];
  el("app").innerHTML=
   '<div class="w" id="err" style="display:none">⚠️ آخرین اجرای ربات خطا داشت؛ اطلاعات نمایش‌داده‌شده ممکن است قدیمی باشد.</div>'
  +'<div class="w" id="closed" style="display:none">بازار بسته است یا داده‌ی تازه‌ای نرسیده؛ تا شروع دوباره‌ی بازار سیگنال جدیدی نمی‌آید.</div>'
  +(key==="gold"
    ?'<div class="c"><div class="t">قیمت لحظه‌ای اونس طلا (XAU/USD)</div><div class="price" id="liveP">...</div><div id="liveS" class="n">در حال دریافت...</div><div class="n" id="liveT"></div><div class="n" id="liveSrc"></div></div>'
    :'<div class="n" style="margin:6px 4px 2px">قیمت لحظه‌ای '+I.name+' ('+I.en+')</div><div class="c quote" id="q-'+key+'"></div>')
  +'<div class="c chart" id="chart"></div>'
  +'<div class="n" style="margin:-4px 4px 12px">ابزار رسم از نوار سمت راست چارت در دسترسه. رسم‌ها با بستن صفحه ذخیره نمی‌شن.</div>'
  +'<div class="c"><div class="t">سیگنال‌های فعال</div><div id="sigs" class="n">در حال بارگذاری...</div><div class="n" id="lv" style="margin-top:8px"></div></div>'
  +'<div class="c"><h2>آمار سیگنال‌ها</h2><div id="stats"></div><div class="n" id="last" style="margin-top:8px"></div>'
  +'<div style="margin-top:10px" id="wk-'+key+'"></div><div class="n" id="up" style="margin-top:4px"></div></div>';
  bigChart("chart",I.tv);
  if(key==="gold")goldPrice(); else quote("q-"+key,I.tv);
  function load(){
    Promise.all([I.sig?getJSON(I.sig).catch(function(){return null}):Promise.resolve(null),
                 I.asig?getJSON(I.asig).catch(function(){return null}):Promise.resolve(null),
                 I.gs?getJSON(I.gs).catch(function(){return null}):Promise.resolve(null)]).then(function(x){
      var d=x[0], a=x[1], g=x[2];
      if(g){
        var gl=(g.open_trades||[]).map(function(t){return {side:t.side,kind:"gann",order:t.entry,sl:t.sl_now,tps:t.tps,tp_hit:t.tp_hit,status:t.state==="WAITING_FOR_ENTRY"?"PENDING":"ACTIVE",created:null}});
        showSignals({signals:gl,levels:{}});
        el("closed").style.display=g.market_open===false?"block":"none";
        el("lv").textContent=g.anchors_status==="VALID"?"ربات بادبزن‌ها را رسم کرده و سطوح و خطوط را زیر نظر دارد.":"لنگرهای فعلی باطل شده‌اند؛ تا ثبت لنگر جدید سیگنالی صادر نمی‌شود.";
        el("up").textContent="آخرین بررسی ربات: "+(g.generated_at?fa(g.generated_at):"-");
        return;
      }
      if(I.gann){el("sigs").innerHTML="سیگنال‌دهی این بخش به‌زودی فعال می‌شود.";el("up").textContent="";return}
      if(!d&&!a){el("sigs").innerHTML="سیگنال‌دهی این بخش به‌زودی فعال می‌شود.";el("up").textContent="";return}
      if(d)lastBot=d;
      showSignals({signals:((d&&d.signals)||[]).concat((a&&a.signals)||[]),levels:(d&&d.levels)||{}});
      var src=d||a;
      el("closed").style.display=src.market_open===false?"block":"none";
      el("up").textContent="آخرین کندل پردازش‌شده‌ی ربات: "+(src.last_candle_utc?fa(src.last_candle_utc):"-");
    });
    getAll(I).then(function(x){
      var rows=x.liq.concat(x.a);
      el("stats").innerHTML=statsHTML(x);
      var last=lastOf(rows);
      el("last").textContent=last?("آخرین سیگنال: "+lastLabel(last)+" — "+fa(last.created_utc)):"هنوز سیگنالی منتشر نشده است.";
      el("wk-"+key).innerHTML=rows.length?('<div class="wk">'+weeklySVG(rows)+'</div>'+LEGEND):"";
    });
    if(key==="gold")fetch("error.json?t="+Date.now()).then(function(r){el("err").style.display=r.ok?"block":"none"}).catch(function(){});
  }
  load(); setInterval(load,60000);
}

function page(key){
  document.title=(key==="home"?"زیمکس ZMAX":"زیمکس ZMAX | "+INST[key].name);
  shell(key); if(key==="home")home(); else instPage(key);
}
return {page:page,weekKey:weekKey,aggregate:aggregate,weeklySVG:weeklySVG,summary:summary,parseCSV:parseCSV,INST:INST,NAV:NAV};
})();
