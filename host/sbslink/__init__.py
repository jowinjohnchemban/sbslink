"""sbslink - talk to a smart battery gauge through the sbslink-bridge ESP32 firmware."""

from .bridge import Bridge, BridgeError

__all__ = ["Bridge", "BridgeError"]
__version__ = "0.1.0"
