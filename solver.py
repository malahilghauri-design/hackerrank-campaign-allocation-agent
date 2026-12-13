#!/usr/bin/env python3
"""Deterministic campaign allocation agent. No model calls."""
import argparse,csv,json,math,os,re,sqlite3
from collections import defaultdict

def rows(db,table):
    con=sqlite3.connect(f"file:{db}?mode=ro",uri=True);con.row_factory=sqlite3.Row
    out=[dict(r) for r in con.execute(f'SELECT * FROM "{table}"')];con.close();return out

def load(base):
    d={}
    d['requests']=list(csv.DictReader(open(os.path.join(base,'marketing_requests.csv'),newline='',encoding='utf-8')))
    d['scopes']=rows(os.path.join(base,'case_scopes.sqlite'),'case_scopes')
    d['ads']={r['ad_id']:r for r in rows(os.path.join(base,'ads.sqlite'),'ads')}
    d['deliveries']=rows(os.path.join(base,'delivery_report.sqlite'),'delivery_report')
    d['outcomes']=rows(os.path.join(base,'outcome_reports.sqlite'),'outcome_reports')
    d['secondary']=rows(os.path.join(base,'secondary_reports.sqlite'),'secondary_reports')
    d['limits']=rows(os.path.join(base,'ad_limits.sqlite'),'ad_limits')
    d['ab']=rows(os.path.join(base,'ab_tests.sqlite'),'ab_tests')
    d['segments']=rows(os.path.join(base,'video_segment_metrics.sqlite'),'video_segment_metrics')
    return d

def latest(items,as_of):
    ok=[x for x in items if x.get('reported_on') and x['reported_on']<=as_of]
    return max(ok,key=lambda x:(x['reported_on'],x.get('report_id',''))) if ok else None

def money(x):
    x=round(float(x),2)
    return int(x) if x.is_integer() else x

def solve(base):
    d=load(base)
    scopes_by_case=defaultdict(list); scope_by_id={}
    for s in d['scopes']:
        scope_by_id[s['scope_id']]=s
        if s['case_id']: scopes_by_case[s['case_id']].append(s)
    del_by_scope=defaultdict(list); del_by_id={}
    for x in d['deliveries']:
        del_by_scope[x['scope_id']].append(x);del_by_id[x['delivery_id']]=x
    out_by_del=defaultdict(list); sec_by_del=defaultdict(list); lim_by_key=defaultdict(list); seg_by_del=defaultdict(list)
    for x in d['outcomes']: out_by_del[x['delivery_id']].append(x)
    for x in d['secondary']: sec_by_del[x['delivery_id']].append(x)
    for x in d['limits']: lim_by_key[(x['scope_id'],x['ad_id'])].append(x)
    for x in d['segments']: seg_by_del[x['delivery_id']].append(x)
    ab_by_delivery=defaultdict(list)
    for x in d['ab']: ab_by_delivery[x['delivery_id']].append(x)
    results=[]; traces=[]
    for req in d['requests']:
        as_of=req['as_of']; budget=float(req['budget_usd'] or 0)
        # signed contribution terms, e.g. $22 per qualifying unit for ad_09
        contrib={}
        for amt,ad in re.findall(r'\$([0-9]+(?:\.[0-9]+)?)(?:\s+per[^.]{0,80}?)?\s+for\s+(ad_\d+)',req['question'],re.I):
            contrib[ad]=float(amt)
        for ad,amt in re.findall(r'(ad_\d+)[^.]{0,60}?\$([0-9]+(?:\.[0-9]+)?)\s+per',req['question'],re.I):
            contrib.setdefault(ad,float(amt))
        default_value=float(req['outcome_value_usd']) if req['outcome_value_usd'] else None
        incentive=float(req['incentive_cost_usd']) if req['incentive_cost_usd'] else 0.0
        cands=[]
        for scope in scopes_by_case.get(req['case_id'],[]):
            for dl in del_by_scope.get(scope['scope_id'],[]):
                ad=d['ads'].get(dl['ad_id'],{})
                if ad.get('campaign_id')!=req['campaign_id'] or ad.get('ad_source')!='campaign': continue
                outcome=latest([x for x in out_by_del[dl['delivery_id']] if x['event']==req['success_event']],as_of)
                secondary=latest([x for x in sec_by_del[dl['delivery_id']] if x['metric']==req['secondary_metric']],as_of)
                limits=[x for x in lim_by_key.get((scope['scope_id'],dl['ad_id']),[]) if x['effective_on']<=as_of and x['reported_on']<=as_of]
                limit=max(limits,key=lambda x:(x['effective_on'],x['reported_on'],x['limit_id'])) if limits else None
                count=outcome['count'] if outcome else None
                outcome_status='unavailable'
                if outcome:
                    outcome_status='pending' if count is None or (outcome.get('settles_on') and outcome['settles_on']>as_of) else 'confirmed'
                sec_value=None; sec_status='unavailable'; meets=None
                if secondary:
                    if secondary['numerator'] is None or (secondary.get('settles_on') and secondary['settles_on']>as_of):
                        sec_status='pending'
                    elif secondary['denominator']:
                        sec_value=100.0*secondary['numerator']/secondary['denominator'];sec_status='confirmed'
                        lim=float(req['secondary_limit_pct'])
                        meets=sec_value<=lim+1e-9 if req['secondary_operator']=='<=' else sec_value>=lim-1e-9
                spend=float(dl['spend_usd'] or 0)
                cpo=spend/count if count else None
                value=contrib.get(dl['ad_id'],default_value)
                net=(count*(value-incentive)-spend) if count is not None and value is not None else None
                # ranking score, higher is better
                if req['objective']=='net_value' and net is not None and spend:
                    score=net/spend
                elif count and spend:
                    score=count/spend
                else: score=-1
                cap_candidates=[budget]
                if scope.get('max_spend_usd') is not None: cap_candidates.append(float(scope['max_spend_usd']))
                if limit: cap_candidates.append(float(limit['max_spend_usd']))
                cap=min(cap_candidates)
                eligible=bool(scope.get('eligible')) and cap>0 and outcome_status=='confirmed' and count and count>0 and meets is True
                if req['objective']=='net_value' and net is not None and net<=0: eligible=False
                cands.append(dict(scope=scope,delivery=dl,ad=ad,outcome=outcome,secondary=secondary,limit=limit,count=count,
                    outcome_status=outcome_status,sec_value=sec_value,sec_status=sec_status,meets=meets,spend=spend,cpo=cpo,
                    value=value,net=net,score=score,cap=cap,eligible=eligible))
        # If same ad/scope has multiple deliveries, keep strongest evidence row for allocation;
        # metrics below still can show alternatives from other scopes/ads.
        ranked=sorted([c for c in cands if c['eligible']],key=lambda c:(-c['score'],c['cpo'] or 1e18,c['delivery']['ad_id'],c['scope']['scope_id']))
        q=req['question'].lower()
        one_only=bool(re.search(r'at most one|one complete block|full-budget alternatives|one more \$|just one .*block|one .*booking before|single .*placement',q))
        allocations=[]; scope_used=defaultdict(float); remaining=budget; funded=[]
        for c in ranked:
            if remaining<=0: break
            scope_cap=c['scope'].get('max_spend_usd')
            scope_room=(float(scope_cap)-scope_used[c['scope']['scope_id']]) if scope_cap is not None else remaining
            amt=min(remaining,c['cap'],scope_room)
            # avoid duplicate ad+scope allocations from multiple historical deliveries
            if any(a['ad_variant_id']==c['delivery']['ad_id'] and a['scope']['scope_id']==c['scope']['scope_id'] for a in allocations): continue
            if amt<=0: continue
            amt=money(amt)
            allocations.append({'ad_variant_id':c['delivery']['ad_id'],'scope':{'scope_id':c['scope']['scope_id']},'allocation_usd':amt})
            funded.append(c);scope_used[c['scope']['scope_id']]+=amt;remaining=round(remaining-amt,2)
            if one_only: break
        unallocated=money(budget-sum(a['allocation_usd'] for a in allocations))
        # decision metrics: funded first, then best alternatives / blockers, max 8 unique ad+scope
        metric_cands=[]; seen=set()
        for c in funded+sorted(cands,key=lambda x:-x['score']):
            key=(c['delivery']['ad_id'],c['scope']['scope_id'])
            if key in seen: continue
            seen.add(key);metric_cands.append(c)
            if len(metric_cands)>=8: break
        metrics=[]
        for c in metric_cands:
            if req['objective']=='net_value':
                primary={'name':'net_value','value':money(c['net']) if c['net'] is not None else None,'unit':'USD','status':c['outcome_status'] if c['net'] is not None else 'unavailable'}
            elif req['objective']=='max_confirmed_outcomes':
                primary={'name':'confirmed_outcomes','value':c['count'],'unit':'outcomes','status':c['outcome_status']}
            else:
                primary={'name':'cost_per_outcome','value':round(c['cpo'],4) if c['cpo'] is not None else None,'unit':'USD','status':c['outcome_status'] if c['cpo'] is not None else 'unavailable'}
            metrics.append({'ad_variant_id':c['delivery']['ad_id'],'scope':{'scope_id':c['scope']['scope_id']},'primary':primary,
                'secondary':{'name':req['secondary_metric'],'value':round(c['sec_value'],4) if c['sec_value'] is not None else None,'unit':'percent','status':c['sec_status'],'operator':req['secondary_operator'],'limit':money(float(req['secondary_limit_pct'])),'meets_limit':c['meets']}})
        creative=[]
        for c in funded[:3]:
            segs=[s for s in seg_by_del.get(c['delivery']['delivery_id'],[]) if s['reported_on']<=as_of]
            if segs:
                best=max(segs,key=lambda s:(s['cta_clicks'] or 0)/max(1,s['playbacks_at_start'] or 1))
                ref=f"{best['segment_start_ms']//1000:02d}:{best['segment_start_ms']%1000//10:02d}-{best['segment_end_ms']//1000:02d}:{best['segment_end_ms']%1000//10:02d} ({best['segment_start_ms']}-{best['segment_end_ms']}ms)"
                creative.append({'ad_variant_id':c['delivery']['ad_id'],'element':'video segment','proposed_change':'Keep this segment prominent and test opening with it against the current opening.','reference':ref,'source_id':best['segment_report_id']})
            else:
                copy=(c['ad'].get('ad_copy') or '')[:180]
                creative.append({'ad_variant_id':c['delivery']['ad_id'],'element':'copy and CTA','proposed_change':f"Keep the funded copy and CTA ({c['ad'].get('cta') or 'current CTA'}); test one headline change at a time.",'reference':copy,'source_id':c['delivery']['ad_id']})
        comparisons=[]; comp_ids=set()
        for c in cands:
            for ab in ab_by_delivery.get(c['delivery']['delivery_id'],[]):
                if ab['reported_on']<=as_of: comp_ids.add(ab['comparison_id'])
        for cid in sorted(comp_ids)[:3]:
            arms=[x for x in d['ab'] if x['comparison_id']==cid and x['reported_on']<=as_of]
            findings=[]
            for arm in arms:
                dl=del_by_id.get(arm['delivery_id'],{})
                oc=latest([x for x in out_by_del[arm['delivery_id']] if x['event']==req['success_event']],as_of)
                sc=latest([x for x in sec_by_del[arm['delivery_id']] if x['metric']==req['secondary_metric']],as_of)
                cnt=oc['count'] if oc else None
                cpo=(dl.get('spend_usd')/cnt) if cnt and dl.get('spend_usd') else None
                sec=(100*sc['numerator']/sc['denominator']) if sc and sc['numerator'] is not None and sc['denominator'] else None
                findings.append(f"{arm['arm_id']} ({dl.get('ad_id')}): spend ${dl.get('spend_usd')}, outcomes {cnt}, cost/outcome {round(cpo,2) if cpo else None}, secondary {round(sec,2) if sec is not None else 'pending/unavailable'}%")
            comparisons.append({'status':'analyzed','comparison_id':cid,'arms':[a['arm_id'] for a in arms],
                'varied':sorted(set(a['changed_element'][:160] for a in arms)),'held_fixed':sorted(set(a['held_fixed'][:160] for a in arms)),
                'finding':'; '.join(findings)+f". Secondary limit is {req['secondary_operator']} {req['secondary_limit_pct']}%; allocation follows arms that meet it."})
        # proposed test
        if funded:
            best=funded[0]
            prop={'status':'proposed','comparison_id':None,'arms':[best['delivery']['ad_id']+' current',best['delivery']['ad_id']+' creative edit'],
                'varied':['one creative element only'],'held_fixed':[best['scope']['region']+' audience',best['scope']['platform'],best['scope']['channel'],'offer','spend per arm'],
                'decision_rule':f"Switch only if the edit improves {req['objective']} on {req['success_event']} and {req['secondary_metric']} stays {req['secondary_operator']} {req['secondary_limit_pct']}% after reports settle."}
            m=re.search(r'\$([0-9]+(?:\.[0-9]+)?)\s*(?:of media\s*)?for each arm|\$([0-9]+(?:\.[0-9]+)?)\s*per arm',req['question'],re.I)
            if m:
                per=float(m.group(1) or m.group(2)); fee_m=re.search(r'\$([0-9]+(?:\.[0-9]+)?)\s*(?:one-time\s*)?fee',req['question'],re.I)
                cost=2*per+(float(fee_m.group(1)) if fee_m else 0)
                prop.update({'estimated_cost_usd':money(cost),'available_for_test_usd':unallocated,'fits_budget':cost<=float(unallocated)})
            comparisons.append(prop)
        evidence=[{'source_id':req['case_id'],'detail':f"Budget ${money(budget)}, objective {req['objective']}, success {req['success_event']}, secondary {req['secondary_metric']} {req['secondary_operator']} {req['secondary_limit_pct']}% as of {as_of}."}]
        for c in metric_cands[:6]:
            if c['outcome']: evidence.append({'source_id':c['outcome']['report_id'],'detail':f"{c['delivery']['ad_id']} in {c['scope']['region']}: {c['count']} {req['success_event']} on ${c['spend']} spend."})
            if c['secondary']: evidence.append({'source_id':c['secondary']['report_id'],'detail':f"{c['delivery']['ad_id']} secondary {c['secondary']['numerator']}/{c['secondary']['denominator']} = {round(c['sec_value'],2) if c['sec_value'] is not None else 'pending'}%."})
            if c['limit']: evidence.append({'source_id':c['limit']['limit_id'],'detail':f"Ad spend cap ${c['limit']['max_spend_usd']} for {c['delivery']['ad_id']} in {c['scope']['scope_id']}."})
        for comp in comparisons:
            if comp.get('comparison_id'): evidence.append({'source_id':comp['comparison_id'],'detail':'Completed comparison used in comparisons_json.'})
        if allocations:
            rationale=(f"Fund {', '.join(a['ad_variant_id']+' in '+a['scope']['scope_id']+' $'+str(a['allocation_usd']) for a in allocations)} because these eligible placements have confirmed {req['success_event']} evidence, meet {req['secondary_metric']} {req['secondary_operator']} {req['secondary_limit_pct']}%, and rank best on {req['objective']} within scope and ad caps. Leave ${unallocated} unallocated where caps bind or evidence is pending, unavailable, ineligible, or fails the secondary limit.")
        else:
            rationale=(f"Leave the full ${money(budget)} unallocated: no eligible placement has confirmed {req['success_event']} evidence and a measurable {req['secondary_metric']} result meeting {req['secondary_operator']} {req['secondary_limit_pct']}% within spend caps at {as_of}. Revisit when pending reports settle or caps reopen.")
        row={'case_id':req['case_id'],'allocations_json':json.dumps(allocations,separators=(',',':')),
            'unallocated_budget_usd':unallocated,'decision_metrics_json':json.dumps(metrics,separators=(',',':')),
            'creative_recommendations_json':json.dumps(creative,separators=(',',':')),
            'comparisons_json':json.dumps(comparisons,separators=(',',':')),
            'evidence_refs_json':json.dumps(evidence,separators=(',',':')),'rationale':rationale}
        results.append(row)
        traces.append({'case_id':req['case_id'],'candidates':len(cands),'eligible_candidates':len(ranked),'allocations':allocations,'unallocated_budget_usd':unallocated,'model_calls':0})
    return results,traces

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--dataset',required=True);ap.add_argument('--output',default='output.csv');ap.add_argument('--traces',default='')
    a=ap.parse_args();rows,traces=solve(a.dataset)
    fields=['case_id','allocations_json','unallocated_budget_usd','decision_metrics_json','creative_recommendations_json','comparisons_json','evidence_refs_json','rationale']
    with open(a.output,'w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields,lineterminator='\n');w.writeheader();w.writerows(rows)
    if a.traces:
        os.makedirs(os.path.dirname(a.traces) or '.',exist_ok=True)
        with open(a.traces,'w',encoding='utf-8') as f:
            for t in traces:f.write(json.dumps(t,separators=(',',':'))+'\n')
    print(f'wrote {len(rows)} rows to {a.output}')
if __name__=='__main__':main()
