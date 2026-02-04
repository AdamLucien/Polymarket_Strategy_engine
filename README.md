# SwissTony NO-only bot (Polymarket)

Minimalni skeleton pro NO-only strategii s filtry podle zadanych prahu.

## Rychly start
1. Nainstaluj zavislosti:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. Nastav klic a adresu penezenky:

```bash
export PM_PRIVATE_KEY="..."
```

Uprav `config.yaml`:
- `wallet.user_address`
- `risk.capital_usdc`
- nastav `execution.dry_run` na `false` az kdyz jsi si jisty

3. Spust:

```bash
python -m swiss_tony.main
```

## Godmode Dashboard
```bash
streamlit run godmode.py
```

## Executioner (manualni exekuce z JSON payloadu)
1. Vypln `.env` (viz `.env.example`).
2. Spust:
```bash
python execute.py
```

## Co to dela
- bere trhy z Gamma API
- filtruje kategorie (ban sport/crypto)
- hlida NO/YES ceny a likviditu
- uplatni "Time Squeeze" pravidlo
- uplatni risk limity
- zada NO limit prikazy (nebo jen loguje v `dry_run`)
- hlida stop-loss (NO < 0.85) a uzavira pozici

## Bezpecnost
Nekladu zadne ochrany proti nespravne konfiguraci klice/adresy. Ujisti se, ze bezi `dry_run`, dokud vse nesedi.
