from pathlib import Path

p = Path('backend/app/generation.py')
s = p.read_text(encoding='utf-8-sig')
marker = '# Gauge missing-lane compatibility'
old = '\n    model_path, _ = swmmanywhere(config)\n'
new = '''
    # Gauge missing-lane compatibility
    from swmmanywhere.graph_utilities import graphfcns
    if version('swmmanywhere') != '0.2.4':
        raise ValueError('This fix requires SWMManywhere 0.2.4.')
    cover = graphfcns['calculate_streetcover']
    required = cover.required_edge_attributes
    try:
        cover.required_edge_attributes = [x for x in required if x != 'lanes']
        model_path, _ = swmmanywhere(config)
    finally:
        cover.required_edge_attributes = required
'''
if marker not in s and 'with streetcover_compatibility():' not in s:
    assert old in s, 'File version differs; no file changed. Share this message.'
    updated = s.replace(old, new, 1)
    anchor = "    native = convert_generated(model_path, boundary, version('swmmanywhere'))\n"
    assert anchor in updated, 'Native-model hook missing; no file changed.'
    updated = updated.replace(anchor, anchor + "    native['gauge_model']['generator']['streetcover_policy'] = 'Missing drive-road lane tags use the generator default of 1 lane; road width remains estimated.'\n", 1)
    compile(updated, str(p), 'exec')
    backup = Path('data/generation_before_lane_fix.py')
    backup.parent.mkdir(parents=True, exist_ok=True)
    if not backup.exists():backup.write_text(s, encoding='utf-8')
    p.write_text(updated, encoding='utf-8')
launcher = Path('scripts/start.py')
start = launcher.read_text(encoding='utf-8-sig')
hook = "env=os.environ.copy();env['PYTHONUNBUFFERED']='1'\n"
cleanup = '''# Gauge bundled-wheel environment
gauge_rasterio_spec=importlib.util.find_spec('rasterio')
if os.name=='nt' and gauge_rasterio_spec and gauge_rasterio_spec.origin and (Path(gauge_rasterio_spec.origin).parent/'proj_data/proj.db').is_file():
 for gauge_geo_key in ('PROJ_DATA','PROJ_LIB','GDAL_DATA','GDAL_DRIVER_PATH'):
  env.pop(gauge_geo_key,None)
'''
if 'gauge_rasterio_spec' not in start:
    assert hook in start, 'Launcher version differs; share this message.'
    updated = start.replace(hook,hook+cleanup,1)
    compile(updated,str(launcher),'exec')
    backup=Path('data/start_before_projection_fix.py')
    if not backup.exists():backup.write_text(start,encoding='utf-8')
    launcher.write_text(updated,encoding='utf-8')
print('Both fixes ready. Start Gauge again.')
