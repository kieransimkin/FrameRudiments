"""Command line for editor-independent project import and parity evidence."""
import argparse
import json
from pathlib import Path
import sys
import wave
from zipfile import BadZipFile

from ..io import read_json
from . import importer_for, publish, registry, report
from .parity import compare


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    for name in ("inspect", "convert"):
        cmd = commands.add_parser(name)
        cmd.add_argument("source", type=Path)
        cmd.add_argument("--editor", choices=sorted(registry()))
        if name == "convert":
            cmd.add_argument("--media-map", required=True, type=Path)
            cmd.add_argument("--output", required=True, type=Path)
    cmd = commands.add_parser("compare")
    for name in ("reference-frames", "candidate-frames", "reference-audio", "candidate-audio",
                 "reference-fps", "candidate-fps"):
        cmd.add_argument("--" + name, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            result = {name: list(adapter.extensions) for name, adapter in registry().items()}
        elif args.command == "compare":
            result = compare(args.reference_frames, args.candidate_frames, args.reference_audio,
                             args.candidate_audio, reference_fps=args.reference_fps,
                             candidate_fps=args.candidate_fps)
        else:
            adapter = importer_for(args.source, args.editor)
            if args.command == "inspect":
                result = report(adapter.inspect(args.source))
            else:
                mapping = read_json(args.media_map)
                if not isinstance(mapping, dict) or any(not isinstance(v, str) for v in mapping.values()):
                    raise ValueError("Media map must map source UUID strings to local paths")
                media = {k: args.media_map.resolve().parent / v for k, v in mapping.items()}
                plan = adapter.compile(args.source, media)
                result = report(plan) if plan.blockers else publish(plan, args.output)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 2 if (args.command == "convert" and result["blockers"]
                     or args.command == "compare" and result["status"] != "exact-decoded-match") else 0
    except (ValueError, OSError, RuntimeError, TypeError, KeyError, ZeroDivisionError,
            BadZipFile, wave.Error, EOFError) as exc:
        print(f"FrameRudiments project import: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
