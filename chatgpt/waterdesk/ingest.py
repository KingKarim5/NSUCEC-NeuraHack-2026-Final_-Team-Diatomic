"""Load the organizer's archive directly. Generated observations stay distinguishable."""
import csv
import io
import json
import math
import re
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath
from zipfile import ZipFile

TABLES = ("dma_master", "dma_metrics", "pressure_events", "work_orders",
          "citizen_reports", "critical_sites", "crews", "landmark_gazetteer")
SCENARIOS = {"Base": "Baseline", "A": "Billing spike", "B": "Report flood",
             "C": "Stale pressure", "B+C": "Flood + stale pressure",
             "D": "Combined stress", "E": "Case closure"}
START = "2025-12-01T18:00:00Z"


def instant(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or "T" not in value:
        raise ValueError("UTC offset required")
    return parsed.astimezone(timezone.utc)


def stamp(dt):
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z")


def validate(value, rule, field="record"):
    """Implement the constraints used by the ten supplied schemas (offline)."""
    kinds = rule.get("type", [])
    kinds = [kinds] if isinstance(kinds, str) else kinds
    kind = {str: "string", float: "number", int: "integer", dict: "object",
            list: "array", type(None): "null"}.get(type(value), "invalid")
    if kinds and kind not in kinds and not (kind == "integer" and "number" in kinds):
        raise ValueError(f"{field}: wrong type")
    if "enum" in rule and value not in rule["enum"]:
        raise ValueError(f"{field}: unsupported value")
    if value is None:
        return
    if isinstance(value, dict):
        for key in rule.get("required", []):
            if key not in value or value[key] is None:
                raise ValueError(f"{key}: required")
        for key, spec in rule.get("properties", {}).items():
            if key in value:
                validate(value[key], spec, key)
    elif isinstance(value, list):
        for item in value:
            validate(item, rule["items"], field)
    elif isinstance(value, str):
        if len(value) > rule.get("maxLength", math.inf) or not re.fullmatch(rule.get("pattern", r"(?s:.*)"), value):
            raise ValueError(f"{field}: invalid text")
        if rule.get("format") == "date-time":
            try:
                instant(value)
            except ValueError:
                raise ValueError(f"{field}: invalid timestamp") from None
    elif not math.isfinite(value) or value < rule.get("minimum", -math.inf):
        raise ValueError(f"{field}: outside allowed range")


class Pack:
    def __init__(self, path):
        with ZipFile(path) as archive:
            self.files = {n.removeprefix("Data_Pack/"): archive.read(n).decode("utf-8-sig")
                          for n in archive.namelist() if n.startswith("Data_Pack/") and not n.endswith("/")}
        self.schemas = {PurePosixPath(n).name.split(".")[0]: json.loads(v)
                        for n, v in self.files.items() if n.startswith("schemas/")}
        self.ids = set()
        self.base = {}
        for table in TABLES:
            self.base[table] = self.rows("samples/" + table + ".csv", table)
            if table == "dma_master":
                self.ids = {r["dma_id"] for r in self.base[table]}
        self.generated = self.history()
        self.base["dma_metrics"] += self.generated

    def record(self, raw, table):
        rule = self.schemas[table]
        row = {}
        for key, val in raw.items():
            if key not in rule["properties"] or key == "ground_truth_tag":
                continue
            types = rule["properties"][key].get("type", [])
            if val in ("", "null"):
                val = None
            elif key == "data_quality_flags":
                val = val.split("|")
            elif "integer" in types or "number" in types:
                try:
                    val = int(val) if "integer" in types else float(val)
                except ValueError:
                    raise ValueError(f"{key}: invalid number") from None
            row[key] = val
        validate(row, rule)
        self.check_dma(row, table)
        return row

    def check_dma(self, row, table):
        key = row.get("dma_id") or row.get("dma_id_hint")
        if key and table != "dma_master" and key not in self.ids:
            raise ValueError("dma_id: unknown district")

    def rows(self, filename, table):
        records = []
        for i, raw in enumerate(csv.DictReader(io.StringIO(self.files[filename])), 2):
            row = self.record(raw, table)
            row["source"] = f"{filename} · row {i}"
            records.append(row)
        return records

    def invalid_fixture(self):
        results = []
        for i, raw in enumerate(csv.DictReader(io.StringIO(self.files["samples/invalid_ingest.csv"])), 2):
            try:
                self.record(raw, "dma_metrics")
                reason = None
            except ValueError as exc:
                reason = str(exc)
            results.append({"row": i, "rejected": reason is not None, "reason": reason})
        return results

    def history(self):
        result = []
        for district in sorted(self.ids):
            anchor = min((r for r in self.base["dma_metrics"] if r["dma_id"] == district), key=lambda r: r["ts"])
            for day in range(28, 0, -1):
                factor = 1 + .025 * math.sin(day * 2 * math.pi / 7)
                row = {key: round(anchor[key] * factor, 3) for key in
                       ("metered_consumption_kl", "night_flow_kl_h", "inflow_kl")}
                row.update(dma_id=district, ts=stamp(instant(anchor["ts"]) - timedelta(days=day)),
                           data_quality_flags=["estimated"], source="Generated · weekly anchor model", generated=True)
                result.append(row)
        return result

    def replay(self, name):
        if name not in SCENARIOS:
            raise ValueError("Unknown replay")
        data = deepcopy(self.base)
        data.update(sensors=[], flags=[], closure=None, as_of=START, scenario=name)
        for letter in ([] if name == "Base" else name.split("+")):
            for path, payload in sorted(self.files.items()):
                if not path.startswith("scenarios/scenario_" + letter.lower() + "_"):
                    continue
                if path.endswith(".csv"):
                    table = "citizen_reports" if "citizen_reports" in path else "dma_metrics"
                    rows = self.rows(path, table)
                    data[table].extend(rows)
                    data["as_of"] = max([data["as_of"]] + [r["ts"] for r in rows])
                    continue
                obj = json.loads(payload)
                validate(obj, self.schemas[PurePosixPath(path).stem])
                if "sensors" in obj:
                    for row in obj["sensors"] + obj["dma_metric_overlay"]:
                        self.check_dma(row, "scenario")
                        row["source"] = path
                    data.update(sensors=obj["sensors"], flags=obj["dma_metric_overlay"])
                else:
                    if obj["wo_id"] not in {r["wo_id"] for r in data["work_orders"]}:
                        raise ValueError("Unknown work order")
                    data["closure"] = dict(obj, source=path)
        return data

