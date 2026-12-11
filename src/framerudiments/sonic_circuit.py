"""Authored signal routes with source-timed, launch-latched packets."""

from bisect import bisect_right
from functools import lru_cache
import re

from .io import fields, number
from .note_view_support import text
from .sonic_stage_track import StageTrack

EPS = 1e-9
MAX_HITS = 96
MAX_PACKETS = 128
IDENT = re.compile(r"[a-z][a-z0-9_]{0,31}")


def identity(value, description):
    if not isinstance(value, str) or not IDENT.fullmatch(value):
        raise ValueError(f"{description} needs a lowercase alphanumeric id (underscores allowed)")
    return value


class CircuitAtlas:
    def __init__(self, project, config, stages, names, events, seed):
        fields(config, {"nodes", "routes", "labels", "afterglow_seconds", "reactive"}, "circuit atlas")
        node_rows, route_rows = config.get("nodes"), config.get("routes")
        if not isinstance(node_rows, list) or not 2 <= len(node_rows) <= 32:
            raise ValueError("Circuit Atlas needs 2..32 authored nodes")
        if not isinstance(route_rows, list) or not 1 <= len(route_rows) <= 24:
            raise ValueError("Circuit Atlas needs 1..24 authored routes")
        self.labels = config.get("labels", bool(project.font_ref))
        self.reactive = config.get("reactive", True)
        if type(self.labels) is not bool or self.labels and not project.font_ref:
            raise ValueError("Circuit Atlas labels need a boolean and a pinned font")
        if type(self.reactive) is not bool:
            raise ValueError("Circuit Atlas reactive must be a boolean")
        if not names:
            raise ValueError("Circuit Atlas needs named, pinned peak lanes")
        self.names, self.events = tuple(names), events
        self.times = tuple(event[0] for event in events)
        self.afterglow = number(
            config.get("afterglow_seconds", 0.22), "Circuit afterglow", minimum=0.02, maximum=0.8
        )
        nodes, seen, locations = [], set(), set()
        for row in node_rows:
            fields(row, {"id", "label", "at"}, "circuit node")
            node = identity(row.get("id"), "Circuit node")
            at = row.get("at")
            if node in seen or not isinstance(at, list) or len(at) != 2:
                raise ValueError("Circuit nodes need distinct ids and two normalized coordinates")
            xy = tuple(number(v, "Circuit node coordinate", minimum=0.055, maximum=0.945) for v in at)
            if xy in locations:
                raise ValueError("Circuit node coordinates must be distinct")
            nodes.append(dict(id=node, label=text(row.get("label", node), "Circuit node label", 32), at=xy))
            seen.add(node)
            locations.add(xy)
        routes, route_ids = [], set()
        self.by_lane = [[] for _ in names]
        parameters = dict(traces=(0.75, 0.0, 2.0), glow=(0.9, 0.0, 2.0))
        for row in route_rows:
            fields(row, {"id", "lane", "via", "travel_seconds", "gain"}, "circuit route")
            route = identity(row.get("id"), "Circuit route")
            lane = row.get("lane")
            path = row.get("via")
            if route in route_ids or not isinstance(lane, str) or lane not in names:
                raise ValueError("Circuit routes need unique ids and existing peak lane names")
            if (
                not isinstance(path, list)
                or not 2 <= len(path) <= 12
                or any(not isinstance(node, str) or node not in seen for node in path)
                or len(set(path)) != len(path)
            ):
                raise ValueError("Circuit route via must name 2..12 distinct existing nodes")
            duration = number(
                row.get("travel_seconds", 0.7), "Circuit travel time", minimum=0.05, maximum=2.5
            )
            gain = number(row.get("gain", 1), "Circuit route gain", minimum=0, maximum=1)
            index = names.index(lane)
            self.by_lane[index].append(len(routes))
            routes.append(dict(id=route, lane=index, via=tuple(path), travel_seconds=duration))
            parameters["route_" + route] = (gain, 0.0, 1.0)
            route_ids.add(route)
        self.routes = tuple(routes)
        self.lookback = max(r["travel_seconds"] for r in routes) + self.afterglow
        self.stage = StageTrack(project, stages, parameters)
        self._launch_at = lru_cache(maxsize=2048)(self._launch)
        from .sonic_circuit_art import CircuitArt

        self.art = CircuitArt(
            tuple(nodes), self.routes, project.font_ref["path"] if self.labels else None, seed
        )
        self.evidence = dict(
            nodes=nodes,
            routes=[dict(row, lane=names[row["lane"]]) for row in routes],
            stage_track=self.stage.evidence,
            afterglow_seconds=self.afterglow,
            reactive=self.reactive,
            policy="route gains latched at the original audio peak; a cue cannot reroute an in-flight packet",
            packet_budget=MAX_PACKETS,
            hit_budget=MAX_HITS,
        )

    def _launch(self, when, lane):
        state = self.stage.at(when)["state"]
        return tuple(
            (i, state["route_" + self.routes[i]["id"]])
            for i in self.by_lane[lane]
            if state["route_" + self.routes[i]["id"]] > 0
        )

    def at(self, now):
        stage = self.stage.at(now)
        gains = tuple(stage["state"]["route_" + route["id"]] for route in self.routes)
        start = bisect_right(self.times, now - self.lookback)
        end = bisect_right(self.times, now + EPS)
        hit_start = max(start, end - MAX_HITS)
        packets = []
        if self.reactive:
            for when, lane, strength in self.events[hit_start:end]:
                age = max(0.0, now - when)
                for index, gain in self._launch_at(when, lane):
                    duration = self.routes[index]["travel_seconds"]
                    if age + EPS >= duration + self.afterglow:
                        continue
                    arrived = max(0.0, age - duration) if age + EPS >= duration else None
                    progress = 1.0 if arrived is not None else age / duration
                    packets.append((when, index, progress, strength * gain, arrived, gain))
        visual = packets[-MAX_PACKETS:]
        report = dict(
            stage=stage,
            route_gains={r["id"]: g for r, g in zip(self.routes, gains)},
            omitted_hits=max(0, hit_start - start) if self.reactive else 0,
            omitted_packets=len(packets) - len(visual),
            packets=[
                dict(
                    route=self.routes[i]["id"],
                    lane=self.names[self.routes[i]["lane"]],
                    launch_source_seconds=when,
                    arrival_source_seconds=when + self.routes[i]["travel_seconds"],
                    progress=progress,
                    phase="arrived" if arrived is not None else "travel",
                    strength=strength,
                    latched_gain=gain,
                )
                for when, i, progress, strength, arrived, gain in visual
            ],
        )
        return (
            report,
            gains,
            tuple((i, progress, strength, arrived) for _, i, progress, strength, arrived, _ in visual),
        )

    def draw(self, canvas, ctx, bands, palette):
        report, gains, packets = self.at(ctx.source_seconds)
        self.art.draw(
            canvas,
            palette,
            gains,
            packets,
            bands if self.reactive else (0.0, 0.0, 0.0),
            {k: report["stage"]["state"][k] for k in ("traces", "glow")},
        )
        return report
