"""Small, explicitly non-official projection of the legacy central-bank desk analysis."""

import hashlib
import json

from backend.storage.sqlite_store import ROOT

STANCE_VALUE = {"hawkish": 1.0, "neutral": 0.0, "dovish": -1.0, "unclassified": 0.0}
FOCUS_LABELS = {
    "inflation": "通膨",
    "employment": "就業",
    "growth": "成長",
    "wages": "薪資",
    "policy": "政策溝通／既有政策路徑",
}


def _stance_label(score):
    if score >= 0.20:
        return "偏鷹"
    if score <= -0.20:
        return "偏鴿"
    return "中性／分歧"


def _scenarios(code, dominant):
    assets = {
        "US": ("美債", "美元", "2Y／SOFR"),
        "UK": ("英債", "英鎊", "2Y Gilt／SONIA"),
        "EA": ("德債與歐元區公債", "歐元", "2Y Schatz／€STR"),
    }
    bonds, currency, front_end = assets[code]
    return [
        {
            "id": "hawkish",
            "title": "偏鷹意外",
            "trigger": f"{FOCUS_LABELS[dominant]}高於央行容忍區間，且投票／措辭確認反應門檻上移。",
            "policy_path": "市場增加升息或延後降息定價。",
            "front_end": f"{front_end} 殖利率上行，通常反應最快。",
            "long_end": f"{bonds}長端由通膨補償與期限溢價決定；方向多為上行，但幅度未必大於短端。",
            "curve": "基準情境為熊市趨平；若同時伴隨財政供給／QT 衝擊，可能改為熊市趨陡。",
            "fx": f"相對政策利差擴大時，{currency}傾向走強。",
        },
        {
            "id": "dovish",
            "title": "偏鴿意外",
            "trigger": "成長或就業顯著轉弱，或通膨回落速度快於央行預期，且委員會訊號轉向風險管理。",
            "policy_path": "市場增加降息或提前降息定價。",
            "front_end": f"{front_end} 殖利率下行，通常反應最快。",
            "long_end": f"{bonds}長端視衰退風險與期限溢價而定；純需求衝擊通常下行。",
            "curve": "基準情境為牛市趨陡；若通膨同步快速下滑，亦可能全曲線平行下移。",
            "fx": f"相對政策利差收窄時，{currency}傾向走弱。",
        },
        {
            "id": "supply",
            "title": "供給型通膨／縮表衝擊",
            "trigger": "通膨上行但成長下行，或 QT／發債供給使期限溢價上升。",
            "policy_path": "反應函數出現衝突：短端取決於央行是否優先壓制通膨，長端更受供給與期限溢價主導。",
            "front_end": f"{front_end} 方向取決於政策可信度與委員會取捨。",
            "long_end": f"{bonds}長端殖利率與波動率偏上行。",
            "curve": "較偏向熊市趨陡；不能沿用一般成長衝擊的牛市趨陡規則。",
            "fx": f"{currency}方向不固定，需比較實質利差與風險溢價。",
        },
    ]


def central_bank_analysis():
    source = json.loads(
        (ROOT / "config" / "central_banks.json").read_text(encoding="utf-8")
    )
    banks = {}
    for bank in source.get("banks", []):
        code = bank["country"]
        officials = []
        numerator = denominator = 0.0
        counts = {"hawkish": 0, "neutral": 0, "dovish": 0, "unclassified": 0}
        for row in bank.get("officials", []):
            stance = row.get("stance", "unclassified")
            counts[stance] = counts.get(stance, 0) + 1
            vote_weight = 1.25 if row.get("voting") else 1.0
            numerator += STANCE_VALUE.get(stance, 0.0) * vote_weight
            denominator += vote_weight
            identity = f'{code}|{row.get("name", "")}|{row.get("role", "")}'
            officials.append(
                {
                    "id": hashlib.sha256(identity.encode()).hexdigest()[:16],
                    "name": row.get("name", ""),
                    "role": row.get("role", ""),
                    "voting": bool(row.get("voting")),
                    "stance": stance,
                    "signal": row.get("signal", ""),
                    "evidence_date": row.get("evidence_date", ""),
                    "source_url": row.get("source_url", ""),
                }
            )
        score = round(numerator / denominator, 3) if denominator else 0.0
        reaction = bank.get("reaction_function", {})
        weights = reaction.get("weights", {})
        dominant = max(weights, key=weights.get) if weights else "policy"
        banks[code] = {
            "name": bank.get("bank", code),
            "committee": bank.get("committee", ""),
            "officials": officials,
            "stance_counts": counts,
            "stance_score": score,
            "stance_label": _stance_label(score),
            "reaction_function": {
                "methodology": reaction.get("methodology", ""),
                "weights": weights,
                "as_of": reaction.get("as_of", source.get("as_of", "")),
                "source_url": reaction.get("source_url", bank.get("source_url", "")),
                "dominant_driver": dominant,
                "dominant_driver_label": FOCUS_LABELS[dominant],
            },
            "market_scenarios": _scenarios(code, dominant),
        }
    return {
        "as_of": source.get("as_of", ""),
        "classification_note": source.get("classification_note", ""),
        "logic": {
            "stance_score": "鷹派=+1、中性／未分類=0、鴿派=-1；有投票權者權重1.25、其餘1.00，取加權平均。分數≥+0.20為偏鷹、≤-0.20為偏鴿，其間為中性／分歧。",
            "reaction_weights": "權重是近一年官方決策、逐名投票與公開發言的訊號強度占比；只表示央行目前最關注的資訊，不是Taylor rule係數，也不直接等於升降息機率。",
            "impact_order": "先判斷資料相對央行預期的意外，再映射政策路徑；短端反映政策利率，長端另加期限溢價／QT／發債供給，最後才推導曲線、匯率與久期。",
            "guardrail": "所有結果均為條件式情境，不是點預測；若通膨與成長訊號互相衝突，使用供給型衝擊情境，不強行套用一般鷹鴿方向。",
        },
        "banks": banks,
    }
