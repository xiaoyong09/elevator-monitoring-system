"""Share the last JPEG between viewers of the same capture source."""
import threading


class PreviewCache:
    def __init__(self):
        self._lock = threading.Lock()
        self._key = None
        self._value = None

    def encode(self, marker, frame, encoder, *, max_width, quality):
        key = (marker, max_width, quality)
        with self._lock:
            if marker is not None and key == self._key:
                return self._value
            result = encoder(frame, max_width=max_width, quality=quality)
            if marker is not None and result[0] is not None:
                self._key, self._value = key, result
            return result
