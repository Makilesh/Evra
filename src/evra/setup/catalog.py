"""What first-run setup can put on a PC, read from the model catalogue (`evra/models.yaml`):

- `models`: the speech models Evra downloads itself (`evra.modelstore`);
- `engine`: the Ollama release Evra runs when the PC has no Ollama of its own, pinned by a
  manifest of every file's SHA-256 (`evra.setup.install`);
- `llm_models`: the Ollama models a setup may pull, with what they weigh and their licence;
- `profiles`: the setups, the largest model first: a note model and an embedding model, the context
  they run at, and the memory they need (graphics memory to run on the GPU, or the PC's memory
  to run on the processor).

The licence gate reads the same file (`tools/license_gate.py`), so setup never downloads
anything the gate has not passed.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from evra.config import LlmSettings
from evra.modelstore import CATALOG, ModelSpec, load_catalog
from evra.setup.install import MANIFESTS, EngineRelease, load_release


class CatalogError(ValueError):
    pass


@dataclass(frozen=True)
class EngineSpec:
    release: EngineRelease
    minimum: str  # the oldest Ollama of the owner's that Evra uses instead of its own copy
    licence: str
    attribution: str

    @property
    def version(self) -> str:
        return self.release.version


@dataclass(frozen=True)
class LlmModel:
    id: str  # Ollama's name, "gemma4:12b"
    size_mb: int  # what Ollama downloads (the pinned engine's pull)
    licence: str
    attribution: str


@dataclass(frozen=True)
class Profile:
    id: str
    note_model: str
    embedding_model: str
    num_ctx: int
    context_budget: int
    gpu_mb: int  # graphics memory (as Windows reports the card's) to run fully on the GPU
    ram_mb: int  # PC memory to run on the processor alone; 0: too slow there, never offered

    def llm_settings(self, base: LlmSettings) -> LlmSettings:
        """`base` with this profile's models and context."""
        return base.model_copy(
            update={
                "model": self.note_model,
                "embedding_model": self.embedding_model,
                "num_ctx": self.num_ctx,
                "context_budget": self.context_budget,
            }
        )

    @property
    def models(self) -> tuple[str, ...]:
        return (self.note_model, self.embedding_model)


@dataclass(frozen=True)
class Catalog:
    speech: tuple[ModelSpec, ...]
    engine: EngineSpec
    llm_models: dict[str, LlmModel]
    profiles: tuple[Profile, ...]  # the largest model first

    def profile(self, profile_id: str) -> Profile | None:
        return next((p for p in self.profiles if p.id == profile_id), None)

    def size_mb(self, model: str) -> int:
        entry = self.llm_models.get(model)
        return entry.size_mb if entry is not None else 0


def load(path: Path = CATALOG, manifests: Path = MANIFESTS) -> Catalog:
    raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    try:
        engine = raw["engine"]
        release = load_release(manifests / str(engine["manifest"]))
        if release.version != str(engine["version"]):
            raise CatalogError(
                f"models.yaml: engine {engine['version']}, manifest {release.version}"
            )
        catalog = Catalog(
            speech=tuple(load_catalog(path).values()),
            engine=EngineSpec(
                release=release,
                minimum=str(engine["minimum"]),
                licence=str(engine["licence"]),
                attribution=str(engine.get("attribution", "")),
            ),
            llm_models={
                str(m["id"]): LlmModel(
                    id=str(m["id"]),
                    size_mb=int(m["size_mb"]),
                    licence=str(m["licence"]),
                    attribution=str(m.get("attribution", "")),
                )
                for m in raw.get("llm_models") or []
            },
            profiles=tuple(
                Profile(
                    id=str(p["id"]),
                    note_model=str(p["note_model"]),
                    embedding_model=str(p["embedding_model"]),
                    num_ctx=int(p["num_ctx"]),
                    context_budget=int(p["context_budget"]),
                    gpu_mb=int(p["gpu_mb"]),
                    ram_mb=int(p.get("ram_mb", 0)),
                )
                for p in raw.get("profiles") or []
            ),
        )
    except (KeyError, TypeError, ValueError, OSError) as exc:
        if isinstance(exc, CatalogError):
            raise
        raise CatalogError(f"models.yaml: {type(exc).__name__} {exc}") from None
    for profile in catalog.profiles:
        for model in profile.models:
            if model not in catalog.llm_models:
                raise CatalogError(f"models.yaml: profile {profile.id} uses {model}, not listed")
    return catalog
