"""sbslink - talk to a smart battery gauge through the sbslink-bridge ESP32 firmware."""

from .bridge import Bridge, BridgeError

__all__ = ["Bridge", "BridgeError"]
# Single source of the version (SemVer MAJOR.MINOR.PATCH). Release tags are v<version>;
# builds add the commit as build metadata (<version>+<commit>). See CHANGELOG.md.
__version__ = "0.3.0"
