"""Use one accepted pair for offline regression tests. Original files stay read-only."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from verify_servo import verify


def check(files):
    verify(*files)
    original = [path.read_bytes() for path in files]
    count = 0
    with TemporaryDirectory() as temp:
        staged = [Path(temp) / str(i) for i in range(4)]
        for path, data in zip(staged, original):
            path.write_bytes(data)

        def reject(i, rows):
            nonlocal count
            staged[i].write_text("\n".join(rows) + "\n", encoding="utf-8")
            try:
                verify(*staged)
            except ValueError:
                count += 1
            else:
                raise RuntimeError(f"Invalid trace accepted after {count} rejections")
            finally:
                staged[i].write_bytes(original[i])

        for i, data in enumerate(original):
            lines = data.decode("utf-8-sig").splitlines()
            reject(i, lines[:-1])
            reject(i, lines + lines[-2:])
            if i % 2 == 0:
                # Mutate each channel after the common prefix.
                for column in range(13):
                    bad = lines.copy()
                    k = 1 + (len(lines)-2)//2
                    row = bad[k].split(",")
                    row[column] = str(float(row[column]) + 0.25)
                    bad[k] = ",".join(row)
                    reject(i, bad)
                reject(i, [lines[0].replace("echo_N", "drive_N"), *lines[1:]])
                reject(i, [*lines[:-1], lines[-1].replace("0.8,", "nan,", 1)])
            else:
                reject(i, [*lines[:2], "1 WRONG 1", *lines[3:]])
                reject(i, [*lines[:4], *lines[6:]])
                # Simulate a magnitude-only force sensor on the braking segment.
                bad = lines.copy()
                k = next(j for j in range(5, len(bad), 2) if float(bad[j].split()[1]) < -1)
                fields = bad[k].split()
                fields[1] = fields[1].lstrip("-")
                bad[k] = " ".join(fields)
                reject(i, bad)
                # Corrupt a hold point and keep every macro-step unchanged.
                k = next(j for j in range(4, len(lines), 2)
                         if 0.0199 < float(lines[j]) < 0.020)
                reject(i, [*lines[:k], *lines[k+2:]])
                reject(i, [*lines[:k+1], "1 0 0 0 0 0", *lines[k+2:]])
        try:
            verify(*staged[2:], *staged[:2])
        except ValueError:
            count += 1
        else:
            raise RuntimeError("Reversed test arms accepted")
    print(f"Verified a positive pair and rejected {count} mutated cases")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs=4, type=Path, metavar="PATH")
    check(parser.parse_args().files)
