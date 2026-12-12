"""Intervention catalogue (FR-27, MAIN-2).

The catalogue is data, not code: each intervention type lists its target kind,
editable parameters with units, defaults and allowed ranges, and an optional unit
cost. Forms and the AI assistant render from this data; backend translators
(scenario engine) enforce the same limits.

Costs: no verified rate source exists yet, so every seeded unit_cost is None and
the comparison must show "Unavailable", never 0. An Admin publishes sourced rates
as a new catalogue version.
"""
from sqlalchemy import select, func

from . import domain
from .models import CatalogueVersion, CatalogueItem

UNSOURCED = 'Awaiting sourced rates. No unit cost has been verified for this item.'

SEED_V1 = [
    {
        'type_code': 'pipe_enlarge', 'label': 'Enlarge pipe', 'target_kind': 'pipe',
        'parameters': [
            {'name': 'new_diameter_m', 'label': 'New diameter', 'unit': 'm', 'min': 0.15, 'max': 3.0, 'default': 0.9, 'step': 0.05},
        ],
        'cost_unit': 'm', 'cost_basis': 'per_metre_length',
    },
    {
        'type_code': 'new_pipe', 'label': 'New pipe', 'target_kind': 'node_pair',
        'parameters': [
            {'name': 'diameter_m', 'label': 'Diameter', 'unit': 'm', 'min': 0.15, 'max': 3.0, 'default': 0.6, 'step': 0.05},
            {'name': 'roughness', 'label': "Manning's n", 'unit': '', 'min': 0.009, 'max': 0.03, 'default': 0.013, 'step': 0.001},
        ],
        'cost_unit': 'm', 'cost_basis': 'per_metre_length',
    },
    {
        'type_code': 'storage_tank', 'label': 'Storage tank', 'target_kind': 'junction',
        'parameters': [
            {'name': 'area_m2', 'label': 'Plan area', 'unit': 'm²', 'min': 10, 'max': 20000, 'default': 500, 'step': 10},
            {'name': 'depth_m', 'label': 'Storage depth', 'unit': 'm', 'min': 0.5, 'max': 10, 'default': 2, 'step': 0.1},
        ],
        'cost_unit': 'm³', 'cost_basis': 'per_cubic_metre_volume',
    },
    {
        'type_code': 'permeable_surface', 'label': 'Permeable surface', 'target_kind': 'catchment',
        'parameters': [
            {'name': 'treated_area_m2', 'label': 'Treated impervious area', 'unit': 'm²', 'min': 10, 'max': 100000, 'default': 500, 'step': 10},
        ],
        'cost_unit': 'm²', 'cost_basis': 'per_square_metre_area',
    },
    {
        'type_code': 'partial_blockage', 'label': 'Partial blockage', 'target_kind': 'pipe',
        'parameters': [
            {'name': 'blocked_fraction', 'label': 'Blocked fraction of area', 'unit': '', 'min': 0.05, 'max': 0.8, 'default': 0.3, 'step': 0.05},
        ],
        # A blockage is a condition being tested, not a purchasable measure.
        'cost_unit': '', 'cost_basis': 'not_applicable',
    },
]

SEED_META = {'currency': 'PKR', 'cost_year': 2026, 'note': 'Seeded v1: parameter limits only; unit costs await a sourced schedule of rates.'}


def items_hash(meta, items):
    body = {'currency': meta['currency'], 'cost_year': meta['cost_year'],
            'items': sorted(({k: i.get(k) for k in ['type_code', 'label', 'target_kind', 'parameters', 'unit_cost', 'cost_unit', 'cost_basis', 'source_note']} for i in items), key=lambda x: x['type_code'])}
    return domain.digest(body)


def validate_items(items):
    """Reject malformed catalogue content before it is published."""
    codes = set()
    for item in items:
        code = item.get('type_code')
        if not code or code in codes:
            raise ValueError(f'Catalogue item type_code missing or duplicated: {code!r}.')
        codes.add(code)
        for p in item['parameters']:
            if not (p['min'] <= p['default'] <= p['max']):
                raise ValueError(f'{code}.{p["name"]}: default must lie within min and max.')
        cost = item.get('unit_cost')
        if cost is not None and (not isinstance(cost, (int, float)) or cost < 0):
            raise ValueError(f'{code}: unit cost must be a non-negative number or empty.')
        if cost is not None and len((item.get('source_note') or '').strip()) < 5:
            raise ValueError(f'{code}: a unit cost needs a source reference.')


def publish(db, meta, items, author_id=None):
    """Create the next immutable catalogue version. Caller commits."""
    # Validate as submitted, so a priced item cannot borrow the default note.
    validate_items(items)
    items = [dict(i, unit_cost=i.get('unit_cost'), source_note=(i.get('source_note') or '').strip() or UNSOURCED) for i in items]
    number = (db.scalar(select(func.max(CatalogueVersion.version_no))) or 0) + 1
    version = CatalogueVersion(version_no=number, currency=meta['currency'], cost_year=meta['cost_year'],
                               author_id=author_id, content_hash=items_hash(meta, items), note=meta.get('note', ''))
    db.add(version)
    db.flush()
    for i in items:
        db.add(CatalogueItem(catalogue_version_id=version.id, type_code=i['type_code'], label=i['label'],
                             target_kind=i['target_kind'], parameters=i['parameters'], unit_cost=i['unit_cost'],
                             cost_unit=i['cost_unit'], cost_basis=i['cost_basis'], source_note=i['source_note']))
    db.flush()
    return version


def ensure_seed(db):
    """Publish seed v1 once, on an empty catalogue. Never overwrites admin versions."""
    if db.scalar(select(func.count(CatalogueVersion.id))):
        return None
    return publish(db, SEED_META, SEED_V1)


def current(db):
    return db.scalar(select(CatalogueVersion).where(CatalogueVersion.status == 'PUBLISHED').order_by(CatalogueVersion.version_no.desc()).limit(1))


def view(db, version):
    items = db.scalars(select(CatalogueItem).where(CatalogueItem.catalogue_version_id == version.id).order_by(CatalogueItem.type_code))
    return {'id': version.id, 'version_no': version.version_no, 'currency': version.currency, 'cost_year': version.cost_year,
            'content_hash': version.content_hash, 'note': version.note, 'created_at': version.created_at.isoformat(),
            'items': [{'type_code': i.type_code, 'label': i.label, 'target_kind': i.target_kind, 'parameters': i.parameters,
                       'unit_cost': i.unit_cost, 'cost_unit': i.cost_unit, 'cost_basis': i.cost_basis,
                       'cost_available': i.unit_cost is not None, 'source_note': i.source_note} for i in items]}
