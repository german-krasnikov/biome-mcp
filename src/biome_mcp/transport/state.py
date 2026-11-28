"""BridgeState enum — shared across all engine MCPs."""
import enum


class BridgeState(enum.Enum):
    DISCONNECTED = "disconnected"
    CONNECTED = "connected"
    FAILED = "failed"
    DORMANT = "dormant"
    WAKING = "waking"
