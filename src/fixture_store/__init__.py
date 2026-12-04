# 픽스처 저장소 패키지 (M2). 전사만 읽고 레이블 경로는 차단한다.
from .store import FixtureStore, LabelAccessDenied

__all__ = ["FixtureStore", "LabelAccessDenied"]
