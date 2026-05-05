from __future__ import annotations

from dataclasses import dataclass

import chromadb  # type: ignore[import]
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction  # type: ignore[import]

from bot.bus.state_bus import SharedStateBus


@dataclass
class Skill:
    name: str
    description: str
    action_sequence: list[str]  # human-readable steps, e.g. ["move toward flag", "loot ammo"]
    success_rate: float          # rolling average updated after each execution


class SkillLibrary:
    """Persistent ChromaDB-backed skill store for Tier 3.

    Skills are stored as natural-language descriptions. On each Tier 3 cycle,
    the current state is used as a semantic query to retrieve the top-k most
    relevant past skills, which are injected into the Sonnet prompt.
    """

    COLLECTION = "skills"
    TOP_K = 3

    def __init__(self, persist_dir: str) -> None:
        self._client = chromadb.PersistentClient(path=persist_dir)
        self._col = self._client.get_or_create_collection(
            self.COLLECTION,
            embedding_function=DefaultEmbeddingFunction(),
        )

    async def query(self, bus: SharedStateBus) -> list[Skill]:
        """Retrieve top-k skills most relevant to the current game state."""
        if self._col.count() == 0:
            return []

        query_text = (
            f"{bus.strategic_goal.objective} "
            f"health={bus.player_health_pct:.0f}% "
            f"ammo={bus.player_ammo}"
        )
        results = self._col.query(query_texts=[query_text], n_results=self.TOP_K)
        skills: list[Skill] = []
        for meta in results["metadatas"][0]:
            skills.append(Skill(
                name=meta["name"],
                description=meta["description"],
                action_sequence=meta["action_sequence"].split("|"),
                success_rate=float(meta["success_rate"]),
            ))
        return skills

    def store(self, skill: Skill, skill_id: str) -> None:
        """Upsert a skill after a successful execution sequence."""
        self._col.upsert(
            ids=[skill_id],
            documents=[skill.description],
            metadatas=[{
                "name": skill.name,
                "description": skill.description,
                "action_sequence": "|".join(skill.action_sequence),
                "success_rate": str(skill.success_rate),
            }],
        )
