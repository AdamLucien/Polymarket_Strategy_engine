import requests

print("🕵️ ZAHAJUJI DIAGNOSTIKU SÍTĚ...")

endpoints = [
    {
        "name": "CLOB API",
        "url": "https://clob.polymarket.com/markets",
        "params": {"active": "true", "limit": 10},
    },
    {
        "name": "GAMMA API (Alternative)",
        "url": "https://gamma-api.polymarket.com/markets",
        "params": {"active": "true", "limit": 10, "order": "volume"},
    },
]

headers = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json",
}

for ep in endpoints:
    print(f"\n📡 TESTUJI: {ep['name']} ({ep['url']})")
    try:
        r = requests.get(ep["url"], params=ep["params"], headers=headers, timeout=10)
        print(f"   STATUS CODE: {r.status_code}")

        if r.status_code == 200:
            data = r.json()

            if isinstance(data, list):
                print(f"   ✅ ÚSPĚCH: Vrátil se SEZNAM (List). Počet: {len(data)}")
                if len(data) > 0:
                    print(f"   🔎 Ukázka keys: {list(data[0].keys())}")
            elif isinstance(data, dict):
                print(f"   ✅ ÚSPĚCH: Vrátil se OBJEKT (Dict). Keys: {list(data.keys())}")
                if "data" in data and isinstance(data["data"], list):
                    print(f"   ➡️ Obsahuje pole 'data'. Počet: {len(data['data'])}")
                elif "data" in data:
                    print(f"   ⚠️ 'data' není list, ale {type(data['data'])}")
            else:
                print(f"   ❓ NEZNÁMÝ TYP: {type(data)}")
        else:
            print("   ❌ CHYBA: Server odmítl spojení.")
            print(f"   Body: {r.text[:200]}")
    except Exception as e:
        print(f"   💀 KRITICKÁ CHYBA: {str(e)}")

print("\n🏁 DIAGNOSTIKA DOKONČENA.")
