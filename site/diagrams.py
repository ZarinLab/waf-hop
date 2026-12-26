"""Accessible, responsive diagrams. Every route also reads in document order."""
from html import escape

ICONS = {
    'client': 'M3 4h18v13H3zM8 21h8m-4-4v4',
    'shield': 'M12 2 21 6v5q0 7-9 11Q3 18 3 11V6Zm-4 9 3 3 5-6',
    'route': 'M2 10h5v5H2zm15-7h5v5h-5zm0 13h5v5h-5zM7 12h5m5-7h-5v13h5',
    'app': 'M3 4h18v16H3zm0 5h18M6 6.5h1m2 0h1',
    'pods': 'M3 3h18v7H3zm0 11h18v7H3zM6 6.5h2m-2 11h2',
    'store': 'M3 6a9 4 0 1 0 18 0 9 4 0 1 0-18 0v12a9 4 0 0 0 18 0V6M3 12a9 4 0 0 0 18 0',
    'lock': 'M5 10h14v11H5zm3 0V7a4 4 0 0 1 8 0v3m-4 4v3',
    'chart': 'M3 3v18h18M7 16v-4m5 4V5m5 11V8',
    'box': 'M2 7 12 2l10 5v10l-10 5-10-5Zm0 0 10 5 10-5m-10 5v10M7 4.5l10 5',
}

FLOWS = {
    'architecture': ('Inside the request path', [
        ('client', 'Client', 'HTTPS · 443'),
        ('shield', 'WAF pod', 'TLS · 8443'),
        ('route', 'Gateway', 'Private HTTP'),
        ('app', 'Application', 'Route target')],
        'The Service forwards traffic to one NGINX replica. Its local agent inspects the request before NGINX sends it to the gateway.'),
    'learning': ('One learning tenant', [
        ('pods', 'Replicas', 'Local signals'),
        ('store', 'Shared Files', 'Private store'),
        ('route', 'SmartSync', 'Merge window'),
        ('pods', 'Replicas', 'Merged state')],
        'Agents write observations through authenticated peers. SmartSync reads and writes the shared store. Replicas then fetch the merged state from that store.'),
    'models': ('Two types of learning', [
        ('box', 'Base model', 'Basic or advanced'),
        ('chart', 'Local patterns', 'Site traffic'),
        ('shield', 'Local policy', 'Detect or prevent'),
        ('route', 'Decision', 'Allow or block')],
        'The pre-trained model and local traffic patterns inform inspection. The policy determines enforcement. Sharing between replicas is optional.'),
    'offline': ('Across the offline boundary', [
        ('box', 'Release', 'Verify hashes'),
        ('lock', 'Transfer', 'Approved media'),
        ('pods', 'Nodes', 'Preload images'),
        ('shield', 'Inspection', 'Local policy')],
        'Only the staging machine needs the external downloads. Repeat the transfer when you update the software or model.'),
    'tuning': ('What the dashboard measures', [
        ('pods', 'Agents', 'Learning state'),
        ('chart', 'Observer', 'Local samples'),
        ('store', 'Tuning', 'Local database'),
        ('lock', 'Dashboard', 'Protected view')],
        'The observer reads the learning volume. The tuning service calculates progress. Protect access to the resulting view independently of WAF inspection.'),
    'install': ('Before you switch traffic', [
        ('box', 'Stage', 'Chart + images'),
        ('route', 'Configure', 'Private gateway'),
        ('pods', 'Install', 'Two replicas'),
        ('shield', 'Verify', 'Allow + block')],
        'Keep your current route in service until both replicas pass the local checks and the test route returns the expected results.'),
    'recovery': ('Restore without overwriting live state', [
        ('lock', 'Snapshot', 'Encrypted S3'),
        ('shield', 'Verify', 'Keys + digest'),
        ('store', 'Restore', 'Empty target'),
        ('chart', 'Validate', 'Both streams')],
        'Keep the original snapshot and volume intact. Test the restored tenant on an isolated target before moving traffic.'),
}


def diagram(key):
    title, steps, note = FLOWS[key]
    cells = []
    for icon, name, caption in steps:
        cells.append(f'<li><svg viewBox="0 0 24 24" aria-hidden="true"><path d="{ICONS[icon]}"/></svg>'
                     f'<strong>{escape(name)}</strong><small>{escape(caption)}</small></li>')
    controls = ''
    if key == 'architecture':
        controls = '''<div class="switch" role="group" aria-label="Example policy verdict" hidden>
<button aria-pressed="true" data-verdict="allowed">Allowed</button>
<button aria-pressed="false" data-verdict="blocked">Blocked</button></div>'''
    return f'''<figure class="diagram {key}"><div class="figbar"><b>{title}</b>{controls}</div>
<ol>{''.join(cells)}</ol><figcaption aria-live="polite">{escape(note)}</figcaption></figure>'''
