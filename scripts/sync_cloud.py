import base64
import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

TOKEN = os.environ.get("GITHUB_TOKEN", "")
HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "painel-afiliados-sync",
}
if TOKEN:
    HEADERS["Authorization"] = f"Bearer {TOKEN}"


def gh_get_json(url: str):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def gh_get_file_json(repo: str, path: str):
    meta = gh_get_json(f"https://api.github.com/repos/{repo}/contents/{path}")
    raw = base64.b64decode(meta["content"]).decode("utf-8-sig")
    return json.loads(raw)


def count_social_24h(social_data: dict, now: datetime) -> dict:
    cutoff = now - timedelta(hours=24)
    yt_up = yt_pub = ig_up = tk_up = 0
    for entry in social_data.values():
        if not isinstance(entry, dict):
            continue
        for plat, info in entry.items():
            if not isinstance(info, dict):
                continue
            up_str = info.get("uploaded_at", "")
            sch_str = info.get("scheduled_for", "")
            up_dt = datetime.fromisoformat(up_str.replace("Z", "+00:00")) if up_str else None
            sch_dt = datetime.fromisoformat(sch_str.replace("Z", "+00:00")) if sch_str else None
            pub_dt = sch_dt if sch_dt else up_dt
            if up_dt and cutoff <= up_dt <= now:
                if plat == "youtube":
                    yt_up += 1
                elif plat == "instagram":
                    ig_up += 1
                elif plat == "tiktok":
                    tk_up += 1
            if pub_dt and cutoff <= pub_dt <= now and plat == "youtube":
                yt_pub += 1
    return {
        "youtube_uploaded": yt_up,
        "youtube_published": yt_pub,
        "instagram_uploaded": ig_up,
        "tiktok_uploaded": tk_up,
    }


def fetch_workflows(repo: str, limit: int = 8) -> dict:
    data = gh_get_json(f"https://api.github.com/repos/{repo}/actions/runs?per_page={limit}")
    runs = []
    success = 0
    for r in data.get("workflow_runs", [])[:limit]:
        concl = r.get("conclusion") or r.get("status") or "unknown"
        if concl == "success":
            success += 1
        runs.append(
            {
                "name": r.get("name", ""),
                "conclusion": concl,
                "created_at": r.get("created_at", ""),
                "url": r.get("html_url", ""),
            }
        )
    return {
        "repo": repo,
        "success": success,
        "total": len(runs),
        "latest_status": runs[0]["conclusion"] if runs else "unknown",
        "runs": runs,
    }


def main():
    now = datetime.now(timezone.utc)
    out = {
        "synced_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "br_social_24h": {"youtube_uploaded": 0, "youtube_published": 0, "instagram_uploaded": 0, "tiktok_uploaded": 0},
        "br_youtube_cloud_history": [],
        "workflows": {},
    }

    try:
        social = gh_get_file_json("fabiomps-tech/achadinhos-ofertas", "data/social_log.json")
        out["br_social_24h"] = count_social_24h(social, now)
    except Exception as exc:
        out["br_social_error"] = str(exc)

    try:
        metrics = gh_get_file_json("fabiomps-tech/achadinhos-ofertas", "data/metrics_history.json")
        if isinstance(metrics, list):
            for item in metrics[-30:]:
                yt = item.get("youtube", {}) if isinstance(item, dict) else {}
                if yt.get("ok"):
                    out["br_youtube_cloud_history"].append(
                        {
                            "date": item.get("date", ""),
                            "subscribers": yt.get("subscribers", 0),
                            "total_views": yt.get("total_views", 0),
                            "video_count": yt.get("video_count", 0),
                        }
                    )
    except Exception as exc:
        out["br_metrics_error"] = str(exc)

    for key, repo in [("br", "fabiomps-tech/achadinhos-ofertas"), ("us", "fabiomps-tech/us-deals-engine")]:
        try:
            out["workflows"][key] = fetch_workflows(repo, limit=8)
        except Exception as exc:
            out["workflows"][key] = {"repo": repo, "error": str(exc), "success": 0, "total": 0, "runs": []}

    dest = Path("data/cloud_live.json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Updated data/cloud_live.json successfully.")


if __name__ == "__main__":
    main()
