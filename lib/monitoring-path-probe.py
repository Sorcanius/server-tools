#!/usr/bin/python3 -IBS
"""One read-only path metadata probe with stable exit codes."""
import os
import sys


def main(args):
    # Delegation may only target an unprivileged identity, including when
    # a local account name is unexpectedly reassigned to UID 0.
    if len(args) == 2 and args[0] == "--unprivileged":
        if os.geteuid() == 0:
            return 11
        args = args[1:]
    if len(args) != 1 or not os.path.isabs(args[0]):
        return 2
    try:
        os.stat(args[0])
    except (FileNotFoundError, NotADirectoryError):
        return 10
    except OSError:
        return 11
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
