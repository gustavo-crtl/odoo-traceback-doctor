"""Settings loaded from environment variables (or CLI flags)."""

from __future__ import annotations

import os
from dataclasses import dataclass

from .addons_index import AddonsIndex, _split_paths


@dataclass(frozen=True)
class Settings:
    addons_path: tuple[str, ...]
    third_party_paths: tuple[str, ...] = ()

    @classmethod
    def from_env(cls, addons_path: str | None = None, third_party: str | None = None) -> Settings:
        """Explicit values win over ODOO_ADDONS_PATH / ODOO_THIRD_PARTY_PATHS."""
        addons = addons_path or os.environ.get("ODOO_ADDONS_PATH", "")
        if not addons.strip():
            raise RuntimeError(
                "No addons path configured. Set ODOO_ADDONS_PATH (comma separated) or pass --addons-path."
            )
        third = third_party if third_party is not None else os.environ.get("ODOO_THIRD_PARTY_PATHS", "")
        return cls(tuple(_split_paths(addons)), tuple(_split_paths(third)))

    def build_index(self) -> AddonsIndex:
        return AddonsIndex.from_paths(list(self.addons_path), third_party=self.third_party_paths)
