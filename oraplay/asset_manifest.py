"""Content fingerprints for explicitly public portal assets, cached per process."""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from django.conf import settings

@lru_cache(maxsize=1)
def portal_asset_manifest():
    from workbench.portal_views import PORTAL_ASSETS
    root = Path(settings.BASE_DIR) / 'online-oracle-compiler'
    return {name: (sha256((root / name).read_bytes()).hexdigest()[:16], root / name)
            for name in sorted(PORTAL_ASSETS) if (root / name).is_file()}

def asset_url(name):
    asset = portal_asset_manifest().get(name)
    if asset is None:
        raise ValueError(f'Unknown public portal asset: {name}')
    return f'/portal/assets/fingerprinted/{asset[0]}/{name}'
