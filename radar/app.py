"""Local web page for the radar: Radar, Rush, Packet, Questions, Lanes, Report.
Listens on 127.0.0.1 only."""
import datetime as dt
import html
import json
import re
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import cvs, db, facts, packet, pipeline, profile, settings, setup, sources

LOCK = threading.Lock()
STATE = {"running": False, "log": [], "jobs": {}}
e = html.escape

CSS = """
:root{color-scheme:light dark;--field:#8c8a84;--shade:rgba(0,0,0,.12);--w:948px;--bg:#f7f6f3;--card:#fff;--ink:#1b1b1a;--mute:#6b6a66;--line:#e3e1dc;--acc:#2f5bd3;--on-acc:#fff;--good:#1f7a4d;--warn:#a35a00;--bad:#b3261e;--chip:#eeede9}
@media (prefers-color-scheme:dark){:root{--field:#77756f;--shade:rgba(0,0,0,.6);--bg:#161615;--card:#201f1e;--ink:#ecebe8;--mute:#a19f9a;--line:#33322f;--acc:#7c9cff;--on-acc:#10131f;--good:#5cc28f;--warn:#e0a050;--bad:#ff8a80;--chip:#2b2a28}}
a{color:var(--acc)}section[id],[id=job]{scroll-margin-top:72px}summary{cursor:pointer}details>summary{margin-bottom:8px}
.card>h2:first-child,section.card>h2{margin-top:0}input[type=file]{max-width:100%}pre,dd,td,.t{overflow-wrap:anywhere}
.tw{overflow-x:auto}.tw td button{white-space:nowrap}.flash{border-color:var(--good)}.flash button{margin-left:8px}
a.btn{display:inline-block;background:none;border:1px solid var(--field);border-radius:8px;padding:6px 12px;color:var(--ink);text-decoration:none}
a.btn:hover,button:not(.p):not(.quiet):not(.x):not(.pill):hover{background:var(--chip)}
a.btn.p{background:var(--acc);border-color:var(--acc);color:var(--on-acc)}a.btn.p:hover{background:var(--acc)}
a.t:hover{text-decoration:underline}button.d{color:var(--bad);border-color:var(--bad)}
.pill{display:inline-block;padding:4px 12px;border-radius:99px;background:var(--chip);border:1.5px solid transparent;color:var(--ink);text-decoration:none;font-size:14px}
.pill:hover{border-color:var(--line)}
[hidden]{display:none!important}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,system-ui,'Segoe UI',sans-serif}
nav{padding:10px 16px;border-bottom:1px solid var(--line);background:var(--card);position:sticky;top:0;z-index:5}
nav .in{max-width:var(--w);margin:0 auto;display:flex;gap:4px;align-items:center;flex-wrap:wrap}
a:has(>button){text-decoration:none}.card .card{border:0;border-top:1px solid var(--line);border-radius:0;padding:14px 0 0;margin:14px 0 0;background:none}
code{overflow-wrap:anywhere}
.job .track{height:6px;background:var(--chip);border-radius:3px;margin:10px 0 6px;overflow:hidden}.job .track div{height:6px;background:var(--acc)}
@media (prefers-reduced-motion:no-preference){.job .track div{transition:width 1s linear}}
.job ol{list-style:none;padding:0;margin:6px 0 0}.job li{padding:2px 0;color:var(--mute)}.job li.now{color:var(--ink);font-weight:600}.job li.done{color:var(--good)}
nav b{margin-right:12px}nav a{color:var(--mute);text-decoration:none;padding:6px 10px;border-radius:8px;white-space:nowrap}nav a:hover{color:var(--ink);background:var(--chip)}
nav a.on{color:var(--ink);box-shadow:inset 0 -2px 0 var(--acc);border-radius:8px 8px 0 0}nav .tabs{display:flex;gap:2px;flex-wrap:wrap}nav .n{font-variant-numeric:tabular-nums}
nav .quiet{display:flex;gap:2px}nav .quiet a{font-size:13px;padding:6px 6px}#runstate:empty{display:none}#runstate{min-width:0;flex:0 1 auto;margin:0 6px}#runstate .pill{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:240px;font-variant-numeric:tabular-nums}nav b,nav .tabs,nav .quiet,nav .in>.m{flex:none;white-space:nowrap}
html{scroll-padding-top:72px}summary{padding:3px 0}.note button.x{min-width:24px;min-height:24px}.job li .m{font-weight:400}.job details{margin:6px 0 0}.job details>summary{margin:0;font-size:13px;color:var(--mute)}
#runstate>button{padding:4px 10px;font-size:14px;white-space:nowrap}.res{margin:0;display:flex;gap:8px 12px;flex-wrap:wrap;align-items:baseline}.res:focus{outline:none}.res .also{flex-basis:100%}
.views,.lanes{display:flex;gap:6px;flex-wrap:wrap;margin:0 0 12px}.pill .n{margin-left:6px;font-variant-numeric:tabular-nums;opacity:.85}
.vtabs{display:flex;gap:4px 18px;flex-wrap:wrap;margin:0 0 12px;border-bottom:1px solid var(--line)}.vtabs a{color:var(--mute);text-decoration:none;padding:6px 0;display:inline-block;margin-bottom:-1px}.vtabs a:hover{color:var(--ink)}
.vtabs a.on{color:var(--ink);font-weight:600;box-shadow:inset 0 -2px 0 var(--ink)}.vtabs .n{margin-left:6px;font-variant-numeric:tabular-nums}
.rhead{display:flex;flex-wrap:wrap;align-items:center;gap:6px 14px;margin:0 0 12px}.rhead h1{margin:0}.rhead .sp{flex:1}.rhead .go{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.farbox{display:inline-flex;gap:6px;align-items:center;font-size:14px;color:var(--ink);min-height:24px}.farbox input{width:24px;height:24px;margin:0;accent-color:var(--acc)}
.skip{position:absolute;left:8px;top:-60px;z-index:20;background:var(--card);padding:8px 12px;border-radius:8px;border:1px solid var(--line)}.skip:focus{top:8px}
.docrow{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:baseline;padding:6px 0;border-bottom:1px solid var(--line)}.docrow b{min-width:5.5rem}.docrow .sep{color:var(--mute)}.docrow a{display:inline-block;padding:3px 0}
.cvrow b{min-width:14rem}.cvrow .m{min-width:8.5rem}.cvrow .old{flex-basis:100%}
.keyfold{margin:0;font-size:13px}.keyfold>summary{color:var(--mute);margin:0}.keyfold[open]{flex-basis:100%}.keyfold dl{grid-template-columns:auto 1fr;margin:6px 0}.keyfold kbd{margin:0}
.ph .row:has(.hstate){flex-wrap:wrap}.person{margin:8px 0 6px}.person p{margin:2px 0}.pname b{font-size:17px;margin-right:6px}.acts.fuacts{margin:4px 0 0;gap:2px 4px}.fuacts button{padding:3px 8px;font-size:14px}.hstate{display:flex;flex-direction:column;align-items:flex-end;gap:6px}.hstate .acts{margin:0;justify-content:flex-end}@media (max-width:620px){.hstate{align-items:flex-start;flex-basis:100%}.hstate .acts{justify-content:flex-start}}
.rr{padding:10px 16px;margin:0 0 8px;display:grid;grid-template-columns:minmax(0,1fr) auto auto;grid-template-areas:"t f a" "w w w" "r r r";column-gap:12px;align-items:center}
.rr>h3{grid-area:t;margin:0;font-size:16px;line-height:1.35;min-width:0;overflow-wrap:anywhere}.rr>.fit{grid-area:f;margin:0}.rr>.acts{grid-area:a;margin:0;flex-wrap:nowrap;gap:6px}.rr>.where{grid-area:w}.rr>.read{grid-area:r}
.rr>.acts>button,.rr>.acts>.btn,.rr>.acts summary{padding:4px 10px;font-size:14px}.rr .where a.out{white-space:nowrap;padding:2px 0;display:inline-block}
.rr h3 a{color:var(--ink);text-decoration:none}.rr h3 a:hover{text-decoration:underline}.rr .where{margin:2px 0 0;font-size:13px;color:var(--mute)}.rr .co{color:var(--ink)}
.rr dl{max-width:80ch}.rr details.read{margin:4px 0 0;min-width:0}.rr details.read>summary{margin:0;display:flex;gap:6px;list-style:none;font-size:14px;max-width:80ch}.rr details.read>summary::-webkit-details-marker{display:none}
.rr details.read>summary::before{content:"▸";color:var(--mute);flex:none}.rr details.read[open]>summary::before{content:"▾"}
.rr .why{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:1;overflow:hidden;min-width:0}.rr details.read[open] .why{-webkit-line-clamp:unset}
.rr.gone{display:block;padding:10px 16px;border-left:3px solid var(--good)}.filters{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:0 0 12px}.filters .lanes{margin:0;min-width:0}
@media (max-width:720px){.rr{grid-template-columns:minmax(0,1fr) auto;grid-template-areas:"t f" "w w" "r r" "a a"}.rr>.acts{margin-top:8px}.rr .why{-webkit-line-clamp:2}.filters .lanes{flex:1 1 100%}}.chip.v{margin-left:6px;white-space:nowrap}.chip.v.far{color:var(--warn)}.chip.v.open{color:var(--good)}.old{color:var(--warn)}
details.menu{position:relative;display:inline-block}details.menu>summary{list-style:none;margin:0;background:none;border:1px solid transparent;border-radius:8px;padding:6px 8px;color:var(--acc)}details.menu>summary:hover{text-decoration:underline}details.menu>summary::-webkit-details-marker{display:none}
details.menu .list{position:absolute;z-index:4;left:0;top:calc(100% + 4px);background:var(--card);border:1px solid var(--line);border-radius:10px;box-shadow:0 8px 24px var(--shade);padding:6px;display:flex;flex-direction:column;min-width:230px;max-width:min(300px,86vw)}
details.menu.up .list{top:auto;bottom:calc(100% + 4px)}.rush details.menu,.acts details.menu{margin:0}details.menu .list button{background:none;border:0;text-align:left;padding:8px 10px;border-radius:6px}details.menu .list button:hover,details.menu .list button:focus-visible{background:var(--chip)}details.menu .list .m{padding:2px 10px}
details.grp>summary{margin:24px 0 8px}details.grp>summary h2,section.grp>h2{display:inline;margin:0}section.grp>h2{display:block;margin:12px 0 8px}.div{display:flex;align-items:center;gap:10px;color:var(--mute);font-size:13px;margin:16px 0 8px}.div::after{content:"";flex:1;border-top:1px solid var(--line)}
.drop{display:flex;gap:12px;align-items:center;padding:8px 0;border-bottom:1px solid var(--line)}.drop>span:first-child{flex:1;min-width:0}.drop [data-res]{flex:none;max-width:60%}
details.why>summary b{font-weight:600;margin-right:8px}details.why[open]>summary{margin-bottom:4px}::placeholder{color:var(--mute);opacity:1}
nav .sp{flex:1}main{max-width:calc(var(--w) + 32px);margin:0 auto;padding:20px 16px 60px}h1{font-size:22px;margin:4px 0 16px}h2{font-size:16px;margin:24px 0 8px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:0 0 12px}
.row{display:flex;gap:12px;align-items:baseline;flex-wrap:wrap}.t{font-weight:600;font-size:16px;color:var(--ink);text-decoration:none}.m{color:var(--mute);font-size:13px}
.fit{margin-left:auto;font-weight:700;font-variant-numeric:tabular-nums}.chip{display:inline-block;font-size:13px;color:var(--mute)}
.chip.v::before,.chip.ps::before,.chip.st::before,.chip.due::before,.chip.warn::before{content:"";display:inline-block;width:6px;height:6px;border-radius:50%;background:currentColor;margin-right:5px;vertical-align:2px}
dl{display:grid;grid-template-columns:110px 1fr;gap:4px 12px;margin:10px 0 0}dt{color:var(--mute);font-size:13px}dd{margin:0}
button,select,input,textarea{font:inherit;color:inherit}button{background:none;border:1px solid var(--field);border-radius:8px;padding:6px 12px;cursor:pointer;color:var(--ink)}
button.p{background:var(--acc);border-color:var(--acc);color:var(--on-acc)}button:disabled{opacity:.5;cursor:not-allowed}.acts{display:flex;gap:8px;margin-top:12px;flex-wrap:wrap;align-items:center}
select,input,textarea{background:var(--bg);border:1px solid var(--field);border-radius:8px;padding:6px 8px}select{max-width:100%}textarea{width:100%;min-height:60px;field-sizing:content;max-height:40vh}:focus-visible{outline:2px solid var(--acc);outline-offset:2px}h3{font-size:14px;font-weight:600;margin:18px 0 6px}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line)}th{color:var(--mute);font-weight:500;vertical-align:bottom}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap;overflow-wrap:normal}td.nw,th.nw{white-space:nowrap;overflow-wrap:normal}.pill.on,.pill.on:hover{background:var(--card);color:var(--ink);border-color:var(--ink)}.bar{height:8px;background:var(--acc);border-radius:4px}.empty{color:var(--mute);padding:30px 0;text-align:center}
.note{display:flex;gap:10px;align-items:baseline;background:var(--card);border:1px solid var(--line);border-left:3px solid var(--acc);border-radius:8px;padding:10px 14px;margin:0 0 12px}.note.good{border-left-color:var(--good)}.note.warn{border-left-color:var(--warn)}.note.bad{border-left-color:var(--bad)}.note>span{flex:1}.note button.x{padding:0 8px;line-height:1.4}.note.float{position:fixed;bottom:max(24px,env(safe-area-inset-bottom));left:50%;transform:translateX(-50%);z-index:9;width:max-content;max-width:min(640px,92vw);box-shadow:0 8px 24px var(--shade)}.flag{border-left:3px solid var(--bad);padding-left:10px}.gap{border-left:3px solid var(--warn);padding-left:10px}.ok{border-left:3px solid var(--good);padding-left:10px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px;margin:0 0 12px}.stats .card{margin:0}.stat b{display:block;font-size:22px}pre{white-space:pre-wrap;font-size:13px;color:var(--mute)}
.ph{margin:0 0 14px}.ph .row{flex-wrap:nowrap;align-items:baseline}.ph h1{margin:4px 0 0;min-width:0}.ph p{margin:4px 0 0}.fit{white-space:nowrap}.step h2{display:flex;gap:10px;align-items:center;margin:0 0 10px;scroll-margin-top:72px}.step .n{display:inline-grid;place-items:center;flex:none;width:24px;height:24px;border-radius:99px;background:var(--chip);color:var(--ink);font-size:13px;font-weight:600}.step.now .n{background:var(--acc);color:var(--on-acc)}.step.done .n{background:none;border:1px solid var(--good);color:var(--good)}.step.later>h2{color:var(--mute)}.gaps{margin:0;padding-left:18px}details.card>pre{font:inherit;font-size:14px;color:var(--ink);max-width:72ch}
.rewrites{padding-left:18px}.rewrites li{margin:0 0 10px}.rush .sub{margin-top:16px}.rush details{margin-top:12px}.rush h3{margin:0 0 6px}.rush .answers>div{display:grid;grid-template-columns:1fr auto;gap:2px 12px;align-items:start;margin:10px 0}.rush .answers button{margin:0}
textarea.letter{min-height:260px;max-width:72ch;display:block;margin-top:6px}.rush label.m{display:block}.rush .acts label.m{display:inline}
.rush-bar{position:sticky;bottom:0;z-index:3;display:flex;flex-wrap:wrap;gap:8px;align-items:center;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 16px;margin-top:12px;bottom:8px;box-shadow:0 -8px 24px var(--shade)}
.rush-bar .sp{flex:1}kbd{font:12px ui-monospace,Menlo,monospace;color:inherit;border:1px solid currentColor;border-bottom-width:2px;border-radius:4px;padding:0 4px;opacity:.75}
html:has(.rush-bar){scroll-padding-bottom:112px}
.queue{list-style:none;margin:0;padding:0}.queue li{display:flex;flex-wrap:wrap;gap:4px 12px;align-items:center;padding:10px 0;border-bottom:1px solid var(--line)}.queue li:last-child{border-bottom:0}
.queue li>a{flex:1 1 280px;min-width:0;text-decoration:none;color:var(--ink)}.queue li>a .t{display:block;overflow-wrap:anywhere}.queue li>a:hover .t{text-decoration:underline}.queue .fit{margin-left:0}
.chip.ps{white-space:nowrap}.chip.ps.ready{color:var(--good)}.chip.ps.ask,.chip.ps.stale,.chip.due{color:var(--warn)}
.chip.due{margin-left:6px;white-space:nowrap}button.quiet{background:none;border-color:transparent;color:var(--acc);padding-left:8px;padding-right:8px}button.quiet:hover,a.btn.quiet:hover{text-decoration:underline}a.btn.quiet{border-color:transparent;color:var(--acc);padding-left:8px;padding-right:8px}a.btn.quiet:hover{background:none}
details.step>summary{list-style:none;margin:0}details.step>summary::-webkit-details-marker{display:none}details.step>summary h2{margin:0;flex-wrap:wrap}details.step[open]>summary h2{margin-bottom:10px}
details.step>summary h2::after{content:"▸";color:var(--mute);margin-left:auto}details.step[open]>summary h2::after{content:"▾"}.step h2 .sum,.step h2 .st{font-weight:400}
.lead{margin:12px 0 4px}.lead p{margin:0 0 8px;max-width:72ch}.lead .hl{font-size:17px;font-weight:600}.rush .letter-read>p,.rush details>p,.rewrites li{max-width:72ch}
textarea.letter{max-height:none}.step pre{font:inherit;font-size:14px;color:var(--ink);max-width:72ch}.rush .foot{border-top:1px solid var(--line);padding-top:10px;margin-top:16px}
.rush .answers button{min-width:5.5em}.rush [data-need] input{display:block;margin-top:4px}[data-need]>.said{grid-column:1/-1}[data-need]>.said:empty{display:none}.rush details.unset>summary{font-size:14px}table.apps td{vertical-align:top}table.apps select{max-width:12em}table.apps .nrow td{background:var(--bg)}table.apps tbody+tbody tr:first-child td{border-top:1px solid var(--line)}
details.card:not(.step)>summary h2{display:inline;margin:0;font-size:16px}.due .drop [data-res]{margin:0;flex:none;max-width:60%;justify-content:flex-end}
@media (max-width:620px){table.apps thead{display:none}table.apps,table.apps tbody,table.apps tr,table.apps td{display:block;width:auto}table.apps tbody{border-bottom:1px solid var(--line);padding:8px 0}
 table.apps td,table.apps tbody+tbody tr:first-child td{border:0;padding:3px 0}table.apps tr:first-child{display:grid;grid-template-columns:1fr 1fr;gap:4px 12px}table.apps tr:first-child td:first-child{grid-column:1/-1}
 table.apps td[data-l]:not(:first-child)::before{content:attr(data-l);display:block;color:var(--mute);font-size:12px}table.apps .nrow td{padding:8px}.due .drop,.step .note{flex-wrap:wrap}.step .note>span{flex:1 1 100%}.due .drop [data-res]{max-width:none;justify-content:flex-start;flex:1 1 100%;min-width:0;flex-wrap:wrap}}
@media (min-width:901px){nav .in{flex-wrap:nowrap}nav .tabs{flex-wrap:nowrap}nav a{padding:6px 8px}nav a.on{font-weight:600}}
nav .brk{display:none}@media (max-width:900px){html{scroll-padding-top:12px}nav{position:static}nav .in{flex-wrap:wrap;row-gap:4px}nav .brk{display:block;order:2;flex-basis:100%;height:0}nav .tabs{display:contents}nav .tabs a{order:3}nav .quiet{order:3;margin-left:auto;flex:none;white-space:nowrap}nav a,nav b,nav span{white-space:nowrap}.bar-sticky{top:0!important}}
@media (max-width:900px){.note.float{top:auto;bottom:96px}}@media (max-width:520px){nav .wide{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}nav a{padding:6px 8px}.views .pill{padding:6px 9px}.lanes{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;-webkit-mask-image:linear-gradient(to right,#000 85%,transparent);mask-image:linear-gradient(to right,#000 85%,transparent)}.lanes .pill{white-space:nowrap}.rr{padding:12px 14px}dl{grid-template-columns:1fr}dt{margin-top:6px}.keyfold{display:none}input,select,textarea{font-size:16px}.stats{grid-template-columns:1fr 1fr}}
.q-item>p.m{margin:4px 0}.q-item .row{flex-wrap:wrap}input.short{width:100%;max-width:22rem}.q-item .res{margin-top:6px}.q-item>input,.q-item>textarea{margin:4px 0}
.alist{border-top:1px solid var(--line);margin:0 0 8px}.arow{display:grid;grid-template-columns:minmax(8rem,13rem) 1fr auto;gap:2px 12px;align-items:baseline;padding:8px 0;border-bottom:1px solid var(--line)}
.arow>.t{font-size:15px}.arow .aval{min-width:0;overflow-wrap:anywhere}.arow .sc{display:block}.arow>.said,.arow>.aedit{grid-column:1/-1}.arow>.said:empty,.fact>.said:empty{display:none}
.fbar{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;margin:0 0 12px}.fbar input{flex:1 1 200px;max-width:24rem}.fbar .views{margin:0}button.pill{border-color:transparent}
.fact .ft{display:flex;gap:8px;align-items:baseline}.fact .fx{flex:1;min-width:0;overflow-wrap:anywhere}.fact.head .fx{font-weight:600}#facts .fact .meta,#held .fact .meta{margin:2px 0 0}
.fact .fa{flex:none;display:flex;gap:2px}.fact .fa button{padding:2px 8px}.fgroup .fact:not(.head){padding-left:16px}.fgroup .fact.head:not(:only-child){border-bottom:0}
button.quiet.d{border-color:transparent;color:var(--mute)}button.quiet.d:hover,button.quiet.d:focus-visible{color:var(--bad)}button.fold{font-size:13px;padding:2px 8px;margin:0 0 4px 8px}.fedit{margin:6px 0}.fedit label{display:block;margin:6px 0 2px}#held .fact{border-bottom:0}
@media (max-width:520px){.arow{grid-template-columns:1fr auto}.arow .aval{grid-column:1/-1;grid-row:2}.fact .ft{flex-wrap:wrap}.fact .fx{flex-basis:100%}.fact .fa{margin:2px 0 0 auto}.fgroup .fact:not(.head){padding-left:10px}}
.kinds{border-top:1px solid var(--line);margin-top:12px}.kind{padding:10px 0;border-bottom:1px solid var(--line)}.kind:last-child{border-bottom:0}.kind.flash{box-shadow:inset 3px 0 0 var(--good);padding-left:12px}
.krow{display:flex;gap:8px 12px;align-items:center;flex-wrap:wrap}.krow h3{margin:0;font-size:15px;flex:1 1 14rem;min-width:0;overflow-wrap:anywhere}.krow h3:focus{outline:none}.krow select{width:10.5rem}
.krow .lopen{min-width:4.5rem;font-size:14px;font-variant-numeric:tabular-nums;display:inline-block;padding:2px 0;line-height:20px}
.opts input[type=checkbox],.opts input[type=radio]{width:24px;height:24px;margin:0;flex:none;accent-color:var(--acc)}.card .opts label{align-items:flex-start;line-height:24px}.kind>.said{margin:6px 0 0}.kind>.said:empty{display:none}.ledit{margin:10px 0 4px;padding:12px 0 0;border-top:1px dashed var(--line)}
details.addkind{margin:10px 0 4px}details.addkind[open]{border:1px solid var(--line);border-radius:10px;padding:10px 12px}details.addkind>summary{color:var(--acc);font-weight:600;margin:0}details.addkind[open]>summary{margin-bottom:10px}
input.num{width:6.5rem}input.mid{max-width:28rem}.q input[type=text]{max-width:36rem}.q input.short{max-width:14rem}[data-pc].bad{color:var(--bad);font-weight:600}
ul.tags{list-style:none;padding:0;margin:6px 0 8px;display:flex;flex-wrap:wrap;gap:6px}ul.tags li{display:inline-flex;align-items:center;gap:2px;background:var(--chip);border-radius:4px;padding:2px 2px 2px 8px;font-size:14px}
ul.tags button.x{background:none;border:0;padding:0 6px;min-width:24px;min-height:24px;color:var(--mute);border-radius:99px;line-height:1}ul.tags button.x:hover{color:var(--bad);background:var(--card)}
.tagadd{display:flex;gap:8px;max-width:28rem}.tagadd input{flex:1;min-width:0}
ul.reasons{list-style:none;padding:0;margin:0 0 8px}ul.reasons li{display:grid;grid-template-columns:minmax(0,1fr) 4.5rem 6rem minmax(9rem,15rem);gap:4px 12px;align-items:center;padding:6px 0;border-bottom:1px solid var(--line)}
ul.reasons .n{text-align:right;font-variant-numeric:tabular-nums}ul.reasons .track{display:block;height:8px;background:var(--chip);border-radius:4px;overflow:hidden}ul.reasons .bar{display:block}
table.runs td,table.runs th{vertical-align:top}table.runs td.why{min-width:14rem}table.runs td.why details>summary{margin:0;font-size:13px;color:var(--mute)}
table.funnel th[scope=row]{color:var(--ink);font-weight:600}table.funnel tr:first-child th:last-child{white-space:normal;width:6.5rem}table.funnel th[scope=row] .m{display:block;font-weight:400}tr.total th,tr.total td{color:var(--ink);font-weight:700;border-top:2px solid var(--line)}
.tw.more{box-shadow:inset -14px 0 10px -12px var(--shade)}
@media (max-width:620px){ul.reasons li{grid-template-columns:minmax(0,1fr) auto}ul.reasons .track{grid-column:1/-1}ul.reasons li>.m{grid-column:1/-1}
 table.runs thead{display:none}table.runs,table.runs tbody,table.runs tr{display:block}table.runs tbody{border-bottom:1px solid var(--line);padding:8px 0}
 table.runs td{display:inline;border:0;padding:0;text-align:left;white-space:normal;min-width:0!important}table.runs td.when,table.runs td.why,table.runs td.flag{display:block}
 table.runs td.when{font-weight:600}table.runs td.why{margin-top:4px}table.runs td.flag{padding-left:10px;margin-top:6px}
 table.runs td[data-s]::after{content:" " attr(data-s)}table.runs td.n+td.n::before{content:" → ";color:var(--mute)}table.runs td.cost::before{content:" · "!important}table.runs td.why::before{content:"Most dropped for: ";color:var(--mute)}.krow h3{flex-basis:100%}
 .krow select{width:9.5rem}.krow .lopen{min-width:0}.krow>button{margin-left:auto}}.krow>button{min-width:4.5rem}
"""

JS = """
function say(text,tone,undo,keep,onclose){   // one note at a time; it leaves after 5 s (not while pointed at or focused), errors stay until ×
 const d=document.createElement('div');d.className='note float '+(tone||'good');d.setAttribute('role',tone==='bad'?'alert':'status');
 const s=document.createElement('span');s.textContent=text+' ';d.append(s);[].concat(undo||[]).forEach(u=>s.append(u,' '));
 const x=document.createElement('button');x.className='x';x.setAttribute('aria-label','Close');x.textContent='×';x.onclick=()=>{d.remove();if(onclose)onclose()};d.append(x);
 document.querySelectorAll('.note.float').forEach(o=>o.remove());document.body.append(d);
 if(tone!=='bad'){let t;const stop=()=>clearTimeout(t),go=()=>{stop();t=setTimeout(()=>{if(d.contains(document.activeElement))return;d.remove();if(onclose)onclose()},5000)};
  d.addEventListener('mouseenter',stop);d.addEventListener('mouseleave',go);d.addEventListener('focusin',stop);d.addEventListener('focusout',go);go()}
 return d}
function showUpdate(html){   // once per message: Job Radar updated itself, or a new version is out
 if(!html)return;try{if(localStorage.getItem('upd')===html)return;localStorage.setItem('upd',html)}catch(_){}
 const d=say('','good');d.querySelector('span').innerHTML=html}
function leaveRow(row,text,undo,more){   // a Radar row leaves the list; one note says what happened, with Undo
 const all=[...document.querySelectorAll('.rr[data-row]')],i=all.indexOf(row);
 const near=all.slice(i+1).concat(all.slice(0,i).reverse()).find(r=>!r.hidden&&r!==row);
 row.hidden=true;let d=null;const els=(more||[]).slice();
 if(undo){const u=document.createElement('button');u.textContent='Undo';u.setAttribute('aria-label','Undo: '+text);
  u.onclick=async()=>{u.disabled=true;if(await undo()){row.hidden=false;row.querySelectorAll('[disabled]').forEach(x=>x.disabled=false);if(d)d.remove();
   const f=row.querySelector('h3 a');if(f)f.focus()}else u.disabled=false};els.unshift(u)}
 d=say(text,'good',els,true);const f=near&&near.querySelector('h3 a');if(f)f.focus({preventScroll:false});return d}
function said(el,text){let t=el.parentNode.querySelector('.said');if(!t){t=document.createElement('span');t.className='m said';t.setAttribute('role','status');el.after(t)}
 t.textContent=text;clearTimeout(t._t);t._t=setTimeout(()=>t.textContent='',5000)}
async function post(u,b){let r;try{r=await fetch(u,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(b||{})})}
 catch(_){say('Job Radar is not running. Double-click setup.command in the Job Radar folder to open it again.','bad');return null}
 if(!r.ok){const t=await r.text();let m=t;try{m=JSON.parse(t).error||t}catch(_){}say(m,'bad');return null}return r.json()}
function stored(k){try{const v=JSON.parse(sessionStorage.getItem(k)||'null');return Array.isArray(v)?v:v&&v.items?v:v?[v]:[]}catch(_){return []}}
function flash(text,undo,who){   // a note for the next page, with its Undo
 const l=[{text,undo,who}];   // one note at most: the newest
 try{sessionStorage.setItem('flash',JSON.stringify(l))}catch(_){}}
const UNDO={save:'unsave',dismiss:'restore',applied:'unapply',unapply:'applied',unsave:'save'};
const DONE={save:'saved. It is in To apply.',dismiss:'marked not interested. It is under Not interested on the Radar.',
 applied:'marked as applied: follow up in 10 days, under Applied.',unapply:'back in To apply, not applied.',unsave:'removed from To apply. It is back on the Radar.'};
const BACK={saved:'back in To apply.',applied:'back in Applied.',scored:'back on the Radar.',new:'back on the Radar; it is scored in the next search.'};
const K={scored:'open',new:'',saved:'saved',applied:'applied',dismissed:'dismissed',filtered:'dropped'};
function bump(k,d){if(k)document.querySelectorAll('[data-count="'+k+'"]').forEach(x=>{const v=Math.max(0,+x.textContent.replace(/\\D/g,'')+d);x.textContent=v.toLocaleString('en-US');
 const h=x.closest('[data-hide0]');if(h)h.hidden=!v})}   // a count that reaches 0 hides what only it explains ("· 0 due")
function moved(row,was,now,sign){if(was===now)return;bump(K[was],-sign);bump(K[now],sign);(row.dataset.keys||'').split(' ').forEach(k=>bump(k,-sign))}
function unsaved(){return [...document.querySelectorAll('main textarea')].some(x=>x.value.trim()!==x.defaultValue.trim())}
function result(row,text,undo,more){   // the row becomes one line that says what happened, with Undo; Undo puts the row back as it was
 const box=row.querySelector('[data-res]')||row,old=box.innerHTML,p=document.createElement('p');p.className='res';p.setAttribute('role','status');p.tabIndex=-1;
 const s=document.createElement('span');s.textContent=text;p.append(s);(more||[]).forEach(x=>p.append(x));
 if(undo){const u=document.createElement('button');u.textContent='Undo';u.setAttribute('aria-label','Undo: '+text);u.onclick=async()=>{u.disabled=true;
  if(await undo()){box.innerHTML=old;row.classList.remove('gone');box.querySelectorAll('[disabled]').forEach(x=>x.disabled=false);
   const f=box.querySelector('button,summary');if(f)f.focus()}else u.disabled=false};p.append(u)}
 box.innerHTML='';box.append(p);if(box===row)row.classList.add('gone');p.focus({preventScroll:true});return p}
function twMark(){document.querySelectorAll('.tw:not(.more)').forEach(w=>{if(!w.clientWidth||w.scrollWidth<=w.clientWidth+1)return;   // a table wider than the screen: reachable by keyboard, with a cue at the edge
 const t=w.querySelector('table');w.tabIndex=0;w.setAttribute('role','region');w.setAttribute('aria-label',(t&&t.getAttribute('aria-label')||'Table')+', scrolls sideways');w.classList.add('more')})}
addEventListener('DOMContentLoaded',twMark);document.addEventListener('toggle',()=>setTimeout(twMark),true);
function link(text,href){return Object.assign(document.createElement('a'),{textContent:text,href})}
function nm(c){return c?(c.dataset.title||'')+(c.dataset.company?', '+c.dataset.company:''):''}   // "Title, Company": several roles share a title
async function fb(id,action,el,reason){reason=reason||'';const row=el.closest('[data-row]');
 const m=el.closest('details.menu');if(m)m.open=false;
 if(!row&&(action==='applied'||action==='dismiss')&&unsaved()&&!confirm('You have text that is not saved (the letter or the pasted questions). Leave it?'))return;
 el.disabled=true;const r=await post('/api/feedback',{id,action,reason});if(!r){el.disabled=false;return}
 const c=el.closest('[data-title]'),t=c&&!(row&&row.querySelector('[data-res]'))?'“'+nm(c)+'” ':'';   // a row that keeps its title needs no name
 const w=x=>(t?t+(/^back/.test(x)?'is ':''):'')+(t?x:x[0].toUpperCase()+x.slice(1));
 const done=action==='restore'?BACK[r.status]||BACK.scored:action==='applied'&&r.follow_up?'marked as applied: follow up on '+r.follow_up+', under Applied.'
  :action==='dismiss'?'marked not interested: '+reason+'.':DONE[action];
 if(!row){const u=action==='restore'&&['dismissed','filtered'].includes(r.was.status)?{id,action:'unrestore',was:r.was}:UNDO[action]?{id,action:UNDO[action]}:null;
  flash(w(done)+(action==='dismiss'?' It is under Not interested on the Radar.':''),u,nm(c));
  const bar=document.querySelector('.rush-bar[data-next]');   // from the queue: on to the next role
  if(bar&&['applied','dismiss','unsave'].includes(action)){location.href=bar.dataset.next;return}scrollTo(0,0);location.reload();return}
 moved(row,r.was.status,r.status,1);
 let undo=null;
 if(action==='restore'&&['dismissed','filtered'].includes(r.was.status))undo=async()=>{const u=await post('/api/feedback',{id,action:'unrestore',was:r.was});if(u)moved(row,r.was.status,r.status,-1);return u};
 else if(UNDO[action])undo=async()=>{const u=await post('/api/feedback',{id,action:UNDO[action]});if(u)moved(row,r.was.status,r.status,-1);return u};
 const co=c&&c.dataset.company,more=action==='restore'?[link('Open it','/job/'+id)]:action==='dismiss'&&reason==='company'&&co?[avoidBtn(id,co)]:[];
 if(row.classList.contains('rr')){leaveRow(row,w(done),undo,more);return}
 result(row,w(done),undo,more)}
function avoidBtn(id,co){const b=document.createElement('button');b.className='quiet';b.textContent='Also avoid '+co;
 b.setAttribute('aria-label','Also avoid '+co+' from now on: its roles never reach your Radar');b.onclick=()=>avoidCo(id,b,co);return b}
async function avoidCo(id,el,co){   // the company on your avoid list; its other open roles dropped, each saying so on its own line; one Undo takes it all back
 el.disabled=true;const r=await post('/api/feedback',{id,action:'avoid'});if(!r){el.disabled=false;return}
 const n=(r.ids||[]).length,others=[];
 (r.ids||[]).forEach(x=>{const o=document.querySelector('[data-row][data-id="'+x+'"]');if(!o||o.classList.contains('gone'))return;
  others.push([o,o.innerHTML,o.className]);moved(o,(r.undo.was||{})[x]||'scored','filtered',1);if(o.classList.contains('rr'))o.hidden=true;else result(o,'“'+nm(o)+'” dropped: '+co+' is on your avoid list.')});
 const text=co+' is on your avoid list from now on'+(n?', and its '+n+' other open role'+(n===1?' was':'s were')+' dropped':'')+'. ';
 const box=document.createElement('span');box.setAttribute('role','status');box.append(text,link('Change it under Search, Where and level','/search#avoid'),' ');
 const u=document.createElement('button');u.textContent='Undo';u.setAttribute('aria-label','Undo: '+text);
 u.onclick=async()=>{u.disabled=true;if(!await post('/api/feedback',{id,action:'unavoid',undo:r.undo})){u.disabled=false;return}
  others.forEach(([o,h,k])=>{o.innerHTML=h;o.className=k;o.hidden=false;moved(o,(r.undo.was||{})[o.dataset.id]||'scored','filtered',-1)});
  const again=el.closest('[data-row]')?avoidBtn(id,co):el;el.disabled=false;box.replaceWith(again);again.focus();
  };
 box.append(u);el.replaceWith(box);const res=box.closest('.res');if(res){box.className='also';res.append(box)}u.focus()}   // its own line, below the row's own Undo
function keepView(href){const u=new URL(href,location.href),k=new URLSearchParams();['lane','far'].forEach(x=>{const v=u.searchParams.get(x);if(v)k.set(x,v)});
 document.cookie='radarview_'+location.port+'='+encodeURIComponent(k.toString())+';path=/;max-age=31536000;samesite=strict'}
document.addEventListener('click',ev=>{const a=ev.target.closest('.filters a.pill,a.keepview');if(a)keepView(a.href)});   // the Radar's filter is remembered for the next visit
function farGo(x){const h=x.dataset.href;keepView(h);location.href=h}
document.addEventListener('click',ev=>{document.querySelectorAll('details.menu[open]').forEach(d=>{if(!d.contains(ev.target))d.open=false})});
document.addEventListener('keydown',ev=>{if(ev.key!=='Escape')return;const d=document.querySelector('details.menu[open]');if(d){d.open=false;d.querySelector('summary').focus()}});
document.addEventListener('toggle',ev=>{const d=ev.target;if(!d.classList||!d.classList.contains('menu'))return;   // the reasons open upwards when there is no room below
 if(d.open){const l=d.querySelector('.list');d.classList.remove('up');const below=innerHeight-d.getBoundingClientRect().bottom;if(l&&below<l.offsetHeight+12&&d.getBoundingClientRect().top>below)d.classList.add('up')}},true);
document.addEventListener('focusout',ev=>{const d=ev.target.closest&&ev.target.closest('details.menu[open]');if(d&&ev.relatedTarget&&!d.contains(ev.relatedTarget))d.open=false});
document.addEventListener('toggle',ev=>{const d=ev.target;if(d.open&&d.classList&&d.classList.contains('read'))document.querySelectorAll('details.read[open]').forEach(o=>{if(o!==d)o.open=false})},true);
if(document.querySelector('.rush-bar')&&'scrollRestoration' in history)history.scrollRestoration='manual';
if(location.pathname==='/rush'&&/^#(applied|finished|app-)/.test(location.hash))location.replace('/applied'+location.hash);   // old /saved#applied links
document.addEventListener('click',ev=>{const a=ev.target.closest('a[data-key=s]');if(!a)return;
 if(unsaved()&&!confirm('You have text that is not saved (the letter or the pasted questions). Leave it?')){ev.preventDefault();return}
 try{const l=JSON.parse(sessionStorage.getItem('skipped')||'[]');l.push(a.dataset.id);sessionStorage.setItem('skipped',JSON.stringify(l.slice(-300)))}catch(_){}});
document.addEventListener('click',ev=>{if(ev.target.closest('[data-start]'))try{sessionStorage.removeItem('skipped')}catch(_){}});
function queueMarks(){const q=document.querySelector('.queue');if(!q)return;let sk=[],at='';try{sk=JSON.parse(sessionStorage.getItem('skipped')||'[]');at=sessionStorage.getItem('rushAt')||''}catch(_){}
 sk.forEach(id=>{const li=q.querySelector('[data-id="'+id+'"]');if(li&&!li.querySelector('.sk')){const c=document.createElement('span');c.className='chip st sk';c.textContent='skipped';li.append(c)}});
 const li=at&&q.querySelector('[data-id="'+at+'"]'),r=document.getElementById('resume');
 if(li&&li!==q.firstElementChild&&r){r.hidden=false;r.append('or ',link('continue with '+nm(li),'/rush?at='+encodeURIComponent(at)))}}
function keysOn(){try{return localStorage.getItem('keys')!=='off'}catch(_){return true}}
function keysShow(on){const b=document.getElementById('keys');if(b)b.checked=on;document.documentElement.classList.toggle('nokeys',!on)}
function keysToggle(){const on=!keysOn();try{localStorage.setItem('keys',on?'on':'off')}catch(_){}keysShow(on)}
function pkKey(sec){const c=sec&&sec.querySelector('[data-pk]');return c?'pk:'+c.dataset.pk:''}
function pkGet(k){try{return JSON.parse(localStorage.getItem(k)||'{}')}catch(_){return {}}}
function pkShow(sec){const k=pkKey(sec);if(!k)return;const v=pkGet(k),need=[...sec.querySelectorAll('[data-pdf]')].map(a=>a.dataset.pdf);
 if(!(v.ok||need.length&&need.every(x=>v[x])))return;   // ticked only once you said it looks right, or opened both PDFs
 sec.classList.remove('now');sec.classList.add('done');const h=sec.querySelector('h2'),n=h&&h.querySelector('.n');if(n)n.textContent='✓';
 if(h&&!h.querySelector('.st')){const s=document.createElement('span');s.className='m st';s.textContent=' (checked)';h.append(s)}
 const c=sec.querySelector('.check');if(c)c.innerHTML='<span class=m>You checked this packet. A rebuild asks you again.</span>';
 const s3=document.getElementById('s3');if(s3&&!s3.classList.contains('later'))s3.classList.add('now');barFill()}
function barFill(){   // one filled button: Looks right until the packet is checked, then I applied; the letter's Save while it is changed
 const d=[...document.querySelectorAll('textarea.letter')].some(t=>t.value.trim()!==t.defaultValue.trim()),s2=document.getElementById('s2'),ok=!!(s2&&s2.classList.contains('done'));
 document.querySelectorAll('.check button').forEach(b=>b.classList.toggle('p',!d));
 document.querySelectorAll('.rush-bar [data-primary="1"]').forEach(a=>a.classList.toggle('p',ok&&!d))}
function looksRight(b){const sec=b.closest('.step'),k=pkKey(sec),v=pkGet(k);v.ok=1;try{localStorage.setItem(k,JSON.stringify(v))}catch(_){}pkShow(sec);
 const h=sec.querySelector('h2');if(h){h.tabIndex=-1;h.focus({preventScroll:true})}}   // the button is gone: focus stays on its step
document.addEventListener('click',ev=>{const a=ev.target.closest('[data-pdf]');if(!a)return;const sec=a.closest('.step'),k=pkKey(sec);if(!k)return;
 const v=pkGet(k);v[a.dataset.pdf]=1;try{localStorage.setItem(k,JSON.stringify(v))}catch(_){}setTimeout(()=>pkShow(sec),0)});
addEventListener('DOMContentLoaded',()=>{document.querySelectorAll('.step [data-pk]').forEach(c=>pkShow(c.closest('.step')));keysShow(keysOn());queueMarks();
 const ra=document.querySelector('[data-at]');if(ra)try{sessionStorage.setItem('rushAt',ra.dataset.at)}catch(_){}});
function editLetter(b,on){const box=b.closest('.letter-box'),t=box.querySelector('textarea'),r=box.querySelector('.letter-read');
 r.hidden=on;box.querySelector('.letter-edit').hidden=!on;if(on){t.focus();return}t.value=t.defaultValue;letterDirty(t);r.querySelector('button').focus()}
function letterDirty(t){const d=t.value.trim()!==t.defaultValue.trim(),s=t.closest('.letter-edit').querySelector('[data-save]');if(s)s.classList.toggle('p',d);barFill()}
function showFlash(){const f=stored('flash').slice(-1)[0];try{sessionStorage.removeItem('flash')}catch(_){}if(!f)return;   // the note carried from the last page, as the one note on screen
 let b=null;if(f.undo){b=document.createElement('button');b.textContent='Undo';b.setAttribute('aria-label','Undo: '+f.text);b.onclick=async()=>{b.disabled=true;const r=await post('/api/feedback',f.undo);
  if(!r){b.disabled=false;return}const w=f.who?'“'+f.who+'” is ':'',t=f.undo.action==='restore'?BACK[r.status]||BACK.scored:f.undo.action==='unrestore'?'back where it was.':DONE[f.undo.action]||'undone.';
  try{sessionStorage.setItem('flash',JSON.stringify([{text:'Undone: '+w+t}]))}catch(_){}location.reload()}}
 say(f.text,'good',b,true)}
addEventListener('DOMContentLoaded',()=>{const a=document.querySelector('nav a.on');if(a)a.scrollIntoView({inline:'center',block:'nearest'});
 let g=null;try{g=sessionStorage.getItem('goto');sessionStorage.removeItem('goto')}catch(_){}
 const t=document.getElementById(g||decodeURIComponent(location.hash.slice(1)));if(t){const d=t.closest('details');if(d)d.open=true;if(g)t.scrollIntoView()}});
addEventListener('hashchange',()=>{const t=document.getElementById(decodeURIComponent(location.hash.slice(1))),d=t&&t.closest('details');if(d)d.open=true});
async function cp(el){const t=el.dataset.c;try{await navigator.clipboard.writeText(t)}catch(_){const a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();document.execCommand('copy');a.remove()}
 const w=el.querySelector('[data-label]')||el,o=w.textContent;el.style.minWidth=el.offsetWidth+'px';w.textContent='✓ Copied';setTimeout(()=>w.textContent=o,2000);
 const st=el.closest('.sub')&&el.closest('.sub').querySelector('.cpst');if(st)st.textContent='Copied '+(el.getAttribute('aria-label')||o).replace(/^Copy:? ?/,'')+'.'}
const dmy=d=>d.toLocaleDateString('en-GB',{day:'numeric',month:'short'});
const isoOf=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
function told(c,text){const t=c&&c.querySelector('.said');if(!t){say(text,'good');return}t.textContent=text;clearTimeout(t._t);t._t=setTimeout(()=>t.textContent='',5000)}
async function track(id,el){const c=el.closest('[data-job]'),b={id},t=c&&nm(c),who=t&&!c.querySelector('.said')?' ('+t+')':'';
 if(el.name==='notes')b.notes=el.value;else b.follow_up_on=el.value;if(!await post('/api/track',b))return;el.defaultValue=el.value;
 if(el.name==='notes'){const nb=c.querySelector('[aria-controls^="nr-"]'),v=el.value.trim();if(nb)nb.textContent=!v?'Add notes':v.length>40?v.slice(0,40)+'…':v;told(c,'Notes saved'+who+'.');return}
 const d=c.querySelector('.chip.due'),now=el.value&&new Date(el.value+'T09:00')<=Date.now(),open=!c.closest('#apps-done')&&!ENDED.includes((c.querySelector('select[name=stage]')||{}).value);
 if(d&&!now){d.remove();bump('due',-1)}else if(!d&&now&&open){const x=document.createElement('span');x.className='chip due';x.textContent='due';el.after(' ',x);bump('due',1)}   // due now: said where it is, and counted in the tab
 told(c,(el.value?'Follow-up on '+dmy(new Date(el.value+'T09:00')):'No follow-up reminder')+who+'.')}
async function fu(id,days,el){const row=el.closest('[data-row]'),inp=document.getElementById('fu-'+id),old=inp?inp.value:'';el.disabled=true;
 if(!await post('/api/track',{id,follow_up_days:days})){el.disabled=false;return}
 const d=new Date(Date.now()+days*864e5),due=inp&&inp.parentNode.querySelector('.chip.due');if(inp)inp.value=inp.defaultValue=isoOf(d);if(due)due.remove();
 document.querySelectorAll('[data-due="'+id+'"]').forEach(x=>x.remove());bump('due',-1);
 result(row,'Followed up. Next reminder on '+dmy(d)+'.',async()=>{const u=await post('/api/track',{id,follow_up_on:old});if(u){if(inp)inp.value=inp.defaultValue=old;bump('due',1)}return u})}
const ENDED=['offer','rejected','no reply','withdrew'];
function setStage(id,s,prev){const sel=document.getElementById('st-'+id);if(sel){sel.value=s;[...sel.options].forEach(o=>o.defaultSelected=o.value===s)}
 const tb=document.querySelector('tbody[data-job="'+id+'"]'),fin=ENDED.includes(s);if(tb)tb.querySelectorAll('.fuacts,.chip.due').forEach(x=>x.hidden=fin);document.querySelectorAll('[data-stage="'+id+'"]').forEach(x=>x.textContent=s);if(!tb||fin===ENDED.includes(prev))return;
 const to=document.getElementById(fin?'apps-done':'apps-open');if(!to)return;const from=tb.parentNode,back=tb._from;tb._from={parent:from,next:tb.nextSibling};
 if(back&&back.parent===to&&back.next&&back.next.parentNode===to)to.insertBefore(tb,back.next);else to.append(tb);   // Undo puts it back in its place
 bump('applied',fin?-1:1);bump('finished',fin?1:-1);
 [['apps-open','apps-none'],['apps-done','finished']].forEach(([t,h])=>{const tbl=document.getElementById(t),n=tbl&&tbl.querySelectorAll('tbody').length;
  if(tbl&&t==='apps-open'){tbl.hidden=!n;document.getElementById(h).hidden=!!n}else if(tbl)document.getElementById(h).hidden=!n})}
async function stage(id,s,el){const sel=document.getElementById('st-'+id)||el,def=sel.tagName==='SELECT'&&[...sel.options].find(o=>o.defaultSelected),prev=def?def.value:'applied';
 if(s===prev)return;el.disabled=true;const r=await post('/api/track',{id,stage:s});el.disabled=false;if(!r){if(sel.tagName==='SELECT')sel.value=prev;return}
 setStage(id,s,prev);const c=sel.closest('[data-job]')||el.closest('[data-title]'),t=c&&c.dataset.title?'“'+nm(c)+'”: ':'';
 const moves=ENDED.includes(s)!==ENDED.includes(prev)&&document.getElementById('apps-open');
 const text=t+'stage '+s+'.'+(moves?(ENDED.includes(s)?' Moved to Finished; its follow-up date is kept.':' Back with the open applications.'):'');
 const undo=async()=>{const u=await post('/api/track',{id,stage:prev});if(u)setStage(id,prev,s);return u};
 const row=el.tagName==='BUTTON'&&el.closest('[data-row]');if(row&&!moves){result(row,text,undo);return}
 const b=document.createElement('button');b.textContent='Undo';b.setAttribute('aria-label','Undo: '+text);
 b.onclick=async()=>{b.disabled=true;if(await undo()){say(t+'stage back to '+prev+'.','good');const x=document.getElementById('st-'+id);if(x&&x.offsetParent)x.focus()}else b.disabled=false};say(text,'good',b,true);
 if(moves)b.focus();else if(sel.tagName==='SELECT')sel.focus()}   // focus stays where you are: on the row, or on Undo when the row moved away
async function notApplied(id,el){const tb=el.closest('[data-job]'),old=tb.innerHTML,fin=!!tb.closest('#apps-done'),t=nm(tb);el.disabled=true;
 if(!await post('/api/feedback',{id,action:'unapply'})){el.disabled=false;return}bump(fin?'finished':'applied',-1);bump('saved',1);
 tb.innerHTML='<tr><td colspan=5></td></tr>';
 result(tb.querySelector('td'),'“'+t+'” is back in To apply, not applied.',async()=>{const u=await post('/api/feedback',{id,action:'applied'});
  if(u){tb.innerHTML=old;bump(fin?'finished':'applied',1);bump('saved',-1)}return u})}
function notesToggle(b){const r=document.getElementById(b.getAttribute('aria-controls')),open=r.hidden;r.hidden=!open;b.setAttribute('aria-expanded',open);if(open)r.querySelector('textarea').focus()}
async function rebuild(id,el){const t=el.closest('details').querySelector('textarea').value;if(!t.trim()){el.closest('details').querySelector('textarea').focus();return}
 const o=el.innerHTML;el.disabled=true;el.textContent='Building…';setTimeout(watch,300);if(await post('/api/packet',{id,pasted:t})){try{sessionStorage.setItem('goto','step-2')}catch(_){}location.reload()}else{el.disabled=false;el.innerHTML=o}}
document.addEventListener('keydown',ev=>{if(ev.repeat||ev.target.closest('input,textarea,select')||ev.metaKey||ev.ctrlKey||ev.altKey||!keysOn())return;
 const k=(ev.key||'').toLowerCase(),el=k.length===1&&document.querySelector('[data-key="'+k+'"]');if(!el||el.disabled)return;ev.preventDefault();
 if(performance.now()<1200)return;   // a second press a moment after the first never lands on the next role
 if(k==='a'){el.focus();say('Press Enter to mark it applied.','good');return}   // A and B only get you to the button: marking applied and a paid build take Enter
 if(k==='b'){el.focus();say('Press Enter to '+(/Rebuild/.test(el.textContent)?'rebuild':'build')+' the packet (about $0.02).','good');return}el.click()})
let watching=false,lastKind='';const TITLE=document.title;
function dirty(){return [...document.querySelectorAll('main input,main textarea,main select')].filter(x=>x.type!=='file'&&x.type!=='password'&&x.type!=='search'&&!('free' in x.dataset)).some(x=>x.type==='checkbox'||x.type==='radio'?x.checked!==x.defaultChecked:
 x.tagName==='SELECT'?(()=>{const d=[...x.options].findIndex(o=>o.defaultSelected);return x.selectedIndex!==(d<0?0:d)})():x.value!==x.defaultValue)}
async function watch(){if(watching)return;watching=true;
 const tick=async()=>{let s=null;try{s=await (await fetch('/api/status',{cache:'no-store'})).json()}catch(_){setTimeout(tick,3000);return}
  const box=document.getElementById('job'),pill=document.getElementById('runstate');
  if(s&&s.html){if(s.kind==='search')document.querySelectorAll('.lastprob').forEach(x=>x.remove());lastKind=s.kind;const op=!!box.querySelector('details[open]');box.innerHTML=s.html;if(op){const d=box.querySelector('details');if(d)d.open=true};if(pill)pill.innerHTML=s.pill;document.title=s.short+' · Job Radar';setTimeout(tick,1000);return}
  watching=false;document.title=TITLE;if(pill&&s)pill.innerHTML='noidle' in pill.dataset?'':s.button||'';box.innerHTML=s&&s.done||'';
  if(lastKind==='search'&&location.pathname==='/'){const b=document.createElement('button');b.textContent='Show them';b.onclick=()=>{location.href='/'};
   say('The search is done. Its new roles are ready.','good',b,true)}   // never reload under the reader: the list would move
  else if(lastKind==='search'&&!(s&&s.done))say('The search is done. Its new roles are on the Radar.','good');lastKind=''};   // a result note (or a failure) speaks for itself
 tick()}
async function peek(){if(watching||document.hidden)return;   // a search or build started elsewhere (the daily search, another tab): show it as it starts
 try{const s=await (await fetch('/api/status',{cache:'no-store'})).json();if(s&&s.html&&!watching)watch()}catch(_){}}
async function build(id,el){const o=el.innerHTML;el.disabled=true;el.textContent='Building…';setTimeout(watch,300);const r=await post('/api/packet',{id});
 if(!r){el.disabled=false;el.innerHTML=o;return}if(r.closed)flash('The posting is closed, so no packet was built. It is under Closed in To apply.');
 if(r.closed)location.reload();else if(location.pathname==='/rush'||location.pathname==='/job/'+id){try{sessionStorage.setItem('goto','step-2')}catch(_){}location.reload()}else location.href='/job/'+id}
async function letter(id,el){const box=el.closest('.letter-box').querySelector('textarea');const o=el.innerHTML;el.disabled=true;el.textContent='Updating PDF…';
 if(await post('/api/letter',{id,text:box.value})){box.defaultValue=box.value;flash('Letter saved and its PDF updated.');try{sessionStorage.setItem('goto','step-2')}catch(_){}location.reload()}else{el.disabled=false;el.innerHTML=o}}
function ansScope(every,n){return every?'for every application':n>1?'for these '+n+' forms':'for this role'}
async function ans(el,skip){   // a question answered (or skipped): it keeps its name, says where the answer is used, and can be changed
 const it=el.closest('[data-ids]'),ids=it.dataset.ids.split(',').map(Number),box=it.querySelector('input[type=text],textarea'),ev=it.querySelector('[name=every]'),every=!!(ev&&ev.checked);
 const text=skip?'':box.value.trim();if(!skip&&!text){box.focus();said(el,'Write an answer first, or skip this field.');return}
 el.disabled=true;const r=await post('/api/answer',{ids,text,skip:!!skip,every});el.disabled=false;if(!r)return;
 const form=[...it.children].filter(x=>!x.classList.contains('row')),keep=form.map(x=>x.cloneNode(true));box.defaultValue=box.value;
 const p=document.createElement('p');p.className='res';p.setAttribute('role','status');p.tabIndex=-1;const sp=document.createElement('span');
 const others=r.others?' It also answers '+r.others+' other form'+(r.others===1?'':'s')+'.':'';
 sp.textContent=skip?'Skipped: it stays blank on the form.':'Saved '+ansScope(every,ids.length)+': '+(text.length>120?text.slice(0,120)+'…':text)+'.'+others;p.append(sp);
 const b=document.createElement('button');b.className='quiet';b.textContent=skip?'Undo':'Edit';b.setAttribute('aria-label',b.textContent+': '+it.dataset.label);
 b.onclick=async()=>{if(skip){b.disabled=true;if(!await post('/api/answer/reopen',{ids})){b.disabled=false;return}bump('questions',1);qcount(1);delete it.dataset.done}
  p.remove();keep.forEach(x=>it.append(x));const f=it.querySelector('input[type=text],textarea');if(f)f.focus()};p.append(b);
 form.forEach(x=>x.remove());it.append(p);if(!it.dataset.done){bump('questions',-1);qcount(-1);it.dataset.done=1}
 const all=[...document.querySelectorAll('.q-item')],at=all.indexOf(it),open=x=>x.querySelector('input[type=text],textarea');
 const next=all.slice(at+1).concat(all.slice(0,at)).map(open).find(Boolean);   // the next question still open, else the first
 (next||b).focus({preventScroll:false})}
function qcount(d){const k=document.getElementById('qcount');if(k)k.textContent=Math.max(0,+k.textContent+d)}
document.addEventListener('keydown',ev=>{if(ev.key!=='Enter'||ev.isComposing)return;const x=ev.target,it=x.closest&&x.closest('.q-item,.aedit,[data-need]');if(!it)return;
 if(!(ev.metaKey||ev.ctrlKey)&&!(x.tagName==='INPUT'&&x.type==='text'))return;   // Enter saves a one-line answer; a long one takes Cmd/Ctrl+Enter
 ev.preventDefault();const b=it.querySelector('button.p')||it.querySelector('button');if(b)b.click()});
document.addEventListener('input',ev=>{const it=ev.target.closest&&ev.target.closest('.q-item,.aedit,[data-need],.arow');if(!it)return;
 it.querySelectorAll('.said').forEach(t=>{if(!t.querySelector('button'))t.textContent=''})});   // an error about the field goes once you type
document.addEventListener('input',ev=>{const it=ev.target.closest&&ev.target.closest('.q-item');if(!it)return;   // Save answer fills once the answer changed
 const sv=it.querySelector('[data-asave]'),f=it.querySelector('input[type=text],textarea'),c=it.querySelector('[name=every]');
 if(sv&&f)sv.classList.toggle('p',f.value.trim()!==f.defaultValue.trim()||!!(c&&c.checked!==c.defaultChecked))});
async function wsSave(b){   // an answer given in the role workspace: saved for every form that asks, then a row to copy like the others
 const row=b.closest('[data-need]'),x=row.querySelector('input'),t=x.value.trim(),lab=row.dataset.label;
 if(!t){x.focus();told(row,'Write the answer first.');return}
 b.disabled=true;const r=row.dataset.st?await post('/api/settings/standing',{[row.dataset.st]:t})
  :await post('/api/answer',{ids:row.dataset.ids.split(',').map(Number),text:t,every:row.dataset.every==='1'});b.disabled=false;if(!r)return;
 const d=document.createElement('div'),sp=document.createElement('span'),bb=document.createElement('b');bb.textContent=lab;sp.append(bb,document.createElement('br'),t);
 const c=document.createElement('button');c.className='quiet';c.dataset.c=t;c.setAttribute('aria-label','Copy: '+lab);c.onclick=()=>cp(c);const l=document.createElement('span');l.dataset.label='';l.textContent='Copy';c.append(l);d.append(sp,c);
 const sub=row.closest('.sub'),st=sub&&sub.querySelector('.cpst');
 if(row.dataset.st){const box=sub&&sub.querySelector('.answers');if(box)box.append(d);row.remove();const u=sub&&sub.querySelector('details.unset');
  if(u&&!u.querySelector('[data-need]'))u.remove();else if(u)u.querySelector('summary').textContent='Answers most forms ask, not set yet ('+u.querySelectorAll('[data-need]').length+')'}
 else{row.replaceWith(d);bump('questions',-1);const n=sub&&sub.querySelector('[data-needn]');if(n){n.textContent=Math.max(0,+n.textContent-1);const v=sub.querySelector('[data-needv]');if(v)v.textContent=n.textContent==='1'?'needs':'need';if(n.textContent==='0')n.closest('[data-needline]').remove()}}
 if(st)st.textContent='Saved '+lab+(row.dataset.st||row.dataset.every==='1'?' for every application':' for this role')+'.';c.focus()}
function ansEdit(b){   // a saved answer changed in place: the field keeps its name
 const row=b.closest('.arow');if(row.querySelector('.aedit')){row.querySelector('.aedit input[type=text],.aedit textarea').focus();return}
 const v=row.dataset.v||'',lab=row.dataset.label,q=row.dataset.kind==='q',ed=document.createElement('div');ed.className='aedit';
 const x=document.createElement(v.length>60?'textarea':'input');if(x.tagName==='INPUT'){x.type='text';x.className='short'}x.defaultValue=v;x.setAttribute('aria-label','Your answer: '+lab);ed.append(x);
 if(row.dataset.eg){const h=document.createElement('p');h.className='m';h.textContent='For example: '+row.dataset.eg;x.setAttribute('aria-describedby',(h.id='eg-'+(row.dataset.key||'x')));ed.append(h)}
 let ev=null;if(q){const pp=document.createElement('p');pp.className='m';const l=document.createElement('label');ev=document.createElement('input');ev.type='checkbox';ev.name='every';
  ev.defaultChecked=row.dataset.every==='1';l.append(ev,' Use this for every application');pp.append(l);ed.append(pp)}
 const a=document.createElement('div');a.className='acts';const sv=document.createElement('button');sv.textContent='Save';sv.setAttribute('aria-label','Save: '+lab);
 const cn=document.createElement('button');cn.className='quiet';cn.textContent='Cancel';cn.onclick=()=>{ed.remove();b.hidden=false;b.focus()};a.append(sv,cn);
 ed.addEventListener('input',()=>sv.classList.toggle('p',x.value!==x.defaultValue||!!(ev&&ev.checked!==ev.defaultChecked)));   // Save fills once something changed
 ed.addEventListener('change',()=>sv.classList.toggle('p',x.value!==x.defaultValue||!!(ev&&ev.checked!==ev.defaultChecked)));
 ed.addEventListener('keydown',k=>{if(k.key==='Escape'){k.preventDefault();cn.click()}});   // Esc cancels, back on Edit
 if(q&&v&&!row.dataset.fact){const kf=document.createElement('button');kf.className='quiet';kf.textContent='Add to your facts';kf.title='Letters may then cite it; it is never printed on the résumé.';
  kf.onclick=async()=>{kf.disabled=true;if(await post('/api/answer/fact',{id:+row.dataset.ids.split(',')[0]})){row.dataset.fact=1;kf.textContent='In your facts: letters may cite it'}else kf.disabled=false};a.append(kf)}
 ed.append(a);b.hidden=true;row.append(ed);x.focus();x.setSelectionRange(x.value.length,x.value.length);
 sv.onclick=async()=>{const t=x.value.trim();if(q&&!t){x.focus();told(row,'Write an answer, or Cancel.');return}sv.disabled=true;
  const r=q?await post('/api/answer',{ids:row.dataset.ids.split(',').map(Number),text:t,every:ev.checked}):await post('/api/settings/standing',{[row.dataset.key]:t});
  sv.disabled=false;if(!r)return;row.dataset.v=t;
  if(ev){const was=row.dataset.every;row.dataset.every=ev.checked?'1':'0';if(was!==row.dataset.every)row.querySelector('.sc').textContent=ev.checked?'Now used for every application':'Now used for this role only'}
  const av=row.querySelector('.av');av.textContent=t||'Not set: each form asks';av.classList.toggle('m',!t);
  b.textContent=t?'Edit':'Add';b.setAttribute('aria-label',b.textContent+': '+lab);ed.remove();b.hidden=false;b.focus();
  told(row,t?'Saved '+(q?ansScope(ev.checked,1):'for every application')+'.':'Cleared: each form asks for it again.')}}
async function runNow(el){el.disabled=true;el.textContent='Starting…';lastKind='search';if(await post('/api/run')){setTimeout(watch,300);el.textContent='Searching…'}else{el.disabled=false;el.textContent='Search now'}}
function laneCuts(){const d=(document.getElementById('lanes')||{}).dataset||{};return {main:+d.main||7,extra:+d.extra||5}}
function laneStateOf(w,on){const c=laneCuts();return !on||w<c.extra?'off':w>=c.main?'every':'extra'}
function laneWeightFor(s,w){const c=laneCuts();if(s==='every')return w>=c.main?w:c.main;if(s==='extra')return w>=c.extra&&w<c.main?w:w>=c.main?Math.max(c.extra,c.main-1):c.extra;return w}
const LANE_SAY={every:'in every search, from the next one',extra:'in the extra search (fewer roles), from the next one',off:'off, so it is not searched and its roles sink on your Radar'};
function laneSay(row,text,undo){const s=row.querySelector(':scope > .said');s.textContent=text+' ';clearTimeout(s._t);
 if(undo){const b=document.createElement('button');b.className='quiet';b.textContent='Undo';b.setAttribute('aria-label','Undo: '+text);
  b.onclick=async()=>{b.disabled=true;if(await undo())s.textContent='Undone.';else b.disabled=false};s.append(b)}}
function lanePaint(row,r){row.dataset.w=r.weight;row.dataset.on=r.active?1:0;const st=laneStateOf(r.weight,r.active),sel=row.querySelector('[data-state]');
 sel.value=st;[...sel.options].forEach(o=>o.defaultSelected=o.value===st);
 const h=row.querySelector('h3');h.textContent=r.name;const ed=row.querySelector('.ledit'),set=(n,v)=>{const x=ed.querySelector('[name='+n+']');x.value=x.defaultValue=v};
 set('n',r.name);set('d',r.description);set('p',r.phrases.join(', '));set('w',String(r.weight));laneLive(ed);
 row.querySelectorAll('[aria-label]').forEach(x=>{const a=x.getAttribute('aria-label');if(/^(Edit|Save) /.test(a))x.setAttribute('aria-label',a.split(' ')[0]+' '+r.name)});
 sel.setAttribute('aria-label','When the search looks for '+r.name);if(typeof paidHint==='function')paidHint()}
async function laneState(sel){const row=sel.closest('.kind'),prev={weight:+row.dataset.w,active:row.dataset.on==='1'},s=sel.value;
 const was=laneStateOf(prev.weight,prev.active);if(s===was)return;
 const w=laneWeightFor(s,prev.weight);sel.disabled=true;const r=await post('/api/lane',{id:row.dataset.lane,weight:w,active:s!=='off'});sel.disabled=false;
 if(!r){sel.value=was;return}lanePaint(row,r);sel.focus();
 laneSay(row,r.name+' is '+LANE_SAY[s]+'.',async()=>{const u=await post('/api/lane',{id:row.dataset.lane,weight:prev.weight,active:prev.active});if(u){lanePaint(row,u);sel.focus()}return u})}
function laneEdit(b,open){const row=b.closest('.kind'),ed=row.querySelector('.ledit'),eb=row.querySelector('[aria-controls]');open=open===undefined?ed.hidden:open;
 if(!open){ed.querySelectorAll('input,textarea').forEach(x=>{x.value=x.defaultValue;x.removeAttribute('aria-invalid')});ed.querySelectorAll('.err').forEach(x=>x.textContent='');laneLive(ed)}
 ed.hidden=!open;eb.setAttribute('aria-expanded',open);eb.textContent=open?'Close':'Edit';if(open){const s=row.querySelector(':scope > .said');if(s)s.textContent='';ed.querySelector('input').focus()}else eb.focus()}
function phrasesOf(t){return t.value.split(',').map(s=>s.trim()).filter(Boolean)}
function laneLive(ed){const p=ed.querySelector('[name=p]'),pc=ed.querySelector('[data-pc]');if(p&&pc){const n=phrasesOf(p).length;pc.textContent=n+' of 12'+(n>12?': remove '+(n-12):'');pc.classList.toggle('bad',n>12)}
 const w=ed.querySelector('[name=w]'),ws=ed.querySelector('[data-wsay]');if(w&&ws){const v=w.value.trim(),n=+v,ok=v!==''&&w.checkValidity();
  ws.textContent=ok?'At '+n+': '+{every:'every search',extra:'extra search',off:'not searched'}[laneStateOf(n,true)]+'.':''}
 const add=ed.querySelector('[data-ladd]');if(add)add.classList.toggle('p',[...ed.querySelectorAll('input[type=text],textarea')].some(x=>x.value.trim()));
 const row=ed.closest('.kind');if(row){const ch=[...ed.querySelectorAll('input,textarea')].some(x=>x.value!==x.defaultValue),sv=ed.querySelector('[data-lsave]');
  sv.classList.toggle('p',ch);ed.querySelector('.lsaved').textContent=ch?'Not saved yet':''}}
document.addEventListener('input',ev=>{const ed=ev.target.closest&&ev.target.closest('.ledit,#add');if(!ed)return;laneLive(ed);
 const x=ev.target,er=x.getAttribute('aria-describedby')||(x.id&&'err-'+x.id);const s=er&&document.getElementById(er);   // a corrected field loses its error at once
 if(s&&s.classList.contains('err')&&x.value.trim()!==''&&x.checkValidity()){s.textContent='';x.removeAttribute('aria-invalid')}});
function laneErr(f,id,text){const s=document.getElementById(id);if(s)s.textContent=text;if(text)f.setAttribute('aria-invalid','true');else f.removeAttribute('aria-invalid');return !text}
function laneCheck(box,ids){   // every field checked before anything is sent; the first wrong one gets the focus
 const n=box.querySelector('[name=n]'),d=box.querySelector('[name=d]'),p=box.querySelector('[name=p]'),w=box.querySelector('[name=w]'),bad=[];
 if(!laneErr(n,ids.n,n.value.trim()?'':'Give it a name.'))bad.push(n);
 if(!laneErr(d,ids.d,d.value.trim()?'':'Describe the work in a sentence or two.'))bad.push(d);
 const k=phrasesOf(p).length;if(!laneErr(p,ids.p,k>12?'12 search phrases at most; this has '+k+'. Remove '+(k-12)+'.':''))bad.push(p);
 if(w&&!laneErr(w,ids.w,w.value.trim()!==''&&w.checkValidity()?'':'The weight is a number from 0 to 10, in steps of 0.25.'))bad.push(w);
 const others=[...document.querySelectorAll('.kind h3')].filter(h=>!box.closest('.kind')||h!==box.closest('.kind').querySelector('h3')).map(h=>h.textContent.trim().toLowerCase());
 if(n.value.trim()&&others.includes(n.value.trim().toLowerCase())&&!laneErr(n,ids.n,'You already have a kind of work with this name.'))bad.push(n);
 if(bad.length){bad[0].focus();return false}return true}
async function laneSave(b){const row=b.closest('.kind'),ed=row.querySelector('.ledit'),id=row.dataset.lane,f=n=>ed.querySelector('[name='+n+']');
 if(!laneCheck(ed,{n:'err-lname-'+id,d:'err-ld-'+id,p:'err-lp-'+id,w:'err-lw-'+id}))return;
 const was={id,name:row.querySelector('h3').textContent,description:f('d').defaultValue,phrases:phrasesOf({value:f('p').defaultValue}),weight:+row.dataset.w,active:row.dataset.on==='1'};
 b.disabled=true;const r=await post('/api/lane',{id,name:f('n').value.trim(),description:f('d').value,phrases:phrasesOf(f('p')),weight:+f('w').value,active:row.dataset.on==='1'});b.disabled=false;
 if(!r)return;lanePaint(row,r);laneEdit(b,false);   // saved: the editor closes, focus back on Edit, with Undo to the values before
 laneSay(row,r.name+' saved. Its open roles are re-ranked now; the search uses it from the next one.',async()=>{const u=await post('/api/lane',was);if(u)lanePaint(row,u);return u})}
async function newLane(el){const box=el.closest('details'),f=n=>box.querySelector('[name='+n+']');
 if(!laneCheck(box,{n:'nn-err',d:'nd-err',p:'np-err'}))return;
 const s=f('s').value,c=laneCuts(),w=s==='every'?c.main:s==='extra'?Math.max(c.extra,c.main-1):c.extra;
 el.disabled=true;const r=await post('/api/lane/new',{name:f('n').value.trim(),description:f('d').value,phrases:phrasesOf(f('p')),weight:w,active:s!=='off'});el.disabled=false;
 if(!r)return;const list=document.querySelector('.kinds'),t=document.createElement('div');t.innerHTML=r.html;const row=t.firstElementChild;
 const empty=list.querySelector('.empty');if(empty)empty.remove();list.prepend(row);
 box.querySelectorAll('input,textarea').forEach(x=>{x.value=x.defaultValue=''});f('s').value='extra';laneLive(box);box.open=false;
 row.classList.add('flash');setTimeout(()=>row.classList.remove('flash'),4000);if(typeof paidHint==='function')paidHint();
 laneSay(row,'Added. It is '+LANE_SAY[s]+'. It cannot be deleted, only switched off.');row.querySelector('h3').focus();
 if(location.hash==='#add')history.replaceState(null,'',location.pathname+location.search)}
document.addEventListener('keydown',ev=>{if(ev.key!=='Escape')return;const ed=ev.target.closest&&ev.target.closest('.ledit');if(ed&&!ed.hidden){ev.preventDefault();laneEdit(ed,false)}});   // Esc closes the editor, back on Edit
addEventListener('hashchange',()=>{if(location.hash==='#add'){const d=document.getElementById('add');if(d){d.open=true;d.scrollIntoView({block:'start'});document.getElementById('nn').focus()}}});
addEventListener('beforeunload',ev=>{if(['/applied','/search','/profile'].includes(location.pathname)&&!(typeof leaving!=='undefined'&&leaving)&&dirty())ev.preventDefault()});
"""


TABS = [("/", "Radar"), ("/rush", "To apply"), ("/applied", "Applied"), ("/profile", "Profile"), ("/search", "Search")]
QUIET = [("/report", "Report"), ("/settings", "Settings")]
ENDED = ("offer", "rejected", "no reply", "withdrew")


def nav_counts():
    """What needs you, for the tab labels: roles to apply to, open applications and follow-ups due, questions to answer."""
    if (STATE.get("ctx") or {}).get("con") is None or profile._active is None or not profile.active().db_path.exists():
        return {}
    con = db.reader()
    try:
        st = {r[0]: r[1] for r in con.execute("SELECT status, COUNT(*) FROM jobs GROUP BY status")}
        ended = ",".join("?" * len(ENDED))
        active = con.execute(f"SELECT COUNT(*) FROM jobs WHERE status='applied' AND COALESCE(stage,'applied') NOT IN ({ended})", ENDED).fetchone()[0]
        due = con.execute(f"SELECT COUNT(*) FROM jobs WHERE status='applied' AND follow_up_at IS NOT NULL AND follow_up_at <= ? "
                          f"AND COALESCE(stage,'applied') NOT IN ({ended})", (time.time(), *ENDED)).fetchone()[0]
        qs = len({packet.field_key(r["field"]) for r in packet.open_questions(con)})      # one per field, however many forms ask it
        try:
            held = sum(1 for _, why in facts.gated(facts.load())["held"] if why == "marked to confirm")
        except Exception:
            held = 0
        return {"saved": st.get("saved", 0), "applied": active, "due": due, "questions": qs, "held": held}
    except Exception:
        return {}
    finally:
        con.close()


def tab_label(u, t, c):
    """A tab's words, with what waits there: "To apply 15", "Applied 13 · 2 due", "Profile · 9 to answer · 2 to confirm"."""
    if not c:
        return t
    if u == "/rush":
        return f"{t} <span class=n data-count=saved>{c.get('saved', 0)}</span>"
    if u == "/applied":
        return (f"{t} <span class=n data-count=applied>{c.get('applied', 0)}</span>"
                f"<span data-hide0{' hidden' if not c.get('due') else ''}> · <span class=n data-count=due>{c.get('due', 0)}</span> due</span>")
    if u == "/profile" and (c.get("questions") or c.get("held")):
        q, h = c.get("questions", 0), c.get("held", 0)
        return (t + (f"<span class=wide> ·</span> <span class=n data-count=questions>{q}</span><span class=wide> to answer</span>" if q else "")
                + (f"<span data-hide0> · <span class=n data-count=held>{h}</span><span class=wide> to confirm</span></span>" if h else ""))
    return t


def _update_note():
    """The update news (updated itself, or a new version waits): shown once per message, as a note at the bottom."""
    try:
        from . import update
        return update.notice()
    except Exception:
        return ""


def page(title, body, on="", ready=True, skip=""):
    """Every tab, the same app. ready=False: no profile yet, so the only way on is Settings (where setup starts).
    skip: (id, words) of a link past the navigation, for keyboards."""
    c = nav_counts() if ready else {}
    tab = lambda u, t, label: f'<a href="{u}"' + (' class=on aria-current=page' if u == on else '') + f'>{label}</a>'
    nav = ("<span class=tabs>" + "".join(tab(u, t, tab_label(u, t, c)) for u, t in TABS) + "</span>") if ready else ""
    quiet = "<span class=quiet>" + "".join(tab(u, t, t) for u, t in (QUIET if ready else QUIET[1:])) + "</span>"
    idle = on not in ("/", "/search")          # those two pages carry Search now in their own head, beside its cost
    run = "<span class=sp style='flex:1'></span>" + (f"<span id=runstate{'' if idle else ' data-noidle'}>{run_state(idle)}</span>" if ready else "")
    name = profile._active.name if ready and profile._active is not None else ""
    try:                                  # the profile's name on screen only where there is more than one to tell apart
        who = (name if len(profile.names()) > 1 else "") if ready else "set up"
    except Exception:
        who = ""
    note = PREVIEW_NOTE if setup.PREVIEW else (banner(on) if ready else "")
    upd = _update_note() if ready and not setup.PREVIEW else ""
    body = body.replace("<table", "<div class=tw><table").replace("</table>", "</table></div>")   # wide tables scroll, not the page
    who_title = f" title='Profile: {e(name)}'" if name else ""     # outside the f-string below: Python 3.11 cannot nest them
    who_tag = f"<span class=m style='margin-right:10px'>{e(who)}</span>" if who else ""
    skip_link = f"<a class=skip href='#{skip[0]}'>{e(skip[1])}</a>" if skip else ""
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{e(title)} · Job Radar</title><style>{CSS}{setup.SETUP_CSS}</style></head>"
            f"<body>{skip_link}<nav aria-label='Job Radar'><div class=in><b{who_title}>Job Radar</b>{who_tag}{nav}{run}<span class=brk></span>{quiet}</div></nav>"
            f"<main><div id=job>{job_html() or done_html()}</div>{note}{body}</main>"
            f"<script>{JS}</script><script>showFlash();showUpdate({json.dumps(upd)});if(document.querySelector('#job .job'))watch();setInterval(peek,5000);addEventListener('visibilitychange',peek)</script></body></html>")


def run_state(idle=True):
    """The header's right end: what is running and how long is left while something runs; else "Search now"
    (idle=False: the page shows Search now itself, beside what it costs)."""
    j = job_status()
    if not j:
        return "<button onclick='runNow(this)'>Search now</button>" if idle else ""
    el, est = int(j["elapsed"]), max(5, int(j["est"]))
    verb = {"search": "Searching", "packet": "Building packet", "facts": "Building facts"}.get(j["kind"], "Working")
    return f"<a class=pill href='#job' title='See the progress'>{verb} · {time_left(el, est).removeprefix('about ')}</a>"


def time_left(el, est):
    left = est - el
    if left > 90:
        return f"about {round(left / 60)} min left"
    if left > 10:
        return f"about {left} s left"
    return "almost done" if el < est * 1.5 else "taking longer than usual"


def done_html():
    """For two minutes after a search or a packet build: how it ended."""
    d = STATE.get("last")
    if not d or time.time() - d["at"] > 120:
        return ""
    return (f"<div class='note {'bad' if d.get('bad') else 'good'}' role=status><span>{d['html']}</span>"
            "<button class=x onclick=\"this.closest('.note').remove()\" aria-label='Close'>×</button></div>")


def job_start(kind, title, steps, est, note=""):
    STATE.setdefault("jobs", {})[kind] = {"kind": kind, "title": title, "steps": [{"key": k, "name": n} for k, n in steps], "at": steps[0][0],
                    "detail": "", "started": time.time(), "est": float(est), "note": note}


def job_step(key, detail="", kind="search"):
    j = STATE.get("jobs", {}).get(kind)
    if j is not None:
        j["at"], j["detail"] = key, str(detail)[:160]


def job_status():
    """The most important job running now (for the header)."""
    jobs = jobs_running()
    return jobs[0] if jobs else None


def jobs_running():
    """Everything running now, for the progress panel: searches and packet builds in this page, a profile build,
    and a search another process started (the daily schedule, or the first search after setup)."""
    now = time.time()
    out = [{**j, "elapsed": now - j["started"]} for j in list(STATE.get("jobs", {}).values())]
    if not any(j["kind"] == "search" for j in out):
        ext = external_search()
        if ext:
            out.append(ext)
    fj = facts_job()
    if fj:
        out.append(fj)
    return sorted(out, key=lambda j: ["search", "packet", "facts"].index(j["kind"]) if j["kind"] in ("search", "packet", "facts") else 9)


def facts_job():
    if setup.JOB.get("running") and setup.JOB.get("started"):
        text = " ".join(setup.JOB.get("lines") or [])
        at = "lanes" if "Proposing lanes" in text else "check" if "Checking each one" in text else "draft"
        return {"kind": "facts", "title": "Rebuilding your facts" if setup.JOB.get("rebuild") else "Building your profile",
                "steps": [{"key": "draft", "name": "Reading your documents (Sonnet)"}, {"key": "check", "name": "Checking every line against them (Opus)"},
                          {"key": "lanes", "name": "Choosing your kinds of work"}], "at": at, "detail": "", "started": setup.JOB["started"],
                "elapsed": time.time() - setup.JOB["started"], "est": 120.0, "note": "Follow it on the Profile tab. The other tabs work meanwhile."}
    return None


def external_search():
    if profile._active is None or not profile._active.db_path.exists():
        return None
    con = db.reader()
    try:
        r = con.execute("SELECT started FROM runs WHERE finished IS NULL AND started > ? ORDER BY id DESC LIMIT 1",
                        (time.time() - 1800,)).fetchone()
        if r:
            return {"kind": "search", "title": "A search is running", "steps": [{"key": k, "name": n} for k, n in pipeline.RUN_STEPS],
                    "at": None, "detail": "", "started": r["started"], "elapsed": time.time() - r["started"], "est": search_estimate(con),
                    "note": "Started outside this page (the daily search, or the first one after setup). Its roles appear on the Radar when it is done."}
    except Exception:
        return None
    finally:
        con.close()
    return None


def search_estimate(con):
    """How long a search takes here: the longest of the last five that fetched jobs (3 min before there are any)."""
    try:
        ds = [r[0] for r in con.execute("SELECT finished-started FROM runs WHERE finished IS NOT NULL AND fetched>0 ORDER BY id DESC LIMIT 5")]
    except Exception:
        ds = []
    return max(30.0, max(ds)) if ds else 180.0


def job_html():
    return "".join(job_card(j) for j in jobs_running())


def job_card(j):
    """A running job in one line (what it does now, the time left) and a bar; the steps fold away."""
    el, est = int(j["elapsed"]), max(5, int(j["est"]))
    keys = [s["key"] for s in j["steps"]]
    at = keys.index(j["at"]) if j.get("at") in keys else -1
    items = "".join(f"<li class={'done' if i < at else 'now' if i == at else ''}>{'✓' if i < at else '●' if i == at else '○'} {e(s['name'])}"
                    + (f" <span class=m>· {e(j['detail'])}</span>" if i == at and j["detail"] else "") + "</li>" for i, s in enumerate(j["steps"]))
    steps = f"<details><summary>All steps ({at + 1} of {len(keys)})</summary><ol>{items}</ol></details>" if at >= 0 else ""   # unknown step: no list pretending
    now = (j["steps"][at]["name"] + (f": {j['detail']}" if j["detail"] else "")) if at >= 0 else j["title"]
    return (f"<div class='card job' data-kind='{e(j['kind'])}'><div class=row><b>{e(now)}</b><span class=sp style='flex:1'></span>"
            f"<span class=m style='font-variant-numeric:tabular-nums'>{el // 60}:{el % 60:02d} · {time_left(el, est)}</span></div>"
            f"<div class=track><div style='width:{min(95, 100 * el / est):.0f}%'></div></div>{steps}"
            + (f"<p class=m style='margin:6px 0 0'>{e(j['note'])}</p>" if j.get("note") else "") + "</div>")


def status_json():
    jobs = jobs_running()
    if jobs:
        j = jobs[0]
        verb = {"search": "Searching", "packet": "Building", "facts": "Building profile"}.get(j["kind"], "Working")
        kind = "search" if any(x["kind"] == "search" for x in jobs) else j["kind"]
        return {"kind": kind, "html": "".join(job_card(x) for x in jobs), "pill": run_state(),
                "short": f"{verb} {int(j['elapsed']) // 60}:{int(j['elapsed']) % 60:02d}"}
    return {"button": run_state(), "done": done_html()}


def finish(kind, html, bad=False):
    STATE["last"] = {"kind": kind, "html": html, "bad": bad, "at": time.time()}


def not_found():
    return page("Not found", "<h1>Not found</h1><p class=empty>This page does not exist, or the role was removed. <a href='/'>Back to the Radar</a></p>")


def banner(on=""):
    """What needs you about the search, on every tab: a failed, missing or missed search. Follow-ups due and facts
    waiting for your OK are counted on their tabs instead."""
    if (STATE.get("ctx") or {}).get("con") is None or not profile.active().db_path.exists():
        return ""
    con = db.reader()
    try:
        return _banner(con, on)
    finally:
        con.close()


def daily_due(now):
    """When the daily search was last due (a datetime), or None when there is no daily search."""
    st = settings.search_state(profile.active())
    if not st["daily"]:
        return None
    hh, mm = (int(x) for x in st["time"].split(":"))
    t = dt.datetime.fromtimestamp(now)
    due = t.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if due > t:
        due -= dt.timedelta(days=1)
    while st["weekdays"] and due.weekday() > 4:
        due -= dt.timedelta(days=1)
    return due


def catch_up(ctx, every=300):
    """The background page: a daily search that macOS ran while the Mac slept (and so lost the internet), or did not
    run at all, runs here as soon as the Mac is awake and online. At most twice after each due time."""
    from . import wake
    time.sleep(90)
    while True:
        try:
            due = daily_due(time.time())
            if due is not None and time.time() - due.timestamp() < 20 * 3600 and not STATE["running"] \
                    and not jobs_running() and not setup.JOB["running"]:
                con = db.reader()
                try:
                    runs = con.execute("SELECT finished, errors FROM runs WHERE started >= ?",
                                       (due.timestamp() - 1800,)).fetchall()
                finally:
                    con.close()
                done = any(r["finished"] and not wake.offline_run(jl(r["errors"], [])) for r in runs)
                if not done and len(runs) < 2 and not any(not r["finished"] for r in runs) and wake.ready():
                    print(time.strftime("%d %b %H:%M"), f"catching up the daily search due {due:%H:%M}", flush=True)
                    ctx["start_search"]()
        except Exception as ex:                            # never stops the page
            print("catch-up:", ex, flush=True)
        time.sleep(every)


def missed_daily(con, now, here="at the top right"):
    """The daily search was due (over 90 minutes ago) and no search started since: say so on every tab."""
    import sys
    if sys.platform != "darwin" or setup.PREVIEW:
        return ""
    due = daily_due(now)
    if due is None or now - due.timestamp() < 90 * 60:
        return ""
    ran = con.execute("SELECT 1 FROM runs WHERE started >= ?", (due.timestamp() - 1800,)).fetchone()   # a search just before stops the daily one
    if ran:
        return ""
    where = profile.shielded()
    why = (profile.shielded_message(where) if where else
           "The computer may have been off at that time (if it was asleep, macOS runs it when it wakes).")
    return (f"The daily search due {due:%a %d %b %H:%M} did not run. {e(why)} Press “Search now” {here}, "
            "or change the time under <a href='/search#search'>Search</a>.")


KEYS_LINK = "<a href='/settings#keys'>Settings, Keys</a>"
FREE_STILL = " The free job boards were still searched."


def problem_words(err):
    """One search problem as a sentence that says what to do (html). Known problems get their fix; others their
    first 120 characters, without the JSON a service sent."""
    t = " ".join(str(err or "").split())
    low = t.lower()
    treg = low.startswith("treg") or " treg " in f" {low} "
    if treg and ("402" in low or "insufficient_balance" in low or "balance" in low):
        return ("The paid search (Treg) stopped: its balance is too low. Add funds at "
                "<a href='https://treg.to/app#billing' target=_blank rel=noopener>treg.to/app#billing</a> or change the Treg token in "
                + KEYS_LINK + "." + FREE_STILL)
    if "treg_token" in low and ("no treg_token" in low or "not set" in low):
        return "The paid search (Treg) has no token. Add it in " + KEYS_LINK + "." + FREE_STILL
    if treg and re.search(r"http 40[13]\b", low):
        return "The paid search (Treg) refused the token. Check the Treg token in " + KEYS_LINK + "." + FREE_STILL
    if treg and "pass the $" in low:
        cap = re.search(r"\$[\d.]+", t)
        return f"Part of the paid search was skipped: it would have cost more than your cap of {e(cap.group(0) if cap else 'the cap')} a search."
    if treg and "no lane reaches weight" in low:
        return "The paid search had no kind of work to look for. Put one in every search under <a href='/search#lanes'>Search, Kinds of work</a>."
    if low.startswith("scoring") and re.search(r"\b40[13]\b|authentic|api key|x-api-key", low):
        return "Claude could not score the new roles: the Anthropic key was refused. Check it in " + KEYS_LINK + ". They are scored in the next search."
    if low.startswith("scoring") and ("credit" in low or "balance" in low or "billing" in low):
        return ("Claude could not score the new roles: the Anthropic account has no credit left. Add credit at "
                "<a href='https://console.anthropic.com/settings/billing' target=_blank rel=noopener>console.anthropic.com</a>. They are scored in the next search.")
    if low.startswith("scoring"):
        return "Claude could not score some new roles; they are scored in the next search."
    m = re.match(r"(greenhouse|lever|ashby):([^:]+):", t)
    if m:
        return f"The {e(m.group(1).title())} board of {e(m.group(2))} did not answer; the other boards were searched."
    short = re.split(r"\s*[{\[]", t, 1)[0].rstrip(" :;,")          # no JSON on screen
    short = short if len(short) <= 120 else short[:120].rsplit(" ", 1)[0] + "…"
    return e(short[:1].upper() + short[1:]) + ("" if short.endswith((".", "…")) else ".")


def problems(errs):
    """The search's problems as sentences, the same problem from several searches said once."""
    return list(dict.fromkeys(problem_words(x) for x in errs or [] if str(x or "").strip()))


def _banner(con, on=""):
    """At most one box, about the search only: its problem, a search that never ran, or a daily search that was missed.
    A new search removes it at once (class lastprob, see watch())."""
    now, text = time.time(), ""
    try:
        last = con.execute("SELECT started, finished, errors FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
        busy = STATE["running"] or con.execute("SELECT 1 FROM runs WHERE finished IS NULL AND started > ?", (now - 1800,)).fetchone()
        said = problems(jl(last["errors"], []) if last else [])
        here = "at the top right" if on not in ("/", "/search") else "at the top of this page"
        if busy:
            pass
        elif said:
            more = len(said) - 1
            text = (f"The last search ({when(last['started'])}) had a problem. {said[0]}"
                    + (f" <a href='/search#history'>{more} more in Search history</a>" if more else ""))
        elif not last:
            text = f"No search has run yet. Press “Search now” {here}."
        elif missed_daily(con, now):
            text = missed_daily(con, now, here)
        elif last["finished"] < now - 2 * 86400:
            text = (f"No search has finished since {dt.datetime.fromtimestamp(last['finished']):%d %b}. "
                    f"Press “Search now” {here}, or check the daily search under <a href='/search#search'>Search</a>.")
    except Exception:
        return ""
    return f"<div class='note warn lastprob'><span>{text}</span></div>" if text else ""


def start_here():
    """What a tab shows before the profile is ready, true to the moment."""
    if setup.JOB["running"]:
        msg = "Your profile is being built. Follow the progress in Settings."
    elif setup.reviewing() is not None:
        msg = "One step left: check your profile in Settings and confirm it."
    elif setup.JOB["error"]:
        msg = "Building your profile stopped. See what happened in Settings."
    else:
        msg = ("Your profile is built with Claude from your CV, LinkedIn and portfolio. Settings shows how, and where your keys go. "
               "Job Radar then starts finding jobs that fit you.")
    return f"<div class=card><h2>Start in Settings</h2><p>{msg}</p><div class=acts><a class='btn p' href='/settings'>Open Settings</a></div></div>"


def jl(v, d=None):
    try:
        return json.loads(v) if v else d
    except ValueError:
        return d


STATUS_WORDS = {"saved": "saved", "applied": "applied", "dismissed": "not interested", "filtered": "dropped", "closed": "closed"}


READ_NOTE = "Claude's first read; it can overstate. The packet checks every claim against your facts."
RADAR_NOTE = "Best fit first. Fit is Claude's first read of the posting and can overstate; the packet checks every claim against your facts."
CURRENCY = {"USD": "$", "EUR": "€", "GBP": "£"}
PER = {"yearly": "a year", "monthly": "a month", "weekly": "a week", "daily": "a day", "hourly": "an hour"}


def salary_words(s):
    """'149040.0–195615.0 USD yearly' -> '$149,040–195,615 a year'. Other forms are kept, with · for •."""
    s = " ".join(str(s or "").split())
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*[–-]\s*(\d+(?:\.\d+)?|\?)\s*([A-Z]{3})?\s*([a-z]+)?", s)
    if not m:
        return s.replace(" • ", " · ")
    lo, hi, cur, per = m.groups()
    sym = CURRENCY.get(cur or "", f"{cur} " if cur else "")
    amount = f"{sym}{float(lo):,.0f}–{float(hi):,.0f}" if hi != "?" else f"from {sym}{float(lo):,.0f}"
    return amount + (f" {PER.get(per, per)}" if per else "")


def clean_words(t):
    """The scorer's own words for your facts ('your block') in yours."""
    t = re.sub(r"\b([Yy]our|[Tt]he) block's\b", lambda m: "Your" if m.group(1)[0].isupper() else "your", str(t or ""))
    plural = {"shows": "show", "does": "do", "is": "are", "lists": "list", "mentions": "mention", "has": "have", "says": "say"}
    t = re.sub(r"\b([Yy]our|[Tt]he) block (shows|does|is|lists|mentions|has|says)\b",
               lambda m: ("Your" if m.group(1)[0].isupper() else "your") + " facts " + plural[m.group(2)], t)
    return re.sub(r"\b([Yy]our|[Tt]he) block\b", lambda m: "Your facts" if m.group(1)[0].isupper() else "your facts", t)


def first_sentence(t, cap=220):
    t = " ".join(clean_words(t).split())
    m = re.match(r"(.+?[.!?])(?:\s|$)", t)
    t = m.group(1) if m else t
    return t if len(t) <= cap else t[:cap].rsplit(" ", 1)[0] + "…"


def split_gaps(j):
    """The gaps in two lists: what could rule the role out, and what is only to confirm."""
    real, check = [], []
    for g in (clean_words(x).strip() for x in jl(j["gaps"], [])):
        if not g:
            continue
        if re.match(r"to confirm\s*:", g, re.I):
            g = g.split(":", 1)[1].strip()
            check.append(g[:1].upper() + g[1:])
        elif re.search(r"\bconfirm\b", g, re.I):
            check.append(g[:1].upper() + g[1:])
        else:
            real.append(g[:1].upper() + g[1:])
    return real, check


LIVE = re.compile(r"\b(?:live(?: and work)? in|work from|reside in|be based in)\s+(?:the\s+)?([A-Z][\w.' -]*?)(?=\s+(?:for|as|and|or|to|with|on)\b|\s*[;,.()]|$)")
MOVE = re.compile(r"relocat|on-?site|in-person|in person|\bmove to\b", re.I)
ONLY = re.compile(r"\b(US|USA|U\.S\.|United States|Canada|UK|United Kingdom)\s+only\b", re.I)
SHORT = {"united states": "US", "usa": "US", "us": "US", "u.s.": "US", "u.s": "US", "united kingdom": "UK", "uk": "UK"}


def place_verdict(j, rules):
    """Can you do this role from where you are, in words: (kind, words). kind: far (you would have to live or move
    there), near (on site in a place you chose), open (a place you can work from), ask (not clear)."""
    real, _ = split_gaps(j)
    allow = []
    try:
        allow = [a for a in rules.get("allow_locations", []) if a != "remote"]
        if ("eu" in allow or "europe" in allow) and not rules.get("remote_where_allowed"):
            from . import onboard                 # "EU" as a place means its countries, unless only the places named count
            allow += [c.lower() for c in onboard.EU]
        loc = pipeline.place_text(j["location"])
        here = any(pipeline._word(a, loc) for a in allow)
    except Exception:
        here = False
    def yours(place):                     # "Europe", "EU", "Romania": a place you can work from is not a limit
        try:
            return any(pipeline._word(a, pipeline.place_text(place)) for a in allow)
        except Exception:
            return False
    m = ONLY.search(str(j["location"] or ""))
    if m and not yours(m.group(1)):
        return "far", f"{SHORT.get(m.group(1).lower(), m.group(1))} residents only"
    for g in real:
        m = LIVE.search(g)
        if m:
            place = m.group(1).strip().rstrip(".")
            if yours(place):
                continue                          # "live in Europe": fine, but the location may still name one country
            place = SHORT.get(place.lower(), place)
            return "far", (f"{place} residents only" if len(place) <= 18 else "Residents only")
        if MOVE.search(g):
            return ("near", "On site, in a place you chose") if here else ("far", "You would have to move")
    if rules.get("remote_where_allowed") and j["remote"] and not here:   # "Germany (Remote)": remote, but tied to a place
        rest = re.sub(r"\((?:remote|hybrid|in-person|on-site)\)|\bremote\b|[-–;:,]+\s*$", " ", str(j["location"] or ""), flags=re.I).strip(" ,;-–")
        if rest and not any(pipeline._word(w, rest.lower()) for w in pipeline.REGION_WORDS):
            first = rest.split(";")[0].split(",")[-1].strip() or rest
            return "far", (f"{first} only" if len(first) <= 18 and "+" not in first else "Tied to other countries")
    return ("open", "Open to you") if here else ("ask", "Location to confirm")


def radar_rules():
    try:
        return profile.active().config()["rules"]
    except Exception:
        return {}


def avoided(company):
    """Is this company on your avoid list already?"""
    key = pipeline.company_key(company or "")
    return bool(key) and key in {pipeline.company_key(c) for c in radar_rules().get("avoid_companies", [])}


def verdict_chip(verdict):
    return f" <span class='chip v {verdict[0]}'>{e(verdict[1])}</span>" if verdict else ""


def posted_words(j):
    """'posted 3 days ago'; an old posting says it may be closed. '' when the posting gives no date."""
    try:
        raw, src = j["posted"], j["source"]
    except (IndexError, KeyError):
        return ""
    try:
        p = dt.datetime.fromisoformat(str(raw or "").replace("Z", "+00:00"))
    except ValueError:
        return ""
    if p.tzinfo is None:
        p = p.replace(tzinfo=dt.timezone.utc)
    days = max(0, (dt.datetime.now(dt.timezone.utc) - p).days)
    ago = ("posted today" if days == 0 else "posted yesterday" if days == 1 else f"posted {days} days ago" if days < 60
           else f"posted {days // 30} months ago" if days < 730 else f"posted {days // 365} years ago")
    if pipeline.too_old(radar_rules(), {"posted": raw, "source": src}):
        return f"<span class=old>{ago}: it may be closed</span>"
    return ago


def where_line(j, verdict=None):
    bits = [f"<span class=co>{e(j['company'] or '')}</span>" if j["company"] else "",
            e(j["location"] or ""), "remote" if j["remote"] and "remote" not in str(j["location"] or "").lower() else "",
            e(salary_words(j["salary"])) if j["salary"] else "", posted_words(j)]
    return " · ".join(x for x in bits if x) + verdict_chip(verdict)


def lanes_map(con):
    return {l["id"]: l for l in db.lanes(con, active_only=False)}


def role_row(j, lanes, rules, keys, verdict):
    """One open role on the Radar in three short lines: the title with its fit and actions, where it is, and why you fit,
    which opens Claude's full read."""
    jid = e(j["id"])
    name = e(f"{j['title']}, {j['company']}" if j["company"] else str(j["title"] or ""))
    fit = f"<span class=fit>Fit {j['fit']:.0f}</span>" if j["fit"] is not None else "<span class='fit m'>not scored</span>"
    why = first_sentence(j["why_fit"]) if j["why_fit"] else ""
    url = pipeline.safe_url(j["url"])
    post = (f" · <a class=out href='{e(url)}' target=_blank rel=noopener aria-label='Open the posting: {name}'>Posting ↗</a>" if url else "")
    acts = btn("Save", onclick=f"fb('{jid}','save',this)", attrs=f"aria-label='Save: {name}'") + dismiss_part(j)
    return (f"<article class='card rr' id='r-{jid}' data-row data-id='{jid}' data-keys='{e(keys)}' data-title='{e(j['title'] or '')}' "
            f"data-company='{e(j['company'] or '')}'><h3><a href='/job/{jid}'>{e(j['title'])}</a></h3>{fit}<div class=acts>{acts}</div>"
            f"<p class=where>{where_line(j, verdict)}{post}</p>"
            f"<details class=read><summary><span class=why>{e(why) or 'Why it exists, what could rule it out'}</span></summary>"
            f"{role_read(j, lanes, note=False, fit_shown=why)}</details></article>")


def search_cost(con):
    """What a search costs here and how long it takes, one helper for every page: ('about $0.16', 2).
    The average of the last five searches that read postings and ran to the end: it is not a ceiling."""
    rows = con.execute("SELECT COALESCE(cost_llm,0)+COALESCE(cost_treg,0), errors FROM runs WHERE finished IS NOT NULL "
                       "AND fetched>0 ORDER BY id DESC LIMIT 5").fetchall()
    costs = [r[0] for r in rows if r[0] and not jl(r[1], [])] or [r[0] for r in rows if r[0]]   # a search a problem cut short is no guide
    cost = f"about {money(sum(costs) / len(costs))}" if costs else "a few cents"
    return cost, max(1, round(search_estimate(con) / 60))


def search_go(con, busy, primary=False):
    """Search now, with what it costs and how long it takes beside it; while a search runs, where its progress is."""
    if busy:
        return "<span class='go m'>A search is running: its progress is at the top.</span>"
    cost, mins = search_cost(con)
    return (f"<span class=go>{btn('Search now', primary, onclick='runNow(this)')}"
            f"<span class=m>{cost} · {mins} min</span></span>")


def when(t):
    """'today 08:38', 'yesterday 08:38', 'Tue 1 Dec, 08:38'."""
    d = dt.datetime.fromtimestamp(t)
    days = (dt.date.today() - d.date()).days
    return (f"today {d:%H:%M}" if days == 0 else f"yesterday {d:%H:%M}" if days == 1 else f"{d:%a} {d.day} {d:%b}, {d:%H:%M}")


def view_tabs(con, view):
    """Open, Not interested, Dropped: three views of the Radar, as text tabs (a filter is something else)."""
    n = {r[0]: r[1] for r in con.execute("SELECT status, COUNT(*) FROM jobs WHERE status IN ('scored','dismissed','filtered') GROUP BY status")}
    tabs = [("open", "/", "Open", n.get("scored", 0), "open"), ("dismissed", "/?view=dismissed", "Not interested", n.get("dismissed", 0), "dismissed"),
            ("dropped", "/?view=dropped", "Dropped", n.get("filtered", 0), "dropped")]
    return ("<div class=vtabs role=group aria-label='Which roles'>" + "".join(
        f"<a{' class=on aria-current=page' if k == view else ''} href='{u}'>{t}<span class=n data-count={c}>{v:,}</span></a>"
        for k, u, t, v, c in tabs) + "</div>")


def v_radar(con, q):
    view = q.get("view", [""])[0]
    if view == "dropped":
        return v_dropped(con, q)
    if view == "dismissed":
        return v_dismissed(con, q)
    lanes = lanes_map(con)
    lane = q.get("lane", [""])[0]
    show_far = q.get("far", [""])[0] != "hide"     # remote roles from anywhere are shown (George, 1 Dec 2026); hiding them is a choice, remembered
    rules = radar_rules()
    th = rules.get("fit_threshold", 6)
    allrows = con.execute("SELECT * FROM jobs WHERE status='scored' ORDER BY rank DESC").fetchall()
    verdicts = {r["id"]: place_verdict(r, rules) for r in allrows}
    is_far = lambda r: verdicts[r["id"]][0] == "far"
    allrows = sorted(allrows, key=lambda r: (-round(r["fit"] or 0), is_far(r)))   # within one fit, the ones you could take first
    seen = [r for r in allrows if show_far or not is_far(r)]
    per_lane = {}
    for r in seen:
        per_lane[r["lane"]] = per_lane.get(r["lane"], 0) + 1
    in_lane = [r for r in allrows if not lane or r["lane"] == lane]
    far = sum(1 for r in in_lane if is_far(r))
    rows = [r for r in in_lane if show_far or not is_far(r)]
    shown, rows = len(rows), rows[:100]
    last = con.execute("SELECT id, started, errors FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
    busy = con.execute("SELECT 1 FROM runs WHERE finished IS NULL AND started > ?", (time.time() - 1800,)).fetchone() or STATE["running"]
    newest = last["id"] if last else None
    is_new = lambda r: newest is not None and r["run_id"] == newest
    n_new = sum(1 for r in allrows if is_new(r))       # the same open roles the count before it counts
    keep = lambda **kw: "/?" + urllib.parse.urlencode({k: v for k, v in {"lane": lane, "far": "" if show_far else "hide", **kw}.items() if v})
    chip = lambda on, href, label, n, key="": (f"<a class='pill{' on' if on else ''}' href='{e(href)}'{' aria-current=true' if on else ''}>{e(label)}"
                                               f"<span class=n{' data-count=' + e(key) if key else ''}>{n}</span></a>")
    lane_chips = ([chip(not lane, keep(lane=""), "All kinds of work", len(seen), "open")]
                  + [chip(k == lane, keep(lane=k), v["name"], per_lane.get(k, 0), f"lane:{k}") for k, v in lanes.items() if per_lane.get(k) or k == lane])
    far_box = (f"<label class=farbox><input type=checkbox{' checked' if show_far else ''} data-href='{e(keep(far='hide' if show_far else ''))}' "
               f"onchange='farGo(this)'><span>Show roles you would have to move for (<span class=n data-count=far>{far}</span>)</span></label>" if far else "")
    many = len(lane_chips) > 2 or bool(lane)          # one kind of work only: nothing to filter
    counts = " · ".join(x for x in (f"<span data-count=open>{len(allrows)}</span> open", f"{n_new} new" if n_new else "",
                                    f"searched {when(last['started'])}" if last else "") if x)
    head = (f"<header class=rhead><h1>Radar</h1><span class=m>{counts}</span><span class=sp></span>"
            + ("" if not allrows and not busy else search_go(con, busy)) + "</header>" + view_tabs(con, "open")
            + (f"<div class=filters>" + (f"<div class=lanes role=group aria-label='Show one kind of work'>{''.join(lane_chips)}</div>" if many else "")
               + f"{far_box}</div>" if allrows and (many or far_box) else ""))
    if not rows:
        if far and not show_far:
            body = (f"<p class=empty>Every open role here is one you would have to move for. "
                    f"<a class=keepview href='{e(keep(far=''))}'>Show {'it' if far == 1 else f'the {far}'}</a></p>")
        elif lane:
            body = f"<p class=empty>No open roles here. <a class=keepview href='{e(keep(lane=''))}'>Show all open roles</a></p>"
        elif busy:
            body = "<p class=empty>A search is running (see the top of the page). New roles appear here when it is done.</p>"
        else:
            body = ("<div class=empty><p>No open roles. Everything found so far is saved, applied to or marked not interested.</p>"
                    f"<div class=acts style='justify-content:center'>{search_go(con, busy, primary=True)}</div></div>")
        return page("Radar", head + f"<div id=roles tabindex=-1>{body}</div>", "/", skip=("roles", "Skip to the roles"))
    groups = [("best", "Best fit (7 and up)", [r for r in rows if (r["fit"] or 0) >= 7]),
              ("border", f"Borderline ({th:g})" if th >= 6 else "Borderline (under 7)", [r for r in rows if (r["fit"] or 0) < 7])]
    out = []
    n_shown_new = sum(1 for r in rows if is_new(r))
    mixed = 0 < n_shown_new < len(rows)
    for k, label, rs in groups:
        if not rs:
            continue
        if mixed:
            rs = [r for r in rs if is_new(r)] + [r for r in rs if not is_new(r)]
        items = []
        for i, r in enumerate(rs):
            if mixed and not is_new(r) and (i == 0 or is_new(rs[i - 1])):
                old = sum(1 for x in rs if not is_new(x))
                items.append(f"<p class=div>From earlier searches · {old}</p>")
            items.append(role_row(r, lanes, rules, f"lane:{r['lane']} group:{k}" + (" far" if verdicts[r["id"]][0] == "far" else ""), verdicts[r["id"]]))
        h = f"<h2 id=h-{k}>{label} · <span class=n data-count=group:{k}>{len(rs)}</span></h2>"
        if k == "best" or not groups[0][2]:
            out.append(f"<section class=grp aria-labelledby=h-{k}>{h}{''.join(items)}</section>")
        else:
            out.append(f"<details class=grp id=borderline><summary>{h}</summary>{''.join(items)}</details>")
    if shown > len(rows):
        out.append(f"<p class=m>The best 100 of {shown} are shown.</p>")
    out.append(f"<p class=m>{RADAR_NOTE}</p>")
    return page("Radar", head + f"<div id=roles tabindex=-1>{''.join(out)}</div>", "/", skip=("roles", "Skip to the roles"))


DROP_ORDER = ["location", "excluded title word", "title filter", "language", "avoid-list company", "too old", "company flood", "duplicate",
              "closed", "hard requirement", "no lane", "too junior", "too senior", "low fit", "old card"]
DROP_HOME = {"location": ("/search#where", "Where and level"), "excluded title word": ("/search#titles-never", "Title words never to show"),
             "title filter": ("/search#titles-include", "Title words to look for"), "language": ("/search#languages", "Languages"),
             "avoid-list company": ("/search#avoid", "Companies to avoid"), "low fit": ("/search#s_fit", "Lowest score to keep"),
             "no lane": ("/search#lanes", "Kinds of work"), "hard requirement": ("/profile#facts", "Your facts"),
             "too junior": ("/search#seniority", "Levels to search"), "too senior": ("/search#seniority", "Levels to search")}


def slug(k):
    """A reason as one word, for the counters a row moves ("location or visa" -> "location-or-visa")."""
    return re.sub(r"[^a-z0-9]+", "-", str(k or "none").lower()).strip("-") or "none"


def drop_row(r, why, keys):
    """A role set aside, with Bring back; Bring back changes the row in place, with Undo."""
    jid = e(r["id"])
    name = e(f"{r['title']}, {r['company']}" if r["company"] else str(r["title"] or ""))
    meta = " · ".join(x for x in (e(r["company"] or ""), f"fit {r['fit']:.0f}" if r["fit"] is not None else "not scored",
                                  f"<span class='chip st'>{e(why)}</span>" if why else "") if x)
    return (f"<div class=drop data-row data-id='{jid}' data-keys='{e(keys)}' data-title='{e(r['title'] or '')}' data-company='{e(r['company'] or '')}'>"
            f"<span><a href='/job/{jid}'>{e(r['title'])}</a><br><span class=m>{meta}</span></span>"
            f"<span data-res><button onclick=\"fb('{jid}','restore',this)\" aria-label='Bring back: {name}'>Bring back</button></span></div>")


def find_box(view, qtext):
    return (f"<form class=row role=search method=get action='/' style='margin:0 0 12px;flex-wrap:nowrap'><input type=hidden name=view value='{e(view)}'>"
            f"<input type=search name=q value='{e(qtext)}' aria-label='Find by title or company' placeholder='Title or company' style='flex:1;min-width:0'>"
            "<button>Find</button>" + (f"<a href='/?view={e(view)}'>Clear</a>" if qtext else "") + "</form>")


def v_dropped(con, q):
    """Roles your rules or the score set aside, grouped by the reason, rule reasons first, each with the setting that decides it."""
    qtext = q.get("q", [""])[0].strip()[:80]
    open_why = q.get("why", [""])[0]
    try:
        n_more = max(20, min(2000, int(q.get("n", ["20"])[0])))
    except ValueError:
        n_more = 20
    like = f"%{qtext}%"
    flt = " AND (title LIKE ? OR company LIKE ?)" if qtext else ""
    args = (like, like) if qtext else ()
    counts = {r[0]: r[1] for r in con.execute(f"SELECT COALESCE(filter_reason,''), COUNT(*) FROM jobs WHERE status='filtered'{flt} GROUP BY 1", args)}
    total = sum(counts.values())
    order = [k for k in DROP_ORDER if counts.get(k)] + sorted(k for k in counts if k not in DROP_ORDER)
    out = [f"<header class=ph><h1>Radar</h1><p class=m>Dropped by your rules or the score, grouped by why; each group links to its rule.</p></header>",
           view_tabs(con, "dropped"), find_box("dropped", qtext)]
    if not total:
        out.append("<p class=empty>" + ("Nothing dropped matches that." if qtext else "Nothing dropped yet.") + "</p>")
    for k in order:
        n = counts[k]
        limit = n_more if k == open_why else 20
        score = k in ("low fit", "hard requirement", "no lane", "old card", "too junior", "too senior")
        rs = con.execute(f"SELECT * FROM jobs WHERE status='filtered' AND COALESCE(filter_reason,'')=?{flt} ORDER BY "
                         + ("COALESCE(fit,0) DESC, " if score else "") + "COALESCE(first_seen,0) DESC LIMIT ?", (k, *args, limit)).fetchall()
        words = REASON_WORDS.get(k, k) or "no reason kept"
        home = DROP_HOME.get(k)
        sl = re.sub(r"[^a-z]+", "-", (k or "none").lower()).strip("-")
        more = (f"<p><a href='/?{e(urllib.parse.urlencode({'view': 'dropped', 'why': k, 'n': limit + 20, **({'q': qtext} if qtext else {})}))}#why-{sl}'>"
                + (f"Show the other {n - len(rs)}" if n - len(rs) <= 20 else "Show 20 more") + f"</a> <span class=m>({len(rs)} of {n:,} shown)</span></p>" if n > len(rs) else "")
        out.append(f"<details class='card why' id='why-{sl}'{' open' if k == open_why or qtext else ''}><summary><b>{e(words[:1].upper() + words[1:])}</b>"
                   f"<span class='n m' data-count='why:{slug(k)}'>{n:,}</span></summary>"
                   + (f"<p class=m>Decided by <a href='{home[0]}'>{home[1]}</a>.</p>" if home else "")
                   + "".join(drop_row(r, "", f"why:{slug(k)}") for r in rs) + more + "</details>")
    return page("Dropped · Radar", "".join(out), "/")


def v_dismissed(con, q):
    """Roles you marked Not interested: why, added up, then the newest first, each with Bring back."""
    qtext = q.get("q", [""])[0].strip()[:80]
    try:
        n = max(40, min(2000, int(q.get("n", ["40"])[0])))
    except ValueError:
        n = 40
    like = f"%{qtext}%"
    flt = " AND (title LIKE ? OR company LIKE ?)" if qtext else ""
    args = (like, like) if qtext else ()
    total = con.execute("SELECT COUNT(*) FROM jobs WHERE status='dismissed'").fetchone()[0]
    why = con.execute("SELECT COALESCE(dismiss_reason,'no reason'), COUNT(*) n FROM jobs WHERE status='dismissed' GROUP BY 1 ORDER BY n DESC").fetchall()
    rs = con.execute(f"SELECT j.* FROM jobs j WHERE status='dismissed'{flt} ORDER BY (SELECT MAX(at) FROM feedback f WHERE f.job_id=j.id) DESC LIMIT ?",
                     (*args, n)).fetchall()
    found = con.execute(f"SELECT COUNT(*) FROM jobs WHERE status='dismissed'{flt}", args).fetchone()[0]
    out = [f"<header class=ph><h1>Radar</h1><p class=m>Roles you marked not interested, newest first.</p></header>",
           view_tabs(con, "dismissed")]
    if why:
        out.append("<p>Why you passed: " + " · ".join(f"{e(r[0])} <span class=n data-count='dis:{slug(r[0])}'>{r[1]}</span>" for r in why) + "</p>")
        if why[0][0] == "location or visa" and why[0][1] * 2 > total:
            out.append("<p class=m>Most are about location or visa. If the search should leave these out, check "
                       "<a href='/search#where'>where you can work</a>.</p>")
        out.append(find_box("dismissed", qtext))
    out.append("<div class=card>" + ("".join(drop_row(r, r["dismiss_reason"] or "", f"dis:{slug(r['dismiss_reason'] or 'no reason')}") for r in rs)
                                    or "<p class=empty>" + ("Nothing matches that." if qtext else
                                                            "Nothing yet. Roles you mark “Not interested” are listed here, and can be brought back.") + "</p>")
               + (f"<p><a href='/?{e(urllib.parse.urlencode({'view': 'dismissed', 'n': n + 40, **({'q': qtext} if qtext else {})}))}'>"
                  + (f"Show the other {found - len(rs)}" if found - len(rs) <= 40 else "Show 40 more") + "</a> "
                  f"<span class=m>({len(rs)} of {found:,} shown)</span></p>" if found > len(rs) else "") + "</div>")
    return page("Not interested · Radar", "".join(out), "/")


def day(t):
    """'1 Dec', or '' when there is no date."""
    try:
        d = dt.datetime.fromtimestamp(t) if t else None
    except (ValueError, OverflowError, OSError, TypeError):
        return ""
    return f"{d.day} {d:%b}" if d else ""


def iso_day(t):
    """The date for a date field ('2026-12-10'), or ''."""
    try:
        return dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d") if t and t < 4e9 else ""
    except (ValueError, OverflowError, OSError, TypeError):
        return ""


def usable_facts():
    """(ids a packet may cite now, every fact's words, the fact file), or (None, {}, {}) when it cannot be read."""
    try:
        fx = facts.load()
        texts = {k: (f.get("text") or ", ".join(x for x in (f.get("title"), f.get("org")) if x)) for k, f in fx["by_id"].items()}
        return set(facts.gated(fx)["by_id"]), texts, fx
    except (OSError, ValueError, KeyError):
        return None, {}, {}


def cited(p):
    """Every fact id the packet's résumé, letter and role-written lines rest on."""
    cl = jl(p["cover_letter"], [])
    tl = jl(p["tailored"], {}) if "tailored" in p.keys() else {}
    return (jl(p["resume_facts"], []) + [i for c in cl if c.get("pdf", True) and not c.get("edited") for i in c.get("fact_ids", [])]
            + [i for k in ("headline", "summary") if isinstance(tl.get(k), dict) for i in tl[k].get("fact_ids", [])])


def form_answers(p):
    """The form's questions and their answers: one row per label, no hidden parser fields."""
    out, seen = [], set()
    for a in jl(p["answers"], []) if p else []:
        label = re.sub(r"\s*\((text|select|textarea)\)\s*$", "", str(a.get("field", ""))).strip()
        if packet.not_a_question(label) or label.lower() in seen:
            continue
        seen.add(label.lower())
        out.append({**a, "field": label})
    return out


def packet_state(p, usable):
    """A saved role's packet in a word, for the queue: (kind, words)."""
    if not p or p["status"] == "closed":
        return "none", "No packet"
    if usable is not None and any(i not in usable for i in cited(p)):
        return "stale", "Facts changed: rebuild"
    if any(not a.get("answer") and a.get("status") != "skipped" for a in form_answers(p)):
        return "ask", "Needs your answer"
    return "ready", "Packet ready"


def live_words(note):
    """How the posting looked when the packet was built, in sentences: 'HTTP 403' becomes what it means for you."""
    out = []
    for part in (x.strip() for x in str(note or "").split(";")):
        low = part.lower()
        code = re.match(r"http (\d+)", low)
        if not part:
            continue
        if low.startswith("open"):
            out.append("The posting was open when this was built.")
        elif code:
            out.append("Their site would not let Job Radar check the posting" + (" (too many checks at once)" if code.group(1) == "429" else "")
                       + ": open it to see it is still live.")
        elif low.startswith("form not readable"):
            out.append("Its form could not be read here (their page builds it with script), so see it on their site.")
        elif low.startswith("the application form is on"):
            out.append("The form is on the employer's own site: paste its questions under Apply to get answers.")
        elif low.startswith("applies through"):
            out.append("You apply through " + part[len("applies through"):].strip() + ".")
        else:
            out.append(part[:1].upper() + part[1:] + ("" if part.endswith(".") else "."))
    return " ".join(out)


def variant_words(fx, v):
    """'product-design' -> 'Product designer version' (the résumé version by its name, not its id)."""
    label = (((fx or {}).get("variants") or {}).get(v or "") or {}).get("label") or str(v or "").replace("-", " ")
    label = re.sub(r"\s*\([^)]*\)", "", label).strip()
    return f"{label[:1].upper()}{label[1:]} version" if label else "your résumé"


RESULT = re.compile(r"\d|%|[$€£]|\b(grew|grow|cut|raised|reduc|increas|decreas|doubl|halv|improv|lower|boost|saved|won|led to|result|"
                    r"less|fewer|faster|so that|which (let|made|meant|gave|helped)|confirm|showed|went live|launched|shipped|adopted|opened)", re.I)


def what_note(line, fact):
    """Why a line is marked, and what to do: the result was in your fact but left out, or your fact gives none."""
    if not says_what(line):
        return ""
    if fact and not says_what(fact):
        return "your fact has a result this line left out: rebuild, or add it when you edit"
    return "no result: your fact says what you did, not what changed. If there was a result, add it to the fact on Profile"


def says_what(text):
    """A first test of your rule for résumés and letters: a line with no number and no outcome says what, not what changed."""
    return not RESULT.search(str(text or ""))


def closed_part(con):
    """Saved or applied roles whose posting closed since, each with Bring back."""
    closed = con.execute("SELECT * FROM jobs j WHERE status='closed' AND (closed_from IN ('saved','applied') OR (closed_from IS NULL AND EXISTS "
                         "(SELECT 1 FROM feedback f WHERE f.job_id=j.id AND f.action IN ('save','applied')))) "
                         "ORDER BY COALESCE(closed_at, last_seen) DESC LIMIT 30").fetchall()
    if not closed:
        return ""
    return (f"<section class=card id=closed aria-labelledby=h-closed><h2 id=h-closed>Closed since you saved them · {len(closed)}</h2>"
            "<p class=m>Gone from its board, or its page says “not found”. Still open? Bring it back.</p>"
            + "".join(drop_row(r, ("closed " + day(r["closed_at"])) if r["closed_at"] else "", "") for r in closed) + "</section>")


def saved_roles(con):
    return con.execute("SELECT * FROM jobs WHERE status='saved' ORDER BY rank DESC").fetchall()


QUEUE_ORDER = {"ask": 0, "ready": 1, "stale": 2, "none": 3}


def queue(con, rows):
    """The saved roles in the order to apply: a packet that needs your answer, then ready ones, then the rest; best fit first in each.
    -> [(row, (kind, words))]"""
    usable, _, _ = usable_facts()
    packets = {r["job_id"]: r for r in con.execute("SELECT * FROM packets")}
    out = [(r, packet_state(packets.get(r["id"]), usable)) for r in rows]
    return sorted(out, key=lambda x: QUEUE_ORDER.get(x[1][0], 9))      # stable: rank order within each state


def v_rush(con, q):
    """To apply: the queue of saved roles, or (?at=<id>) one of them in the role workspace, with the queue's bar."""
    rows = [r for r, _ in queue(con, saved_roles(con))]
    at = q.get("at", [""])[0]
    if at:
        j = con.execute("SELECT * FROM jobs WHERE id=?", (at,)).fetchone()
        if j and j["status"] == "saved":
            return workspace(con, j, order=rows)
    return queue_view(con, rows)


def queue_view(con, rows):
    head = "<header class=ph><h1>To apply</h1><p class=m>Your saved roles, ready packets first.</p></header>"
    if not rows:
        return page("To apply", f"<div class=rush>{head}<p class=empty>No saved roles. Save the roles you want on the <a href='/'>Radar</a>, "
                    "then apply to them here one by one.</p>" + closed_part(con) + "</div>", "/rush")
    rules = radar_rules()
    items, ready = [], []
    for r, (kind, words) in queue(con, rows):
        fit = f"<span class=fit>Fit {r['fit']:.0f}</span>" if r["fit"] is not None else "<span class='fit m'>not scored</span>"
        if kind in ("ready", "ask"):
            ready.append(r)
        items.append(f"<li data-id='{e(r['id'])}' data-title='{e(r['title'] or '')}' data-company='{e(r['company'] or '')}'>"
                     f"<a href='/rush?at={e(r['id'])}'><span class=t>{e(r['title'])}</span>"
                     f"<span class=m>{where_line(r, place_verdict(r, rules))}</span></a>{fit}"
                     + (f"<span class='chip ps {kind}'>{e(words)}</span>" if kind != "none" else "") + "</li>")
    first = ready[0] if ready else max(rows, key=lambda r: r["rank"] or 0)   # no packet ready: the best fit
    label = ("Apply to the one that is ready" if len(ready) == 1 else f"Start with the {len(ready)} that are ready" if ready
             else "Start with the best one")
    first_id = first["id"]                    # outside the f-string below: Python 3.11
    start = (f"<div class=acts style='margin:0 0 16px'>{btn(label, True, href=f'/rush?at={first_id}', attrs='data-start')}"
             "<span class=m id=resume hidden></span></div>")
    return page("To apply", f"<div class=rush>{head}{start}<section class=card aria-labelledby=h-queue><h2 id=h-queue>Saved · "
                f"<span class=n data-count=saved>{len(rows)}</span></h2><ol class=queue>{''.join(items)}</ol></section>{closed_part(con)}</div>", "/rush")


def btn(label, primary=False, key="", href="", onclick="", attrs="", cls=""):
    """A button in the app's own style (or a link that looks like one): primary (filled, one per screen), secondary
    (the default, outlined) or cls='quiet' (text only). key: the keyboard shortcut; the shortcuts are listed once, not on the buttons."""
    ka = (f" data-key={e(key)} aria-keyshortcuts={e(key)}" if key else "") + (f" {attrs}" if attrs else "")
    c = " ".join(x for x in ("p" if primary else "", cls) if x)
    if href:
        return f"<a class='btn{' ' + c if c else ''}'{ka} href='{e(href)}'><span data-label>{label}</span></a>"
    return f"<button{(' class=' + chr(39) + c + chr(39)) if c else ''}{ka} onclick=\"{onclick}\"><span data-label>{label}</span></button>"


KEYS_HELP = [("A", "I applied"), ("S", "Skip to the next role"), ("B", "Build or rebuild the packet"), ("O", "Open the posting")]


def keys_fold():
    """The keyboard shortcuts, listed once, with the switch to turn them off."""
    return ("<details class=keyfold><summary>Keyboard shortcuts</summary><dl>"
            + "".join(f"<dt><kbd>{k}</kbd></dt><dd>{t}</dd>" for k, t in KEYS_HELP)
            + "</dl><label class=m><input type=checkbox id=keys checked onchange='keysToggle(this)'> Use them</label></details>")


def copy_btn(label, text, cls="", name=""):
    """A button that copies text; name: what a screen reader hears ("Copy: City"), when the label alone repeats."""
    return (f"<button{(' class=' + cls) if cls else ''} data-c='{e(text)}'" + (f" aria-label='{e(name)}'" if name else "")
            + f" onclick='cp(this)'><span data-label>{e(label)}</span></button>")


def standing_answers():
    try:
        return packet.standing(profile.active().config(), facts.load())
    except (OSError, ValueError, KeyError):
        return []


EXAMPLES = {"notice": "1 month", "start": "1 February 2027, or two weeks after an offer", "salary": "€60,000 a year, gross",
            "heard": "LinkedIn", "sponsorship": "No, I have the right to work in the EU"}


def my_location():
    try:
        return (facts.load().get("person") or {}).get("location", "")
    except (OSError, ValueError, KeyError):
        return ""


def need_row(label, attrs, hint="", pre="need", value=""):
    """An answer the form needs and you have not given: a short field and Save, right where you paste from.
    Saved, it turns into the usual row with Copy (wsSave)."""
    fid = pre + "-" + re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
    return (f"<div data-need {attrs} data-label='{e(label, quote=True)}'><span><label for='{fid}'><b>{e(label)}</b></label>"
            + (f"<span class=m> · for example: {e(hint)}</span>" if hint else "")
            + (f"<span class=m> · suggested from where you are based: check it</span>" if value else "")
            + f"<input type=text id='{fid}' class=short autocomplete=off value='{e(value, quote=True)}'></span>"
            f"<button onclick='wsSave(this)' aria-label='Save: {e(label, quote=True)}'>Save</button><span class='m said' role=status></span></div>")


def answers_part(p, sent=False, qs=None):
    """One list to paste from: this role's form answers first, then your standing answers, each with Copy.
    What the form asks and you have not answered yet gets a field here (qs: this role's open questions), so you
    answer it where you need it; the same answer then serves every form that asks."""
    ans = form_answers(p)
    ready = [(a["field"], a["answer"]) for a in ans if a.get("answer")]
    todo = [a["field"] for a in ans if not a.get("answer") and a.get("status") != "skipped"]
    skipped = [a["field"] for a in ans if not a.get("answer") and a.get("status") == "skipped"]
    have = {k.lower() for k, _ in ready}
    standing = [(k, v) for k, v in standing_answers() if k.lower() not in have]
    rows = ready + standing
    items = "".join(f"<div><span><b>{e(k)}</b><br>{e(v)}</span>{copy_btn('Copy', v, 'quiet', name=f'Copy: {k}')}</div>" for k, v in rows)
    if skipped:
        items += f"<div><span class=m>Left blank on purpose: {', '.join(e(x) for x in skipped)}</span></div>"
    by_key = {}
    for r in qs or []:
        by_key.setdefault(packet.field_key(r["field"]), []).append(r)
    inline = [(f, by_key[packet.field_key(f)]) for f in todo if packet.field_key(f) in by_key] if not sent else []
    rest = [f for f in todo if f not in [x for x, _ in inline]]
    if inline:
        items += (f"<div class=gap data-needline><span><b><span data-needn>{len(inline)}</span> <span data-needv>need{'s' if len(inline) == 1 else ''}</span> your answer.</b> "
                  "<span class=m>Saved here, it fills every form that asks the same.</span></span></div>"
                  + "".join(need_row(field_label(f), f"data-ids='{','.join(str(r['id']) for r in rs)}' data-every={1 if packet._reusable(f) else 0}",
                                     value=from_profile(field_label(f), my_location())) for f, rs in inline))
    if rest:
        items += (f"<div class=gap><span><b>{len(rest)} " + ("left for you to fill in on the form:" if sent else f"need{'s' if len(rest) == 1 else ''} your answer:")
                  + "</b> " + ", ".join(e(x) for x in rest) + "</span>" + ("" if sent else btn("Answer on Profile", href=f"/profile#q-job-{p['job_id']}")) + "</div>")
    allt = "\n\n".join(f"{k}\n{v}" for k, v in rows)
    try:
        st = profile.active().config().get("standing", {})
    except Exception:
        st = {}
    unset = [(k, label) for k, label in packet.STANDING if not str(st.get(k, "")).strip() and label.lower() not in have]
    more = ("" if sent or not unset else
            f"<details class=unset><summary>Answers most forms ask, not set yet ({len(unset)})</summary><div class=answers>"
            + "".join(need_row(label, f"data-st={k}", EXAMPLES.get(k, ""), "st") for k, label in unset)
            + "</div><p class=m>Set once, each is listed here to copy for every role.</p></details>")
    foot = "" if sent else "<p class=m><a href='/profile#answers'>See all your answers</a></p>"
    if not rows and not todo and not skipped:
        return f"<div class=sub><h3>Answers to paste</h3>{more or '<p class=m>No answers kept for this form.</p>'}{foot}</div>"
    return (f"<div class=sub><h3>Answers to paste</h3><div class=row><span class=m>"
            + ("What you answered on the form." if sent else "Your name, email, phone and files you fill in yourself.")
            + "</span>" + (copy_btn("Copy all", allt, "", name="Copy all answers") if len(rows) > 1 else "") + "</div>"
            f"<div class=answers>{items}</div>{more}{foot}<span class='m cpst' role=status></span></div>")


def flags_part(p):
    """The packet's red flags: what in the posting your record does not meet. First, because it can end the role here."""
    flags = jl(p["red_flags"], []) if p else []
    if not flags:
        return ""
    return ("<div class=sub><h3>Check these first</h3>" + "".join(f"<p class=flag><b>{e(f['requirement'])}</b> {e(f['why'])}</p>" for f in flags) + "</div>")


def dismiss_part(j):
    """"Not interested ▾": one press opens the reasons; choosing one marks the role (with Undo where the row stays).
    "The company" then offers to avoid it from now on, on the row's result line."""
    jid = e(j["id"])
    name = e(f"{j['title']}, {j['company']}" if j["company"] else str(j["title"] or ""))
    items = []
    for r in pipeline.DISMISS_REASONS:
        label = {"company": "The company"}.get(r, r[:1].upper() + r[1:])
        items.append(f"<button type=button aria-label='{e(label)}: {name}' onclick=\"fb('{jid}','dismiss',this,{e(json.dumps(r))})\">{e(label)}</button>")
    return (f"<details class=menu><summary aria-label='Not interested: {name}'>Not interested ▾</summary>"
            f"<div class=list role=group aria-label='Why not: {name}'><span class=m>Why not?</span>{''.join(items)}</div></details>")


def role_read(j, lanes, note=True, fit_shown="", confirm=True, head_via=False):
    """What Claude read in the posting: why the role exists, why you fit, what could rule it out, what to confirm.
    fit_shown: the part of "why you fit" already on screen (the Radar row): not said twice.
    confirm=False: the packet's checked flags stand in for the "to confirm" list. head_via: the page's head names the source already."""
    real, check = split_gaps(j)
    check = check if confirm else []
    ul = lambda xs: "<ul class=gaps>" + "".join(f"<li>{e(g)}</li>" for g in xs) + "</ul>"
    ln = lanes.get(j["lane"], {}).get("name", j["lane"] or "")
    via = sources.source_name(j["source"] if "source" in j.keys() else "")
    rows = [("Why it exists", e(clean_words(j["why_exists"])) or "<span class=m>not scored yet</span>"),
            ("Why you fit", e(clean_words(j["why_fit"])) or "<span class=m>not scored yet</span>")]
    if fit_shown and " ".join(clean_words(j["why_fit"]).split()) == fit_shown:
        rows.pop()
    if real:
        rows.append(("Could rule it out", f"<div class=gap>{ul(real)}</div>"))
    if check:
        rows.append(("To confirm", ul(check)))
    if not real and not check and confirm:
        rows.append(("Gaps", "<span class=m>none named</span>"))
    if ln or via:
        rows.append(("Kind of work", (f"<span class=chip>{e(ln)}</span>" if ln else "") + (f" <span class=m>found via {e(via)}</span>" if via and not head_via else "")))
    return ("<dl>" + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in rows) + "</dl>"
            + (f"<p class=m>{READ_NOTE}</p>" if note else ""))


def role_head(j, crumb=""):
    """The role at the top of its page, in every state: the title as the page's h1, company, place, pay, the fit, and the
    posting's one link. An applied role shows its stage and whether its follow-up is due instead of the fit."""
    jid = e(j["id"])
    via = sources.source_name(j["source"] if "source" in j.keys() else "")
    where = " · ".join(e(x) for x in (j["company"], j["location"], "remote" if j["remote"] and "remote" not in str(j["location"] or "").lower() else "",
                                       salary_words(j["salary"]) if j["salary"] else "pay not stated", f"via {via}" if via else "") if x)
    url = pipeline.safe_url(j["url"])
    post = (f" · <a href='{e(url)}' target=_blank rel=noopener data-key=o aria-keyshortcuts=o>Open the posting ↗</a>" if url else "")
    if j["status"] == "applied":
        st = j["stage"] or "applied"
        due = bool(j["follow_up_at"]) and j["follow_up_at"] <= time.time() and st not in ENDED
        name = e(f"{j['title']}, {j['company']}" if j["company"] else str(j["title"] or ""))
        right = (f"<div class=hstate><span>Stage: <b data-stage='{jid}'>{e(st)}</b>" + (f" <span class='chip due' data-due='{jid}'>due</span>" if due else "") + "</span>"
                 + (f"<div class=acts data-row><button onclick=\"fu('{jid}',7,this)\" aria-label='Followed up: remind in 7 days ({name})'>"
                    "Followed up: remind in 7 days</button>"
                    f"<button class=quiet onclick=\"stage('{jid}','no reply',this)\" aria-label='No reply: close it ({name})'>No reply: close it</button></div>"
                    if due else "") + "</div>")
        v = None
    else:
        right = f"<span class=fit>Fit {j['fit']:.0f}</span>" if j["fit"] is not None else "<span class='fit m'>not scored yet</span>"
        v = place_verdict(j, radar_rules())
    return (f"<header class=ph>{crumb}<div class=row><h1>{e(j['title'])}</h1><span class=sp style='flex:1'></span>{right}</div>"
            f"<p class=m>{where}{verdict_chip(v)}{post}</p></header>")


def step(n, title, body, state="", fold=""):
    """One step of the role workspace. The numbers never change: 1 The role, 2 Your packet, 3 Apply.
    state: now (the one to do), done, later (comes after the one to do). fold: a one-line summary; the step starts folded to it."""
    h = (f"<h2 id=step-{n}><span class=n aria-hidden=true>{'✓' if state == 'done' else n}</span>{title}"
         + (" <span class='m st'>(done)</span>" if state == "done" else "") + (f" <span class='m sum'>{fold}</span>" if fold else "") + "</h2>")
    cls = f"card step{(' ' + state) if state else ''}"
    if fold:
        return f"<details class='{cls}' id=s{n}><summary>{h}</summary>{body}</details>"
    return f"<section class='{cls}' id=s{n} aria-labelledby=step-{n}>{h}{body}</section>"


def posting_text(j):
    return f"<details><summary>Posting text</summary><pre>{e(j['description'][:12000])}</pre></details>" if j["description"] else ""


def role_step(j, lanes, p):
    """Step 1, The role: Claude's read and the packet's flags, with Save, Not interested and Remove.
    Once a packet exists the role is decided, so the step folds to one line."""
    st = j["status"]
    jid = e(j["id"])
    name = e(f"{j['title']}, {j['company']}" if j["company"] else str(j["title"] or ""))
    flags = jl(p["red_flags"], []) if p else []
    acts = []
    if st in ("scored", "new"):
        acts.append(btn("Save", True, onclick=f"fb('{jid}','save',this)", attrs=f"aria-label='Save: {name}'"))
    acts.append(dismiss_part(j))
    if st == "saved":
        acts.append(btn("Remove from To apply", onclick=f"fb('{jid}','unsave',this)", attrs=f"aria-label='Remove from To apply: {name}'", cls="quiet d"))
    body = (flags_part(p) + role_read(j, lanes, note=not p, confirm=not flags, head_via=True)
            + f"<div class=acts>{''.join(acts)}</div>" + posting_text(j))
    if not p:
        return step(1, "The role", body, "now")
    real, check = split_gaps(j)
    bits = []                                       # the fit is in the page's head already
    if flags:
        bits.append(f"{len(flags)} thing{'s' if len(flags) != 1 else ''} your facts do not show")
    else:
        bits += [f"{len(real)} could rule it out" if real else "", f"{len(check)} to confirm" if check else ""]
    return step(1, "The role", body, "done", fold=" · ".join(x for x in bits if x) or "Claude's read of the posting")


def packet_view(j, p, usable, texts, fx, sent=False):
    """What the packet says, to read before you send it: the PDFs first, the headline and summary a recruiter reads,
    the lines written for this role, the letter. sent: the record of what you sent. -> (html, stale)"""
    jid = e(j["id"])
    cl = jl(p["cover_letter"], [])
    tl = jl(p["tailored"], {}) if "tailored" in p.keys() else {}
    used = jl(p["resume_facts"], [])
    gone = [i for i in dict.fromkeys(cited(p)) if usable is not None and i not in usable]
    stale = bool(gone) and not sent
    out = []
    if stale:
        held = [texts[i] for i in gone if i in texts]
        removed = sum(1 for i in gone if i not in texts)
        what = ([f"{len(held)} line{'s' if len(held) != 1 else ''} you have put on hold (“{e(held[0][:90])}”{' and others' if len(held) > 1 else ''})"]
                if held else []) + ([f"{removed} line{'s' if removed != 1 else ''} you have removed"] if removed else [])
        out.append(f"<div class='note warn'><span><b>Your facts changed since this packet was built.</b> It uses {' and '.join(what)}. "
                   "Rebuild it before you send it (about $0.02, under a minute).</span>"
                   + btn("Rebuild packet", True, key="b", onclick=f"build('{jid}',this)") + "</div>")
    rp = Path(p["resume_path"] or "")
    lp = Path(p["letter_path"]) if "letter_path" in p.keys() and p["letter_path"] else None
    old = "old " if stale else ""
    letter_text = "\n\n".join(c["text"] for c in jl(p["cover_letter"], []) if c.get("pdf", True))
    sep = "<span class=sep aria-hidden=true>·</span>"
    doc = lambda what, path, key, copy="": (                # one row per document: open it, download it (and copy the letter's text)
        f"<div class=docrow><b>{what}</b><a href='/files/{e(path.name)}' target=_blank rel=noopener data-pdf={key} "
        f"aria-label='Open the {old}{what.lower()} PDF'>Open ↗</a>{sep}<a download href='/files/{e(path.name)}' "
        f"aria-label='Download the {old}{what.lower()}'>Download</a>" + (f"{sep}{copy}" if copy else "") + "</div>")
    docs = ([doc("Résumé", rp, "resume")] if p["resume_path"] else []) + ([doc(
        "Letter", lp, "letter", copy_btn("Copy its text", letter_text, "quiet", name="Copy the letter text") if letter_text and not sent else "")] if lp else [])
    if docs and not has_pdf(p):
        docs = []
        out.append("<div class='note warn'><span>The PDFs of this packet are missing from your profile folder. "
                   + ("" if sent else "Rebuild the packet to make them again.") + "</span></div>")
    if docs:
        out.append(f"<div class=docs>{''.join(docs)}</div>")
    n = lambda t: len(t.get("fact_ids", []))
    mark = lambda t: not sent and says_what(t)     # what was sent is a record: no marks
    tops = [(k, tl[k]) for k in ("headline", "summary") if isinstance(tl.get(k), dict)]
    if tops:
        out.append("<div class=lead>" + "".join(
            f"<p class={'hl' if k == 'headline' else 'sm'}>{e(t['text'])} <span class=m>· {'headline' if k == 'headline' else 'summary'}, "
            f"from {n(t)} fact{'s' if n(t) != 1 else ''}</span></p>" for k, t in tops) + "</div>")
    inpdf = [c for c in cl if c.get("pdf", True)]
    left = [c for c in cl if not c.get("pdf", True)]
    pg = p["resume_pages"] if "resume_pages" in p.keys() else None
    pages = ("one page" if pg == 1 else f"{pg} pages" + ("" if p["resume_variant"] == "full" else ", still too long after trimming: check it")) if pg else ""
    out.append(f"<p class=m>Résumé: {e(variant_words(fx, p['resume_variant']))}" + (f" · {pages}" if pages else "")
               + (f", from {len(used)} of your facts" if used else "") + ".</p>")
    lines = tl.get("bullets") if isinstance(tl.get("bullets"), dict) else {}
    lines = [(i, t) for i, t in lines.items() if i in used]
    if lines:
        out.append("<h3>Lines written for this role</h3><p class=m>Each says only what its fact says, in this posting's words; the other lines "
                   "are your facts word for word.</p><ul class=rewrites>" + "".join(
                       f"<li{' class=gap' if what_note(t, texts.get(i)) else ''}>{e(t)}"
                       + (f" <span class=m>· {e(what_note(t, texts.get(i)))}</span>" if what_note(t, texts.get(i)) else "")
                       + f"<br><span class=m>Your fact: {e(texts.get(i) or 'a fact you have since removed or put on hold')}</span></li>" for i, t in lines) + "</ul>")
    paras, srcs = [], []
    for k, c in enumerate(inpdf):
        weak = c.get("edited") or c.get("unsourced") or not c.get("fact_ids")
        src = ("your own words: check them yourself" if c.get("edited") else
               "no fact behind it; it is in this older PDF" if weak else f"from {n(c)} fact{'s' if n(c) != 1 else ''}")
        what = not weak and 0 < k < len(inpdf) - 1 and mark(c["text"])     # the opening and the close say why you and what next
        paras.append(f"<p class={'gap' if weak or what else 'ok'}>{e(c['text'])} <span class=m>· {e(src)}"
                     + (" · says what you did, not what changed" if what else "") + "</span></p>")
        if c.get("fact_ids") and not c.get("edited"):
            srcs.append(f"<li><span class=m>{e(c['text'][:60])}…</span><ul>"
                        + "".join(f"<li>{e(texts.get(i) or 'a fact you have since removed or put on hold')}</li>" for i in c["fact_ids"]) + "</ul></li>")
    paras += [f"<p class=gap><s>{e(c['text'])}</s> <span class=m>· left out of the PDF: no fact behind it. "
              "If it is true, put it back when you edit the letter.</span></p>" for c in left]
    behind = f"<details><summary>The facts behind each paragraph</summary><ol class=m>{''.join(srcs)}</ol></details>" if srcs else ""
    if sent:
        out.append(f"<h3>Your letter</h3>{''.join(paras) or '<p class=m>No letter was kept.</p>'}{behind}")
    else:
        draft = e(chr(10).join(c["text"] + chr(10) for c in inpdf).strip())
        out.append("<h3>Your letter</h3><p class=m>Check each paragraph says why you, what changed and the result.</p><div class=letter-box>"
                   f"<div class=letter-read{' hidden' if not inpdf else ''}>{''.join(paras)}<div class=acts>"
                   "<button onclick='editLetter(this,true)'>Edit the letter</button></div></div>"
                   f"<div class=letter-edit{'' if not inpdf else ' hidden'}><label class=m for='letter-{jid}'>"
                   + ("No letter yet: write it here, a blank line between paragraphs." if not inpdf else
                      "A blank line between paragraphs. What you save is the letter; changed paragraphs count as your own words, so check them yourself.")
                   + f"</label><textarea id='letter-{jid}' class=letter oninput='letterDirty(this)'>{draft}</textarea><div class=acts>"
                   + btn("Save and update the PDF", onclick=f"letter('{jid}',this)", attrs="data-save")
                   + ("<button onclick='editLetter(this,false)'>Cancel</button>" if inpdf else "") + f"</div></div></div>{behind}")
    if not sent and not stale:
        out.append(f"<div class='acts check' data-pk='{jid}:{int(p['created'] or 0)}'><button class=p onclick='looksRight(this)'>Looks right</button>"
                   "<span class=m>Press it once you have read it, or open both PDFs.</span></div>")
    cost = f" · cost ${p['cost']:.2f}" if p["cost"] else ""
    out.append(f"<div class='acts foot'><span class=m>Built {when(p['created']) if p['created'] else ''}{cost}. {e(live_words(p['live_note']))}</span>"
               + ("" if sent or stale else "<span class=sp style='flex:1'></span>"
                  + f"<button class=quiet onclick=\"if(confirm('Rebuild this packet? About $0.02. An edited letter is kept.'))build('{jid}',this)\">Rebuild packet</button>")
               + "</div>")
    return "".join(out), stale


def has_pdf(p):
    """Are the packet's PDFs in the profile folder (where /files/ serves them from)?"""
    try:
        docs = profile.active().documents
        return all((docs / Path(x).name).exists() for x in (p["resume_path"], p["letter_path"] if "letter_path" in p.keys() else None) if x)
    except Exception:
        return True


def apply_step(j, p, stale=False, qs=None):
    """Step 3, Apply: the posting, the files and the letter to take with you, and the answers to paste."""
    jid = e(j["id"])
    where = "(“Open the posting” is at the top)" if pipeline.safe_url(j["url"]) else "(this role has no posting link)"
    if not p:                                   # folded: it comes after the packet, or with your own résumé
        name = e(f"{j['title']}, {j['company']}" if j["company"] else str(j["title"] or ""))
        own = (f"<p class=m>Apply on their site {where}. Nothing is sent for you.</p>" + answers_part(None)
               + (f"<div class=acts>{btn('I applied', key='a', onclick=f'fb({chr(39)}{jid}{chr(39)},{chr(39)}applied{chr(39)},this)', attrs=f'aria-label={chr(39)}I applied: {name}{chr(39)}')}</div>"
                  if j["status"] == "saved" else ""))
        return step(3, "Apply", own, "later", fold="after the packet, or with your own résumé")
    body = (f"<p>Fill in the form on their site {where} with the résumé and letter from step 2 and the answers below. Nothing is sent for you.</p>"
            + answers_part(p, qs=qs))
    fields, shown = jl(p["fields"], []), []
    for f in fields:
        lab = str(f.get("label") or "").strip()
        if lab and not packet.not_a_question(lab) and lab.lower() not in [x[0].lower() for x in shown]:
            shown.append((lab, f.get("required")))
    if shown:
        body += (f"<details><summary>Every field on the form ({len(shown)}, * required)</summary><ul>"
                 + "".join(f"<li>{e(l)}{' *' if r else ''}</li>" for l, r in shown) + "</ul></details>")
    body += ("<details><summary>" + ("The form's questions were not read. Paste them to get answers (about $0.02)" if not fields else
                                      "Paste the form's questions instead (about $0.02)")
             + f"</summary><label class=m for='pasted-{jid}'>Copy the questions from the application form, one per line (a * at the end "
             "means required). The packet is rebuilt with them.</label>"
             f"<textarea id='pasted-{jid}' name=pasted style='min-height:120px'></textarea>"
             f"<div class=acts>{btn('Rebuild packet with these questions', onclick=f'rebuild({chr(39)}{jid}{chr(39)},this)')}</div></details>")
    if stale:
        return step(3, "Apply", f"<details><summary>Apply with the old packet anyway</summary>{body}</details>", "later")
    return step(3, "Apply", body)


def tracker_part(r):
    """An application's stage, follow-up date and notes, on the applied role's own page. Each field saves when you leave it."""
    jid = e(r["id"])
    st = r["stage"] or "applied"
    opts = "".join(f"<option{' selected' if x == st else ''}>{x}</option>" for x in pipeline.STAGES)
    return (f"<section class=card aria-labelledby=h-app><h2 id=h-app>Your application</h2>"
            f"<p class=m>Applied {day(r['applied_at']) or '(date not recorded)'}. Each field saves when you leave it.</p>"
            f"<div data-job='{jid}' data-title='{e(r['title'] or '')}' data-company='{e(r['company'] or '')}'><dl>"
            f"<dt><label for='st-{jid}'>Stage</label></dt><dd><select id='st-{jid}' name=stage onchange=\"stage('{jid}',this.value,this)\">{opts}</select></dd>"
            f"<dt><label for='fu-{jid}'>Follow up on</label></dt><dd><input id='fu-{jid}' name=fu type=date value='{iso_day(r['follow_up_at'])}' "
            f"onchange=\"track('{jid}',this)\"> <span class=m>empty: no reminder</span></dd>"
            f"<dt><label for='n-{jid}'>Notes</label></dt><dd><textarea id='n-{jid}' name=notes onchange=\"track('{jid}',this)\">{e(r['notes'] or '')}</textarea>"
            "<span class=m>Who you spoke to, what comes next.</span></dd></dl>"
            f"<div class=acts><span class='m said' role=status></span><span class=sp style='flex:1'></span>"
            f"<button class=quiet onclick=\"fb('{jid}','unapply',this)\">I did not apply</button></div></div></section>")


def workspace(con, j, order=None):
    """One role, one layout, from To apply and from its own page: 1 The role · 2 Your packet · 3 Apply.
    order: the saved roles, when opened from the queue: the bar then reads "I applied → next · Skip".
    An applied role shows its application and what you sent; a role set aside shows its packet as one folded record."""
    lanes = lanes_map(con)
    jid = e(j["id"])
    st = j["status"]
    p = con.execute("SELECT * FROM packets WHERE job_id=?", (j["id"],)).fetchone()
    closed_note = live_words(p["live_note"]) if p is not None and p["status"] == "closed" else None
    if closed_note is not None:
        p = None                                    # the posting closed when it was built: build it afresh if the role comes back
    usable, texts, fx = usable_facts()
    tab, href, back = {"saved": ("/rush", "/rush", "To apply"), "closed": ("/rush", "/rush", "To apply"), "applied": ("/applied", f"/applied#app-{jid}", "Applied"),
                       "dismissed": ("/", "/?view=dismissed", "Not interested"), "filtered": ("/", "/?view=dropped", "Dropped")}.get(st, ("/", "/", "Radar"))
    why = (j["dismiss_reason"] if st == "dismissed" else REASON_WORDS.get(j["filter_reason"] or "", j["filter_reason"] or "") if st == "filtered" else "")
    home = DROP_HOME.get(j["filter_reason"] or "") if st == "filtered" else None
    status = ("" if st in ("scored", "new", "saved", "applied") else f" · <span class='chip st'>{e(STATUS_WORDS.get(st, st))}{': ' + e(why) if why else ''}</span>"
              + (f" <a href='{home[0]}'>Change: {e(home[1])}</a>" if home else ""))
    ids = [r["id"] for r in order] if order is not None else []
    place = f" · role {ids.index(j['id']) + 1} of {len(ids)}" if j["id"] in ids else ""
    out = [role_head(j, f"<p class=m><a href='{e(href)}'>← {back}</a>{place}{status}</p>")]
    attrs = f" data-title='{e(j['title'] or '')}' data-company='{e(j['company'] or '')}'" + (f" data-at='{jid}'" if place else "")
    if st == "applied":
        out.append(tracker_part(j))
        if p:
            view, _ = packet_view(j, p, usable, texts, fx, sent=True)
            built = f", built {day(p['created'])}" if p["created"] else ""
            out.append(f"<details class=card><summary>What you sent{built}</summary>{view}{answers_part(p, sent=True)}</details>")
        out.append(f"<details class=card><summary>The role, as Claude read it</summary>{role_read(j, lanes, note=False, head_via=True)}{posting_text(j)}</details>")
        return page(j["title"], f"<div class=rush{attrs}>{''.join(out)}</div>", tab)
    if st in ("dismissed", "filtered", "closed"):
        name = e(f"{j['title']}, {j['company']}" if j["company"] else str(j["title"] or ""))
        co = " ".join(str(j["company"] or "").split())
        avoid = (f"<button class=quiet onclick=\"avoidCo('{jid}',this,{e(json.dumps(co))})\">Avoid {e(co)} from now on</button>"
                 if st == "dismissed" and j["dismiss_reason"] == "company" and co and not avoided(co) else "")
        out.append(f"<section class=card aria-labelledby=h-role><h2 id=h-role>The role</h2>{role_read(j, lanes, note=False, head_via=True)}<div class=acts>"
                   + btn("Bring back", onclick=f"fb('{jid}','restore',this)", attrs=f"aria-label='Bring back: {name}'")
                   + avoid + f"</div>{posting_text(j)}</section>")
        if closed_note is not None:
            out.append(f"<p class=m>The posting had closed when the packet was built. {e(closed_note)}</p>")
        if p:
            view, _ = packet_view(j, p, usable, texts, fx, sent=True)
            out.append(f"<details class=card><summary>Packet built {day(p['created'])} (résumé and letter)</summary>{view}</details>")
        return page(j["title"], f"<div class=rush{attrs}>{''.join(out)}</div>", tab)
    out.append(role_step(j, lanes, p))
    if p:
        view, stale = packet_view(j, p, usable, texts, fx)
        out.append(step(2, "Your packet", view, "now"))
        out.append(apply_step(j, p, stale, [r for r in packet.open_questions(con) if r["job_id"] == j["id"]]))
    else:
        stale = False
        out.append(step(2, "Your packet", "<p>The résumé, the cover letter and the answers to the form, made from your facts for this role "
                        "(about $0.02, under a minute).</p><div class=acts>"
                        + btn("Build packet", st == "saved", key="b", onclick=f"build('{jid}',this)") + "</div>"))
        out.append(apply_step(j, None))
    i = ids.index(j["id"]) if j["id"] in ids else -1
    nxt = ("/rush?at=" + urllib.parse.quote(ids[i + 1]) if i + 1 < len(ids) else "/rush") if i >= 0 else ""
    if st == "saved" and p:                     # the bar comes with the packet; before it, "I applied" is in step 3
        ready = not stale                       # filled only once the packet is checked (barFill): the fill follows the step
        next_attr = f' data-next="{e(nxt)}"' if nxt else ""     # outside the f-string below: Python 3.11
        out.append(f"<div class=rush-bar{next_attr}>"
                   + btn("I applied → next" if nxt.startswith("/rush?at=") else "I applied", key="a", onclick=f"fb('{jid}','applied',this)",
                         attrs=f"data-primary={'1' if ready else '0'}")
                   + (btn("Skip", key="s", href=nxt, attrs=f"data-id='{jid}'", cls="quiet") if nxt else "")
                   + "<span class=sp></span>" + keys_fold() + "</div>")
    elif st == "saved" and nxt:                 # from the queue, before a packet: Skip still moves on
        out.append(f"<div class=acts>{btn('Skip to the next role', key='s', href=nxt, attrs=f'data-id={chr(39)}{jid}{chr(39)}', cls='quiet')}"
                   f"<span class=sp style='flex:1'></span>{keys_fold()}</div>")
    elif st in ("saved", "scored", "new"):
        out.append(f"<div class=acts><span class=sp style='flex:1'></span>{keys_fold()}</div>")
    return page(j["title"], f"<div class=rush{attrs}>{''.join(out)}</div>", tab)


def v_job(con, jid):
    j = con.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    return workspace(con, j) if j else None


def note_label(notes):
    """The notes button shows the start of your notes, so you see them without opening."""
    v = " ".join(str(notes or "").split())
    return "Add notes" if not v else v if len(v) <= 40 else v[:40] + "…"


NOREC = "<span class=m title='date not recorded' aria-label='date not recorded'>–</span>"


def app_rows(r, now):
    """One application in the Applied table: the role, when you applied, the stage, the follow-up date; notes fold under it."""
    jid = e(r["id"])
    st = r["stage"] or "applied"
    name = e(f"{r['title']}, {r['company']}" if r["company"] else str(r["title"] or ""))
    fu = r["follow_up_at"]
    due = bool(fu) and fu <= now and st not in ENDED
    opts = "".join(f"<option{' selected' if x == st else ''}>{x}</option>" for x in pipeline.STAGES)
    notes = r["notes"] or ""
    label = note_label(notes)
    return (f"<tbody data-job='{jid}' id='app-{jid}' data-title='{e(r['title'] or '')}' data-company='{e(r['company'] or '')}'><tr>"
            f"<td data-l=Role><a href='/job/{jid}'>{e(r['title'])}</a><br><span class=m>{e(r['company'] or '')}</span></td>"
            f"<td class=nw data-l=Applied>{day(r['applied_at']) or NOREC}</td>"
            f"<td data-l=Stage><select id='st-{jid}' name=stage aria-label='Stage: {name}' onchange=\"stage('{jid}',this.value,this)\">{opts}</select></td>"
            f"<td data-l='Follow up'><span class=nw><input id='fu-{jid}' name=fu type=date value='{iso_day(fu)}' aria-label='Follow up on: {name}' "
            f"onchange=\"track('{jid}',this)\">" + (" <span class='chip due'>due</span>" if due else "") + "</span>"
            + (f"<span class='acts fuacts' data-row><button onclick=\"fu('{jid}',7,this)\" aria-label='Followed up: remind in 7 days ({name})'>Followed up</button>"
               f"<button class=quiet onclick=\"stage('{jid}','no reply',this)\" aria-label='No reply: close it ({name})'>No reply</button></span>" if due else "") + "</td>"
            f"<td data-l=Notes><button type=button class=quiet aria-expanded=false aria-controls='nr-{jid}' aria-label='Notes: {name}' onclick='notesToggle(this)'>{e(label)}</button></td></tr>"
            f"<tr class=nrow id='nr-{jid}' hidden><td colspan=5><label class=m for='n-{jid}'>Notes on {name}: who you spoke to, what comes next</label>"
            f"<textarea id='n-{jid}' name=notes onchange=\"track('{jid}',this)\">{e(notes)}</textarea>"
            f"<div class=acts><span class=sp style='flex:1'></span><button class=quiet onclick=\"notApplied('{jid}',this)\" "
            f"aria-label='I did not apply: {name}'>I did not apply</button></div></td></tr></tbody>")


def v_applied(con, q):
    """Applied: one table of open applications, the follow-ups due first with their two actions in the row; finished ones folded."""
    now = time.time()
    rows = con.execute("SELECT * FROM jobs WHERE status='applied'").fetchall()
    ended = sorted((r for r in rows if (r["stage"] or "applied") in ENDED), key=lambda r: -(r["applied_at"] or r["first_seen"] or 0))
    active = sorted((r for r in rows if (r["stage"] or "applied") not in ENDED),
                    key=lambda r: (r["follow_up_at"] is None, r["follow_up_at"] or 0, -(r["applied_at"] or 0)))
    due = [r for r in active if r["follow_up_at"] and r["follow_up_at"] <= now]
    by = {}
    for r in active:
        by[r["stage"] or "applied"] = by.get(r["stage"] or "applied", 0) + 1
    summary = " · ".join([f"{n} {k}" for k, n in sorted(by.items(), key=lambda x: pipeline.STAGES.index(x[0]) if x[0] in pipeline.STAGES else 9)]
                         + ([f"<span data-hide0><span class=n data-count=due>{len(due)}</span> follow-up{'s' if len(due) != 1 else ''} due</span>"] if due else [])
                         + ([f"{len(ended)} finished"] if ended else []))
    out = ["<header class=ph><h1>Applied</h1><p class=m>" + (summary + ". " if summary else "")
           + "Soonest follow-up first. Each field saves when you leave it."
           + (" “–”: date not recorded." if any(not r["applied_at"] for r in rows) else "") + "</p></header>"]
    head = ("<thead><tr><th scope=col>Role</th><th scope=col>Applied</th><th scope=col>Stage</th><th scope=col>Follow up</th>"
            "<th scope=col>Notes</th></tr></thead>")
    out.append(f"<section aria-labelledby=h-open><h2 id=h-open>Open applications · <span class=n data-count=applied>{len(active)}</span></h2>"
               f"<p class=empty id=apps-none{' hidden' if active else ''}>No open applications. Press “I applied” on a role in "
               f"<a href='/rush'>To apply</a> and it is tracked here.</p>"
               f"<table class=apps id=apps-open{'' if active else ' hidden'}>{head}{''.join(app_rows(r, now) for r in active)}</table></section>")
    out.append(f"<details class=card id=finished{'' if ended else ' hidden'}><summary><h2>Finished (<span class=n data-count=finished>{len(ended)}</span>)</h2>"
               f"<span class=m>: offer, rejected, no reply or withdrew</span></summary>"
               f"<table class=apps id=apps-done>{head}{''.join(app_rows(r, now) for r in ended)}</table></details>")
    return page("Applied", "".join(out), "/applied")


def v_questions(con, q):
    return page("Profile", answers_section(con), "/profile")


def field_label(field):
    """A form field as you would say it: no "(text)", no trailing star."""
    return re.sub(r"\s*\((text|select|textarea)\)\s*$", "", str(field or "")).strip().rstrip("*:").strip()


def ask_groups(con):
    """Open questions, one per field however many forms ask it: [(key, rows)], the most asked first."""
    groups = {}
    for r in packet.open_questions(con):
        groups.setdefault(packet.field_key(r["field"]), []).append(r)
    return sorted(groups.items(), key=lambda g: (-len({r["job_id"] for r in g[1]}), not any(r["reusable"] for r in g[1]), g[1][0]["created"] or 0))


def role_name(r):
    return " · ".join(x for x in (r["company"], r["title"]) if x) or "a role"


def from_profile(label, loc):
    """What your profile already says for a place field: City and Country from where you are based, or ''."""
    parts = [x.strip() for x in str(loc or "").split(",") if x.strip()]
    low = label.lower()
    if re.search(r"\bcity\b|\btown\b", low):
        return parts[0] if parts else ""
    if re.search(r"\bcountry\b", low) and not re.search(r"code|phone", low):
        return parts[-1] if len(parts) > 1 else ""
    if re.search(r"^(current )?location$|where are you (based|located)|based in", low):
        return ", ".join(parts)
    return ""


def ask_item(key, rs, drafts, st, loc=""):
    """One question to answer: the field once, the forms that ask it, a box (filled with a suggestion when there is one),
    and whether the answer is for every application."""
    r0, label = rs[0], field_label(rs[0]["field"])
    roles = list({r["job_id"]: r for r in rs}.values())
    fid = f"qa-{r0['id']}"
    pre, hint = "", ""
    sk = packet.standing_key(label)
    if sk and str(st.get(sk, "")).strip():
        pre, hint = str(st[sk]).strip(), "Your standing answer. Check it fits this form, then save."
    else:
        d = next((drafts[(r["job_id"], key)] for r in rs if (r["job_id"], key) in drafts), "")
        if d:
            pre, hint = d, "Suggested from your facts, not confirmed yet. Check it, then save."
        elif from_profile(label, loc):
            pre, hint = from_profile(label, loc), "Suggested from your profile (where you are based): check it, then save."
    about_you = packet._reusable(label)
    if not about_you:
        hint = (hint + " " if hint else "") + "Say what changed because of you and why it mattered: the packet uses your words."
    box = (f"<input type=text id={fid} class=short value='{e(pre, quote=True)}'>" if about_you else f"<textarea id={fid}>{e(pre)}</textarea>")
    asked = next((str(r["question"] or "").strip() for r in rs if str(r["question"] or "").strip() not in ("", "?")
                  and not str(r["question"]).startswith("Please confirm or write the answer for")), "")   # the fallback line says nothing the label does not
    forms = ", ".join(f"<a href='/job/{e(r['job_id'])}'>{e(role_name(r))}</a>" for r in roles if r["job_id"])
    every = about_you or any(r["reusable"] for r in rs)
    return (f"<div class='card q-item' id='q-{r0['id']}' data-ids='{','.join(str(r['id']) for r in rs)}' data-label='{e(label, quote=True)}'>"
            f"<div class=row><label class=t for={fid}>{e(label)}</label>"
            + (f"<span class=chip>asked by {len(roles)} forms</span>" if len(roles) > 1 else "") + "</div>"
            + (f"<p class=m>{e(asked)}</p>" if asked else "") + box + (f"<p class=m>{e(hint)}</p>" if hint else "")
            + f"<p class=m><label><input type=checkbox name=every {'checked' if every else ''}> Use this for every application</label></p>"
            f"<div class=acts><button data-asave onclick='ans(this)' aria-label='Save answer: {e(label, quote=True)}'>Save answer</button>"
            f"<button class=quiet onclick='ans(this,1)' aria-label='Skip this field: {e(label, quote=True)}'>Skip this field</button>"
            "<span class='m said' role=status></span></div>"
            + (f"<p class=m>Asked by {forms}.</p>" if forms else "") + "</div>")


def answer_row(label, value, scope, kind, data, editable=True, skipped=False, fact=""):
    """One saved answer: the field, your answer, where it is used, and Edit (it keeps its field name)."""
    shown = ("<span class='av m'>Skipped: left blank on the form</span>" if skipped else
             f"<span class=av>{e(value)}</span>" if value else "<span class='av m'>Not set: each form asks</span>")
    act = ("Answer it" if skipped else "Edit" if value else "Add")
    return (f"<div class=arow data-kind={kind} data-label='{e(label, quote=True)}' data-v='{e(value or '', quote=True)}' {data}{fact}>"
            f"<span class=t>{e(label)}</span><span class=aval>{shown}<span class='m sc'>{scope}</span></span>"
            + (f"<button class=quiet onclick='ansEdit(this)' aria-label='{act}: {e(label, quote=True)}'>{act}</button>" if editable else "<span></span>")
            + "<span class='m said' role=status></span></div>")


def answers_section(con):
    """Your answers: what forms still ask (one question per field, however many forms ask it), then every answer
    you have given, standing ones first. Answers for every application fill each packet that asks the same."""
    try:
        cfg = profile.active().config()
    except (OSError, ValueError):
        cfg = {}
    st = cfg.get("standing", {})
    try:
        fx = facts.load()
        kept = set(fx["by_id"])
    except (OSError, ValueError, KeyError):
        fx, kept = {}, set()
    groups = ask_groups(con)
    drafts = {}
    for jid in {r["job_id"] for _, rs in groups for r in rs}:
        p = con.execute("SELECT answers FROM packets WHERE job_id=?", (jid,)).fetchone()
        for a in jl(p["answers"], []) if p else []:
            d = a.get("draft") or (a.get("answer") if a.get("status") == "gap" else "")
            if d:
                drafts[(jid, packet.field_key(a.get("field")))] = str(d)
    unanswered = con.execute("SELECT q.field, j.status FROM questions q LEFT JOIN jobs j ON j.id=q.job_id WHERE q.answer IS NULL").fetchall()
    theirs = sum(1 for r in unanswered if packet.not_a_question(r[0]) and (r[1] or "") not in packet.SENT)
    out = [f"<section class=card id=answers><h2>Your answers"
           + (f" <span class=chip><span id=qcount>{len(groups)}</span> to answer</span>" if groups else "") + "</h2>"
           "<p class=m>What forms ask about you. An answer for every application fills each form that asks it.</p>"]
    if groups:
        first, items = set(), []
        for k, rs in groups:                           # a packet's "Answer them" lands on the first question its form asks
            marks = "".join(f"<span id='q-job-{e(j)}'></span>" for j in dict.fromkeys(r["job_id"] for r in rs) if j and j not in first)
            first |= {r["job_id"] for r in rs}
            items.append(ask_item(k, rs, drafts, st, (fx.get("person") or {}).get("location", "")).replace("<div class=row>", marks + "<div class=row>", 1))
        out.append("<h3>Forms ask</h3>" + "".join(items))
    notes = []
    if theirs:
        notes.append(f"{theirs} other field{'s' if theirs != 1 else ''} (passwords, search boxes) "
                     f"{'are' if theirs != 1 else 'is'} yours to fill on the employer's form.")
    if not groups:
        out.append("<p class=m>Nothing to answer now.</p>")
    rows = [r for r in con.execute("SELECT q.*, j.title, j.company FROM questions q LEFT JOIN jobs j ON j.id=q.job_id "
                                   "WHERE q.answer IS NOT NULL ORDER BY q.answered DESC, q.id DESC").fetchall()
            if not packet.not_a_question(r["field"])]
    once, single = {}, []
    for r in rows:
        if r["reusable"]:
            once.setdefault(packet.field_key(r["field"]), []).append(r)
        else:
            single.append(r)
    eg = lambda k: f"data-key={k} data-eg='{e(EXAMPLES.get(k, ''), quote=True)}'"
    unset = [answer_row(label, "", "", "st", eg(k)) for k, label in packet.STANDING if not str(st.get(k, "")).strip()]
    every = [answer_row(label, str(st[k]).strip(), "", "st", eg(k)) for k, label in packet.STANDING if str(st.get(k, "")).strip()]
    have = {str(st.get(k, "")).strip().lower(): k for k, _ in packet.STANDING}
    for k, rs in once.items():
        r = rs[0]
        sk = packet.standing_key(r["field"])
        if sk and have.get(str(r["answer"]).strip().lower()) == sk:
            continue                                   # the same answer as the standing one: listed once
        fact = " data-fact=1" if f"answer-{r['id']}" in kept else ""
        every.append(answer_row(field_label(r["field"]), r["answer"], "", "q",
                                f"data-ids='{','.join(str(x['id']) for x in rs)}' data-every=1", skipped=bool(r["skipped"]), fact=fact))
    try:
        fixed = [(k, v) for k, v in packet.standing({}, fx)]
    except (TypeError, AttributeError):
        fixed = []
    every += [answer_row(k, v, "From your profile", "fx", "", editable=False) for k, v in fixed] + unset   # what is set first
    out.append(f"<h3 id=standing>For every application</h3><div class=alist>{''.join(every)}</div>")
    if single:
        out.append("<h3>For one role</h3><div class=alist>" + "".join(
            answer_row(field_label(r["field"]), r["answer"], f"For <a href='/job/{e(r['job_id'])}'>{e(role_name(r))}</a>" if r["job_id"] else "",
                       "q", f"data-ids='{r['id']}' data-every=0", skipped=bool(r["skipped"]),
                       fact=" data-fact=1" if f"answer-{r['id']}" in kept else "") for r in single) + "</div>")
    if notes:
        out.append("<p class=m>" + " ".join(notes) + "</p>")
    return "".join(out) + "</section>"


def v_profile(con, q):
    """Profile: facts waiting for your OK, your answers, all your facts, and where they came from."""
    act = profile.active()
    if setup.JOB["running"]:                       # a rebuild of your facts: its progress
        return page("Profile", "<h1>Profile</h1>" + setup.progress_page(), "/profile")
    held = settings.held_section(act)
    return page("Profile", "<header class=ph><h1>Profile</h1>" + settings.person_head(act) + "<p class=m>"
                + ("<a href='#held'>Waiting for your OK</a> · " if held else "")
                + "<a href='#cvs'>Your CVs</a> · <a href='#answers'>Your answers</a> · <a href='#facts'>All facts</a> · <a href='#documents'>Where these came from</a></p></header>"
                + held + cvs.section() + answers_section(con) + settings.facts_section(act) + settings.documents_section(act, settings._rebuild_notice())
                + f"<script>{settings.SETTINGS_JS}{settings.FACTS_JS}{cvs.JS}</script>", "/profile")


LANE_STATES = (("every", "Every search"), ("extra", "Extra search"), ("off", "Off"))


def lane_cuts(cfg):
    """The weights where a kind of work enters the extra search and every search (from the profile's config)."""
    t = (cfg or {}).get("treg") or {}
    return float(t.get("main_lane_weight", 7)), float(t.get("extra_lane_weight", 5))


def lane_state(l, cfg):
    main, extra = lane_cuts(cfg)
    w = float(l["weight"])
    return "off" if not l["active"] or w < extra else "every" if w >= main else "extra"


def lane_of(con, lid):
    r = con.execute("SELECT * FROM lanes WHERE id=?", (lid,)).fetchone()
    if not r:
        raise KeyError(lid)
    d = dict(r)
    d["phrases"] = jl(d["phrases"], [])
    return d


def lane_json(con, lid):
    l = lane_of(con, lid)
    return {"id": l["id"], "name": l["name"], "weight": float(l["weight"]), "active": bool(l["active"]),
            "description": l["description"] or "", "phrases": l["phrases"]}


def lane_moves(con, lid, w):
    """How your own choices moved this kind of work's weight, counted only from the actions that move it."""
    n = {"save": 0, "applied": 0, "wrong": 0}
    net = 0.0
    for r in con.execute("SELECT action, delta FROM feedback WHERE lane=? AND COALESCE(delta,0)!=0", (lid,)):
        d = float(r["delta"])
        net += d
        k = {"save": "save", "unsave": "save", "applied": "applied", "unapply": "applied", "dismiss": "wrong", "restore": "wrong"}.get(r["action"])
        if k:
            n[k] += 1 if (d > 0) == (k != "wrong") else -1
    parts = [f"{v} {t}{'s' if v != 1 else ''}" for v, t in ((max(0, n["save"]), "save"), (max(0, n["applied"]), "application"))
             if v] + ([f"{n['wrong']} “wrong kind of work”"] if n["wrong"] > 0 else [])
    if not parts or abs(net) < 1e-9:
        text = "None of your saves or applications has moved it yet."
    else:
        text = f"Your choices moved it {net:+g}: " + ", ".join(parts) + "."
    return text + (" At the top: more saves will not raise it." if w >= 10 else "")


def lane_row(con, l, cfg, counts=None):
    """One kind of work: its name, when it is searched (the select is the control), its open roles, and Edit for the rest."""
    main, extra = lane_cuts(cfg)
    lid, name = e(l["id"], quote=True), e(l["name"])
    st = lane_state(l, cfg)
    if counts is None:
        counts = {r[0]: r[1] for r in con.execute("SELECT status, COUNT(*) FROM jobs WHERE lane=? GROUP BY status", (l["id"],))}
    n_open = counts.get("scored", 0)
    opts = "".join(f"<option value={k}{' selected' if k == st else ''}>{t}</option>" for k, t in LANE_STATES)
    w = float(l["weight"])
    opened = (f"<a class=lopen href='/?lane={e(urllib.parse.quote(l['id']), quote=True)}' aria-label='{n_open} open roles: {name}'>{n_open} open</a>"
              if n_open else "<span class='m lopen'>0 open</span>")
    sub = " · ".join(x for x in (f"{counts.get('saved', 0) + counts.get('applied', 0)} saved or applied",
                                 f"{counts.get('dismissed', 0)} not interested") if x)
    return (f"<div class=kind id='lane-{lid}' data-lane='{lid}' data-w='{w:g}' data-on='{1 if l['active'] else 0}' role=group aria-labelledby='ln-{lid}'>"
            f"<div class=krow><h3 id='ln-{lid}' tabindex=-1>{name}</h3>"
            f"<select data-state aria-label='When the search looks for {name}' onchange='laneState(this)'>{opts}</select>{opened}"
            f"<button class=quiet aria-expanded=false aria-controls='le-{lid}' aria-label='Edit {name}' onclick='laneEdit(this)'>Edit</button></div>"
            f"<p class='m said' role=status></p>"
            f"<div class=ledit id='le-{lid}' hidden>"
            f"<div class=q><label class=t for='lname-{lid}'>Name</label><input type=text id='lname-{lid}' name=n maxlength=80 required class=mid value='{name}'>"
            f"<span class=err id='err-lname-{lid}' role=alert></span></div>"
            f"<div class=q><label class=t for='ld-{lid}'>What the work is</label><span class=m>What the work changes and for whom, and which result "
            f"of yours shows it. Claude reads this when it scores.</span><textarea id='ld-{lid}' name=d maxlength=600 required>{e(l['description'] or '')}</textarea>"
            f"<span class=err id='err-ld-{lid}' role=alert></span></div>"
            f"<div class=q><label class=t for='lp-{lid}'>Search phrases</label><span class=m>Typed into the job search, separated by commas. "
            f"<span data-pc>{len(l['phrases'])} of 12</span>.</span><textarea id='lp-{lid}' name=p rows=2>{e(', '.join(l['phrases']))}</textarea>"
            f"<span class=err id='err-lp-{lid}' role=alert></span></div>"
            f"<div class=q><label class=t for='lw-{lid}'>Exact weight</label><span class=m>{main:g} to 10: every search · {extra:g} to {main - 0.25:g}: "
            f"extra search · under {extra:g}: not searched. It also ranks the roles on your Radar.</span>"
            f"<span class=row style='gap:8px'><input type=number id='lw-{lid}' name=w min=0 max=10 step=0.25 required value='{w:g}' class=num>"
            f"<span class=m data-wsay></span></span><span class=err id='err-lw-{lid}' role=alert></span></div>"
            f"<p class=m>{e(lane_moves(con, l['id'], w))} On the Radar so far: {sub}.</p>"
            f"<div class=acts><button data-lsave aria-label='Save {name}' onclick='laneSave(this)'>Save</button>"
            f"<button class=quiet onclick='laneEdit(this,false)'>Cancel</button><span class='m lsaved' role=status></span></div></div></div>")


def lanes_body(con, cfg=None):
    """Kinds of work (lanes) as rows: when each is searched, its open roles, and Edit for the description, phrases and weight."""
    if cfg is None:
        try:
            cfg = profile.active().config()
        except Exception:
            cfg = {}
    main, extra = lane_cuts(cfg)
    xq = int(((cfg or {}).get("treg") or {}).get("extra_query_limit", 0) or 0)
    counts = {}
    for r in con.execute("SELECT lane, status, COUNT(*) n FROM jobs WHERE lane IS NOT NULL GROUP BY lane, status"):
        counts.setdefault(r["lane"], {})[r["status"]] = r["n"]
    lanes = db.lanes(con, active_only=False)
    rows = "".join(lane_row(con, l, cfg, counts.get(l["id"], {})) for l in lanes)
    return (f"<section class=card id=lanes data-main='{main:g}' data-extra='{extra:g}'><h2>Kinds of work</h2>"
            "<p class=m>Kinds of work, not job titles. “Extra search” is smaller"
            + (f" (up to {xq} roles per place group)" if xq else " (switched off in your config)") + "; saves and applications raise a kind a little.</p>"
            "<details id=add class=addkind><summary>Add a kind of work</summary>"
            "<div class=q><label class=t for=nn>Name</label><input type=text id=nn name=n maxlength=80 required class=mid aria-describedby=nn-err>"
            "<span class=err id=nn-err role=alert></span></div>"
            "<div class=q><label class=t for=nd>What the work is</label><span class=m>What the work changes and for whom, and which result of yours "
            "shows it.</span><textarea id=nd name=d maxlength=600 required aria-describedby=nd-err></textarea><span class=err id=nd-err role=alert></span></div>"
            "<div class=q><label class=t for=np>Search phrases</label><span class=m>Separated by commas, up to 12; for example: design systems designer, "
            "ui platform designer. <span data-pc>0 of 12</span>.</span><textarea id=np name=p rows=2 aria-describedby=np-err></textarea>"
            "<span class=err id=np-err role=alert></span></div>"
            "<div class=q><label class=t for=ns>Searched in</label><select id=ns name=s>"
            + "".join(f"<option value={k}{' selected' if k == 'extra' else ''}>{t}</option>" for k, t in LANE_STATES) + "</select></div>"
            "<div class=acts><button data-ladd onclick='newLane(this)'>Add this kind of work</button>"
            "<span class=m>It cannot be deleted later, only switched off.</span></div></details>"
            f"<div class=kinds>{rows or '<p class=empty>No kinds of work yet. Add one above.</p>'}</div></section>")


def v_lanes(con, q):
    return page("Search", lanes_body(con), "/search")


def paid_plan(con, cfg):
    """What the paid search asks for, for the live cost line under 'Paid jobs per query'."""
    t = cfg.get("treg") or {}
    places = (1 if t.get("remote", True) else 0) + (1 if t.get("onsite_places") else 0)
    week = con.execute("SELECT COALESCE(SUM(cost_treg),0) FROM runs WHERE started>=?", (time.time() - 7 * 86400,)).fetchone()[0]
    return {"places": places, "extra": int(t.get("extra_query_limit", 0) or 0), "cpj": t.get("cost_per_job", 0.0015),
            "cap": t.get("max_cost_per_run", 0.10), "every": int(float(t.get("every_days", 1) or 1)), "week": money(week) if week else "",
            "about": search_cost(con)[0]}


def next_search(p, now=None):
    """When the daily search runs next, in words, or '' when there is none."""
    import sys
    if sys.platform != "darwin" or setup.PREVIEW:
        return ""
    try:
        st = settings.search_state(p)
    except Exception:
        return ""
    if not st["daily"]:
        return "No daily search: it is off under How often and how many."
    hh, mm = (int(x) for x in st["time"].split(":"))
    t = now or dt.datetime.now()
    nxt = t.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if nxt <= t:
        nxt += dt.timedelta(days=1)
    while st["weekdays"] and nxt.weekday() > 4:
        nxt += dt.timedelta(days=1)
    return f"Next daily search {when(nxt.timestamp()).replace(', ', ' ')}."


def search_top(con, p, busy):
    """The top of Search: the last search, the next one, what one costs, and Search now."""
    last = con.execute("SELECT started, fetched, kept, errors FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
    bits = []
    if last:
        bits.append(f"Last search {when(last['started'])}: {last['fetched']:,} postings read, {last['kept']} reached the Radar"
                    + (" (with a problem: see Search history)" if jl(last["errors"], []) else "") + ".")
    else:
        bits.append("No search has run yet.")
    nxt = next_search(p)
    if nxt:
        bits.append(nxt)
    return (f"<div class='card stop'><div class=rhead><p class=m style='margin:0;flex:1 1 20rem'>{' '.join(bits)} "
            f"<a href='#history'>Search history</a></p>{search_go(con, busy)}</div></div>")


def v_search(con, q):
    """Search: the last and next search with Search now, then kinds of work, where and level, title words, how often
    and how many, and the history of searches."""
    act = profile.active()
    cfg = act.config()
    busy = con.execute("SELECT 1 FROM runs WHERE finished IS NULL AND started > ?", (time.time() - 1800,)).fetchone() or STATE["running"]
    return page("Search", "<header class=ph><h1>Search</h1><p class=m>What the search looks for, when it runs and what it costs.</p></header>"
                + search_top(con, act, busy) + lanes_body(con, cfg) + settings.search_sections(act, paid_plan(con, cfg))
                + history_section(con, busy), "/search")


def history_section(con, busy):
    """The last 14 searches: what each read, kept and cost, and why the others were dropped (summed, each with its rule)."""
    runs = con.execute("SELECT * FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 14").fetchall()
    busy_runs = [r for r in runs if r["fetched"] or r["new"] or r["kept"] or jl(r["errors"], [])]
    idle = len(runs) - len(busy_runs)
    total = {}
    for r in runs:
        for k, v in jl(r["dropped"], {}).items():
            total[k] = total.get(k, 0) + int(v or 0)
    out = ["<section class=card id=history><h2>Search history</h2>"]
    if total:
        top = max(total.values())
        items = []
        for k, v in sorted(total.items(), key=lambda x: -x[1]):
            words = REASON_WORDS.get(k, k) or "no reason kept"
            home = DROP_HOME.get(k)
            slug = re.sub(r"[^a-z]+", "-", (k or "none").lower()).strip("-")
            items.append(f"<li><a href='/?view=dropped&amp;why={e(urllib.parse.quote(k))}#why-{slug}'>{e(words[:1].upper() + words[1:])}</a>"
                         f"<span class=n>{v:,}</span><span class=track aria-hidden=true><span class=bar style='width:{max(2, round(100 * v / top))}%'></span></span>"
                         + (f"<span class=m>Change: <a href='{home[0]}'>{e(home[1])}</a></span>" if home else "<span class=m>No setting decides it</span>")
                         + "</li>")
        out.append(f"<h3>Why roles were dropped in the last {len(runs)} search{'es' if len(runs) != 1 else ''}</h3>"
                   "<p class=m>Each reason opens its roles; “Change” opens its rule.</p>"
                   f"<ul class=reasons>{''.join(items)}</ul>")
    rows = []
    for r in busy_runs:
        errs = jl(r["errors"], [])
        dropped = sorted(jl(r["dropped"], {}).items(), key=lambda x: -int(x[1] or 0))
        words = [f"{int(v):,} {REASON_WORDS.get(k, k)}" for k, v in dropped if v]
        why = (e(words[0]) + (f"<details><summary>+{len(words) - 1} more</summary>{'<br>'.join(e(w) for w in words[1:])}</details>" if len(words) > 1 else "")
               if words else "<span class=m>none</span>")
        read = f"{r['fetched']:,}" if r["fetched"] else "–"
        rows.append(f"<tbody><tr><td class='nw when'>{e(when(r['started']))}</td><td class=n data-s=read>{read}</td>"
                    f"<td class=n data-s=new>{(r['new'] or 0):,}</td><td class=n data-s=passed>{(r['after_rules'] or 0):,}</td>"
                    f"<td class=n data-s='on the Radar'>{(r['kept'] or 0):,}</td>"
                    f"<td class='n cost'>{money((r['cost_llm'] or 0) + (r['cost_treg'] or 0))}</td><td class=why>{why}</td></tr>"
                    + (f"<tr><td colspan=7 class=flag>{' '.join(problems(errs))}</td></tr>" if errs else "") + "</tbody>")
    if runs:
        thead = ("<thead><tr><th class=nw>Started</th><th class=n>Read</th><th class=n>New</th>"
                 "<th class=n>Passed<br>your rules</th><th class=n>On the<br>Radar</th><th class=n>Cost</th><th>Most dropped for</th></tr></thead>")
        out.append(f"<h3>The last {min(3, len(rows))} search{'es' if min(3, len(rows)) != 1 else ''}</h3>"
                   "<p class=m>“–” under Read: it scored roles kept from an earlier search.</p>"
                   f"<table class=runs aria-label='The last searches'>{thead}" + "".join(rows[:3]) + "</table>"
                   + (f"<details><summary>Show the other {len(rows) - 3}</summary><table class=runs aria-label='Earlier searches'>{thead}"
                      + "".join(rows[3:]) + "</table></details>" if len(rows) > 3 else "")
                   + (f"<p class=m>{idle} more search{'es' if idle != 1 else ''} found nothing new.</p>" if idle else ""))
    else:
        out.append("<p class=m>No search has finished yet.</p>")
    if STATE["log"]:
        out.append("<details><summary>The last search's log</summary><pre>" + e("\n".join(STATE["log"][-40:])) + "</pre></details>")
    return "".join(out) + "</section>"


PASSED = "filter_reason IS NULL OR filter_reason IN ('low fit','no lane','hard requirement','too junior')"
ON_RADAR = "fit IS NOT NULL AND filter_reason IS NULL"
SAVED = "status IN ('saved','applied')"
PERIODS = {"day": ("Today", "today"), "week": ("7 days", "in the last 7 days"), "month": ("30 days", "in the last 30 days"),
           "all": ("All", "since the start")}


def period_start(period, now=None):
    """Start of a Report period as a timestamp: today from midnight, 7 or 30 days back, or 0 for all."""
    now = now or dt.datetime.now()
    if period == "day":
        return now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    return (now - dt.timedelta(days={"week": 7, "month": 30}[period])).timestamp() if period in ("week", "month") else 0.0


REASON_WORDS = {"no lane": "fits none of your kinds of work", "low fit": "scored under your lowest score",
                "hard requirement": "asks for something your facts do not show", "duplicate": "the same role from another source",
                "language": "needs a language you do not list", "old card": "on the Radar 21 days with nothing done",
                "title filter": "title not one you look for", "location": "outside the places you can work", "too old": "posted over 30 days ago",
                "excluded title word": "title has a word you never want", "too junior": "too junior", "too senior": "too senior",
                "avoid-list company": "a company you avoid", "closed": "the posting closed",
                "company flood": "more than a few from one company in a search"}


def money(x):
    x = float(x or 0)
    return "$0.00" if x == 0 else "<$0.01" if x < 0.005 else f"${x:,.2f}"


def v_report(con, q):
    """Report: how far the roles got (funnel) and what it cost (spend), for one time window."""
    period = q.get("p", ["month"])[0]
    period = period if period in PERIODS else "month"
    since = period_start(period)
    window = PERIODS[period][1]
    cnt = lambda s: con.execute(f"SELECT COUNT(*) FROM jobs WHERE ({s}) AND COALESCE(first_seen, 0)>=?", (since,)).fetchone()[0]
    try:
        th = profile.active().config()["rules"].get("fit_threshold", 6)
    except Exception:
        th = 6
    funnel = [("New roles", "seen for the first time", cnt("1")),
              ("Passed your rules", "right place, level, language and title", cnt(PASSED)),
              ("Reached the Radar", f"scored {th:g} out of 10 or more", cnt(ON_RADAR)),
              ("Saved", "by you", cnt(SAVED)),
              ("Packet built", "résumé and letter made", con.execute("SELECT COUNT(*) FROM packets p JOIN jobs j ON j.id=p.job_id WHERE p.status='draft' "
                                                                     f"AND j.{SAVED} AND COALESCE(j.first_seen, 0)>=?", (since,)).fetchone()[0]),
              ("Applied", "marked “I applied”", cnt("status='applied'"))]
    pick = "".join(f"<a class='pill{' on' if k == period else ''}' href='/report?p={k}'{' aria-current=true' if k == period else ''}>{v[0]}</a>"
                   for k, v in PERIODS.items())
    spend = con.execute("SELECT purpose, COUNT(*) n, SUM(cost) c FROM usage WHERE at>=? GROUP BY purpose ORDER BY c DESC", (since,)).fetchall()
    treg, paid = con.execute("SELECT COALESCE(SUM(cost_treg),0), COUNT(*) FROM runs WHERE started>=? AND cost_treg>0", (since,)).fetchone()
    total = sum(r["c"] or 0 for r in spend) + treg
    stat = lambda n, label: f"<div class='card stat'><b>{n}</b><span class=m>{label}</span></div>"
    b = [f"<header class=ph><h1>Report</h1>"
         f"<div class=views role=group aria-label='Time window' style='margin:10px 0 0'>{pick}</div></header>"
         f"<div class=stats>{stat(f'{funnel[0][2]:,}', 'new roles')}{stat(f'{funnel[2][2]:,}', 'reached the Radar')}"
         f"{stat(f'{funnel[5][2]:,}', 'applied')}{stat(money(total), 'spent')}</div>"]
    rows_ = []
    for i, (k, what, v) in enumerate(funnel):
        prev = funnel[3][2] if k == "Applied" else funnel[i - 1][2] if i else 0     # applied: of the saved roles (some apply without a packet)
        share = "" if not i else (f"{100 * v / prev:.0f}%" if prev else "–") + (" of saved" if k == "Applied" and prev else "")
        rows_.append(f"<tr><th scope=row>{k}<span class=m>{what}</span></th><td class=n>{v:,}</td><td class='n m'>{share}</td></tr>")
    b.append(f"<section class=card id=funnel><h2>Funnel</h2><p class=m>Roles first found {window}, and how far they got.</p>"
             "<table class=funnel aria-label='Funnel'><tr><th>Step</th><th class=n>Roles</th><th class=n>Of the step above</th></tr>"
             f"{''.join(rows_)}</table>")
    if period in ("week", "month"):
        days = con.execute(f"SELECT date(first_seen,'unixepoch','localtime') d, COUNT(*) seen, SUM({PASSED}) passed, SUM({ON_RADAR}) radar, "
                           f"SUM({SAVED}) saved, SUM(status='applied') applied FROM jobs WHERE first_seen>=? GROUP BY d ORDER BY d DESC", (since,)).fetchall()
        n = lambda x: f"{(x or 0):,}"
        b.append("<details><summary>By day</summary><table class=byday aria-label='By day'><tr><th class=nw>Day</th><th class=n>New</th>"
                 "<th class=n>Passed<br>your rules</th><th class=n>Reached<br>the Radar</th><th class=n>Saved</th><th class=n>Applied</th></tr>"
                 + "".join(f"<tr><td class=nw>{(lambda d: f'{d:%a} {d.day} {d:%b}')(dt.date.fromisoformat(r['d']))}</td><td class=n>{n(r['seen'])}</td>"
                           f"<td class=n>{n(r['passed'])}</td><td class=n>{n(r['radar'])}</td><td class=n>{n(r['saved'])}</td><td class=n>{n(r['applied'])}</td></tr>"
                           for r in days)
                 + "</table>" + ("" if days else "<p class=m>No roles found in this window.</p>") + "</details>")
    b.append("</section>")
    names = {"packet": "Building packets (Claude)", "score": "Scoring roles (Claude)", "facts": "Building your facts (Claude)"}
    radar = funnel[2][2]
    b.append(f"<section class=card id=spend><h2>Spend</h2><p class=m>Each search's own cost is in "
             "<a href='/search#history'>Search history</a>.</p>"
             "<table class=spend aria-label='Spend'><tr><th>What</th><th class=n>Times</th><th class=n>Cost</th></tr>" + "".join(
                 f"<tr><td>{e(names.get(r['purpose'], 'Claude: ' + str(r['purpose'])))}</td><td class=n>{r['n']:,}</td><td class=n>{money(r['c'])}</td></tr>"
                 for r in spend)
             + f"<tr><td>Finding roles (Treg, paid search)</td><td class=n>{paid:,}</td><td class=n>{money(treg)}</td></tr>"
             f"<tr class=total><th scope=row>Total</th><td></td><td class=n>{money(total)}</td></tr></table>"
             + (f"<p class=m>About {money(total / radar)} for each role that reached your Radar {window}.</p>" if radar and total else "")
             + "</section>")
    b.append("<script>(function(){const to={searches:'/search#history',lanes:'/search#lanes',dropped:'/?view=dropped',"
             "'not-interested':'/?view=dismissed'}[location.hash.slice(1)];if(to)location.replace(to)})()</script>")   # old Report sections
    return page("Report", "".join(b), "/report")


def view_cookie(cookie, port):
    """The Radar's remembered filter, from its cookie: 'lane=…&far=hide', or ''."""
    try:
        raw = dict(c.strip().split("=", 1) for c in (cookie or "").split(";") if "=" in c).get(f"radarview_{port}", "")
        q = urllib.parse.parse_qs(urllib.parse.unquote(raw))
    except ValueError:
        return ""
    keep = {"lane": q.get("lane", [""])[0][:80], "far": "hide" if q.get("far", [""])[0] == "hide" else ""}
    return urllib.parse.urlencode({k: v for k, v in keep.items() if v})


def make_handler(ctx):
    STATE["ctx"] = ctx
    """ctx: con, cfg, token, port, srv. con is None while the install has no profile (setup mode)."""
    port = ctx["port"]
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    def bg_run():
        STATE["running"], STATE["log"] = True, []
        con = db.connect()                       # its own connection: the pages and buttons do not wait for it
        try:
            job_start("search", "Searching for new jobs", pipeline.RUN_STEPS, search_estimate(con),
                      "You can keep using the other tabs. New roles appear on the Radar when it is done.")
            rid = pipeline.safe_run(con, ctx["cfg"], log=STATE["log"].append, live_check=False, step=job_step)   # step kind: search
            r = con.execute("SELECT fetched, kept, errors FROM runs ORDER BY id DESC LIMIT 1").fetchone()
            errs = jl(r["errors"], []) if r else ["the search did not start"]
            if rid is None or errs:
                said = problems(errs) or ["It stopped before the end; see the terminal window."]
                finish("search", f"<b>The search had a problem.</b> {said[0]}"
                       + (f" <a href='/search#history'>{len(said) - 1} more in Search history</a>" if len(said) > 1 else ""), True)
            else:
                finish("search", f"<b>Search finished:</b> {r['fetched']:,} postings read, {r['kept']} new role{'s' if r['kept'] != 1 else ''} on the Radar. <a href='/'>Open the Radar</a>")
        finally:
            STATE["running"] = False
            STATE.get("jobs", {}).pop("search", None)
            con.close()

    ctx["start_search"] = lambda: threading.Thread(target=bg_run, daemon=True).start()

    class H(BaseHTTPRequestHandler):
        def _send(self, code, body, ctype="text/html; charset=utf-8", headers=()):
            data = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("content-type", ctype)
            self.send_header("content-length", str(len(data)))
            for k, v in headers:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _json(self, code, obj):
            return self._send(code, json.dumps(obj), "application/json")

        def _redirect(self, where):
            return self._send(303, "", "text/plain", [("location", where)])

        def log_message(self, *a):
            pass

        def _allowed(self, q=None):
            """Only this computer's browser, on this page's own address, holding this profile's key (if it has one).
            The Host check stops DNS rebinding; the key stops other accounts and pages on the machine."""
            if self.headers.get("host") not in hosts:
                return False
            token = ctx.get("token")
            if token is None:
                return True
            cookie = self.headers.get("cookie") or ""
            have = dict(c.strip().split("=", 1) for c in cookie.split(";") if "=" in c).get(f"radar_{port}")
            return have == token or (q is not None and (q.get("t") or [""])[0] == token)

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(u.query)
            if not self._allowed(q):
                return self._send(403, "This page needs your private link. Double-click setup.command in the Job Radar folder "
                                       "to open it (or run: radar open).", "text/plain")
            token = ctx.get("token")
            if token and (q.get("t") or [""])[0] == token and not u.path.startswith("/api/"):  # first visit with the key: remember it
                return self._send(303, "", "text/plain", [("set-cookie", f"radar_{port}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000"),
                                                          ("location", u.path or "/")])
            try:
                if u.path == "/api/setup/status":
                    return self._json(200, setup.status())
                if u.path == "/api/status":
                    return self._json(200, status_json() if ctx["con"] is not None else {})
                ready = ctx["con"] is not None and setup.reviewing() is None
                if u.path.startswith("/setup"):
                    return self._redirect("/settings")
                if u.path == "/settings":
                    with LOCK:
                        return self._send(200, page("Settings", settings.page_body(ctx, q), "/settings", ready))
                moved = {"/saved": "/rush", "/questions": "/profile#answers", "/lanes": "/search#lanes"}   # old addresses (1 Dec 2026)
                if u.path in moved:
                    return self._redirect(moved[u.path])
                titles = {"/": "Radar", "/rush": "To apply", "/applied": "Applied", "/profile": "Profile", "/search": "Search", "/report": "Report"}
                if not ready:   # no profile yet: every tab points to Settings
                    if u.path in titles:
                        return self._send(200, page(titles[u.path], start_here(), u.path, False))
                    return self._redirect("/settings")
                if u.path == "/" and not u.query:     # the Radar as you last filtered it (kind of work, roles you would move for)
                    want = view_cookie(self.headers.get("cookie"), port)
                    if want:
                        return self._redirect("/?" + want)
                routes = {"/": v_radar, "/rush": v_rush, "/applied": v_applied, "/profile": v_profile, "/search": v_search, "/report": v_report}
                if u.path in routes or u.path.startswith("/job/"):
                    con = db.reader()                     # pages never wait for a search or a packet build
                    try:
                        b = routes[u.path](con, q) if u.path in routes else v_job(con, u.path[5:])
                    finally:
                        con.close()
                    return self._send(200, b) if b else self._send(404, not_found(), )
                if u.path.startswith("/files/"):
                    f = profile.active().documents / Path(u.path[7:]).name
                    if f.exists():
                        return self._send(200, f.read_bytes(), "application/pdf" if f.suffix == ".pdf" else "text/html; charset=utf-8")
                return self._send(404, not_found())
            except Exception as ex:
                return self._send(500, page("Something went wrong", f"<h1>Something went wrong</h1><p>{e(type(ex).__name__)}: {e(str(ex))}</p>"
                                            "<p><a href='/'>Back to the Radar</a></p>"))

        def do_POST(self):
            if self.headers.get("origin") not in {f"http://{h}" for h in hosts} or not self._allowed():
                return self._send(403, "forbidden", "text/plain")
            n = int(self.headers.get("content-length") or 0)
            if n > 60 * 1024 * 1024:
                return self._json(413, {"errors": {"_": "The upload is too large (60 MB at most)."}})
            try:
                b = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._json(400, {"errors": {"_": "bad request"}})
            try:
                if self.path == "/api/setup/start":
                    code, out = setup.start(b)
                    return self._json(code, out)
                if self.path == "/api/setup/confirm":
                    return self._json(*confirm_setup(ctx, b))
                if self.path == "/api/setup/retry":
                    return self._json(*setup.retry())
                if self.path == "/api/setup/discard":
                    code, out = setup.discard()
                    if code == 200 and ctx["con"] is not None:      # this server was serving that profile: stop it
                        out["restarting"] = True
                        threading.Timer(1.0, ctx["srv"].shutdown).start()
                    return self._json(code, out)
                if ctx["con"] is None:
                    return self._json(409, {"error": "Set up your profile in Settings first."})
                if self.path.startswith("/api/settings/"):
                    return self._json(*settings_post(ctx, self.path[len("/api/settings/"):], b))
                if self.path == "/api/cv":               # a CV for one kind of work: rendered here, no Claude, no cost
                    try:
                        got = cvs.make(str(b.get("kind", "")))
                    except KeyError:
                        return self._json(400, {"error": "That kind of CV is not in your profile. Reload the page."})
                    fx = facts.load()
                    note = f"{cvs.label(fx, b['kind'])} CV made" + (f" ({got['trimmed']} line{'s' if got['trimmed'] != 1 else ''} left out to fit one page)" if got["trimmed"] else "") + "."
                    return self._json(200, {"row": cvs.row(fx, b["kind"], facts_changed=False), "note": note})
                con, cfg = ctx["con"], ctx["cfg"]
                if self.path == "/api/run":
                    if any(j["kind"] == "search" for j in jobs_running()):
                        return self._json(409, {"error": "A search is already running. Its progress is at the top of the page."})
                    if not STATE["running"]:
                        threading.Thread(target=bg_run, daemon=True).start()
                    return self._send(200, "{}", "application/json")
                if self.path == "/api/packet":          # its own connection, outside the lock: the other tabs keep working
                    if STATE.get("jobs", {}).get("packet"):
                        return self._json(409, {"error": "Another packet is being built (see the top of the page). Try again when it is done."})
                    pc = db.connect()
                    log = []
                    try:
                        row = pc.execute("SELECT title, company FROM jobs WHERE id=?", (b["id"],)).fetchone()
                        name = f"{row['title']}, {row['company']}" if row else "this role"
                        job_start("packet", f"Building the packet: {name}", packet.PACKET_STEPS, 60,
                                  "Usually 30-60 seconds. The other tabs work meanwhile.")
                        try:
                            out = packet.build(pc, cfg, b["id"], log=log.append, pasted=b.get("pasted"),
                                               step=lambda k, d="": job_step(k, d, kind="packet"))
                        except Exception as ex:
                            finish("packet", f"<b>The packet for {e(name)} was not built:</b> {e(str(ex)[:200])}", True)
                            raise
                        finish("packet", (f"<b>Packet ready:</b> <a href='/job/{e(b['id'])}'>{e(name)}</a>" if out else
                                          f"<b>The posting for {e(name)} is closed</b>, so no packet was built. It is under Closed in To apply."))
                    finally:
                        STATE.get("jobs", {}).pop("packet", None)
                        pc.close()
                    return self._send(200, json.dumps({"log": log, "closed": out is None}), "application/json")
                with LOCK:
                    if self.path == "/api/feedback":
                        was = con.execute("SELECT status, filter_reason, dismiss_reason, first_seen, company FROM jobs WHERE id=?", (b["id"],)).fetchone()
                        if was is None:
                            raise KeyError(b["id"])
                        d, hidden, ids, avoid = 0.0, None, [], {}
                        if b["action"] in ("avoid", "unavoid"):     # "Also avoid <company>", and its Undo: the role itself stays as it is
                            if b["action"] == "avoid":
                                hidden = settings.avoid_company(profile.active(), con, b["id"], avoid)
                                ids = list(avoid.get("was", {}))
                            else:
                                u = b.get("undo") or {}
                                settings.unavoid_company(profile.active(), con, str(u.get("name", "")), bool(u.get("added")), u.get("was") or {})
                            ctx["cfg"] = profile.active().config()
                        elif b["action"] == "unrestore":       # Undo of "Bring back": set aside again, as it was
                            w = b.get("was") or {}
                            if w.get("status") == "dismissed":
                                d = pipeline.feedback(con, b["id"], "dismiss", w.get("dismiss_reason") or "")
                            elif w.get("status") == "filtered":
                                con.execute("UPDATE jobs SET status='filtered', filter_reason=?, first_seen=? WHERE id=? AND status IN ('scored','new')",
                                            (w.get("filter_reason"), w.get("first_seen"), b["id"]))
                                con.commit()
                        else:
                            d = pipeline.feedback(con, b["id"], b["action"], b.get("reason", ""))
                        if b.get("avoid") and b.get("reason") == "company" and b["action"] == "dismiss":   # older pages: dismiss and avoid at once
                            hidden = settings.avoid_company(profile.active(), con, b["id"], avoid)
                            ids = list(avoid.get("was", {}))
                            ctx["cfg"] = profile.active().config()
                        now = con.execute("SELECT status, follow_up_at FROM jobs WHERE id=?", (b["id"],)).fetchone()
                        return self._json(200, {"delta": d, "avoided": hidden, "ids": ids, "status": now["status"], "undo": avoid or None,
                                                "follow_up": day(now["follow_up_at"]) if now["follow_up_at"] else "",
                                                "was": {k: was[k] for k in ("status", "filter_reason", "dismiss_reason", "first_seen")}})
                    if self.path == "/api/track":
                        pipeline.track(con, b["id"], b.get("stage"), b.get("notes"), b.get("follow_up_days"), b.get("follow_up_on"))
                        return self._send(200, "{}", "application/json")
                    if self.path == "/api/letter":
                        packet.update_letter(con, b["id"], b["text"])
                        return self._send(200, "{}", "application/json")
                    if self.path == "/api/answer/fact":
                        return self._json(200, {"id": settings.answer_to_fact(profile.active(), con, int(b["id"]))})
                    if self.path == "/api/answer":           # one question, or a field several forms ask ("ids")
                        ids = [int(x) for x in (b.get("ids") or [b["id"]])]
                        every = None if b.get("every") is None else bool(b["every"])
                        before = {r[0] for r in con.execute("SELECT id FROM questions WHERE answer IS NULL")}
                        for i in ids:
                            packet.answer(con, i, b.get("text", ""), bool(b.get("skip")), every)
                        after = {r[0] for r in con.execute("SELECT id FROM questions WHERE answer IS NULL")}
                        return self._json(200, {"others": len(before - after - set(ids))})   # forms beyond the ones listed
                    if self.path == "/api/answer/reopen":    # Undo of "Skip this field"
                        for i in b.get("ids") or []:
                            packet.reopen(con, int(i))
                        return self._json(200, {})
                    if self.path == "/api/lane":            # a kind of work changed: what was stored comes back to the page
                        lid = pipeline.save_lane(con, b)
                        return self._json(200, lane_json(con, lid))
                    if self.path == "/api/lane/new":
                        lid = pipeline.save_lane(con, b, new=True)
                        return self._json(200, {**lane_json(con, lid), "html": lane_row(con, lane_of(con, lid), ctx["cfg"])})
                return self._send(404, "not found", "text/plain")
            except Exception as ex:
                msg = (str(ex) if isinstance(ex, ValueError) else "That item no longer exists. Reload the page." if isinstance(ex, KeyError)
                       else f"{type(ex).__name__}: {ex}")
                return self._json(500, {"error": msg, "errors": {"_": f"Something went wrong: {msg}"}})

    return H


PREVIEW_NOTE = ("<div class='card gap'><b>Preview</b> <span class=m>This is what a new person sees. Nothing here is real: Claude is "
                "replaced by a stand-in (the facts shown are examples, not read from your file), nothing is paid, nothing is scheduled, "
                "and everything is deleted when you close the preview's terminal window.</span></div>")


def settings_post(ctx, what, b):
    """Settings actions on the served profile."""
    p = profile.active()
    with LOCK:
        settings.BACKUPS.clear()          # a change to facts.toml leaves a dated copy: its Undo goes back to the first one
        code, out = _settings_action(ctx, p, what, b)
        if what.startswith("facts/") and code == 200 and settings.BACKUPS and isinstance(out, dict):
            out["undo"] = {"backup": settings.BACKUPS[0].name, "sha": settings.facts_sha(p.facts_path)}
    if what in ("preferences", "keys", "titles", "standing", "rebuild", "facts/remove", "facts/confirm", "facts/edit", "facts/undo"):
        ctx["cfg"] = p.config()
    return code, out


def _settings_action(ctx, p, what, b):
    """One Settings or Profile action. -> (status code, answer)."""
    if what == "preferences":
        code, out = settings.save_preferences(p, b)
    elif what == "keys":
        code, out = settings.save_keys(p, b)
    elif what == "titles":
        code, out = settings.save_titles(p, b)
    elif what == "standing":
        code, out = settings.save_standing(p, b)
    elif what == "facts/remove":
        n, missing = settings.remove_facts(p.facts_path, {str(x) for x in b.get("remove") or []})
        code, out = (200, {"ok": True, "removed": n}) if not missing else \
            (400, {"error": f"Could not find {', '.join(missing)} in facts.toml; nothing else was changed." if not n else
                   f"Removed {n}; could not find {', '.join(missing)}."})
    elif what == "facts/confirm":
        n, missing = settings.confirm_facts(p.facts_path, {str(x) for x in b.get("ok") or []})
        code, out = (200, {"ok": True, "confirmed": n}) if not missing else \
            (400, {"error": f"Could not find {', '.join(missing)} in facts.toml." + (f" Confirmed {n}." if n else "")})
    elif what == "facts/edit":
        new = settings.edit_fact(p, str(b.get("id", "")), b)
        f = facts.load(p.facts_path)["by_id"][str(b["id"])]
        keys = ("title", "org", "start", "end") if f.get("kind") == "role" else ("text",)
        code, out = 200, {"ok": True, "changed": bool(new), "f": {k: str(f.get(k, "")) for k in keys},
                          "source": f.get("source", ""), "held": bool(f.get("hold")),
                          "what": f.get("kind") == "bullet" and says_what(f.get("text", ""))}
    elif what == "facts/undo":
        settings.undo_facts(p, b.get("backup", ""), b.get("sha", ""))
        code, out = 200, {"ok": True}
    elif what == "rebuild":
        code, out = setup.rebuild(b)
    elif what == "computer":
        code, out = settings.save_computer(p, b.get("shared"))
        ctx["cfg"] = p.config()
        ctx["token"] = _token(p, ctx["cfg"])
        out["url"] = f"/settings?t={ctx['token']}" if ctx["token"] else "/settings"
    elif what == "updates":
        code, out = settings.save_updates(p, b.get("auto"))
        ctx["cfg"] = p.config()
    elif what == "search":
        code, out = settings.save_search(p, b)
        ctx["cfg"] = p.config()
        if out.get("restarting"):
            if out.get("stop_background"):   # this page is the background one: stop it after answering
                from . import __main__ as cli
                threading.Timer(1.0, cli.service, [p, ctx["cfg"], "off"]).start()
            elif ctx.get("srv") is not None:
                ctx["handover"] = {"con": ctx["con"], "cfg": ctx["cfg"], "token": ctx["token"], "profile": p}
                threading.Timer(1.0, ctx["srv"].shutdown).start()
    elif what == "delete":
        def gone():          # answer first; then delete, and end this page (it may itself be the background page)
            try:
                settings.delete_profile(p)
            finally:
                if ctx.get("srv") is not None:
                    ctx["srv"].shutdown()
        ctx.update(con=None, token=None)
        threading.Timer(1.0, gone).start()
        return 200, {"ok": True}
    else:
        return 404, {"error": "unknown setting"}
    return code, out


def bare(title, body):
    """A page without the radar's navigation (setup)."""
    note = PREVIEW_NOTE if setup.PREVIEW else ""
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{e(title)} · Job Radar</title><style>{CSS}{setup.SETUP_CSS}</style></head>"
            f"<body><nav><b>Job Radar</b></nav><main>{note}{body}</main></body></html>")


def _token(p, cfg):
    import os
    import secrets
    if not cfg["server"].get("require_key", True):
        return None
    p.data.mkdir(parents=True, exist_ok=True)
    tok_path = p.data / "serve_token"
    if tok_path.exists():
        return tok_path.read_text().strip()
    token = secrets.token_urlsafe(24)
    fd = os.open(tok_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(token)
    return token


def confirm_setup(ctx, b):
    """The person checked their profile: remove the lines they ticked, set up the daily search and the
    background page if asked, and switch this page over to their radar. The review marker goes last,
    so a failure on the way never leaves the page stuck between setup and radar."""
    import os
    import subprocess
    import sys
    from . import __main__ as cli
    p = setup.reviewing()
    if not p:
        return 409, {"error": "nothing to confirm"}
    removed = setup.remove_facts(p, [str(x) for x in b.get("remove") or []])
    setup.confirm_facts(p, [str(x) for x in b.get("ok") or []])
    profile.activate(p)
    p.load_env()
    cfg = p.config()
    con = db.connect()
    db.seed_lanes(con, cfg.get("lanes", []))
    token = _token(p, cfg)
    warnings = []
    if setup.PREVIEW:
        b = {**b, "daily": "", "background": False}
    elif os.environ.get("TREG_TOKEN") or any(cfg.get("watchlist", {}).values()):
        try:   # the first search starts at once, in its own process, so the radar is not empty for a day
            p.data.mkdir(parents=True, exist_ok=True)
            log = open(p.log_path, "a")
            subprocess.Popen([sys.executable, "-m", "radar", "--profile", p.name, "run"], cwd=str(profile.REPO),
                             env={**os.environ, "RADAR_HOME": str(profile.home())}, stdout=log, stderr=log,
                             stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as ex:
            warnings.append(f"The first search did not start ({ex}). Press “Search now” on the Radar.")
    if b.get("daily") and sys.platform == "darwin":
        try:
            cli.schedule(p, ["schedule", str(b["daily"])])
            plist = Path.home() / f"Library/LaunchAgents/{cli._label(p, '')}.plist"
            subprocess.run(["launchctl", "unload", str(plist)], capture_output=True)
            if subprocess.run(["launchctl", "load", str(plist)], capture_output=True).returncode:
                raise RuntimeError("launchctl refused the daily search")
        except (Exception, SystemExit) as ex:
            warnings.append(f"The daily search could not be set up ({ex}). Use “Search now” on the Radar for now.")
    background = False
    if b.get("background") and ctx.get("srv") is not None and sys.platform == "darwin":
        try:
            cli.service(p, cfg, "on")          # the background page takes this port once this one stops
            background = True
        except (Exception, SystemExit) as ex:
            warnings.append(f"The page could not move to the background ({ex}); it keeps running in this window.")
    (p.data / "setup_review").unlink(missing_ok=True)
    if background:
        ctx["handover"] = {"con": con, "cfg": cfg, "token": token, "profile": p}
        threading.Timer(1.0, ctx["srv"].shutdown).start()
        return 200, {"ok": True, "removed": removed, "restarting": True, "url": "/", "warnings": warnings}
    ctx.update(con=con, cfg=cfg, token=token)
    return 200, {"ok": True, "removed": removed, "url": "/", "warnings": warnings}


def keep_updated(ctx, every=1800):
    """The background page: about once a day, move the folder to a newer release (radar/update.py); and when the code
    on disk is newer than the code this page runs (its own update, or another profile's page did it), restart on it:
    the page stops when nothing runs in it, and macOS starts it again at once."""
    from . import __version__, update
    time.sleep(120)                                        # let the page settle after login
    while True:
        try:
            update.maybe(log=lambda m: print("update:", m, flush=True))
            if update.version_on_disk() != __version__ and not jobs_running() and not STATE["running"] \
                    and not setup.JOB["running"]:
                print(f"update: restarting on version {update.version_on_disk()}", flush=True)
                ctx["srv"].shutdown()
                return
        except Exception as ex:                            # an update problem never stops the page
            print("update:", ex, flush=True)
        time.sleep(every)


def _answers(port, seconds):
    import socket
    import time as _t
    until = _t.time() + seconds
    while _t.time() < until:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        _t.sleep(1)
    return False


def serve(con, cfg, open_browser=False, token=None):
    """Serve the radar of the active profile, or the setup page when con is None (no profile yet;
    `token` is then the setup page's own key)."""
    import errno
    port = cfg["server"]["port"]
    if con is not None:
        token = _token(profile.active(), cfg)
    ctx = {"con": con, "cfg": cfg, "token": token, "port": port, "srv": None}
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(ctx))
    except OSError as ex:
        if ex.errno == errno.EADDRINUSE:
            where = profile.active().config_path if con is not None else "radar/defaults.toml"
            raise SystemExit(f"Port {port} is in use (another Job Radar page?). Change [server] port in {where}.")
        raise
    ctx["srv"] = srv
    if con is not None:
        from . import update
        if update.launched_by("serve"):
            threading.Thread(target=keep_updated, args=(ctx,), daemon=True).start()
        if sys.platform == "darwin" and not setup.PREVIEW:
            threading.Thread(target=catch_up, args=(ctx,), daemon=True).start()
    url = f"http://127.0.0.1:{port}/" + ("" if con is not None else "settings") + (f"?t={token}" if token else "")
    print(f"Job Radar{' for ' + profile.active().name if con is not None else ' (new: start in Settings)'}: {url}")
    if token:
        print("(open this link once; the browser then remembers the key)")
    if open_browser:
        import webbrowser
        threading.Timer(0.5, webbrowser.open, [url]).start()
    srv.serve_forever()
    srv.server_close()
    h = ctx.get("handover")
    if h:   # moved to the background: make sure the background page really answers, else keep serving here
        if _answers(port, 30):
            print("Job Radar now runs in the background. You can close this window.")
            return
        from . import __main__ as cli
        try:
            cli.service(h["profile"], h["cfg"], "off")
        except (Exception, SystemExit):
            pass
        print("The background page did not start; Job Radar keeps running in this window. Keep it open.")
        ctx.update(con=h["con"], cfg=h["cfg"], token=h["token"], handover=None)
        srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(ctx))
        ctx["srv"] = srv
        srv.serve_forever()
