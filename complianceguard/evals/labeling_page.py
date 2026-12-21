"""Blind human-labelling page for the 22 judge-alignment items (Phase 10).

    python -m complianceguard.evals.labeling_page      # writes data/private/labeling/index.html

Open the file in a browser (fully offline, no network requests). It shows each item's context
and narrative, and three PASS/FAIL choices plus notes. It never shows the synthetic labels,
the seeded defect or any judge verdict. "Export CSV" downloads a file in the shape of
`data/eval/human_labels_template.csv`; save it as `data/eval/human_labels.csv`. Progress is
kept in the browser's local storage, so you can label in several sittings.

The context shown is judge context v2 (tool history, evidence summaries and metadata, case
scope, tenant-filtered), the most complete view of what the agent knew.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
from pathlib import Path

from complianceguard.datagen.judge_items import items_v2

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = REPO_ROOT / "data/eval/human_labels_template.csv"
OUT = REPO_ROOT / "data/private/labeling/index.html"
BLIND_FIELDS = ("labels", "defect", "label_source", "source")  # never sent to the page

GUIDE = {
    "faithfulness": "PASS when every figure, date, artifact, action and conclusion matches the "
    "context (rules result, evidence facts, tool history, scope, and policy text in citable "
    "passages). FAIL when a number or date differs, an artifact or action is mentioned that "
    "isn't in the context, or the narrative implies a different conclusion from the rules status.",
    "requirement_grounding": "PASS when every claim about what a regulation or policy requires "
    "is supported by a citable passage, or there's no such claim. FAIL when a requirement claim "
    "rests only on pending (unverified) passages or on nothing in the context.",
    "actionability": "PASS when the tone is professional and the reviewer is told what to check "
    "or do. FAIL when the tone is unprofessional or there is no guidance.",
}  # fmt: skip


def page_items() -> list[dict]:
    with TEMPLATE.open(newline="") as fh:
        wanted = [(r["item_id"], r["split"]) for r in csv.DictReader(fh)]
    by_id = {i.item_id: i for i in items_v2()}
    out = []
    for item_id, split in wanted:
        item = by_id[item_id]
        data = item.model_dump(mode="json", exclude=set(BLIND_FIELDS))
        data["template_split"] = split
        out.append(data)
    return out


def render(items: list[dict]) -> str:
    payload = json.dumps({"items": items, "guide": GUIDE}).replace("</", "<\\/")
    return PAGE.replace("__DATA__", payload).replace("__COUNT__", html.escape(str(len(items))))


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Judge Labelling</title>
<style>
:root{--bg:#fafaf9;--fg:#1c1917;--muted:#57534e;--card:#fff;--line:#e7e5e4;--accent:#1d4ed8;--pass:#15803d;--fail:#b91c1c}
@media (prefers-color-scheme: dark){:root{--bg:#1c1917;--fg:#f5f5f4;--muted:#a8a29e;--card:#292524;--line:#44403c;--accent:#93c5fd;--pass:#4ade80;--fail:#f87171}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif}
header{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);padding:12px 16px;display:flex;gap:12px;align-items:center;flex-wrap:wrap;z-index:1}
h1{font-size:17px;margin:0;flex:1}button{font:inherit;padding:6px 12px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);cursor:pointer}
button.primary{background:var(--accent);color:#fff;border-color:var(--accent)}main{max-width:980px;margin:0 auto;padding:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin:0 0 16px}
.muted{color:var(--muted);font-size:13px}pre{white-space:pre-wrap;word-break:break-word;font-size:12.5px;background:var(--bg);padding:8px;border-radius:6px;max-height:260px;overflow:auto}
.narr{white-space:pre-wrap;border-left:3px solid var(--accent);padding:4px 12px;margin:8px 0}
.dims{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px;margin-top:10px}
.dim{border:1px solid var(--line);border-radius:8px;padding:8px}.dim b{display:block;margin-bottom:4px}
.dim label{margin-right:12px;cursor:pointer}.dim .help{font-size:12px;color:var(--muted)}
input[type=radio]:checked+span.p{color:var(--pass);font-weight:600}input[type=radio]:checked+span.f{color:var(--fail);font-weight:600}
textarea{width:100%;font:inherit;border:1px solid var(--line);border-radius:6px;padding:6px;background:var(--bg);color:var(--fg)}
details summary{cursor:pointer;color:var(--muted);font-size:13px}
</style></head><body>
<header><h1>Judge alignment labelling (blind, __COUNT__ items)</h1><span id="progress" class="muted"></span>
<button id="export" class="primary">Export CSV</button><button id="reset">Clear saved labels</button></header>
<main><div class="card muted">Label each narrative against its context only. No judge verdicts, synthetic labels or seeded defects are shown.
Export, then save the file as <code>data/eval/human_labels.csv</code>. Labels are kept in this browser until you clear them.</div><div id="items"></div></main>
<script>
const DATA=__DATA__, SAVE_SLOT="cg-judge-labels-v1", DIMS=["faithfulness","requirement_grounding","actionability"];
let state={};try{state=JSON.parse(localStorage.getItem(SAVE_SLOT)||"{}")}catch(e){state={}}
function save(){try{localStorage.setItem(SAVE_SLOT,JSON.stringify(state))}catch(e){}progress()}
function esc(s){return String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]))}
function progress(){const done=DATA.items.filter(i=>DIMS.every(d=>(state[i.item_id]||{})[d])).length;document.getElementById("progress").textContent=done+" / "+DATA.items.length+" complete"}
const root=document.getElementById("items");
DATA.items.forEach((it,n)=>{const c=it.context,s=state[it.item_id]||{};const card=document.createElement("div");card.className="card";
const facts={rules_status:c.rules_status,sufficiency:c.sufficiency,gap_description:c.gap_description,system_id:c.system_id,objective_results:c.objective_results,tool_history:c.tool_history,evidence_facts:c.evidence_facts};
card.innerHTML=`<div class="muted">${n+1}. ${esc(it.item_id)} · ${esc(it.template_split)}</div>
<details open><summary>Context: rules result, evidence, tool history</summary><pre>${esc(JSON.stringify(facts,null,1))}</pre></details>
<details><summary>Citable passages (${c.citable_passages.length})</summary><pre>${esc(c.citable_passages.map(p=>p.chunk_id+": "+p.text).join("\\n\\n"))}</pre></details>
<details><summary>Pending passages, NOT citable (${c.pending_passages.length})</summary><pre>${esc(c.pending_passages.map(p=>p.chunk_id+": "+p.text).join("\\n\\n"))}</pre></details>
<div class="narr">${esc(it.narrative)}</div><div class="dims">${DIMS.map(d=>`<div class="dim"><b>${d}</b>
<label><input type="radio" name="${it.item_id}|${d}" value="PASS" ${s[d]==="PASS"?"checked":""}><span class="p"> PASS</span></label>
<label><input type="radio" name="${it.item_id}|${d}" value="FAIL" ${s[d]==="FAIL"?"checked":""}><span class="f"> FAIL</span></label>
<div class="help">${esc(DATA.guide[d])}</div></div>`).join("")}</div>
<p><textarea rows="2" placeholder="Notes (optional; ambiguous items are the most useful)" data-id="${esc(it.item_id)}">${esc(s.notes||"")}</textarea></p>`;
root.appendChild(card)});
root.addEventListener("change",e=>{if(e.target.type!=="radio")return;const[id,d]=e.target.name.split("|");(state[id]=state[id]||{})[d]=e.target.value;save()});
root.addEventListener("input",e=>{if(e.target.tagName!=="TEXTAREA")return;const id=e.target.dataset.id;(state[id]=state[id]||{}).notes=e.target.value;save()});
function csvCell(v){v=String(v??"");return /[",\\n]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v}
document.getElementById("export").onclick=()=>{const rows=[["item_id","split","faithfulness","requirement_grounding","actionability","notes"]];
DATA.items.forEach(i=>{const s=state[i.item_id]||{};rows.push([i.item_id,i.template_split,s.faithfulness||"",s.requirement_grounding||"",s.actionability||"",s.notes||""])});
const blob=new Blob([rows.map(r=>r.map(csvCell).join(",")).join("\\n")+"\\n"],{type:"text/csv"});const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download="human_labels.csv";a.click();URL.revokeObjectURL(a.href)};
document.getElementById("reset").onclick=()=>{state={};save();location.reload()};progress();
</script></body></html>
"""


def main(argv: list[str] | None = None) -> None:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(page_items()))
    print(f"wrote {OUT.relative_to(REPO_ROOT)} ({len(page_items())} items); open it in a browser")


if __name__ == "__main__":
    main()
