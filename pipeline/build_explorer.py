#!/usr/bin/env python3
"""Generiert die statische Datei vorlagen-explorer.html aus ratsmonitor.db.

Bettet die Vorlagen ALLER Kommunen als JSON ein und rendert eine durchsuch- und
filterbare Ansicht (Stadt, Vorlagenart, Dienststelle, Zeitraum, Volltext). Lokal
auszuführen nach jedem Initial-Load / Inkrementell-Lauf:

  ./.venv/bin/python build_explorer.py
"""
import json
import os
from datetime import date

import s3util
import store

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "vorlagen-explorer.html")

FIELDS = ["stadt", "vorlagennummer", "betreff", "dienststelle", "vorlagenart",
          "freigabedatum", "detail_url", "pdf_url", "s3_key"]


def load_rows():
    conn = store.connect()
    store.init_db(conn)
    rows = [dict(r) for r in conn.execute(
        f"SELECT {', '.join(FIELDS)} FROM vorlagen ORDER BY freigabedatum DESC"
    ).fetchall()]
    conn.close()
    # PDF-Button zeigt auf die stabile S3-Kopie (via CloudFront), nicht aufs RIS-Original.
    # Fallback auf pdf_url, falls (noch) kein S3-PDF/CLOUDFRONT_DOMAIN vorhanden ist.
    for r in rows:
        r["pdf_view_url"] = s3util.cdn_url(r.pop("s3_key", None)) or r["pdf_url"]
    return rows


TEMPLATE = r"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Ratsmonitor — Vorlagen-Explorer</title>
<style>
  :root {
    --bg: #f4f1ea;
    --panel: #fffdf8;
    --ink: #2b2723;
    --muted: #8a8175;
    --line: #e4ddd0;
    --accent: #3f6f5b;
    --accent-soft: #e7efe9;
    --shadow: 0 1px 2px rgba(50,40,20,.04), 0 4px 16px rgba(50,40,20,.05);
    --beschluss: #3f5f8f; --beschluss-bg:#e8eef6;
    --mitteilung:#7a7163; --mitteilung-bg:#efebe2;
    --antrag:#a8662a; --antrag-bg:#f6e9dc;
    --anfrage:#3f6f5b; --anfrage-bg:#e3efe9;
  }
  * { box-sizing: border-box; }
  body {
    margin:0; background:var(--bg); color:var(--ink);
    font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
  }
  header.top {
    padding:22px 28px 18px; border-bottom:1px solid var(--line);
    background:var(--panel); position:sticky; top:0; z-index:20;
  }
  .top h1 { margin:0 0 3px; font-size:19px; letter-spacing:-.01em; }
  .top .sub { color:var(--muted); font-size:13px; }
  .stats { display:flex; gap:26px; margin-top:12px; flex-wrap:wrap; }
  .stat .n { font-size:22px; font-weight:650; font-variant-numeric:tabular-nums; }
  .stat .l { font-size:11px; text-transform:uppercase; letter-spacing:.05em; color:var(--muted); }
  .layout { display:grid; grid-template-columns:280px 1fr; gap:0; align-items:start; }
  aside {
    position:sticky; top:127px; align-self:start;
    height:calc(100vh - 127px); overflow-y:auto;
    padding:20px; border-right:1px solid var(--line); background:var(--panel);
  }
  aside h2 { font-size:11px; text-transform:uppercase; letter-spacing:.06em; color:var(--muted);
    margin:20px 0 9px; font-weight:650; }
  aside h2:first-child { margin-top:0; }
  .search { width:100%; padding:9px 12px; border:1px solid var(--line); border-radius:9px;
    background:#fff; font-size:14px; color:var(--ink); }
  .search:focus { outline:none; border-color:var(--accent); }
  .chips { display:flex; flex-wrap:wrap; gap:6px; }
  .chip {
    border:1px solid var(--line); background:#fff; color:var(--ink);
    padding:5px 10px; border-radius:99px; font-size:12.5px; cursor:pointer;
    display:inline-flex; align-items:center; gap:6px; transition:all .12s;
  }
  .chip .cnt { color:var(--muted); font-variant-numeric:tabular-nums; font-size:11px; }
  .chip[aria-pressed="true"] { background:var(--accent); border-color:var(--accent); color:#fff; }
  .chip[aria-pressed="true"] .cnt { color:rgba(255,255,255,.8); }
  select.fld { width:100%; padding:8px 10px; border:1px solid var(--line); border-radius:9px;
    background:#fff; font-size:13.5px; color:var(--ink); }
  .row2 { display:flex; gap:8px; }
  .reset { margin-top:18px; width:100%; padding:8px; border:1px solid var(--line);
    background:#fff; border-radius:9px; cursor:pointer; font-size:13px; color:var(--muted); }
  .reset:hover { color:var(--ink); border-color:var(--muted); }
  main { padding:18px 24px 120px; min-width:0; }
  .bar { display:flex; align-items:center; justify-content:space-between; margin-bottom:14px; gap:12px; flex-wrap:wrap; }
  .count { color:var(--muted); font-size:13px; }
  .count b { color:var(--ink); }
  .sortwrap { display:flex; align-items:center; gap:7px; font-size:13px; color:var(--muted); }
  .cards { display:flex; flex-direction:column; gap:10px; }
  .card {
    background:var(--panel); border:1px solid var(--line); border-radius:13px;
    padding:15px 17px; box-shadow:var(--shadow);
  }
  .card .meta { display:flex; align-items:center; gap:9px; flex-wrap:wrap; margin-bottom:7px; }
  .city { font-size:11px; font-weight:600; padding:2px 9px; border-radius:99px;
    border:1px solid currentColor; }
  .vnr { font:600 12px ui-monospace,SFMono-Regular,Menlo,monospace; color:var(--accent);
    background:var(--accent-soft); padding:2px 8px; border-radius:6px; }
  .art { font-size:11px; font-weight:600; padding:2px 9px; border-radius:99px; color:#6b6358; background:#ece7dd; }
  .art.Beschlussvorlage{ color:var(--beschluss); background:var(--beschluss-bg);}
  .art.Mitteilungsvorlage{ color:var(--mitteilung); background:var(--mitteilung-bg);}
  .art.Antrag{ color:var(--antrag); background:var(--antrag-bg);}
  .art.Anfrage{ color:var(--anfrage); background:var(--anfrage-bg);}
  .date { color:var(--muted); font-size:12.5px; font-variant-numeric:tabular-nums; margin-left:auto; }
  .card h3 { margin:0 0 8px; font-size:15.5px; font-weight:600; line-height:1.35; letter-spacing:-.005em; }
  .dst { color:var(--muted); font-size:12.5px; margin-bottom:11px; }
  .links { display:flex; gap:8px; flex-wrap:wrap; }
  .lnk { font-size:12.5px; text-decoration:none; padding:5px 11px; border-radius:8px;
    border:1px solid var(--line); color:var(--ink); display:inline-flex; align-items:center; gap:5px; }
  .lnk:hover { border-color:var(--accent); color:var(--accent); }
  .lnk.primary { background:var(--accent); border-color:var(--accent); color:#fff; }
  .lnk.primary:hover { opacity:.9; color:#fff; }
  .empty { text-align:center; color:var(--muted); padding:60px 20px; }
  mark { background:#fcefb4; color:inherit; padding:0 1px; border-radius:2px; }
  .dock {
    position:fixed; left:280px; right:0; bottom:0; background:var(--panel);
    border-top:1px solid var(--line); padding:12px 24px;
    box-shadow:0 -4px 18px rgba(50,40,20,.06); z-index:15;
  }
  .dock .inner { display:flex; align-items:center; gap:14px; }
  .dock .ptext { flex:1; font-size:12.5px; color:var(--muted); line-height:1.45;
    max-height:42px; overflow:hidden; }
  .dock .ptext b { color:var(--ink); }
  .copybtn { white-space:nowrap; padding:9px 16px; border:none; border-radius:9px;
    background:var(--accent); color:#fff; font-size:13px; font-weight:600; cursor:pointer; }
  .copybtn:hover { opacity:.92; }
  .copybtn.ok { background:#2f7d4f; }
  @media (max-width:820px){
    .layout{ grid-template-columns:1fr; } aside{ position:static; height:auto; border-right:none; border-bottom:1px solid var(--line);}
    .dock{ left:0; }
  }
</style>
</head>
<body>
<header class="top" id="top">
  <h1>Ratsmonitor — Vorlagen-Explorer</h1>
  <div class="sub">Kommunale Ratsinformationssysteme der Region Osnabrück: __CITYLIST__ · Stand __STAND__</div>
  <div class="stats">
    <div class="stat"><div class="n" id="stat-shown">__TOTAL__</div><div class="l">angezeigt</div></div>
    <div class="stat"><div class="n">__TOTAL__</div><div class="l">Vorlagen gesamt</div></div>
    <div class="stat"><div class="n" id="stat-cities">__NCITIES__</div><div class="l">Kommunen</div></div>
  </div>
</header>
<div class="layout">
  <aside>
    <h2>Suche</h2>
    <input class="search" id="q" placeholder="Betreff oder Vorlagennummer…" autocomplete="off">
    <h2>Stadt</h2>
    <div class="chips" id="stadt-chips"></div>
    <h2>Vorlagenart</h2>
    <div class="chips" id="art-chips"></div>
    <h2>Dienststelle / Gremium</h2>
    <select class="fld" id="dst"><option value="">Alle</option></select>
    <h2>Zeitraum</h2>
    <div class="row2">
      <select class="fld" id="mfrom"></select>
      <select class="fld" id="mto"></select>
    </div>
    <button class="reset" id="reset">Filter zurücksetzen</button>
  </aside>
  <main>
    <div class="bar">
      <div class="count"><b id="cnum">__TOTAL__</b> Vorlagen</div>
      <div class="sortwrap">
        Sortierung:
        <select class="fld" id="sort" style="width:auto">
          <option value="date_desc">Datum (neueste)</option>
          <option value="date_asc">Datum (älteste)</option>
          <option value="vnr">Vorlagennummer</option>
          <option value="dst">Dienststelle</option>
        </select>
      </div>
    </div>
    <div class="cards" id="cards"></div>
    <div class="empty" id="empty" style="display:none">Keine Vorlagen für diese Filter.</div>
  </main>
</div>
<div class="dock">
  <div class="inner">
    <div class="ptext" id="ptext"></div>
    <button class="copybtn" id="copy">Analyse-Prompt kopieren</button>
  </div>
</div>
<script>
const DATA = /*__DATA__*/[];
const _artCnt={}; DATA.forEach(d=>{ if(d.vorlagenart) _artCnt[d.vorlagenart]=(_artCnt[d.vorlagenart]||0)+1; });
const ARTEN = Object.keys(_artCnt).sort((a,b)=>_artCnt[b]-_artCnt[a]);
const CITY_COLORS = {"Bramsche":"#3f6f5b","Melle":"#a8662a","Georgsmarienhütte":"#3f5f8f","Bersenbrück":"#8a5a86",
  "Belm":"#c0603a","Bohmte":"#b89030","Bad Essen":"#2f8478","Glandorf":"#a8497a","Bad Laer":"#566fb0"};
const state = { q:"", staedte:new Set(), arten:new Set(), dst:"", mfrom:"", mto:"", sort:"date_desc" };

const months = [...new Set(DATA.map(d=>d.freigabedatum&&d.freigabedatum.slice(0,7)).filter(Boolean))].sort();
const fmtMonth = m => { const [y,mo]=m.split("-"); return ["Jan","Feb","Mär","Apr","Mai","Jun","Jul","Aug","Sep","Okt","Nov","Dez"][+mo-1]+" "+y; };
function fillMonths(sel, last){ sel.innerHTML=""; const o=document.createElement("option"); o.value=""; o.textContent=last?"bis heute":"ab Beginn"; sel.appendChild(o);
  months.forEach(m=>{ const x=document.createElement("option"); x.value=m; x.textContent=fmtMonth(m); sel.appendChild(x); }); }
fillMonths(document.getElementById("mfrom"),false);
fillMonths(document.getElementById("mto"),true);

// stadt chips
const STAEDTE=[...new Set(DATA.map(d=>d.stadt).filter(Boolean))].sort();
const stadtChips=document.getElementById("stadt-chips");
STAEDTE.forEach(s=>{ const c=DATA.filter(d=>d.stadt===s).length;
  const b=document.createElement("button"); b.className="chip"; b.setAttribute("aria-pressed","false"); b.dataset.stadt=s;
  b.innerHTML=esc(s)+' <span class="cnt">'+c+'</span>';
  b.onclick=()=>{ state.staedte.has(s)?state.staedte.delete(s):state.staedte.add(s); b.setAttribute("aria-pressed",state.staedte.has(s)); rebuildDst(); render(); };
  stadtChips.appendChild(b); });

// art chips with counts
const artChips = document.getElementById("art-chips");
ARTEN.forEach(a=>{ const c=DATA.filter(d=>d.vorlagenart===a).length; if(!c) return;
  const b=document.createElement("button"); b.className="chip"; b.setAttribute("aria-pressed","false"); b.dataset.art=a;
  b.innerHTML=esc(a)+' <span class="cnt">'+c+'</span>';
  b.onclick=()=>{ state.arten.has(a)?state.arten.delete(a):state.arten.add(a); b.setAttribute("aria-pressed",state.arten.has(a)); render(); };
  artChips.appendChild(b); });

// dienststelle dropdown (sorted by count, scoped to selected städte)
const dstSel=document.getElementById("dst");
function rebuildDst(){
  // count dienststellen only within the currently selected städte (alle, falls keine gewählt)
  const counts={}; DATA.forEach(d=>{ if(!d.dienststelle) return;
    if(state.staedte.size && !state.staedte.has(d.stadt)) return;
    counts[d.dienststelle]=(counts[d.dienststelle]||0)+1; });
  const prev=state.dst;
  dstSel.innerHTML='<option value="">Alle</option>';
  Object.entries(counts).sort((a,b)=>b[1]-a[1]).forEach(([n,c])=>{ const o=document.createElement("option"); o.value=n; o.textContent=n+" ("+c+")"; dstSel.appendChild(o); });
  // bisherige Auswahl beibehalten, falls in der neuen Stadt-Auswahl noch vorhanden, sonst auf "Alle"
  if(prev && counts[prev]){ dstSel.value=prev; } else { state.dst=""; dstSel.value=""; }
}

function esc(s){ return (s||"").replace(/[&<>"]/g,m=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[m])); }
function hl(s){ s=esc(s); if(!state.q) return s; const t=state.q.trim(); if(!t) return s;
  try{ return s.replace(new RegExp("("+t.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")+")","ig"),"<mark>$1</mark>"); }catch(e){ return s; } }
function fmtDate(d){ if(!d) return ""; const [y,m,da]=d.split("-"); return da+"."+m+"."+y; }

function filtered(){
  const q=state.q.trim().toLowerCase();
  let r=DATA.filter(d=>{
    if(state.staedte.size && !state.staedte.has(d.stadt)) return false;
    if(state.arten.size && !state.arten.has(d.vorlagenart)) return false;
    if(state.dst && d.dienststelle!==state.dst) return false;
    const m=d.freigabedatum?d.freigabedatum.slice(0,7):"";
    if(state.mfrom && m<state.mfrom) return false;
    if(state.mto && m>state.mto) return false;
    if(q){ const hay=((d.betreff||"")+" "+(d.vorlagennummer||"")+" "+(d.stadt||"")).toLowerCase(); if(!hay.includes(q)) return false; }
    return true;
  });
  const s=state.sort;
  r.sort((a,b)=>{
    if(s==="date_desc") return (b.freigabedatum||"").localeCompare(a.freigabedatum||"");
    if(s==="date_asc") return (a.freigabedatum||"").localeCompare(b.freigabedatum||"");
    if(s==="vnr") return (a.vorlagennummer||"").localeCompare(b.vorlagennummer||"");
    if(s==="dst") return (a.dienststelle||"").localeCompare(b.dienststelle||"");
    return 0;
  });
  return r;
}

function render(){
  const r=filtered();
  document.getElementById("cnum").textContent=r.length;
  document.getElementById("stat-shown").textContent=r.length;
  const wrap=document.getElementById("cards");
  document.getElementById("empty").style.display=r.length?"none":"block";
  const CAP=400; const slice=r.slice(0,CAP);
  wrap.innerHTML=slice.map(d=>{
    const col=CITY_COLORS[d.stadt]||"#8a8175";
    const city='<span class="city" style="color:'+col+'">'+esc(d.stadt||"")+'</span>';
    const detail = d.detail_url? '<a class="lnk" href="'+esc(d.detail_url)+'" target="_blank" rel="noopener">RIS-Detailseite ↗</a>':"";
    const pdf = d.pdf_view_url? '<a class="lnk primary" href="'+esc(d.pdf_view_url)+'" target="_blank" rel="noopener">PDF ↗</a>':"";
    return '<div class="card">'
      +'<div class="meta">'
      +city
      +'<span class="vnr">'+esc(d.vorlagennummer||"–")+'</span>'
      +'<span class="art '+esc(d.vorlagenart||"")+'">'+esc(d.vorlagenart||"")+'</span>'
      +'<span class="date">'+fmtDate(d.freigabedatum)+'</span>'
      +'</div>'
      +'<h3>'+hl(d.betreff||"(ohne Betreff)")+'</h3>'
      +'<div class="dst">'+esc(d.dienststelle||"")+'</div>'
      +'<div class="links">'+pdf+detail+'</div>'
      +'</div>';
  }).join("") + (r.length>CAP? '<div class="empty">… und '+(r.length-CAP)+' weitere. Filter verfeinern, um alle zu sehen.</div>':"");
  updatePrompt(r);
}

function updatePrompt(r){
  const parts=[];
  if(state.staedte.size) parts.push("Stadt: "+[...state.staedte].join(", "));
  if(state.arten.size) parts.push("Art: "+[...state.arten].join(", "));
  if(state.dst) parts.push("Dienststelle: "+state.dst);
  if(state.mfrom||state.mto) parts.push("Zeitraum: "+(state.mfrom?fmtMonth(state.mfrom):"Beginn")+" bis "+(state.mto?fmtMonth(state.mto):"heute"));
  if(state.q) parts.push('Suchbegriff "'+state.q.trim()+'"');
  const filt = parts.length? " (Filter — "+parts.join("; ")+")":"";
  document.getElementById("ptext").innerHTML = '<b>'+r.length+'</b> Vorlagen ausgewählt'+(parts.length?' · '+esc(parts.join("; ")):'')+' — Prompt erzeugt eine journalistische Relevanz-Analyse dieser Auswahl.';
  const CAP=80; const list=r.slice(0,CAP).map(d=>"- ["+(d.stadt||"?")+", "+(d.vorlagennummer||"?")+", "+fmtDate(d.freigabedatum)+", "+(d.vorlagenart||"")+", "+(d.dienststelle||"")+"] "+(d.betreff||"")).join("\n");
  const staedteTxt = state.staedte.size? [...state.staedte].join(", ") : "der Region Osnabrück (u.a. Melle, Bramsche, Georgsmarienhütte, Bersenbrück, Belm, Bohmte, Bad Essen)";
  window.__PROMPT__ =
"Du bist Lokaljournalist:in und sichtest Vorlagen aus den kommunalen Ratsinformationssystemen von "+staedteTxt+filt+".\n\n"
+"Hier sind "+Math.min(r.length,CAP)+(r.length>CAP?" von "+r.length:"")+" Vorlagen (Format: [Stadt, Nummer, Datum, Art, Dienststelle] Betreff):\n\n"
+list+"\n\n"
+"Aufgabe:\n"
+"1. Identifiziere die 5-8 journalistisch relevantesten Vorlagen und begründe kurz, warum (Brisanz, Geld, Betroffenheit von Bürger:innen, Konflikt).\n"
+"2. Gruppiere die Vorlagen in inhaltliche Themencluster (auch kommunenübergreifend).\n"
+"3. Schlage pro Top-Vorlage eine konkrete Schlagzeile und einen Recherche-Angle vor.\n"
+"4. Nenne Vorlagen, die zusammen einen größeren Vorgang ergeben könnten (gleiches Thema/Vorhaben).";
}

document.getElementById("copy").onclick=()=>{
  navigator.clipboard.writeText(window.__PROMPT__||"");
  const b=document.getElementById("copy"); const t=b.textContent; b.textContent="✓ Kopiert!"; b.classList.add("ok");
  setTimeout(()=>{ b.textContent=t; b.classList.remove("ok"); },1300);
};

let qt; document.getElementById("q").oninput=e=>{ clearTimeout(qt); qt=setTimeout(()=>{ state.q=e.target.value; render(); },120); };
document.getElementById("dst").onchange=e=>{ state.dst=e.target.value; render(); };
document.getElementById("mfrom").onchange=e=>{ state.mfrom=e.target.value; render(); };
document.getElementById("mto").onchange=e=>{ state.mto=e.target.value; render(); };
document.getElementById("sort").onchange=e=>{ state.sort=e.target.value; render(); };
document.getElementById("reset").onclick=()=>{
  state.q="";state.staedte.clear();state.arten.clear();state.dst="";state.mfrom="";state.mto="";state.sort="date_desc";
  document.getElementById("q").value="";
  document.getElementById("mfrom").value="";document.getElementById("mto").value="";
  document.getElementById("sort").value="date_desc";
  stadtChips.querySelectorAll(".chip").forEach(c=>c.setAttribute("aria-pressed","false"));
  artChips.querySelectorAll(".chip").forEach(c=>c.setAttribute("aria-pressed","false"));
  rebuildDst();
  render();
};
rebuildDst();
render();
</script>
</body>
</html>
"""


def build():
    rows = load_rows()
    staedte = sorted({r["stadt"] for r in rows if r["stadt"]})
    # "Stand" = Abrufdatum (heute). Nicht das MAX-Freigabedatum, da Allris
    # auch künftige Sitzungstermine listen (sonst stünde hier ein Datum in der Zukunft).
    stand = date.today().isoformat()
    y, m, d = stand.split("-")
    stand_de = f"{d}.{m}.{y}"
    # Inline-Script-Kontext: HTML-sensible Sequenzen escapen, damit ein
    # gescraptes Feld (z.B. "</script>" in einem Betreff) nicht aus dem
    # <script>-Block ausbrechen kann (XSS). JSON bleibt valide.
    data_json = (json.dumps(rows, ensure_ascii=False)
                 .replace("</", "<\\/")
                 .replace("<!--", "<\\!--")
                 .replace(" ", "\\u2028")
                 .replace(" ", "\\u2029"))
    # Metadaten-Platzhalter ZUERST ersetzen, DATA zuletzt inlinen — so kann ein
    # gescraptes Feld, das zufällig "__STAND__" o.ä. enthält, das JSON nicht zerschießen.
    html = (TEMPLATE
            .replace("__CITYLIST__", ", ".join(staedte) if staedte else "—")
            .replace("__NCITIES__", str(len(staedte)))
            .replace("__STAND__", stand_de)
            .replace("__TOTAL__", str(len(rows)))
            .replace("/*__DATA__*/[]", data_json))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"vorlagen-explorer.html geschrieben: {len(rows)} Vorlagen, "
          f"{len(staedte)} Kommunen ({', '.join(staedte)}), Stand {stand_de}")


if __name__ == "__main__":
    build()
