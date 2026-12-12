# SPDX-FileCopyrightText: 2020 PANGAEA (https://www.pangaea.de/)
#
# SPDX-License-Identifier: MIT

"""Parsing and harmonisation of spatial and temporal coverage information.

All collectors deliver coverage in one format:

* ``coverage_spatial``:  ``{"name": str | None, "coordinates": [west, south, east, north]}`` for a bounding box
  (also the envelope of a polygon or line) or ``[lon, lat]`` for a point; coordinates are floats in WGS84
  (GeoJSON order).
* ``coverage_temporal``: ``{"name": str | None, "start": str | None, "end": str | None}``; a single date has
  ``start == end``. Dates are kept as given (ISO 8601 strings).
"""

from __future__ import annotations

import json
import re

NUMBER_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
DATE_RE = re.compile(r"^[-+]?\d{4}(-\d{2}(-\d{2})?)?([T ][\d:.]+(Z|[+-]\d{2}:?\d{2})?)?$")
# numeric leaf elements whose meaning is given by the parent (ISO gco:Decimal, gco:Real, ...)
GENERIC_LEAF_NAMES = {"decimal", "real", "integer", "value", "#text"}
DCSV_SPATIAL_KEYS = ["westlimit", "eastlimit", "southlimit", "northlimit", "east", "north"]
DCSV_TEMPORAL_KEYS = ["start", "end"]


def _local(name) -> str:
    return re.split(r"[}:#]", str(name))[-1].lower()


def _to_float(value):
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


class CoverageHelper:
    """Collects coverage information (spatial, temporal) from structured or semi-structured metadata fields."""

    def __init__(self, coverage=None, type=None):
        self.coverage = coverage
        self.type = type

    # ------------------------------------------------------------------ geometry builders
    @staticmethod
    def bbox(west, south, east, north):
        coords = [_to_float(c) for c in (west, south, east, north)]
        return coords if None not in coords else None

    @staticmethod
    def point(lon, lat):
        coords = [_to_float(lon), _to_float(lat)]
        return coords if None not in coords else None

    @staticmethod
    def envelope(pairs):
        """[[lon, lat], ...] -> point (one pair) or bounding box [west, south, east, north]."""
        pairs = [p for p in pairs if p and None not in p]
        if not pairs:
            return None
        if len({tuple(p) for p in pairs}) == 1:
            return list(pairs[0])
        lons = [p[0] for p in pairs]
        lats = [p[1] for p in pairs]
        return [min(lons), min(lats), max(lons), max(lats)]

    @staticmethod
    def pairs(numbers, lat_first=False):
        nums = [_to_float(n) for n in numbers]
        nums = [n for n in nums if n is not None]
        pairs = [nums[i : i + 2] for i in range(0, len(nums) - 1, 2)]
        return [[p[1], p[0]] for p in pairs] if lat_first else pairs

    @staticmethod
    def spatial_entry(coordinates=None, name=None):
        entry = {}
        if name not in (None, ""):
            entry["name"] = str(name).strip()
        if coordinates:
            entry["coordinates"] = coordinates
        return entry or None

    @staticmethod
    def temporal_entry(start=None, end=None, name=None):
        entry = {}
        if start not in (None, ""):
            entry["start"] = str(start).strip()
        if end not in (None, ""):
            entry["end"] = str(end).strip()
        if name not in (None, ""):
            entry["name"] = str(name).strip()
        return entry or None

    # ------------------------------------------------------------------ text formats
    def parse_dcsv(self, value=None):
        """Parse a DCSV encoded DCMI Box, Point or Period
        (https://www.dublincore.org/specifications/dublin-core/dcmi-dcsv/).

        Returns ``{"type": "spatial"|"temporal", "entry": {...}}`` or False if the value is no DCSV.
        """
        value = self.coverage if value is None else value
        dcsv = {}
        for component in str(value).split(";"):
            key_value = component.split("=", 1)
            if len(key_value) == 2 and key_value[0].strip():
                dcsv[key_value[0].strip().lower()] = key_value[1].strip()
        if not dcsv:
            return False
        name = dcsv.get("name")
        if any(key in dcsv for key in DCSV_SPATIAL_KEYS):
            if all(key in dcsv for key in ["westlimit", "eastlimit", "southlimit", "northlimit"]):
                coords = self.bbox(dcsv["westlimit"], dcsv["southlimit"], dcsv["eastlimit"], dcsv["northlimit"])
            else:
                coords = self.point(dcsv.get("east"), dcsv.get("north"))
            return {"type": "spatial", "entry": self.spatial_entry(coords, name)}
        if any(key in dcsv for key in DCSV_TEMPORAL_KEYS):
            return {"type": "temporal", "entry": self.temporal_entry(dcsv.get("start"), dcsv.get("end"), name)}
        if name:
            return {"type": self.type, "entry": {"name": name}}
        return False

    @classmethod
    def parse_wkt(cls, wkt):
        """WKT (optionally with a GeoSPARQL CRS IRI prefix) or GeoJSON geometry -> point or bounding box."""
        text = str(wkt).strip()
        lat_first = False
        crs = re.match(r"^<([^>]+)>\s*(.*)$", text, re.DOTALL)
        if crs:
            # EPSG:4326 has latitude first, CRS84 (the GeoSPARQL default) longitude first
            lat_first = "4326" in crs.group(1) and "CRS84" not in crs.group(1).upper()
            text = crs.group(2)
        if text.startswith("{"):
            try:
                coords = json.loads(text).get("coordinates")
            except (ValueError, AttributeError):
                return None
            flat = []

            def _walk(c):
                if isinstance(c, list) and c and not isinstance(c[0], list):
                    flat.append(c[:2])
                elif isinstance(c, list):
                    for cc in c:
                        _walk(cc)

            _walk(coords)
            return cls.envelope([[_to_float(p[0]), _to_float(p[1])] for p in flat if len(p) >= 2])
        match = re.match(r"^\s*([A-Za-z]+)\s*(?:Z|M|ZM)?\s*\((.*)\)\s*$", text, re.DOTALL)
        if not match:
            return None
        kind = match.group(1).upper()
        numbers = NUMBER_RE.findall(match.group(2))
        if kind == "ENVELOPE":  # CQL / OGC: ENVELOPE(minx, maxx, maxy, miny)
            if len(numbers) == 4:
                west, east, north, south = numbers
                if lat_first:
                    west, east, north, south = south, north, east, west
                return cls.bbox(west, south, east, north)
            return None
        # every coordinate tuple: first two numbers (Z/M values are dropped)
        tuples = [NUMBER_RE.findall(t) for t in re.split(r",|\)\s*,?\s*\(", match.group(2))]
        pairs = [t[:2] for t in tuples if len(t) >= 2]
        if lat_first:
            pairs = [[p[1], p[0]] for p in pairs]
        return cls.envelope([[_to_float(p[0]), _to_float(p[1])] for p in pairs])

    @classmethod
    def parse_temporal_text(cls, text, name=None):
        """ISO 8601 interval ('2023-01-01/2023-12-31', '../2023'), DCSV period, single date or free text."""
        value = str(text).strip()
        if not value:
            return None
        dcsv = cls(value, "temporal").parse_dcsv()
        if dcsv and dcsv.get("type") == "temporal":
            return dcsv.get("entry")
        if "/" in value and not value.startswith(("http://", "https://")):
            start, end = (part.strip() for part in value.split("/", 1))
            return cls.temporal_entry(None if start in ("..", "") else start, None if end in ("..", "") else end, name)
        if DATE_RE.match(value):
            return cls.temporal_entry(value, value, name)
        # free text, e.g. 'Holocene' or '2023-01-01 2023-12-31'
        dates = [d for d in value.split() if DATE_RE.match(d)]
        if len(dates) == 2:
            return cls.temporal_entry(dates[0], dates[1], name)
        return cls.temporal_entry(name=name or value)

    @classmethod
    def parse_spatial_text(cls, text):
        """DCSV box/point, WKT or GeoJSON literal; anything else is taken as a place name."""
        value = str(text).strip()
        if not value:
            return None
        dcsv = cls(value, "spatial").parse_dcsv()
        if dcsv and dcsv.get("type") == "spatial":
            return dcsv.get("entry")
        geometry = cls.parse_wkt(value)
        if geometry:
            return cls.spatial_entry(geometry)
        return cls.spatial_entry(name=value)

    # ------------------------------------------------------------------ structured formats (XML, JSON)
    @staticmethod
    def _xml_leaves(element):
        """(names from the leaf up to the given element, text, attributes) for all leaf texts of an lxml element."""
        for node in element.iter():
            if not isinstance(node.tag, str):
                continue
            text = (node.text or "").strip()
            if len(node) == 0 and text:
                names = []
                current = node
                while current is not None:
                    names.append(_local(current.tag))
                    if current is element:
                        break
                    current = current.getparent()
                srs = ""
                current = node
                while current is not None and not srs:
                    srs = current.get("srsName") or ""
                    current = current.getparent()
                yield names, text, srs

    @staticmethod
    def _json_leaves(obj, names=()):
        if isinstance(obj, dict):
            for key, value in obj.items():
                yield from CoverageHelper._json_leaves(value, (_local(key), *names))
        elif isinstance(obj, list):
            for value in obj:
                yield from CoverageHelper._json_leaves(value, names)
        elif obj not in (None, ""):
            yield list(names), str(obj), ""

    @classmethod
    def _spatial_from_leaves(cls, leaves):
        bounds, pairs, lon, lat, positions = {}, [], None, None, []
        for names, text, srs in leaves:
            name = names[0]
            if name in GENERIC_LEAF_NAMES and len(names) > 1:
                name = names[1]
            for direction in ("west", "east", "south", "north"):
                if direction in name:
                    bounds[direction] = text
                    break
            else:
                if "longitude" in name or name in ("lon", "long"):
                    lon = text
                elif "latitude" in name or name == "lat":
                    lat = text
                elif name in ("poslist", "pos", "coordinates"):
                    lat_first = not srs or ("4326" in srs and "crs84" not in srs.lower())
                    positions.extend(cls.pairs(NUMBER_RE.findall(text), lat_first=lat_first))
                if lon is not None and lat is not None:
                    pairs.append([_to_float(lon), _to_float(lat)])
                    lon, lat = None, None
        if len(bounds) == 4:
            return cls.bbox(bounds["west"], bounds["south"], bounds["east"], bounds["north"])
        return cls.envelope(pairs or positions)

    @classmethod
    def spatial_from_xml(cls, element):
        coords = cls._spatial_from_leaves(cls._xml_leaves(element))
        if coords is None and len(element) == 0 and element.text:
            # DataCite 3: <geoLocationPoint>lat lon</geoLocationPoint>, <geoLocationBox>S W N E</geoLocationBox>
            nums = NUMBER_RE.findall(element.text)
            if len(nums) == 2:
                coords = cls.point(nums[1], nums[0])
            elif len(nums) == 4:
                coords = cls.bbox(nums[1], nums[0], nums[3], nums[2])
        return coords

    @classmethod
    def spatial_from_dict(cls, obj):
        return cls._spatial_from_leaves(cls._json_leaves(obj))

    @classmethod
    def _temporal_from_leaves(cls, leaves):
        start, end, single = None, None, []
        for names, text, _srs in leaves:
            joined = " ".join(names)
            if "begin" in joined or "start" in joined:
                start = start or text
            elif "end" in joined:
                end = end or text
            elif DATE_RE.match(text) or "/" in text:
                single.append(text)
        if start or end:
            return cls.temporal_entry(start, end)
        if single:
            return cls.parse_temporal_text(single[0])
        return None

    @classmethod
    def temporal_from_xml(cls, element, attribute=None):
        if attribute:
            value = element.get(attribute)
            if not value:
                return None
            event = str(element.get("event") or "").lower()  # DDI timePrd/collDate
            if event == "start":
                return {"start": value}
            if event == "end":
                return {"end": value}
            return cls.parse_temporal_text(value)
        if len(element) == 0:
            return cls.parse_temporal_text(element.text or "")
        return cls._temporal_from_leaves(cls._xml_leaves(element))

    @classmethod
    def temporal_from_dict(cls, obj):
        if isinstance(obj, str):
            return cls.parse_temporal_text(obj)
        return cls._temporal_from_leaves(cls._json_leaves(obj))

    @staticmethod
    def merge_periods(entries):
        """Join a start-only entry with a directly following end-only entry (DDI timePrd event=start/end)."""
        merged = []
        for entry in entries:
            if not entry:
                continue
            if merged and set(entry) <= {"end", "name"} and "start" in merged[-1] and "end" not in merged[-1]:
                merged[-1].update(entry)
            else:
                merged.append(dict(entry))
        return merged
