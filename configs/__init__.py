"""NEXUS LAB configuration package.

Settings are loaded from (in order of precedence):
1. Environment variables (prefix ``NEXUS_``)
2. ``.env`` file
3. A YAML profile (``configs/default.yaml`` unless overridden)
4. Built-in defaults
"""

from configs.settings import Settings, get_settings

__all__ = ["Settings", "get_settings"]
