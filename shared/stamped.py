"""Date and time in front of every output line, so each robot's kip.log says when things happened. Used by BOTH robots.

stamp_output() covers everything Python prints, including the error text of a crash.
"""
import sys
import time


class Stamped:
    def __init__(self, stream):
        self.stream, self.line_start = stream, True

    def write(self, text):
        out = ""
        for piece in text.splitlines(keepends=True):
            if self.line_start and piece.strip():
                out += time.strftime("%Y-%m-%d %H:%M:%S  ")
            out += piece
            self.line_start = piece.endswith("\n")
        self.stream.write(out)
        return len(text)

    def __getattr__(self, name):                # flush, fileno, isatty, ...: the real stream's
        return getattr(self.stream, name)


def stamp_output():
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if not isinstance(stream, Stamped):
            setattr(sys, name, Stamped(stream))
