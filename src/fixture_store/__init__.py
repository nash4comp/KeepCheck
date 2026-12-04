# Fixture Store package (M2). Reads transcripts only; label paths are refused.
from .store import FixtureStore, LabelAccessDenied

__all__ = ["FixtureStore", "LabelAccessDenied"]
