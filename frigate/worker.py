"""Optional on-demand OpenVINO worker in the stock Frigate image, with no network.

The only accepted messages are a ping, a synthetic benchmark, and a single
300 x 300 BGR frame. Paths, camera credentials and JPEGs never cross this socket.
"""
import json
import os
from pathlib import Path
import socket
import statistics
import sys
import time

SOCKET = Path('/exchange/infer.sock')
MODEL = '/openvino-model/ssdlite_mobilenet_v2.xml'
LABELS = {1: 'person', 3: 'car', 4: 'motorcycle', 6: 'bus', 8: 'truck', 17: 'cat', 18: 'dog'}
SIZE = 300 * 300 * 3


class Detector:
    def __init__(self):
        import numpy as np
        import openvino as ov
        self.np = np
        self.core = ov.Core()
        model = self.core.read_model(MODEL)
        self.model = self.core.compile_model(model, 'CPU', {
            'INFERENCE_NUM_THREADS': 1, 'NUM_STREAMS': 1, 'PERFORMANCE_HINT': 'LATENCY'})
        self.layout = tuple(self.model.input().shape)
        if self.layout not in ((1, 300, 300, 3), (1, 3, 300, 300)):
            raise ValueError('unsupported model input')
        self.dtype = self.model.input().get_element_type().to_dtype()
        self.req = self.model.create_infer_request()

    def detect(self, raw):
        frame = self.np.frombuffer(raw, dtype=self.np.uint8).reshape((1, 300, 300, 3))
        if self.layout[1] == 3:
            frame = frame.transpose((0, 3, 1, 2))
        frame = self.np.ascontiguousarray(frame, dtype=self.dtype)
        output = self.req.infer([frame])[0]
        scores = {}
        for det in output.reshape(-1, 7):
            if det[0] < 0:
                break
            name, confidence = LABELS.get(int(det[1])), float(det[2])
            if name and 0 < confidence <= 1:
                scores[name] = max(scores.get(name, 0), round(confidence, 4))
        return scores

    def bench(self):
        # Warm up on reproducible synthetic inputs. Never open a camera for a test.
        samples = self.np.random.default_rng(42).integers(0, 256, (4, SIZE), dtype=self.np.uint8)
        durations = []
        for i in range(19):
            start = time.monotonic()
            self.detect(samples[i % 4])
            if i >= 3:
                durations.append(1000 * (time.monotonic() - start))
        return {'medianMs': round(statistics.median(durations), 2),
                'p95Ms': round(max(durations), 2), 'samples': len(durations)}


def serve():
    os.umask(0o077)
    if SOCKET.is_socket():
        try:
            with socket.socket(socket.AF_UNIX) as probe:
                probe.connect(str(SOCKET))
            raise RuntimeError('worker already active')
        except ConnectionRefusedError:
            SOCKET.unlink()
    model = None
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(SOCKET))
        listener.listen(4)
        print('Viora OpenVINO worker ready', flush=True)
        while True:
            conn, _ = listener.accept()
            with conn:
                conn.settimeout(4)
                try:
                    with conn.makefile('rb') as stream:
                        cmd = stream.read(1)
                        if cmd == b'P':
                            result = {'ready': True, 'protocol': 1}
                        elif cmd in (b'B', b'F'):
                            raw = stream.read(SIZE) if cmd == b'F' else None
                            if raw is not None and len(raw) != SIZE:
                                continue
                            if model is None:
                                model = Detector()
                            result = model.bench() if raw is None else {'scores': model.detect(raw)}
                        else:
                            continue
                    conn.sendall(json.dumps(result, allow_nan=False).encode('ascii') + b'\n')
                except Exception as exc:
                    # No data from a frame or request is logged.
                    print('Request failed:', type(exc).__name__, flush=True)
                    try:
                        conn.sendall(b'{"error":true}\n')
                    except OSError:
                        pass


def health():
    """Probe the real exchange without loading the model or touching a camera."""
    with socket.socket(socket.AF_UNIX) as probe:
        probe.settimeout(4)
        probe.connect(str(SOCKET))
        probe.sendall(b'P')
        if json.loads(probe.makefile('rb').readline(200)) != {'ready': True, 'protocol': 1}:
            raise RuntimeError('invalid OpenVINO worker response')


if __name__ == '__main__':
    if sys.argv[1:] == ['--health']:
        health()
    else:
        serve()
