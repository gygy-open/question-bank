"""开发用数据 seed。用法见 ``python -m scripts.seed --help``。"""
from .runner import SECTIONS, SeedAIEnv, SeedReport, resolve_sections, seed

__all__ = ["SECTIONS", "SeedAIEnv", "SeedReport", "resolve_sections", "seed"]
