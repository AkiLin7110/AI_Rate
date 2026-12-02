"""SGD SORA dated-curve inputs; model nodes are not traded 1W quotes or CSA curves."""

from __future__ import annotations

import base64
import csv
import gzip
import hashlib
import json
from collections import defaultdict
from datetime import date, timedelta

from backend.market import fx_swap_backtest as bt
from backend.market.fx_swap_curves import dated_discount, matched_interval
from backend.market.fx_swap_verification import curve_nodes

SECURITY = "YCSW0527 Index"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_identity(receipt):
    if receipt.get("status") != "ok":
        raise ValueError("Unsuccessful curve identity request")
    records = [
        r
        for r in receipt["response"].get("rows", [])
        if r["security"].upper() == SECURITY.upper()
    ]
    if len(records) != 1:
        raise ValueError("Missing or duplicate curve identity")
    row = records[0]
    if (
        row.get("error")
        or row.get("errors")
        or row["fields"].get("NAME", "").upper() != "SGD OIS SORA"
        or row["fields"].get("CRNCY") != "SGD"
    ):
        raise ValueError("Curve is not confirmed as SGD OIS SORA")
    return row["fields"]


def decode_batch(response, expected_days):
    records = json.loads(
        gzip.decompress(base64.b64decode(response["body_gzip_base64"], validate=True))
    )
    if (
        not isinstance(records, list)
        or [r["day"] for r in records] != list(expected_days)
        or len(set(expected_days)) != len(expected_days)
    ):
        raise ValueError("Curve batch dates differ from request")
    return records


def dated_receipt(day, messages):
    date.fromisoformat(day)
    return dict(
        operation="reference_override",
        parameters=dict(
            securities=[SECURITY],
            fields=["INTEREST_RATE_CURVE_ANALYTICS"],
            overrides=[dict(fieldId="REFERENCE_DATE", value=day.replace("-", ""))],
        ),
        response=dict(messages=messages),
    )


def verified_nodes(receipt):
    nodes = curve_nodes(receipt)
    if not nodes or {r["security"].upper() for r in nodes} != {SECURITY.upper()}:
        raise ValueError("Missing SGD SORA historical curve")
    day = nodes[0]["curve_date"]
    # Exercise all duplicates and DF validity before keeping the short grid.
    dated_discount(
        nodes, day, (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    )
    return nodes


def read_curve_receipt(path, expected_day):
    receipt = json.loads(gzip.decompress(path.read_bytes()))
    actual = hashlib.sha256(
        json.dumps(receipt["response"], sort_keys=True).encode()
    ).hexdigest()
    if receipt.get("response_sha256") != actual:
        raise ValueError("Cached native curve response hash differs")
    nodes = verified_nodes(receipt)
    if {r["curve_date"] for r in nodes} != {expected_day}:
        raise ValueError("Cached curve date differs from requested day")
    return nodes


class SgdCurveBook:
    def __init__(self, nodes):
        self.nodes = defaultdict(list)
        for row in nodes:
            if row["security"].upper() != SECURITY.upper():
                raise ValueError("Wrong curve identity")
            self.nodes[row["curve_date"]].append(row)
        for day, values in self.nodes.items():
            anchor = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
            anchors = [r for r in values if r["term"] == "1D"]
            if not anchors or any(r["date"] != anchor for r in anchors):
                raise ValueError("Historical override lacks dated 1D corroboration")
            dated_discount(values, day, anchor)

    def interval(self, day, near, far):
        if day not in self.nodes:
            raise ValueError("Missing same-day SGD SORA curve: " + day)
        return matched_interval(self.nodes[day], day, near, far, 365)


def load_archive(directory):
    manifest = json.loads((directory / "manifest.json").read_text())
    if manifest["security"] != SECURITY or manifest["missing_dates"]:
        raise ValueError("SGD curve capture is incomplete or has wrong identity")
    for row in manifest["files"]:
        if digest(directory / row["file"]) != row["sha256"]:
            raise ValueError("SGD curve source hash differs: " + row["file"])
    verify_identity(json.loads((directory / "identity.json").read_text()))
    with (directory / "nodes.csv").open(encoding="utf-8-sig", newline="") as stream:
        nodes = [
            {
                **row,
                "discount_factor": float(row["discount_factor"]),
                "zero_rate": float(row["zero_rate"]),
            }
            for row in csv.DictReader(stream)
        ]
    book = SgdCurveBook(nodes)
    if set(book.nodes) != set(manifest["requested_dates"]):
        raise ValueError("Normalized SGD curve coverage differs from request")
    return book, manifest


class SgdCurveMarket(bt.ModelMarket):
    """Retain the old cash-ledger model, replacing SGD's flat 1M rate proxy.

    The matched near/far curve rate remains a flat funding/discount proxy inside
    that engine. It does not turn the engine into full CSA curve valuation.
    """

    def __init__(self, quotes, date_overrides, curve_book):
        super().__init__(quotes, date_overrides)
        self.curve_book = curve_book

    def rate(self, currency, day):
        if currency != "SGD":
            return super().rate(currency, day)
        near, far, _ = self.dates("USD/SGD", day)
        try:
            result = self.curve_book.interval(day, near, far)
        except ValueError as exc:
            raise bt.MarketGap(str(exc)) from exc
        return result["simple_rate"], SECURITY + " near/far DF", "1W_curve_DF"
