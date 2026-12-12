"""Bounded SWMM adapter. No empirical risk score or synthetic hydraulic output."""
import math
import re
import tempfile
import time
from datetime import datetime,timedelta
from pathlib import Path
from importlib.metadata import version

class Cancelled(Exception):pass

def section(name,rows):
    return f'\n[{name}]\n'+'\n'.join(' '.join(map(str,row)) for row in rows)+'\n'

def stamp(seconds):
    t=datetime(2026,1,1)+timedelta(seconds=seconds)
    return t.strftime('%m/%d/%Y'),t.strftime('%H:%M:%S')

def build_input(network,load):
    if 'gauge_model' in network:
        from .swmm_input import build_native
        return build_native(network,load)
    features=network['features'];nodes=[f['properties'] for f in features if f['properties']['kind'] in ['junction','storage','outfall']];links=[f['properties'] for f in features if f['properties']['kind'] in ['pipe','channel']];catchments=[f['properties'] for f in features if f['properties']['kind']=='catchment']
    if len(nodes)>500:raise ValueError('Initial SWMM adapter supports at most 500 nodes per run.')
    end_date,end_time=stamp(load['duration_s'])
    out='[TITLE]\nGauge normalized, versioned drainage model\n'
    options=[['FLOW_UNITS','CMS'],['INFILTRATION','HORTON'],['FLOW_ROUTING','DYNWAVE'],['START_DATE','01/01/2026'],['START_TIME','00:00:00'],['REPORT_START_DATE','01/01/2026'],['REPORT_START_TIME','00:00:00'],['END_DATE',end_date],['END_TIME',end_time],['REPORT_STEP','00:01:00'],['WET_STEP','00:00:10'],['DRY_STEP','00:01:00'],['ROUTING_STEP','00:00:05'],['ALLOW_PONDING','NO']]
    out+=section('OPTIONS',options)
    out+=section('JUNCTIONS',[[p['id'],p['invert_m'],p['max_depth_m'],0,0,0] for p in nodes if p['kind']=='junction'])
    out+=section('OUTFALLS',[[p['id'],p['invert_m'],'FREE','NO'] for p in nodes if p['kind']=='outfall'])
    storage=[p for p in nodes if p['kind']=='storage']
    # Name Elev MaxDepth InitDepth FUNCTIONAL A B C SurDepth Fevap: area = A*d^B + C, i.e. constant plan area.
    if storage:out+=section('STORAGE',[[p['id'],p['invert_m'],p['max_depth_m'],0,'FUNCTIONAL',0,0,p['storage_area_m2'],0,0] for p in storage])
    out+=section('CONDUITS',[[p['id'],p['from_node'],p['to_node'],round(p['length_m'],5),p['roughness'],0,0,0,0] for p in links])
    out+=section('XSECTIONS',[[p['id'],'CIRCULAR',p['diameter_m'],0,0,0,1] if p['kind']=='pipe' else [p['id'],'RECT_OPEN',p['depth_m'],p['width_m'],0,0,1] for p in links])
    if catchments and load['rainfall']:
        # Rainfall is deliberately held piecewise constant. A 1-second gage interval
        # makes each supplied discontinuity explicit; adaptive hydraulics remain separate.
        out+=section('RAINGAGES',[['RG','INTENSITY','00:00:01',1,'TIMESERIES','RAIN']])
        out+=section('SUBCATCHMENTS',[[p['id'],'RG',p['outlet_node'],p['area_m2']/10000,p['impervious_pct'],p['width_m'],p['slope_pct'],0] for p in catchments])
        out+=section('SUBAREAS',[[p['id'],p['n_imperv'],p['n_perv'],p['dstore_imperv_mm'],p['dstore_perv_mm'],25,'OUTLET',100] for p in catchments])
        out+=section('INFILTRATION',[[p['id'],p['horton_max_mm_h'],p['horton_min_mm_h'],p['horton_decay_h'],p['horton_dry_days'],0] for p in catchments])
    rows=[]
    if load['rainfall']:
        profile=load['rainfall']['samples'];index=0
        for second in range(math.ceil(load['duration_s'])+1):
            while index+1<len(profile) and second>=profile[index+1]['time_s']:index+=1
            rows.append(['RAIN',*stamp(second),profile[index]['value']])
    # SWMM linearly interpolates inflow time series. Encode a left-constant
    # profile with transitions limited to one second and record this policy.
    inflows=[]
    for i,p in enumerate(load['point_inflows']):
        name=f'IN{i}'
        inflows.append([p['target_node_id'],'FLOW',name,'FLOW',1,1,0])
        samples=p['samples']
        for j,s in enumerate(samples):
            if j and s['time_s']>=1:rows.append([name,*stamp(s['time_s']-1),samples[j-1]['value']])
            rows.append([name,*stamp(s['time_s']),s['value']])
    if inflows:out+=section('INFLOWS',inflows)
    if rows:out+=section('TIMESERIES',rows)
    out+=section('REPORT',[['INPUT','NO'],['CONTROLS','NO'],['SUBCATCHMENTS','ALL'],['NODES','ALL'],['LINKS','ALL']])
    out+=section('MAP',[['UNITS','DEGREES']])
    out+=section('COORDINATES',[[f['properties']['id'],*f['geometry']['coordinates'][:2]] for f in features if f['properties']['kind'] in ['junction','storage','outfall']])
    out+=section('VERTICES',[[f['properties']['id'],*c[:2]] for f in features if f['properties']['kind'] in ['pipe','channel'] for c in f['geometry']['coordinates'][1:-1]])
    out+=section('POLYGONS',[[f['properties']['id'],*c[:2]] for f in features if f['properties']['kind']=='catchment' for c in f['geometry']['coordinates'][0]])
    return out

def classify(depth,full,flood=0,surcharged=False):
    if flood>1e-8 or surcharged or (full>0 and depth>full+1e-6):return 'Overloaded'
    if full>0 and depth/full>=.9:return 'Near capacity'
    return 'Within capacity'

def execute(network,load,progress=lambda x:False):
    from pyswmm import Simulation,Nodes,Links
    props={f['properties']['id']:f['properties'] for f in network['features']}
    series={k:[] for k,p in props.items() if p['kind']!='catchment'}
    node_kinds = ['junction','storage','outfall']
    flooding_kinds = ['junction','storage']
    native = network.get('gauge_model', {})
    length_factor = native.get('length_to_m',1.)
    flow_factor = native.get('flow_to_m3s',1.)
    metrics={k:{'max_depth_m':0.,'peak_flow_m3s':0.,'peak_depth_s':0.,'peak_flow_s':0.,'overflow_volume_m3':0. if p['kind'] in flooding_kinds else None,'overflow_duration_s':0. if p['kind'] in flooding_kinds else None,'first_overflow_s':None,'capacity_status':'Within capacity'} for k,p in props.items() if p['kind']!='catchment'}
    last_s=0.;last_sample=-60.;last_poll=0.;elapsed_wall=time.monotonic()
    with tempfile.TemporaryDirectory(prefix='gauge-swmm-') as tmp:
        inp=Path(tmp)/'model.inp';inp.write_text(build_input(network,load),encoding='utf-8')
        with Simulation(str(inp),str(Path(tmp)/'model.rpt'),str(Path(tmp)/'model.out')) as sim:
            node_objs={n.nodeid:n for n in Nodes(sim)};link_objs={l.linkid:l for l in Links(sim)}
            engine_version=str(sim.engine_version)
            for _ in sim:
                seconds=min((sim.current_time-sim.start_time).total_seconds(),load['duration_s'])
                dt=max(seconds-last_s,0.)
                take=seconds-last_sample>=60 or seconds>=load['duration_s']
                for key,p in props.items():
                    if p['kind']=='catchment':continue
                    source_id=p.get('swmm_id',key)
                    is_node=p['kind'] in node_kinds
                    obj=node_objs[source_id] if is_node else link_objs[source_id]
                    depth=float(obj.depth)*length_factor;flow=float(obj.total_inflow if is_node else obj.flow)*flow_factor
                    flood=max(float(obj.flooding)*flow_factor,0.) if p['kind'] in flooding_kinds else 0.
                    if not all(math.isfinite(x) for x in [depth,flow,flood]):raise ValueError('Solver returned a non-finite hydraulic result.')
                    full=(p.get('max_depth_m',0) or float(obj.full_depth)*length_factor) if is_node else p.get('diameter_m',p.get('depth_m',0))
                    # Junction surcharge starts at its highest connected conduit crown,
                    # even before flooding at the modeled ground elevation.
                    crown=0
                    if p['kind']=='junction':
                        connected=[q for q in props.values() if q['kind'] in ['pipe','channel'] and key in [q['from_node'],q['to_node']]]
                        def conduit_crown(q):
                            offset=q.get('inlet_offset_m',0) if q['from_node']==key else q.get('outlet_offset_m',0)
                            if native.get('options',{}).get('LINK_OFFSETS','DEPTH').upper()=='ELEVATION':offset-=p['invert_m']
                            return offset+q.get('diameter_m',q.get('depth_m',0))
                        crown=max([conduit_crown(q) for q in connected],default=full)
                    status=classify(depth,full,flood,p['kind']=='junction' and depth>crown+1e-6)
                    m=metrics[key]
                    if depth>m['max_depth_m']:m['max_depth_m']=depth;m['peak_depth_s']=seconds
                    if abs(flow)>m['peak_flow_m3s']:m['peak_flow_m3s']=abs(flow);m['peak_flow_s']=seconds
                    if p['kind'] in flooding_kinds:
                        m['overflow_volume_m3']+=flood*dt
                        if flood>1e-8:
                            m['overflow_duration_s']+=dt
                            if m['first_overflow_s'] is None:m['first_overflow_s']=seconds
                    order=['Within capacity','Near capacity','Overloaded']
                    if order.index(status)>order.index(m['capacity_status']):m['capacity_status']=status
                    if take:series[key].append({'time_s':seconds,'depth_m':depth,'flow_m3s':flow,'flooding_m3s':flood if is_node else None,'status':status})
                if take:last_sample=seconds
                last_s=seconds
                if time.monotonic()-last_poll>1:
                    if progress(seconds/load['duration_s']):raise Cancelled()
                    last_poll=time.monotonic()
                if time.monotonic()-elapsed_wall>180:raise ValueError('Run exceeded the initial 180-second execution limit.')
        report=(Path(tmp)/'model.rpt').read_text(errors='replace')
        # Continuity balances are finalized by swmm_end; read the final report,
        # not pre-finalization getters (which may still contain zero).
        def continuity(section):
            match=re.search(re.escape(section)+r'.*?Continuity Error \(%\)\s*\.+\s*([-+0-9.eE]+)',report,re.S)
            return float(match.group(1)) if match else None
        diagnostics={'runoff_continuity_error_pct':continuity('Runoff Quantity Continuity'),'routing_continuity_error_pct':continuity('Flow Routing Continuity')}
        error_lines=[x.strip() for x in report.splitlines() if re.search(r'\bERROR\s+\d+',x)]
        if error_lines:raise ValueError('; '.join(error_lines)[:1500])
        if diagnostics['routing_continuity_error_pct'] is None:raise ValueError('Final routing continuity diagnostics are missing.')
        if any(x is not None and (not math.isfinite(x) or abs(x)>10) for x in diagnostics.values()):raise ValueError(f'Continuity diagnostics exceed the initial 10% acceptance limit: {diagnostics}')
        diagnostics['warnings']=[x.strip() for x in report.splitlines() if 'WARNING' in x][:20]
        diagnostics['acceptance_limit_pct']=10
    first=[m['first_overflow_s'] for m in metrics.values() if m['first_overflow_s'] is not None]
    summary={'verdict':'Overloaded' if any(m['capacity_status']=='Overloaded' for m in metrics.values()) else 'Near capacity' if any(m['capacity_status']=='Near capacity' for m in metrics.values()) else 'Within capacity','overflow_point_count':sum(m['overflow_volume_m3'] is not None and m['overflow_volume_m3']>1e-6 for m in metrics.values()),'overflow_volume_m3':sum(m['overflow_volume_m3'] or 0 for m in metrics.values()),'first_overflow_s':min(first) if first else None,'peak_depth_m':max(m['max_depth_m'] for m in metrics.values()),'diagnostics':diagnostics,'estimate':True,'overflow_integration':'right endpoint at actual adaptive solver steps; timing resolution follows solver steps'}
    return {'summary':summary,'elements':metrics,'series':series,'solver':{'engine':engine_version,'pyswmm':version('pyswmm'),'sampling_s':60,'inflow_transition_policy':'one-second transition between left-constant segments'},'swmm_input':build_input(network,load),'swmm_report':report}
