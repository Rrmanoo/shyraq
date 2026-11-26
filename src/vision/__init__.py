"""Visual processing and Vision-Language Model module."""

from .frame_sampler import FrameSampler, SampledFrame
from .api_vl import VisionLanguageClient, FrameDescription

__all__ = [
    "FrameSampler",
    "SampledFrame",
    "VisionLanguageClient",
    "FrameDescription",
]
