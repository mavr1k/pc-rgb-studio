"""Hot-reloading plugin loader for effects/*.py with built-in i18n support."""
from __future__ import annotations

import importlib.util
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

RGB = Tuple[int, int, int]


@dataclass
class LoadedEffect:
    id: str
    name: str
    description: str
    params: List[Dict[str, Any]]
    render_fn: Callable[..., Dict[str, List[RGB]]]
    path: Path
    mtime: float
    i18n: Dict[str, Any] = field(default_factory=dict)
    needs_screen: bool = False
    error: Optional[str] = None


class EffectsLoader:
    """Loads and hot-reloads effect scripts from effects/."""

    def __init__(self, effects_dir: Path) -> None:
        self.effects_dir = effects_dir
        self.effects: Dict[str, LoadedEffect] = {}

    def reload(self, effect_params: Dict[str, Dict[str, Any]], force: bool = True) -> bool:
        self.effects_dir.mkdir(parents=True, exist_ok=True)
        changed = False
        found_paths = sorted(self.effects_dir.glob("*.py"))
        found_ids = set()

        for path in found_paths:
            if path.name.startswith("_"):
                continue
            mtime = path.stat().st_mtime
            existing = next((e for e in self.effects.values() if e.path == path), None)
            if not force and existing is not None and existing.mtime == mtime:
                found_ids.add(existing.id)
                continue

            changed = True
            mod_name = f"pcrgb_effect_{path.stem}"
            try:
                spec = importlib.util.spec_from_file_location(mod_name, path)
                if spec is None or spec.loader is None:
                    continue
                module = importlib.util.module_from_spec(spec)
                sys.modules[mod_name] = module
                spec.loader.exec_module(module)

                meta = getattr(module, "META", {})
                eff_id = str(meta.get("id", path.stem))
                render_fn = getattr(module, "render", None)
                if not callable(render_fn):
                    raise ValueError(f"{path.name} must define a render(t, ctx, params) function")

                params_schema = list(meta.get("params", []))
                eff = LoadedEffect(
                    id=eff_id,
                    name=str(meta.get("name", eff_id)),
                    description=str(meta.get("description", "")),
                    params=params_schema,
                    render_fn=render_fn,
                    path=path,
                    mtime=mtime,
                    i18n=dict(meta.get("i18n", {})),
                    needs_screen=bool(meta.get("needs_screen", False)),
                )
                self.effects[eff_id] = eff
                found_ids.add(eff_id)

                cur_p = effect_params.setdefault(eff_id, {})
                for spec_p in params_schema:
                    k = spec_p["key"]
                    if k not in cur_p:
                        cur_p[k] = spec_p.get("default")
            except Exception as exc:
                err_id = path.stem
                found_ids.add(err_id)
                self.effects[err_id] = LoadedEffect(
                    id=err_id,
                    name=f"{err_id} (Error)",
                    description=str(exc),
                    params=[],
                    render_fn=lambda t, ctx, p: {},
                    path=path,
                    mtime=mtime,
                    error=traceback.format_exc(),
                )

        for eff_id in list(self.effects.keys()):
            if eff_id not in found_ids:
                del self.effects[eff_id]
                changed = True

        return changed
