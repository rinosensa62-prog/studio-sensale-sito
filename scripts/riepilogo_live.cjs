/* Snapshot of publicly rendered news; no credentials or private data. */
const fs = require("node:fs");
const { chromium } = require("playwright");
const root = "https://studiosensale.it";
const raw = "https://raw.githubusercontent.com/rinosensa62-prog/studio-sensale-sito/main/assets/";
const dest = "assets/riepilogo-live.json";
const sections = {
 "bandi-finanziamenti":"Bandi e finanziamenti","imprese-partita-iva":"Aprire e gestire un’attività",
 "lavoro-paghe":"Lavoro e paghe","caf-famiglie":"Famiglie e CAF",
 "fisco-dichiarazioni":"Dichiarazioni e Fisco","locazioni-immobili":"Locazioni e immobili",
 "successioni-tributi-locali":"Successioni e tributi locali"
};
const clean = url => { try {const u=new URL(url); u.hash="";for(const k of [...u.searchParams.keys()])if(/^utm_|^(fbclid|gclid)$/i.test(k))u.searchParams.delete(k);return u.href.replace(/%[0-9a-f]{2}/gi,m=>m.toUpperCase());}catch{return url;} };
const old=fs.existsSync(dest)?JSON.parse(fs.readFileSync(dest,"utf8")):{};
(async()=>{
 const browser=await chromium.launch({headless:true,args:["--no-sandbox"]});
 const ctx=await browser.newContext({locale:"it-IT",timezoneId:"Europe/Rome"});
 try{
 const feeds=await Promise.all(["aggiornamenti-ufficiali.json","spunti-editoriali.json"].map(async n=>{
   const res=await ctx.request.get(raw+n+"?t="+Date.now(),{timeout:25000});
   if(!res.ok())throw Error(n+" HTTP "+res.status());
   const j=await res.json(); if(!Array.isArray(j.items))throw Error("Feed invalido: "+n);return j;
 }));
 const known=new Map(feeds.flatMap(f=>f.items).map(x=>[clean(x.url),x]));
 async function view(route,selector,category){
   const page=await ctx.newPage();
   try{
    await page.goto(root+route,{waitUntil:"domcontentloaded",timeout:35000});
    await page.locator(selector).first().waitFor({state:"visible",timeout:15000});
    const expected=[...known.values()].filter(x=>!category||x.category===category).length;
    if(expected)await page.locator(selector+" a.official-archive-card, "+selector+" a.external-archive-card").first().waitFor({state:"attached",timeout:25000});
    // The existing grid contains paginated/filterable cards. Wait for the DOM to settle.
    let prev=-1,stable=0;
    for(let i=0;i<12;i++){
      const n=await page.locator(selector+" a.editorial-card").count();
      if(n===prev)stable++;else stable=0;
      prev=n;if(stable>=3)break;await page.waitForTimeout(500);
    }
    const result=await page.evaluate(selector=>{
      const grid=document.querySelector(selector);
      const cards=[...grid.querySelectorAll("a.editorial-card")].map(a=>({
        url:a.href,title:a.querySelector("h3")?.textContent?.trim()||"",
        category:a.dataset.category||"",
        published_at:a.querySelector("time")?.dateTime||null,
        kind:a.classList.contains("official-archive-card")?"official":a.classList.contains("external-archive-card")?"special":"native",
        label:a.innerText.slice(0,200),
        visible:!!a.getClientRects().length
      }));
      const feature=document.querySelector("a.home-feature");
      return {cards,feature:feature?{title:feature.querySelector("h2")?.textContent?.trim(),url:feature.href}:null};
    },selector);
    if(!result.cards.length)throw Error("Griglia vuota: "+route);
    if(expected && !result.cards.some(x=>x.kind!=="native"))throw Error("Feed non caricato: "+route);
    return result;
   }finally{await page.close()}
 }
 const [home,archive,...areas]=await Promise.all([
   view("/","#home-news-items",null),view("/notizie/","#news-items",null),
   ...Object.entries(sections).map(([slug,category])=>view("/argomenti/"+slug+"/",".editorial-grid[data-category-archive]",category))
 ]);
 const checked_at=new Date().toISOString();
 const prevItems=new Map((old.items||[]).map(x=>[clean(x.url),x]));
 const items=[],seen=new Set(),dupes=[];
 const archiveUrls=new Set(archive.cards.map(a=>clean(a.url)));
 const areaUrls=new Map();
 Object.entries(sections).forEach(([slug,category],i)=>areas[i].cards.forEach(a=>{const url=clean(a.url);if(!areaUrls.has(url))areaUrls.set(url,[]);areaUrls.get(url).push({slug,category,card:a});}));
 const homeUrls=new Set(home.cards.map(a=>clean(a.url)));
 const union=[...archive.cards];
 const inUnion=new Set(archiveUrls);
 for(const [url,entries] of areaUrls)if(!inUnion.has(url)){union.push(entries[0].card);inUnion.add(url);}
 for(const a of home.cards)if(!inUnion.has(clean(a.url))){union.push(a);inUnion.add(clean(a.url));}
 for(const a of union){
   const url=clean(a.url);
   if(seen.has(url)){dupes.push(url);continue;}
   seen.add(url);
   if(a.kind==="native" && (/\/guide\//.test(url)||/^GUIDA\b/i.test(a.label)))continue;
   const source=known.get(url);
   const p=prevItems.get(url);
   items.push({id:source?.id||url,url,title:a.title||source?.title||url,
     category:a.category||source?.category||Object.entries(sections).find(([slug],i)=>areas[i].cards.some(c=>clean(c.url)===url))?.[1]||null,
     source:source?.source||(a.kind==="native"?"Studio Commerciale Sensale":null),
     published_at:source?.published_at||a.published_at||null,
     acquired_at:source?.added_at||null,first_seen_at:p?.first_seen_at||checked_at,kind:a.kind,
     observed_on:[...(archiveUrls.has(url)?["/notizie/"]:[]),...(areaUrls.get(url)||[]).map(x=>"/argomenti/"+x.slug+"/"),...(homeUrls.has(url)?["/"]:[])]});
 }
 const byArea=Object.fromEntries(Object.entries(sections).map(([slug,cat],i)=>[cat,{
   cards:areas[i].cards.length,official:areas[i].cards.filter(x=>x.kind==="official").length,
   specialist:areas[i].cards.filter(x=>x.kind==="special").length,
   wrong_category:areas[i].cards.filter(x=>x.kind!=="native"&&x.category&&x.category!==cat).map(x=>x.url)
 }]));
 const missing=[...known.values()].filter(x=>!archiveUrls.has(clean(x.url))).map(x=>({id:x.id,url:x.url,title:x.title,category:x.category,observed_in_sections:(areaUrls.get(clean(x.url))||[]).map(a=>a.category),observed_on_home:homeUrls.has(clean(x.url))}));
 const nowhere=missing.filter(x=>!x.observed_in_sections.length&&!x.observed_on_home);
 const newNativeOrExternal=items.filter(x=>x.kind==="special");
 const issueNative=items.filter(x=>x.kind==="native"&&/\/notizie\/(?:sister-catasto-credenziali-2026|sister-accesso-fine-2026|visto-conformita-vidicoweb)\//i.test(x.url)).map(x=>({url:x.url,title:x.title}));
 const delta=old.checked_at?items.filter(x=>!prevItems.has(clean(x.url))):null;
 const data={checked_at,previous_checked_at:old.checked_at||null,baseline:!old.checked_at,
    archive_cards:archive.cards.length,news_count:items.length,home_feature:home.feature,
    home_latest:home.cards[0]?{title:home.cards[0].title,url:home.cards[0].url}:null,
    latest_matches_feature:home.feature&&home.cards[0]?clean(home.feature.url)===clean(home.cards[0].url):null,
    sections:byArea,feed_updated_at:feeds.map(f=>f.updated_at),
    new_since_previous:delta,items,missing_from_archive:missing,missing_from_all_pages:nowhere,duplicate_urls:dupes,native_editorial_issues:issueNative,unverified_specialist_visible:newNativeOrExternal.map(x=>({id:x.id,url:x.url,title:x.title})),
    note:"first_seen_at indica la prima osservazione nel browser, non la data certa di pubblicazione. Il totale unisce archivio, homepage e categorie senza contare due volte gli stessi URL. Una notizia assente dall’archivio può essere accessibile nella categoria; controllare missing_from_all_pages. L’accessibilità integrale dei link è verificata dall’audit separato."};
 fs.writeFileSync(dest,JSON.stringify(data,null,2)+"\n");
 console.log(JSON.stringify({checked_at,archive_cards:data.archive_cards,news_count:data.news_count,
   new_since_previous:delta?.length??null,missing:missing.length,home_feature:data.home_feature,sections:byArea}));
 }finally{await browser.close()}
})().catch(err=>{console.error(err.stack||err);process.exit(1)});
