from django import template
from oraplay.asset_manifest import asset_url
register = template.Library()
register.simple_tag(asset_url, name='asset_url')
