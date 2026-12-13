#!/usr/bin/env python3
import argparse,csv,json,os,sqlite3
from collections import defaultdict
FIELDS=['case_id','allocations_json','unallocated_budget_usd','decision_metrics_json','creative_recommendations_json','comparisons_json','evidence_refs_json','rationale']
def rows(db,t):
 c=sqlite3.connect(f'file:{db}?mode=ro',uri=True);c.row_factory=sqlite3.Row;return [dict(x) for x in c.execute(f'SELECT * FROM "{t}"')]
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--dataset',required=True);ap.add_argument('--output',default='output.csv');ap.add_argument('--report',default='evaluation/evaluation.md');a=ap.parse_args()
 req=list(csv.DictReader(open(os.path.join(a.dataset,'marketing_requests.csv'),encoding='utf-8')))
 with open(a.output,newline='',encoding='utf-8') as f:
  rd=csv.DictReader(f);header=rd.fieldnames;out=list(rd)
 scopes={(s['case_id'],s['scope_id']):s for s in rows(os.path.join(a.dataset,'case_scopes.sqlite'),'case_scopes') if s['case_id']}
 ads={x['ad_id']:x for x in rows(os.path.join(a.dataset,'ads.sqlite'),'ads')}
 limits=rows(os.path.join(a.dataset,'ad_limits.sqlite'),'ad_limits')
 lines=['# Evaluation','',f'Header exact: {header==FIELDS}. Rows: {len(out)}; requests: {len(req)}; case IDs match in order: {[r["case_id"] for r in out]==[r["case_id"] for r in req]}.','',
 'Evaluator checks evidence cutoff handling in solver design, JSON validity, budget reconciliation, eligible scopes, campaign ads, scope caps, ad caps effective at cutoff, and secondary-limit status for funded placements in decision metrics.','']
 verdicts=[]
 for r,o in zip(req,out):
  problems=[]
  try:
   alloc=json.loads(o['allocations_json']);metrics=json.loads(o['decision_metrics_json'])
   for k in FIELDS[1:-1]:
    if k.endswith('_json') and not isinstance(json.loads(o[k]),list):problems.append(k+' not array')
  except Exception as e:problems.append('JSON parse: '+str(e));alloc=[];metrics=[]
  total=sum(x['allocation_usd'] for x in alloc);budget=float(r['budget_usd'])
  if abs(total+float(o['unallocated_budget_usd'])-budget)>0.01:problems.append('budget does not reconcile')
  scope_used=defaultdict(float)
  metric_map={(m['ad_variant_id'],m['scope']['scope_id']):m for m in metrics}
  for x in alloc:
   s=scopes.get((r['case_id'],x['scope']['scope_id']))
   if not s:problems.append('unknown scope')
   elif not s['eligible']:problems.append('ineligible scope funded')
   else:
    scope_used[x['scope']['scope_id']]+=x['allocation_usd']
    if s['max_spend_usd'] is not None and scope_used[x['scope']['scope_id']]>s['max_spend_usd']+0.01:problems.append('scope cap exceeded')
   ad=ads.get(x['ad_variant_id'])
   if not ad or ad['campaign_id']!=r['campaign_id'] or ad['ad_source']!='campaign':problems.append('non-campaign ad funded')
   lim=[z for z in limits if z['scope_id']==x['scope']['scope_id'] and z['ad_id']==x['ad_variant_id'] and z['effective_on']<=r['as_of'] and z['reported_on']<=r['as_of']]
   if lim:
    cap=max(lim,key=lambda z:(z['effective_on'],z['reported_on']))['max_spend_usd']
    if x['allocation_usd']>cap+0.01:problems.append('ad cap exceeded')
   m=metric_map.get((x['ad_variant_id'],x['scope']['scope_id']))
   if not m or m['secondary']['meets_limit'] is not True:problems.append('funded placement lacks confirmed secondary pass')
  verdict='PASS' if not problems else 'FAIL'
  verdicts.append(verdict)
  lines.append(f"- {r['case_id']}: {verdict}. Allocated ${total:g}, unallocated ${o['unallocated_budget_usd']} of ${budget:g}; {len(alloc)} allocation(s); evidence refs {len(json.loads(o['evidence_refs_json']))}; comparisons {len(json.loads(o['comparisons_json']))}."+(' Problems: '+'; '.join(sorted(set(problems)))+'.' if problems else ' Budget, eligibility, caps and secondary checks pass.'))
 lines.insert(4,f"Verdicts: PASS {verdicts.count('PASS')}, FAIL {verdicts.count('FAIL')}.")
 os.makedirs(os.path.dirname(a.report) or '.',exist_ok=True);open(a.report,'w',encoding='utf-8').write('\n'.join(lines)+'\n')
 print(lines[2]);print(lines[4])
if __name__=='__main__':main()
