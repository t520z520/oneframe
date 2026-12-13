"""Compare a paced callback stream to three observations over the same interval."""
import time

from oneframe import Display


def trial(hz, seconds=3):
    with Display(320, 320) as display:
        display.launch("weston-simple-shm")
        display.wait_mapped()
        before = display.stats()
        start = time.monotonic()
        missed = 0
        images = set()
        for i in range(1, seconds * hz + 1):
            time.sleep(max(0, start + i / hz - time.monotonic()))
            if i % hz == 0:
                png, fresh = display.observe()
                images.add(png)
            else:
                fresh = display.step()
            missed += not fresh
        end = display.stats()
        print(f"{hz} Hz, {time.monotonic()-start:.3f}s",
              *(f"{key}={end[key]-before[key]}" for key in ("callbacks", "buffers", "captures")),
              f"distinct_pngs={len(images)} missed={missed}")


if __name__ == "__main__":
    trial(60)
    trial(1)
