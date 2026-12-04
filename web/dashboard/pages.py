"""The dashboard's shared page (one stylesheet, one top bar, the session trail) and the HTML for Search
(KAN-114) and Privacy settings (KAN-115). The Sessions and Capture pages are in pipeline.py (KAN-111,
KAN-23, KAN-154).

Pure functions: data in, HTML out (everything escaped), so they're easy to test.
"""

from __future__ import annotations

import datetime as dt
from html import escape
from pathlib import Path
from urllib.parse import quote

from contracts import read_session, validate_session
from contracts.events import apply_corrections, finite


# The light theme (KAN-162): a cool grey page with white cards, near-black text and a blue main button. Used
# when the system is set to light, or when the person picks Light in the top bar (a ``theme`` cookie, which
# server.py turns into ``data-theme`` on <html>). Dark stays the default.
LIGHT = """{color-scheme:light;
--color-paper:oklch(97% .004 255);--color-paper-2:oklch(100% 0 0);--color-paper-3:oklch(98% .003 255);
--color-ink:oklch(19% .008 265);--color-ink-2:oklch(32% .012 265);--color-muted:oklch(48% .018 265);
--color-rule:oklch(91.5% .008 255);--color-rule-2:oklch(85% .012 255);--color-edge:oklch(70% .018 255);
--color-accent:oklch(54% .23 264);--color-accent-2:oklch(48% .22 264);--color-accent-edge:oklch(54% .23 264);--color-accent-line:oklch(54% .23 264);--color-accent-ink:oklch(100% 0 0);--color-accent-soft:oklch(94.5% .03 264);--color-accent-text:oklch(45% .2 264);--color-focus:oklch(54% .23 264);
--color-cool:oklch(49% .09 185);--color-cool-soft:oklch(95% .025 185);
--color-ok:oklch(46% .13 150);--color-ok-soft:oklch(95% .04 150);--color-bad:oklch(50% .19 27);--color-bad-soft:oklch(95.5% .03 25);
--color-bar:oklch(100% 0 0);--color-bar-rule:oklch(19% .008 265);--color-nav-on:oklch(95% .006 255);--shadow-card:0 1px 2px oklch(19% .008 265 / 6%);
--radius-card:6px;--radius-pill:5px;--radius-chip:3px}"""
THEMES = ("system", "light", "dark")

# One stylesheet for every screen (KAN-154). Every colour, face and length is a token in the first
# block; nothing below it names a colour. The system's own faces are used: the CSP loads no font.
# Two colour tokens carry meaning and never swap: --color-accent is a person (a review, a correction, the
# next thing to do, the one main button), --color-cool is a tool (the scrubber, a tagger, a model). In dark
# the accent is amber and the tool colour blue; in light the accent is blue and the tool colour teal. Green
# and red are for a result that passed or failed.
CSS = """/* Hallmark · shape: app screen · genre: modern-minimal · theme: Console (deal 1/3, seed local-developer-tool-dashboard-e3bc·34bf5e93·2026-11-26·r0)
 * nav: top bar, the wordmark, three screens, two settings links at the right · signature: the session trail, five stations from recorded to documents · states: empty, error, stored, recording · console: graphite, paper under a light system theme
 * axes: dark/grotesk-sans/chromatic-amber · posture: restrained · modes: light+dark · contrast: pass · v2.0.0
 * finish-review: subagent · 8 findings · 5 resolved 1 partial 2 unresolved · gap: the graphs keep their four cards and Privacy keeps one Save for both panels */
/* Hallmark · pre-emit critique: P4 H4 E4 S4 R4 V3 · weakest: V, the log holds no earlier build to differ from, so variety rests on the trail being this tool's own object */
/* Hallmark · waive 49b · a step link is the recorded command, two or three lines at 320px · the command is shown whole because cutting it would change what the session says */
/* Hallmark · waive 72 · the text measured below the form sits in a closed details element · the provenance fields of a recording are not drawn until the reader opens them */
/* Hallmark · answered F6 · every table cell takes tabular figures from the th,td rule */
/* Hallmark · answered F25 · the graphs' step table is the drawing's text alternative and scrolls sideways inside its own box */
:root{color-scheme:dark;
--space-3xs:2px;--space-2xs:4px;--space-xs:8px;--space-sm:12px;--space-md:16px;--space-lg:24px;--space-xl:40px;--space-2xl:64px;
--text-xs:.75rem;--text-sm:.875rem;--text-md:1rem;--text-lg:1.2rem;--text-xl:1.44rem;--text-2xl:1.728rem;
--ease-out:cubic-bezier(.16,1,.3,1);--dur-micro:120ms;--dur-short:220ms;
--container:1180px;--gutter:32px;--control:36px;--control-l:44px;--rule-hair:1px;
--color-paper:oklch(31.5% .009 268);--color-paper-2:oklch(35.5% .011 270);--color-paper-3:oklch(26% .007 268);
--color-ink:oklch(90% .005 250);--color-ink-2:oklch(82% .007 255);--color-muted:oklch(73% .014 255);
--color-rule:oklch(38.5% .011 270);--color-rule-2:oklch(45% .013 272);--color-edge:oklch(60% .014 270);
--color-accent:oklch(54% .17 274);--color-accent-2:oklch(58% .16 274);--color-accent-edge:oklch(70% .13 274);--color-accent-line:oklch(70% .13 274);--color-accent-ink:oklch(98% .005 274);--color-accent-soft:oklch(38% .06 274);--color-accent-text:oklch(78% .1 274);--color-focus:oklch(72% .13 274);
--color-cool:oklch(77% .09 240);--color-cool-soft:oklch(38% .04 240);
--color-ok:oklch(77% .12 152);--color-ok-soft:oklch(37% .035 152);--color-bad:oklch(76% .12 22);--color-bad-soft:oklch(37% .04 22);
--font-body:"Host Grotesk",ui-sans-serif,system-ui,sans-serif;--font-mono:"Atkinson Hyperlegible Mono",ui-monospace,"Cascadia Mono",Consolas,monospace;
--color-bar:var(--color-paper);--color-bar-rule:var(--color-rule);--color-nav-on:var(--color-paper-2);--shadow-card:none;
--radius-card:10px;--radius-pill:6px;--radius-chip:4px}
""" + "@media (prefers-color-scheme:light){:root:not([data-theme=dark])" + LIGHT + "}\n:root[data-theme=light]" + LIGHT + """
@media (max-width:640px){:root{--gutter:16px}}
*,*::before,*::after{box-sizing:border-box}
html,body{overflow-x:clip}
html{scrollbar-color:var(--color-rule-2) var(--color-paper);-webkit-text-size-adjust:100%}
body{margin:0;background:var(--color-paper);color:var(--color-ink);font:400 var(--text-md)/1.5 var(--font-body);font-synthesis:none;-webkit-font-smoothing:antialiased;caret-color:var(--color-accent)}
::selection{background:color-mix(in oklab,var(--color-accent) 28%,transparent)}
:focus-visible{outline:2px solid var(--color-focus);outline-offset:2px}
a{color:inherit;text-decoration-line:underline;text-decoration-thickness:1px;text-underline-offset:.18em;text-decoration-color:var(--color-edge)}
h1,h2,h3{margin:0;font-weight:500;letter-spacing:-.02em;line-height:1.15;overflow-wrap:break-word;min-width:0;text-wrap:balance}
h1{font-size:var(--text-2xl);letter-spacing:-.03em}h2{font-size:var(--text-lg)}h3{font-size:var(--text-md);font-weight:600;letter-spacing:0}
p{margin:0;text-wrap:pretty}
code,pre,.m{font-family:var(--font-mono);font-size:var(--text-sm);font-weight:350;font-variant-numeric:tabular-nums slashed-zero}
pre{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}p code{overflow-wrap:anywhere}
.skip{position:absolute;left:var(--space-md);top:-96px;padding:var(--space-xs) var(--space-md);background:var(--color-ink);color:var(--color-paper)}
.skip:focus-visible{top:var(--space-md)}
header.bar{background:var(--color-bar);border-bottom:1px solid var(--color-bar-rule)}
header.bar>div{display:flex;flex-wrap:wrap;align-items:center;gap:var(--space-2xs) var(--space-lg);max-width:var(--container);min-height:56px;margin-inline:auto;padding:var(--space-xs) var(--gutter)}
.brand{font-weight:600;letter-spacing:-.02em;text-decoration:none}
header nav{display:flex;gap:var(--space-2xs)}
header nav a{display:inline-flex;align-items:center;min-height:var(--control);padding:0 var(--space-sm);border-radius:var(--radius-pill);color:var(--color-muted);text-decoration:none;white-space:nowrap}
header nav a.on{background:var(--color-nav-on);color:var(--color-ink)}
header nav.aux{margin-left:auto}
@media (max-width:640px){header nav.main{order:3;flex-basis:100%}header nav.main a{flex:1;justify-content:center}}
a.flip{display:inline-flex;align-items:center;justify-content:center;width:var(--control);height:var(--control);border-radius:var(--radius-pill);color:var(--color-muted)}
a.flip svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
a.flip.to-light{display:none}
:root[data-theme=dark] a.flip.to-dark{display:none}:root[data-theme=dark] a.flip.to-light{display:inline-flex}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]) a.flip.to-dark{display:none}:root:not([data-theme=light]) a.flip.to-light{display:inline-flex}}
nav.choice{display:inline-flex;gap:var(--space-3xs);padding:var(--space-3xs);background:var(--color-paper-3);border:1px solid var(--color-rule);border-radius:var(--radius-pill)}
nav.choice a{display:inline-flex;align-items:center;min-height:var(--control);padding:0 var(--space-md);border-radius:var(--radius-chip);color:var(--color-muted);text-decoration:none}
nav.choice a[aria-current]{background:var(--color-paper-2);color:var(--color-ink);box-shadow:var(--shadow-card)}
main{max-width:var(--container);margin-inline:auto;padding:var(--space-xl) var(--gutter) var(--space-2xl)}
.crumbs{font-size:var(--text-sm);color:var(--color-muted);margin-bottom:var(--space-xs);overflow-wrap:anywhere}
main h1{margin-bottom:var(--space-lg)}main h1:has(+ .sub){margin-bottom:0}
p.sub{color:var(--color-muted);margin-top:var(--space-2xs);margin-bottom:var(--space-lg);max-width:68ch}
div.sub,span.sub{display:block;color:var(--color-muted);font-size:var(--text-sm);overflow-wrap:anywhere}
h2.part{margin-top:var(--space-xl);margin-bottom:var(--space-xs)}h2.gap,h3.gap,p.gap{margin-top:var(--space-md)}
p.lead{color:var(--color-muted);margin-bottom:var(--space-sm);max-width:68ch}
.headrow{display:flex;flex-wrap:wrap;gap:var(--space-xs) var(--space-md);align-items:center;justify-content:space-between}
.tabs{display:flex;gap:var(--space-lg);margin:var(--space-lg) 0;box-shadow:inset 0 -1px 0 var(--color-rule);overflow-x:auto}
.tabs a{padding:var(--space-xs) 0;color:var(--color-muted);text-decoration:none;white-space:nowrap}
.tabs a.on{color:var(--color-ink);box-shadow:inset 0 -2px 0 var(--color-accent-line)}
nav.filters{display:flex;flex-wrap:wrap;gap:var(--space-xs);margin-bottom:var(--space-md)}
nav.filters a{padding:var(--space-3xs) var(--space-sm);border:1px solid var(--color-rule-2);border-radius:var(--radius-pill);color:var(--color-ink-2);font-size:var(--text-sm);text-decoration:none;white-space:nowrap}
nav.filters a.on{border-color:var(--color-accent-line);color:var(--color-ink)}
nav.filters a span{margin-left:var(--space-xs);color:var(--color-muted);font-variant-numeric:tabular-nums}
table{width:100%;border-collapse:collapse}
th,td{font-variant-numeric:tabular-nums;text-align:left;padding:var(--space-sm) var(--space-md) var(--space-sm) 0;border-bottom:1px solid var(--color-rule);vertical-align:top}
th{font-size:var(--text-sm);font-weight:400;color:var(--color-muted);white-space:nowrap}th:last-child,td:last-child{padding-right:0}
td.num,th.num{padding-right:var(--space-xl);font-variant-numeric:tabular-nums;text-align:right}
section table tr:last-child td{border-bottom:0}
tr:target td{background:var(--color-paper-2)}
.wrap{overflow-x:auto}
@media (max-width:720px){
table.stack,table.stack tbody,table.stack tr,table.stack td{display:block}
table.stack tr.head{display:none}
table.stack tr{padding:var(--space-sm) 0;border-bottom:1px solid var(--color-rule)}
table.stack td{border:0;padding:var(--space-3xs) 0;text-align:left}
table.stack td[data-label]{display:grid;grid-template-columns:96px minmax(0,1fr);gap:var(--space-sm)}
table.stack td[data-label]::before{content:attr(data-label);color:var(--color-muted);font-size:var(--text-sm)}
table.stack td:empty,table.stack td.none{display:none}
}
.chip{display:inline-block;font-size:var(--text-xs);line-height:1.6;padding:0 var(--space-xs);border:1px solid var(--color-rule-2);border-radius:var(--radius-chip);color:var(--color-ink-2);white-space:nowrap}
.chip.ok{background:var(--color-ok-soft);border-color:var(--color-ok-soft);color:var(--color-ok)}
.chip.bad{background:var(--color-bad-soft);border-color:var(--color-bad-soft);color:var(--color-bad)}
.chip.person,.chip.warn{background:var(--color-accent-soft);border-color:var(--color-accent-soft);color:var(--color-accent-text)}
.chip.tool{background:var(--color-cool-soft);border-color:var(--color-cool-soft);color:var(--color-cool)}
.chip.muted{color:var(--color-muted)}
.ok{color:var(--color-ok)}.bad{color:var(--color-bad)}.warn,.person{color:var(--color-accent-text)}.tool{color:var(--color-cool)}.muted,.later{color:var(--color-muted)}
section{background:var(--color-paper-2);border:1px solid var(--color-rule);border-radius:var(--radius-card);box-shadow:var(--shadow-card);padding:var(--space-lg);margin-bottom:var(--space-md)}
section h2{margin-bottom:var(--space-xs)}
.panels{display:grid;gap:var(--rule-hair);background:var(--color-rule);border:1px solid var(--color-rule);border-radius:var(--radius-card);overflow:hidden;box-shadow:var(--shadow-card)}
.panels>*{background:var(--color-paper-2);padding:var(--space-lg);min-width:0}
label{display:block;font-size:var(--text-sm);color:var(--color-muted)}
label.check{display:flex;gap:var(--space-xs);align-items:center;font-size:var(--text-md);color:var(--color-ink)}
input[type=text],input:not([type]),select,textarea{min-height:var(--control);min-width:0;max-width:100%;padding:0 var(--space-sm);border:1px solid var(--color-edge);border-radius:var(--radius-pill);background:var(--color-paper-3);color:var(--color-ink);font:inherit;outline:2px solid transparent;outline-offset:-3px}
textarea{width:100%;min-height:96px;padding:var(--space-xs) var(--space-sm);font-family:var(--font-mono);font-size:var(--text-sm);resize:vertical}
input[type=file]{display:block;width:100%;padding:var(--space-md);border:1px dashed var(--color-edge);border-radius:var(--radius-pill);background:var(--color-paper-3);color:var(--color-ink-2);font:inherit;font-size:var(--text-sm);cursor:pointer;outline:2px solid transparent;outline-offset:-3px}
input[type=file]::file-selector-button{min-height:28px;margin-right:var(--space-sm);padding:0 var(--space-sm);border:1px solid var(--color-rule-2);border-radius:var(--radius-pill);background:var(--color-paper-2);color:var(--color-ink);font:600 var(--text-sm)/1 var(--font-body);cursor:pointer}
input:focus-visible,select:focus-visible,textarea:focus-visible{outline-color:var(--color-focus)}
input:disabled,select:disabled,textarea:disabled{opacity:.55;cursor:not-allowed}
input[type=checkbox]{width:var(--space-md);height:var(--space-md);accent-color:var(--color-accent-line)}
button,a.button{display:inline-flex;align-items:center;justify-content:center;min-height:var(--control);padding:0 var(--space-md);border:1px solid var(--color-accent-edge);border-radius:var(--radius-pill);background:var(--color-accent);color:var(--color-accent-ink);font:600 var(--text-md)/1 var(--font-body);white-space:nowrap;text-decoration:none;cursor:pointer;transition:background-color var(--dur-short) var(--ease-out),transform var(--dur-micro) var(--ease-out)}
button:active,a.button:active{transform:translateY(1px)}
button:disabled{opacity:.55;cursor:not-allowed;transform:none}
button.secondary,a.button.secondary{background:var(--color-paper-2);border-color:var(--color-rule-2);color:var(--color-ink)}
section button.secondary,.panels a.button.secondary,.panels button.secondary{background:var(--color-paper)}
button.danger{background:var(--color-bad);border-color:var(--color-bad);color:var(--color-paper)}button.danger:hover{background:var(--color-bad);opacity:.9;color:var(--color-paper)}
.actions{display:flex;flex-wrap:wrap;gap:var(--space-sm);align-items:center}form.actions{margin-top:var(--space-md)}
button.small,a.button.small{padding:0 var(--space-sm);font-size:var(--text-sm)}
button.quiet{min-height:0;padding:0;border:0;background:none;color:inherit;font-weight:400;text-decoration:underline;text-decoration-thickness:1px;text-underline-offset:.18em;text-decoration-color:var(--color-edge)}
button.quiet:active{transform:none}
form.inline{display:inline;margin:0}
@media (hover:hover) and (pointer:fine){
a:hover{color:var(--color-accent-text);text-decoration-color:currentColor}
header nav a:hover,.tabs a:hover,.steps a:hover,a.flip:hover{color:var(--color-ink)}a.flip:hover{background:var(--color-nav-on)}
button:hover,a.button:hover{background:var(--color-accent-2);color:var(--color-accent-ink)}
button.secondary:hover,a.button.secondary:hover{background:var(--color-paper-3);border-color:var(--color-edge);color:var(--color-ink)}
button.quiet:hover{background:none;color:var(--color-accent-text)}
}
@media (prefers-reduced-motion:reduce){button,a.button{transition:none}button:active,a.button:active{transform:none}}
.note,.err{max-width:76ch;margin-bottom:var(--space-lg);padding:var(--space-sm) var(--space-md);border-radius:var(--radius-pill);overflow-wrap:anywhere}
.note{background:var(--color-ok-soft)}.err{background:var(--color-bad-soft)}.note.live{background:var(--color-cool-soft)}
details>summary{cursor:pointer;color:var(--color-muted);font-size:var(--text-sm)}details[open]>summary{margin-bottom:var(--space-sm)}details pre{color:var(--color-muted)}
.row{display:flex;flex-wrap:wrap;gap:var(--space-xs) var(--space-sm);align-items:center}
.stackgap>*+*{margin-top:var(--space-md)}.stackgap>input[type=hidden]+*{margin-top:0}.nw{white-space:nowrap}
.fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:var(--space-sm) var(--space-md)}
.fields input,.fields select{display:block;width:100%;margin-top:var(--space-2xs)}
.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
.trail{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:var(--rule-hair);margin:var(--space-lg) 0 0;padding:0;list-style:none;background:var(--color-rule);border:1px solid var(--color-rule);border-radius:var(--radius-card);overflow:hidden;box-shadow:var(--shadow-card)}
.trail li{display:flex;flex-direction:column;gap:var(--space-2xs);min-width:0;padding:var(--space-md);background:var(--color-paper-2)}
.trail .st{font-size:var(--text-sm);color:var(--color-muted)}
.trail .val{font-family:var(--font-mono);font-size:var(--text-2xl);font-weight:400;line-height:1.15;letter-spacing:-.03em;font-variant-numeric:tabular-nums slashed-zero}
.trail .val small{font-family:var(--font-body);font-size:var(--text-sm);letter-spacing:0;color:var(--color-ink-2)}
.trail .val.none{font-family:var(--font-body);font-size:var(--text-md);letter-spacing:0;line-height:1.7;color:var(--color-muted)}
.trail .sub{font-size:var(--text-sm);overflow-wrap:break-word}
.trail li.now{box-shadow:inset 0 2px 0 var(--color-accent-line)}
.trail form{display:inline}a.next,.trail li.now a{color:var(--color-accent-text)}
@media (max-width:900px){.trail{grid-template-columns:minmax(0,1fr)}.trail li{display:grid;grid-template-columns:96px minmax(0,1fr);gap:0 var(--space-sm);align-items:baseline;padding:var(--space-sm) var(--space-md)}.trail .sub{grid-column:2}.trail li.now{box-shadow:inset 2px 0 0 var(--color-accent-line)}}
.adds{grid-template-columns:minmax(0,1fr) minmax(0,1fr);margin-bottom:var(--space-xl)}
@media (max-width:900px){.adds{grid-template-columns:minmax(0,1fr)}}
.adds h2{margin-bottom:var(--space-2xs)}.adds p{color:var(--color-muted);max-width:60ch}.adds p.reading{color:var(--color-ink)}
table.sessions td.name a{font-family:var(--font-mono);font-size:var(--text-sm);font-weight:350;font-variant-numeric:tabular-nums slashed-zero}
table.checks td:first-child{width:1%;color:var(--color-muted)}table.checks td:last-child{width:1%}
.reading{font-family:var(--font-mono);font-size:var(--text-2xl);letter-spacing:-.03em;line-height:1.1;font-variant-numeric:tabular-nums slashed-zero}
.reading small{font-family:var(--font-body);font-size:var(--text-md);letter-spacing:0;color:var(--color-ink-2)}
form.ask{display:flex;gap:var(--space-xs);margin-bottom:var(--space-lg);max-width:960px}
form.ask input{flex:1;min-height:var(--control-l)}form.ask button,form.ask select{min-height:var(--control-l)}
form.ask input{min-width:0}form.ask select{flex:0 0 200px}
@media (max-width:640px){form.ask{flex-wrap:wrap}form.ask input{flex-basis:100%}form.ask select{flex:1 1 0}}
nav.kinds{display:flex;flex-wrap:wrap;align-items:baseline;gap:var(--space-xs) var(--space-lg);margin:calc(-1 * var(--space-xs)) 0 var(--space-md);font-size:var(--text-sm)}
nav.kinds a{color:var(--color-muted);text-decoration:none;padding-block:var(--space-2xs)}nav.kinds a:hover{color:var(--color-ink)}
nav.kinds a span{margin-left:var(--space-2xs);font-variant-numeric:tabular-nums}
nav.kinds a.on{color:var(--color-ink);box-shadow:inset 0 -2px 0 var(--color-accent-line)}
nav.kinds a.only{margin-left:auto}
p.sorted{display:flex;flex-wrap:wrap;align-items:center;gap:var(--space-xs);margin:0 0 var(--space-sm);font-size:var(--text-sm);color:var(--color-muted)}
p.sorted .pill{display:inline-flex;align-items:center;gap:var(--space-2xs);padding:var(--space-3xs) var(--space-2xs) var(--space-3xs) var(--space-sm);border:1px solid var(--color-rule-2);border-radius:var(--radius-pill);background:var(--color-paper-2);color:var(--color-ink-2)}
p.sorted .pill b{color:var(--color-ink);font-weight:600}
p.sorted .pill a{display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;border-radius:var(--radius-chip);color:var(--color-muted);text-decoration:none}
p.sorted .pill a:hover{background:var(--color-nav-on);color:var(--color-ink)}
th a.sort{color:inherit;text-decoration:none}th a.sort:hover{color:var(--color-ink)}th[aria-sort]{color:var(--color-ink)}th sup{font-size:.7em;margin-left:1px}
@media (max-width:640px){nav.kinds{flex-wrap:nowrap;overflow-x:auto;white-space:nowrap;scrollbar-width:none}}
.answer{max-width:72ch;margin-bottom:var(--space-lg);font-size:var(--text-lg);line-height:1.45}.answer p+p{margin-top:var(--space-xs)}
ol.sources{list-style:none;margin:0;padding:0;max-width:92ch}
ol.sources li{display:grid;grid-template-columns:var(--space-xl) minmax(0,1fr);padding:var(--space-md) 0;border-top:1px solid var(--color-rule)}
ol.sources li:first-child{border-top:0}ol.sources li:target{background:var(--color-paper-2)}
ol.sources .n{color:var(--color-muted);font-family:var(--font-mono);font-size:var(--text-sm)}
ol.sources .where{margin-top:var(--space-3xs);color:var(--color-muted);font-size:var(--text-sm);overflow-wrap:anywhere}
ol.sources .exit{margin-left:var(--space-xs);font-size:var(--text-sm);white-space:nowrap}
ol.sources pre,ol.sources .excerpt{margin-top:var(--space-2xs);color:var(--color-muted);overflow-wrap:anywhere}
.review{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);gap:var(--space-lg);align-items:start}
@media (max-width:900px){.review{grid-template-columns:minmax(0,1fr)}}
.review section{margin:0}
@media (min-width:901px){.review>#steps{position:sticky;top:var(--space-md);max-height:calc(100dvh - var(--space-xl));overflow:auto}}
pre.term .ln{display:block}pre.term .add{background:var(--color-ok-soft)}pre.term .del{background:var(--color-bad-soft)}#detail>h2{display:inline-block;margin-right:var(--space-xs)}#detail>h2+.chip{vertical-align:.15em}
.said{margin-top:var(--space-md)}h1+p.sub{margin-bottom:0}.said>*{margin-bottom:var(--space-xs)}
ul.tree,ul.steps{list-style:none;margin:0;padding:0}ul.tree ul.tree{margin-left:var(--space-md)}
.goal{margin-top:var(--space-md);margin-bottom:var(--space-2xs);font-weight:600}ul.tree>li:first-child>.goal{margin-top:0}
ul.steps{margin-left:var(--space-2xs);border-left:1px solid var(--color-rule-2)}
.steps a{display:flex;flex-wrap:wrap;gap:0 var(--space-xs);align-items:baseline;padding:var(--space-2xs) var(--space-sm);color:var(--color-ink-2);text-decoration:none;overflow-wrap:anywhere}
.steps a>code{flex:1 1 60%;min-width:0}
.steps a.mistake{background:var(--color-bad-soft)}.steps a.fix{background:var(--color-ok-soft)}
.steps a.sel{color:var(--color-ink);outline:1px solid var(--color-edge);outline-offset:-1px}
.steps li:target a{color:var(--color-ink)}
.tag{font-size:var(--text-xs);white-space:nowrap}
dl.tags,dl.fields{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:var(--space-2xs) var(--space-md);margin:var(--space-xs) 0 var(--space-md)}
dl.tags dt,dl.fields dt{color:var(--color-muted)}dl.tags dd,dl.fields dd{margin:0;overflow-wrap:anywhere}
dl.fields dt{font-family:var(--font-mono);font-size:var(--text-sm)}
pre.term,pre.text,pre.preview,.doc pre{max-height:520px;margin:var(--space-sm) 0;padding:var(--space-sm) var(--space-md);border:1px solid var(--color-rule);border-radius:var(--radius-pill);background:var(--color-paper-3);color:var(--color-ink-2);overflow:auto}
pre.preview,.doc pre{white-space:pre}pre.preview.prose,.doc pre.plain{white-space:pre-wrap;overflow-wrap:anywhere}
form.fix-tags .grid{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:var(--space-xs) var(--space-md);align-items:center;margin-bottom:var(--space-md)}
form.fix-tags label{margin:0}
details.earlier dl.tags{margin-left:var(--space-md)}
.retag{max-width:76ch;margin-bottom:var(--space-lg);color:var(--color-muted)}
form.filter,form.pick{display:flex;flex-wrap:wrap;gap:var(--space-xs) var(--space-sm);align-items:center;margin-bottom:var(--space-md)}
form.filter input[type=text]{flex:1 1 220px}
table.records td:first-child{color:var(--color-muted);white-space:nowrap}
@media (min-width:721px){table.records td:nth-child(2){min-width:280px;overflow-wrap:anywhere}table.records td:nth-child(3),table.records td:nth-child(4){white-space:nowrap}}
p.pager{display:flex;gap:var(--space-md);align-items:baseline;margin-top:var(--space-sm);color:var(--color-muted)}
.doc{max-width:76ch}
.doc .part{margin-bottom:var(--space-md);padding:var(--space-2xs) var(--space-md);scroll-margin-top:var(--space-md)}
.doc .part:target{background:var(--color-paper-2);box-shadow:inset 2px 0 0 var(--color-accent-line)}
.doc h2{margin-bottom:var(--space-xs)}.doc h3{margin:var(--space-sm) 0 var(--space-2xs)}
.doc p,.doc ul{margin-bottom:var(--space-sm)}.doc ul{padding-left:var(--space-lg)}
ul.explained{list-style:none;margin:var(--space-xs) 0 0;padding:0}ul.explained li+li{margin-top:var(--space-sm)}ul.explained q{color:var(--color-muted)}
ul.plain,ol.plain{margin:0;padding-left:var(--space-lg);max-width:68ch}.plain li+li{margin-top:var(--space-xs)}ul.history{margin-top:var(--space-xs)}
"""

# What a result is, in the reader's words. One muted label, not a colour per kind.
KIND = {"terminal_event": "Command", "file_edit": "File edit", "document": "Document"}

BRAND = "AutoDocs"
# (key, address, label). The flow is the first three: a session comes in (Sessions adds a recording,
# Capture records one live), and Search reads every session and document. Settings holds the rest.
NAV = (("home", "/", "Sessions"), ("ask", "/ask", "Search"))
AUX = (("settings", "/privacy", "Settings"),)
# A screen that belongs to one of those: Records and the document page to Search, Generate to a session,
# Privacy, Appearance and System to Settings.
PARENT = {"explore": "ask", "generate": "home", "privacy": "settings", "appearance": "settings", "system": "settings"}


def page(title: str, active: str, body: str, refresh: int | None = None, refresh_to: str | None = None) -> str:
    """One page of the dashboard. ``refresh`` reloads it after that many seconds (the System screen
    while its checks run, Capture while it records): the CSP forbids scripts, and a meta refresh needs none.
    ``refresh_to`` is the address to load then. Give it whenever the page can be reached at an address with a
    #fragment (/system#checks, /#add): Chromium takes a refresh to such an address for a jump within the page
    and never reloads it (KAN-176)."""
    active = PARENT.get(active, active)

    def links(items) -> str:
        return "".join(
            f'<a href="{href}" class="{"on" if key == active else ""}"{" aria-current=page" if key == active else ""}>{label}</a>'
            for key, href, label in items)

    if not refresh:
        reload = ""
    elif refresh_to is None:
        reload = f"<meta http-equiv=refresh content={int(refresh)}>"
    else:
        reload = f'<meta http-equiv=refresh content="{int(refresh)}; url={escape(refresh_to, quote=True)}">'
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f'<meta name="description" content="AutoDocs: recorded terminal sessions on this machine, scrubbed, tagged and searchable.">'
            f"{reload}<title>{escape(title)} - {BRAND}</title><style>{CSS}</style></head><body>"
            '<a class=skip href="#main">Skip to content</a>'
            f'<header class=bar><div><a class=brand href="/" aria-label="{BRAND}, home">{BRAND}</a>'
            f"<nav class=main aria-label=Screens>{links(NAV)}</nav><nav class=aux aria-label=Settings>{links(AUX)}</nav>"
            f"{FLIP}</div></header><main id=main>{body}</main></body></html>")


# The sun/moon in the top bar: one click to the other theme. Both links are on every page and CSS shows the
# one that fits what is on screen (a set theme, else the system's), since no script may read it.
_MOON = '<svg viewBox="0 0 24 24" aria-hidden=true><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>'
_SUN = ('<svg viewBox="0 0 24 24" aria-hidden=true><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4'
        'M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>')
FLIP = (f'<a class="flip to-dark" href="/theme?set=dark" aria-label="Switch to the dark theme" title="Dark theme">{_MOON}</a>'
        f'<a class="flip to-light" href="/theme?set=light" aria-label="Switch to the light theme" title="Light theme">{_SUN}</a>')


def apply_theme(html: str, theme: str | None) -> str:
    """Stamp the chosen theme on a page drawn by ``page``: ``data-theme`` on <html> (the tokens follow it)
    and, on Settings > Appearance, ``aria-current`` on that choice. Anything but light or dark means the system's."""
    theme = theme if theme in THEMES else "system"
    if theme != "system":
        html = html.replace("<html lang=en>", f"<html lang=en data-theme={theme}>", 1)
    return html.replace(f" data-t={theme}>", f" data-t={theme} aria-current=true>", 1)


def crumbs(*parts: tuple[str, str | None]) -> str:
    """Where this page sits: (label, address) pairs, the last one the page itself (no address)."""
    bits = [f'<a href="{escape(href, quote=True)}">{escape(label)}</a>' if href else f"<span>{escape(label)}</span>"
            for label, href in parts]
    return f'<nav class=crumbs aria-label="You are here">{" / ".join(bits)}</nav>'


def session_tabs(file: str, active: str) -> str:
    """The screens that belong to one session, so its steps, graphs and documents are one step apart."""
    name = quote(file)
    tabs = (("review", f"/session/{name}", "Steps"), ("graphs", f"/session/{name}/graphs", "Graphs"),
            ("generate", f"/generate?session={name}", "Documents"))
    return "<nav class=tabs aria-label=Session>" + "".join(
        f'<a href="{escape(href, quote=True)}" class="{"on" if key == active else ""}">{label}</a>'
        for key, href, label in tabs) + "</nav>"


def settings_tabs(active: str) -> str:
    """Settings' three parts. Each keeps its own address, so a link or a bookmark to Privacy still works."""
    tabs = (("privacy", "/privacy", "Privacy"), ("appearance", "/appearance", "Appearance"), ("system", "/system", "System"))
    return "<nav class=tabs aria-label=Settings>" + "".join(
        f'<a href="{href}" class="{"on" if key == active else ""}"{" aria-current=page" if key == active else ""}>{label}</a>'
        for key, href, label in tabs) + "</nav>"


def render_appearance() -> str:
    """Settings > Appearance: the theme. Each choice is a link (the CSP allows no script); server.py marks the
    current one through ``apply_theme`` and remembers the choice in a cookie."""
    choices = "".join(f'<a href="/theme?set={t}" data-t={t}>{t.capitalize()}</a>' for t in THEMES)
    return page("Appearance", "appearance", "<h1>Settings</h1>" + settings_tabs("appearance")
                + f"<section><h2>Theme</h2><nav class=choice aria-label=Theme>{choices}</nav></section>")


def search_form(question: str = "", extra: str = "") -> str:
    """The one search box. Empty, the Search screen lists every record under it (explore.render_records), and
    ``extra`` holds that list's session picker and kept filters, so one Search button does both."""
    return (f'<form class=ask method=get action="/ask"><input name=q value="{escape(question, quote=True)}" maxlength=500 '
            f'placeholder="An error message, a command, or a question" aria-label="Search"{"" if question else " autofocus"}>'
            f"{extra}<button>Search</button></form>")


def plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {many or word + 's'}"


def inline_code(text) -> str:
    """Text a tagger wrote, escaped, with each `backticked` run shown as code and not as two stray marks."""
    import re

    return re.sub(r"`([^`]+)`", r"<code>\1</code>", escape(str(text)))


def short_path(path) -> str:
    """A folder or file as a page shows it: ``~/...`` when it is under the home folder, so no page prints
    the name of the person's account."""
    try:
        return "~/" + Path(path).resolve().relative_to(Path.home().resolve()).as_posix()
    except (ValueError, OSError, RuntimeError):
        return str(path)


# -- what one session file holds (KAN-111) ----------------------------------------


def current_annotations(events: list[dict]) -> list[dict]:
    """The tags in force: one per step, the latest written, with corrections applied. A session tagged
    twice (KAN-154) keeps both sets in its file; every reader takes the later one, as
    ``artifacts.postmortem.core.build_steps`` does."""
    try:
        events = apply_corrections(events)
    except Exception:  # a damaged correction must not take a page down
        pass
    latest: dict[str, dict] = {}
    for e in events:
        if e.get("type") == "annotation" and isinstance(e.get("target"), str):
            latest[e["target"]] = e
    return list(latest.values())


def session_summary(path: Path) -> dict:
    try:
        h, evs = read_session(path)
    except (OSError, ValueError) as e:
        return {"file": path.name, "broken": type(e).__name__}
    cmds = [e for e in evs if e.get("type") == "command"]
    # any field can be the wrong type in a damaged file: only real, finite numbers count
    end = max((v for e in cmds for v in (e.get("t_end"), e.get("t")) if finite(v)), default=0)
    from artifacts.postmortem import postmortems

    try:
        incidents = postmortems(h, evs)
    except Exception:  # a malformed session shouldn't take the whole page down
        incidents = []
    redaction = h.get("redaction") if isinstance(h.get("redaction"), dict) else {}
    counts = redaction.get("replaced") if isinstance(redaction.get("replaced"), dict) else {}
    provenance = h.get("provenance") if isinstance(h.get("provenance"), dict) else {}
    version = redaction.get("version")
    current = current_annotations(evs)
    return {
        "file": path.name, "id": h.get("id", path.stem), "started": h.get("started"), "origin": h.get("origin"),
        "commands": len(cmds), "edits": sum(e.get("type") == "file_edit" for e in evs),
        "annotations": len(current), "mistakes": sum(a.get("mistake") not in (None, "none") for a in current),
        "reviewed": sum(bool(a.get("reviewed")) for a in current),
        "taggers": sorted({a["model"] for a in current if isinstance(a.get("model"), str)}),
        "all_taggers": sorted({e["model"] for e in evs if e.get("type") == "annotation" and isinstance(e.get("model"), str)}),
        "corrections": sum(e.get("type") == "correction" for e in evs),
        "duration": end, "redaction": version if isinstance(version, str) and version else None,
        "replaced": sum(v for v in counts.values() if isinstance(v, int) and not isinstance(v, bool)),
        "consent": provenance.get("consent"), "license": provenance.get("license"), "source": provenance.get("source"),
        "replaced_by_kind": {k: v for k, v in counts.items() if isinstance(k, str) and isinstance(v, int)
                             and not isinstance(v, bool) and v > 0},
        "explanations": sum(e.get("type") == "explanation" for e in evs),
        "incidents": len(incidents), "unresolved": sum(r["status"] == "unresolved" for r in incidents),
        "valid": not validate_session(h, evs), "skipped": h.get("_skipped_lines", 0),
    }


def _date(iso) -> str:
    """A session date for HTML: formatted, or "no date". Never the raw header text (it could be markup)."""
    if not isinstance(iso, str) or not iso:
        return "no date"
    try:
        return escape(dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M"))
    except ValueError:
        return "invalid date"


def _dur(sec: float) -> str:
    sec = int(sec or 0)
    return f"{sec // 3600}h {sec % 3600 // 60}m" if sec >= 3600 else f"{sec // 60}m {sec % 60}s"


# -- the session trail (KAN-154) ---------------------------------------------------

DOCUMENTS = {"postmortem": "Post-mortem", "script": "Script", "dockerfile": "Dockerfile"}

# What the scrubber replaced, in the reader's words (``capture.scrubbing``'s placeholder kinds). A kind
# not listed here is shown as its own name, lower case.
SCRUBBED_KIND = {"HOST": ("host name", "host names"), "USER": ("user name", "user names"),
                 "PASSWORD": ("password", "passwords"), "TOKEN": ("token", "tokens"), "IP": ("IP address", "IP addresses"),
                 "SECRET": ("secret", "secrets"), "PRIVATE_KEY": ("private key", "private keys"),
                 "NAME": ("listed name", "listed names")}
ORIGIN = {"live": "Captured live", "import": "Imported from a .cast file", "mock": "Synthetic sample"}


def _kinds(counts: dict) -> str:
    """``{"HOST": 1, "USER": 2}`` as "1 host name, 2 user names", largest first."""
    out = []
    for kind, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        one, many = SCRUBBED_KIND.get(kind, (kind.lower().replace("_", " "), kind.lower().replace("_", " ") + "s"))
        out.append(f"<span class=nw>{escape(plural(n, one, many))}</span>")
    return ", ".join(out)


def provenance_line(s: dict) -> str:
    """How the session was recorded and where it came from, as stored in its header."""
    bits = [f"{escape(str(label))} {escape(str(s[key]))}" for key, label in
            (("source", "source"), ("consent", "consent"), ("license", "license")) if s.get(key)]
    how = ORIGIN.get(s.get("origin"), "Recorded")
    return f"<p class=sub>{how}" + (": " + ", ".join(bits) if bits else "") + ".</p>"


def document_kinds(s: dict) -> list[str]:
    """The documents a reviewed session can produce: a post-mortem only when it has an incident."""
    return (["postmortem"] if s.get("incidents") else []) + ["script", "dockerfile"]


def _station(name: str, value: str, sub: str = "", cls: str = "") -> str:
    return (f'<li{f" class={cls}" if cls else ""}><span class=st>{name}</span>{value}'
            + (f"<div class=sub>{sub}</div>" if sub else "") + "</li>")


def _reading(n: int, unit: str) -> str:
    return f"<span class=val>{int(n)} <small>{unit}</small></span>"


def session_trail(s: dict, file: str, tag_buttons: str = "") -> str:
    """What has happened to one recording, as five stations in order: recorded, scrubbed, tagged,
    reviewed, documents. The first one still to do carries the action for it. ``s`` is
    ``session_summary``; ``tag_buttons`` are the forms that tag an untagged session (they need the
    page's token, so the caller builds them)."""
    link = escape(f"/session/{quote(file)}", quote=True)
    scrubbed, tagged, reviewed = s.get("redaction") is not None, s.get("annotations", 0) > 0, s.get("corrections", 0) > 0
    words = lambda n, one, many=None: plural(n, one, many).split(" ", 1)[1]  # noqa: E731
    edits = f", {plural(s['edits'], 'file edit')}" if s.get("edits") else ""
    out = [_station("Recorded", _reading(s.get("commands", 0), words(s.get("commands", 0), "command")),
                    f"<span class=nw>{_date(s.get('started'))}</span><br>{_dur(s.get('duration', 0))}{edits}")]
    if not scrubbed:
        out.append(_station("Scrubbed", "<span class='val none bad'>not scrubbed</span>", "Nothing else runs on it.", "now"))
        later = "<span class='val none'>needs scrubbing</span>"
        return ('<ol class=trail aria-label="What has happened to this recording">' + "".join(out)
                + _station("Tagged", later) + _station("Reviewed", later) + _station("Documents", later) + "</ol>")
    kinds = _kinds(s.get("replaced_by_kind") or {})
    out.append(_station("Scrubbed", _reading(s.get("replaced", 0), words(s.get("replaced", 0), "value") + " replaced"),
                        (f"{kinds}<br>" if kinds else "") + f"by <span class='m tool nw'>{escape(str(s['redaction']))}</span>"))
    if tagged:
        by = ", ".join(f"<span class='m tool nw'>{escape(t)}</span>" for t in s.get("taggers", [])) or "an unnamed tagger"
        mistakes = (f"<span class=bad>{plural(s['mistakes'], 'mistake')}</span>" if s.get("mistakes")
                    else "no mistakes")
        out.append(_station("Tagged", _reading(s["annotations"], words(s["annotations"], "step")), f"{mistakes}<br>by {by}"))
    else:
        out.append(_station("Tagged", "<span class='val none'>not yet</span>", tag_buttons or "Tag its steps to go on.", "now"))
    if not tagged:
        out.append(_station("Reviewed", "<span class='val none'>after tagging</span>"))
    elif reviewed:
        explained = (f", <span class=person>{plural(s['explanations'], 'explanation')}</span>"
                     if s.get("explanations") else "")
        out.append(_station("Reviewed", _reading(s.get("reviewed", 0), f"of {plural(s['annotations'], 'step')}"),
                            f"<span class=person>{plural(s['corrections'], 'correction')}</span>{explained} by a person"))
    else:
        out.append(_station("Reviewed", "<span class='val none'>not yet</span>",
                            f'<a href="{link}#steps">Review the tags</a>', "now"))
    if reviewed:
        kinds = document_kinds(s)
        links = ", ".join(f'<a href="/generate?session={quote(file)}&amp;kind={k}">{DOCUMENTS[k]}</a>' for k in kinds)
        out.append(_station("Documents", _reading(len(kinds), "ready"), links))
    else:
        out.append(_station("Documents", "<span class='val none'>after review</span>"))
    return '<ol class=trail aria-label="What has happened to this recording">' + "".join(out) + "</ol>"


def session_head(path: Path, file: str, active: str, tag_buttons: str = "", notes: str = "") -> str:
    """The top of every screen of one session: where it is, its name, what was just done to it
    (``notes``), its trail, its tabs."""
    s = session_summary(path)
    sid = str(s.get("id", file))
    trail = "" if "broken" in s else session_trail(s, file, tag_buttons)
    where = "" if "broken" in s else provenance_line(s)
    return (f"{crumbs(('Sessions', '/'), (sid, None))}<h1>{escape(sid)}</h1>{where}"
            + (f"<div class=said>{notes}</div>" if notes else "") + f"{trail}{session_tabs(file, active)}")


def render_home(directory: Path, sort: str = "date") -> str:
    """The list on the Sessions page for a folder, without the Add a recording form: what other folders'
    tests read to see how the dashboard lists a session. The server renders the whole page through
    ``pipeline.render_sessions``."""
    from .pipeline import render_sessions

    return render_sessions(Path(directory), new_session=False)


def _text(value) -> str:
    """Any recorded value as HTML text: whatever its type, it is escaped."""
    return escape(value if isinstance(value, str) else str(value))


def _secs(t) -> str:
    return f"{t:.1f}s" if finite(t) else ""


def render_session(path: Path) -> str:
    """Minimal read-only view: the full Session review screen is KAN-112."""
    try:
        h, evs = read_session(path)
    except (OSError, ValueError) as e:
        return page("Unreadable session", "home", f"{crumbs(('Sessions', '/'), (path.name, None))}<h1>{escape(path.name)}</h1>"
                    f"<p class=bad>This file can't be read as a session: {escape(str(e))}</p>")
    from artifacts.postmortem import postmortems, render_markdown

    rows = []
    for e in evs:
        if e.get("type") == "command":
            code = e.get("exit_code")
            cls = "bad" if code not in (0, None, 130) else "muted"
            out = f"<pre>{escape(str(e.get('output'))[:600])}</pre>" if e.get("output") else ""
            # a damaged file can hold any type in any field: every value goes through _text
            rows.append(f"<tr id=\"{escape(str(e.get('id', '')), quote=True)}\"><td class=num>{_secs(e.get('t'))}</td><td><code>{_text(e.get('command'))}</code>{out}</td>"
                        f"<td class={cls}>{'' if code is None else _text(code)}</td></tr>")
        elif e.get("type") == "file_edit":
            rows.append(f"<tr id=\"{escape(str(e.get('id', '')), quote=True)}\"><td class=num>{_secs(e.get('t'))}</td><td>{_text(e.get('change'))} <code>{_text(e.get('path'))}</code>"
                        f"<pre>{escape(str(e.get('diff') or '(binary or too large)')[:1500])}</pre></td><td></td></tr>")
    pms = "".join(f"<section><pre>{escape(render_markdown(r))}</pre></section>" for r in postmortems(h, evs))
    body = (f"{crumbs(('Sessions', '/'), (str(h.get('id', path.name)), None))}<h1>{_text(h.get('id', path.name))}</h1>"
            f"<p class=sub>{_date(h.get('started'))}</p>"
            + (f"<h2 class=part>Incidents</h2>{pms}" if pms else "")
            + "<div class=wrap><table><tr><th>Time</th><th>Event</th><th>Exit</th></tr>" + "".join(rows) + "</table></div>")
    return page(str(h.get("id", "Session")), "home", body)


# -- Search: ask (KAN-114) ----------------------------------------------------------


def _cited(text: str, numbers) -> str:
    """The answer, escaped, with each [n] that names a listed source linked to it. ``numbers`` are the
    listed sources' own numbers: a model that cites only source 2 leaves a list that starts at 2."""
    import re

    def link(m):
        n = int(m.group(1))
        return f'<a href="#s{n}">[{n}]</a>' if n in numbers else m.group(0)

    marker = re.compile(r"\[(\d+)\]")  # outside the f-string: Python 3.11 allows no backslash inside one
    return "".join(f"<p>{marker.sub(link, p)}</p>" for p in escape(text).split("\n") if p.strip())


def render_ask(reply=None, problem: str | None = None, has_docs: bool = False) -> str:
    """reply is web.dashboard.ask.Reply, or None before a question is asked."""
    question = reply.question if reply else ""
    body = "<h1>Search</h1>" + search_form(question)
    if question:
        body += '<p class=pager><a href="/ask">Clear the search and list everything</a></p>'
    if problem:
        body += f'<p class=bad>{escape(problem)}</p>'
    elif reply and question:
        if reply.text:
            body += f"<div class=answer>{_cited(reply.text, {s.number for s in reply.sources})}</div>"
        elif reply.sources and reply.model_tried:
            body += "<p class=lead>The local model did not answer, so these are the closest matches.</p>"
        if not reply.sources:
            body += "<p class=muted>Nothing matched. Try the exact error text or the name of a command.</p>"
        items = []
        for s in reply.sources:
            title = f"<code>{escape(s.title)}</code>" if s.kind != "document" else escape(s.title)
            title = f'<a href="{escape(s.href, quote=True)}">{title}</a>' if s.href else title
            changed = f", last changed in {escape(s.last_changed)}" if s.last_changed else ""
            failed = f'<span class="exit bad">exit {s.exit_code}</span>' if s.exit_code not in (0, None) else ""
            # a rule tagger's summary can be nothing but the command again: the title already says it
            repeats = s.summary and s.summary.strip() in (f"Ran `{s.title}`.", f"`{s.title}`")
            summary = f"<div>{inline_code(s.summary)}</div>" if s.summary and not repeats else ""
            place, _, when = s.where.partition(", ")
            where = escape(place) + (f", <span class=nw>{escape(when)}</span>" if when else "")
            # Terminal output and diffs keep their fixed-width type; a document is prose.
            tag = ("p class=excerpt", "p") if s.kind == "document" else ("pre", "pre")
            excerpt = f"<{tag[0]}>{escape(s.excerpt)}</{tag[1]}>" if s.excerpt else ""
            items.append(f'<li id="s{s.number}"><span class=n>{s.number}</span><div>{title}{failed}{summary}'
                         f'<div class=where>{KIND.get(s.kind, "Result")} from {where}{changed}</div>'
                         f"{excerpt}</div></li>")
        if items:
            body += f"<ol class=sources>{''.join(items)}</ol>"
    return page("Search", "ask", body)


# -- Privacy settings (KAN-115) ------------------------------------------------------

SCRUB_RULES = [
    ("Typed passwords", "anything typed after a password, passphrase, PIN or token prompt"),
    ("Tokens and API keys", "GitHub, GitLab, AWS, Slack, Google, Stripe, OpenAI-style, npm, Hugging Face, JWTs, Bearer headers"),
    ("Secrets in assignments", "values of password=, token:, --api-key and similar"),
    ("Private keys", "the body of any PEM private key"),
    ("Connection strings", "user, password and host in scheme://user:pass@host"),
    ("High-randomness strings", "20+ mixed-case alphanumeric strings that look random"),
    ("IP addresses and hostnames", "except localhost, 0.0.0.0, netmasks and public infrastructure domains"),
    ("Usernames", "in prompts, e-mail addresses and home directories"),
    ("Your extra terms", "the names listed below, wherever they appear"),
]


def _cloud_section(policy: dict | None, problem: str | None) -> str:
    head = "<section><h2>What may leave this machine</h2>"
    if policy is None:
        return (head + "<p>The model router isn’t running, so nothing goes to a cloud model. "
                '<a href="/system#services">Start it from System</a>.</p></section>')
    allowed = bool(policy.get("cloud_allowed"))
    tasks = str(policy.get("cloud_tasks") or "*")
    configured = bool(policy.get("cloud_configured"))
    state = ("Cloud models <b>allowed</b> for tasks <code>" + escape(tasks) + "</code>" if allowed
             else "Cloud models <b>not allowed</b>: everything runs locally")
    return (head + "<div class=stackgap>"
            f"<p>Now: {state}. Local model: <code>{escape(str(policy.get('local_model') or '?'))}</code>"
            + (f", cloud model: <code>{escape(str(policy.get('cloud_model')))}</code>" if configured else ", no cloud model configured")
            + ".</p>"
            "<input type=hidden name=cloud_form value=1>"
            f"<label class=check><input type=checkbox name=cloud_allowed value=1{' checked' if allowed else ''}> "
            "Allow scrubbed events to be sent to a cloud model</label>"
            "<label>Only for these tasks (comma-separated, <code>*</code> = all)"
            f"<div><input name=cloud_tasks value=\"{escape(tasks)}\" autocomplete=off spellcheck=false></div></label>"
            "</div></section>")


def render_privacy(settings: dict, settings_path: Path, saved: bool = False, *, csrf: str = "",
                   policy: dict | None = None, problem: str | None = None) -> str:
    rules = "".join(f"<tr><td>{escape(a)}</td><td class=muted>{escape(b)}</td></tr>" for a, b in SCRUB_RULES)
    body = (
        ("<div class=note>Saved.</div>" if saved else "")
        + "<h1>Settings</h1>" + settings_tabs("privacy")
        + (f"<div class=note>Model router: {escape(problem)}</div>" if saved and problem else "")
        + "<form method=post action=/privacy>"
        + f"<input type=hidden name=csrf value=\"{escape(csrf)}\">"
        + "<section><h2>Scrubbing</h2>"
        + f"<div class=wrap><table>{rules}</table></div>"
        + "<h2 class=gap>Extra terms to always scrub</h2>"
        + f"<textarea name=extra_terms autocomplete=off spellcheck=false placeholder=\"Customer or project names, one per line\" aria-label=\"Extra terms, one per line\">{escape(chr(10).join(settings['extra_terms']))}</textarea>"
        + "</section>"
        + _cloud_section(policy, problem)
        + "<button type=submit>Save</button></form>"
    )
    return page("Privacy", "privacy", body)


def settings_from_form(form: dict[str, list[str]]) -> dict:
    terms = [t for line in form.get("extra_terms", [""]) for t in line.splitlines()]
    return {"extra_terms": terms}


def cloud_from_form(form: dict[str, list[str]]) -> tuple[bool, str] | None:
    """(cloud_allowed, cloud_tasks) when the form had the router section, else None."""
    if not form.get("cloud_form"):
        return None
    return bool(form.get("cloud_allowed")), (form.get("cloud_tasks") or ["*"])[0]
